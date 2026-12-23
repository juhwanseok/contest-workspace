import 'dart:convert';

import 'package:http/http.dart' as http;

import 'fish_api.dart';

/// 가게·낚시터·예상 비용을 서버(`GET /shops` 등)에서 가져와 담아 두는 곳.
/// 서버에 연결할 수 없으면 비어 있고, 화면은 시연 장소 기본값으로 동작한다.

Future<dynamic> _get(String path) async {
  try {
    final response = await http
        .get(Uri.parse('$apiBase$path'))
        .timeout(const Duration(seconds: 8));
    if (response.statusCode != 200) return null;
    return jsonDecode(utf8.decode(response.bodyBytes));
  } catch (_) {
    return null;
  }
}

/// 천 단위 쉼표를 넣은 금액 (예: 25,000원).
String formatWon(num v) =>
    '${v.round().toString().replaceAllMapped(RegExp(r'\B(?=(\d{3})+(?!\d))'), (_) => ',')}원';

class Shop {
  Shop(Map<String, dynamic> j)
    : id = j['id'],
      name = j['name'],
      address = j['address'] ?? '',
      district = j['district'] ?? '',
      lat = (j['lat'] as num).toDouble(),
      lng = (j['lng'] as num).toDouble(),
      featured = j['featured'] == true,
      reviewCount = (j['review_count'] as num?)?.toInt() ?? 0;

  final String id, name, address, district;
  final double lat, lng;
  final bool featured;
  final int reviewCount;

  /// "동삼어촌체험휴양마을 (…)" → 화면 좁은 자리에 들어가는 "동삼어촌체험마을"
  String get shortName => name.split(' (').first.replaceAll('휴양', '');
}

class SpotInfo {
  SpotInfo(Map<String, dynamic> j)
    : id = j['id'],
      name = j['name'],
      waterType = j['water_type'],
      indoor = j['indoor'] == true,
      address = j['address'] ?? '',
      lat = (j['lat'] as num?)?.toDouble(),
      lng = (j['lng'] as num?)?.toDouble(),
      feeText = j['fee_text'],
      personFee = (j['person_fee_from_won'] as num?)?.toInt(),
      distanceKm = (j['distance_km'] as num?)?.toDouble(),
      mainFish = j['main_fish'],
      facility = j['facility'];

  final String id, name, waterType, address;
  final bool indoor;
  final double? lat, lng, distanceKm;
  final String? feeText, mainFish, facility;
  final int? personFee;

  String get waterKo => waterType == 'sea' ? '바다' : '민물';

  /// "가게에서 1.4km" / 같은 곳이면 "가게와 같은 곳" (거리를 모르면 빈 글자).
  String get distanceLabel => distanceKm == null
      ? ''
      : (distanceKm! < 0.05 ? '가게와 같은 곳' : '가게에서 ${distanceKm}km');
  String get fee =>
      personFee != null ? '1인 ${formatWon(personFee!)}' : '요금은 가게에 문의';
}

/// 가게 상세: 시연 가게는 가격표·대여 품목이 들어 있다.
class ShopDetail {
  ShopDetail(Map<String, dynamic> j)
    : raw = j['shop'] as Map<String, dynamic>,
      spots = [
        for (final s in j['recommended_spots'] ?? const [])
          SpotInfo(s as Map<String, dynamic>),
      ];

  final Map<String, dynamic> raw;
  final List<SpotInfo> spots;

  List get _prices => raw['prices'] ?? const [];
  List get _rentalItems => raw['rental_items'] ?? const [];
  String? get hours => raw['hours'];

  /// 화면의 장비 이름에 맞는 대여 가격(원). 가게가 알려 준 것(낚싯대, 구명조끼)만 있고 나머지는 null(문의).
  int? priceWon(String item) {
    if (item.contains('낚싯대')) {
      for (final p in _prices) {
        if ((p['item'] as String).contains('낚싯대'))
          return (p['price_won'] as num).toInt();
      }
    }
    if (item.contains('구명조끼') &&
        _rentalItems.any(
          (x) => (x as String).contains('구명조끼') && x.contains('무료'),
        )) {
      return 0;
    }
    return null;
  }

  /// 가격 문구: 금액, "무료", 또는 문의.
  String priceFor(String item, {bool short = false}) {
    final p = priceWon(item);
    if (p == null) return short ? '문의' : '가게에 문의';
    return p == 0 ? '무료' : formatWon(p);
  }

