import 'dart:convert';

import 'package:http/http.dart' as http;

import 'fish_api.dart';

/// 시연 장소. 우리 서버의 시연 가게(`GET /shops?featured=true`)에서 가져오고,
/// 서버에 연결할 수 없으면 같은 내용의 기본값을 쓴다 (화면이 비지 않게).
class DemoPlace {
  const DemoPlace({
    required this.shopId,
    required this.shopName,
    required this.shortName,
    required this.district,
    required this.spotName,
    required this.spotShort,
    required this.lat,
    required this.lng,
  });

  final String shopId, shopName, shortName, district, spotName, spotShort;
  final double lat, lng;

  /// 부산 영도 동삼어촌체험휴양마을 (data/shops.json의 시연 가게와 같은 값).
  static const fallback = DemoPlace(
    shopId: 'shop-demo-dongsam',
    shopName: '동삼어촌체험휴양마을 (동삼어촌계 유어장 낚시터)',
    shortName: '동삼어촌체험마을',
    district: '영도구',
    spotName: '동삼어촌계 유어장 낚시터',
    spotShort: '동삼어촌계 유어장',
    lat: 35.06978643,
    lng: 129.0812768,
  );
}

Future<DemoPlace> loadDemoPlace() async {
  try {
    final list = jsonDecode(
      utf8.decode(
        (await http
                .get(Uri.parse('$apiBase/shops?featured=true'))
                .timeout(const Duration(seconds: 6)))
            .bodyBytes,
      ),
    );
    final shop = (list['shops'] as List).first as Map<String, dynamic>;
    final detail = jsonDecode(
      utf8.decode(
        (await http
                .get(Uri.parse('$apiBase/shops/${shop['id']}'))
                .timeout(const Duration(seconds: 6)))
            .bodyBytes,
      ),
    );
    final spot = (detail['recommended_spots'] as List).first;
    final name = shop['name'] as String;
    final spotName = spot['name'] as String;
    return DemoPlace(
      shopId: shop['id'],
      shopName: name,
      // "동삼어촌체험휴양마을 (…)" → 화면 좁은 자리에 들어가는 "동삼어촌체험마을"
      shortName: name.split(' (').first.replaceAll('휴양', ''),
      district: shop['district'] ?? DemoPlace.fallback.district,
      spotName: spotName,
      spotShort: spotName.replaceAll(' 낚시터', ''),
      lat: (shop['lat'] as num).toDouble(),
      lng: (shop['lng'] as num).toDouble(),
    );
  } catch (_) {
    return DemoPlace.fallback;
  }
}