  /// 서버에 연결할 수 없을 때 쓰는 시연 가게 기본값 (data/shops.json의 시연 가게와 같은 가격).
  static ShopDetail demoFallback() => ShopDetail({
    'shop': {
      'prices': [
        {'item': '낚싯대 대여(1개)', 'price_won': 5000},
      ],
      'rental_items': ['낚싯대 (1개 5,000원)', '구명조끼 (무료)'],
    },
    'recommended_spots': [],
  });
}

class Estimate {
  Estimate(Map<String, dynamic> j)
    : total = (j['total_won'] as num).toInt(),
      partial = j['total_is_partial'] == true,
      items = [
        for (final i in j['items'] ?? const [])
          if (i['price_won'] != null)
            (i['item'] as String, (i['price_won'] as num).toInt()),
      ];
  final int total;
  final bool partial;

  /// 1인 기준 항목과 금액 (낚시터 이용료, 대여료, 미끼 등).
  final List<(String, int)> items;

  /// 장비 대여료를 뺀 나머지 (낚시터 이용료·미끼 등, 1인 기준, 0원 제외).
  List<(String, int)> get extras => [
    for (final i in items)
      if (i.$2 > 0 && !i.$1.contains('낚싯대') && !i.$1.contains('구명조끼')) i,
  ];
}

class CatalogCache {
  List<Shop> shops = [];
  final details = <String, ShopDetail>{};
  final spotDetails = <String, SpotInfo>{};
  final estimates = <String, Estimate>{};
  String? selectedShopId, selectedSpotId;

  Shop? get selectedShop {
    for (final s in shops) {
      if (s.id == selectedShopId) return s;
    }
    return null;
  }

  ShopDetail? get detail => details[selectedShopId];

  /// 가격을 읽을 곳: 선택한 가게의 상세, 서버에서 가게 목록을 못 받았을 때는 시연 가게 기본값.
  ShopDetail? get priceSource =>
      detail ?? (shops.isEmpty ? ShopDetail.demoFallback() : null);

  SpotInfo? get selectedSpot {
    final id = selectedSpotId;
    if (id == null) return null;
    return spotDetails[id] ??
        detail?.spots.where((s) => s.id == id).firstOrNull ??
        allSpots.where((s) => s.id == id).firstOrNull;
  }

  Estimate? get estimate => estimates['$selectedShopId|$selectedSpotId'];

  /// 모든 낚시터 (지도에서 대여점과 색으로 구분해 보여 줄 때 쓴다).
  List<SpotInfo> allSpots = [];

  Future<void> loadAllSpots() async {
    if (allSpots.isNotEmpty) return;
    final j = await _get('/spots');
    if (j == null) return;
    allSpots = [
      for (final s in j['spots'] as List) SpotInfo(s as Map<String, dynamic>),
    ];
  }

  Future<void> loadShops() async {
    final j = await _get('/shops');
    if (j == null) return;
    shops = [
      for (final s in j['shops'] as List) Shop(s as Map<String, dynamic>),
    ];
    // 시연 가게(featured)가 기본 선택
    selectedShopId ??=
        (shops.where((s) => s.featured).firstOrNull ?? shops.firstOrNull)?.id;
  }

  void selectShop(String id) {
    if (selectedShopId == id) return;
    selectedShopId = id;
    selectedSpotId = null;
  }

  Future<void> loadDetail(String id) async {
    if (details.containsKey(id)) return;
    final j = await _get('/shops/$id');
    if (j != null) details[id] = ShopDetail(j as Map<String, dynamic>);
  }

  Future<void> loadSpot(String id) async {
    if (spotDetails.containsKey(id)) return;
    final j = await _get('/spots/$id');
    if (j == null) return;
    // 가게에서 온 거리(distance_km)는 상세 응답에 없으니 기존 값을 유지한다.
    final base = detail?.spots.where((s) => s.id == id).firstOrNull;
    final spot = j['spot'] as Map<String, dynamic>;
    final fee = j['fee'] as Map<String, dynamic>?;
    spotDetails[id] = SpotInfo({
      ...spot,
      'fee_text': spot['fee'],
      'person_fee_from_won': fee?['person_fee_from_won'],
      'distance_km': base?.distanceKm,
    });
  }

  Future<void> loadEstimate(String shopId, String spotId) async {
    final key = '$shopId|$spotId';
    if (estimates.containsKey(key)) return;
    final j = await _get('/estimate?shop_id=$shopId&spot_id=$spotId');
    if (j != null) estimates[key] = Estimate(j as Map<String, dynamic>);
  }
}
