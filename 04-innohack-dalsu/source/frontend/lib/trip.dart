import 'dart:typed_data';

import 'aquarium.dart';
import 'data_api.dart';
import 'demo_place.dart';
import 'fish_api.dart';
import 'osm_map.dart';

/// A rental item. [price] is only a sample: the real price comes from the
/// selected shop's data (see [FishingTrip.priceOf]); items the shop gave no price for are "문의".
class Gear {
  const Gear(this.name, this.route, this.price, {this.personal = true});
  final String name, route;
  final int price;

  /// Personal gear is rented one per person; shared gear (뜰채) once per group.
  final bool personal;
}

const gears = [
  Gear('바다용 세트', 'starter-set', 18000),
  Gear('민물용 세트', 'float-set', 22000),
  Gear('낚싯대 단품', 'rod', 8000),
  Gear('스피닝 릴', 'reel', 6000),
  Gear('구명조끼', 'life-jacket', 5000),
  Gear('뜰채', 'net', 4000, personal: false),
];

Gear gearNamed(String name) => gears.firstWhere((g) => g.name == name);
Gear? gearAt(String route) {
  for (final g in gears) {
    if (g.route == route) return g;
  }
  return null;
}

String won(int value) {
  final digits = value.toString();
  final out = StringBuffer();
  for (var i = 0; i < digits.length; i++) {
    if (i > 0 && (digits.length - i) % 3 == 0) out.write(',');
    out.write(digits[i]);
  }
  return '$out원';
}

/// Everything the visitor chose during this run of the app.
class FishingTrip {
  FishingTrip({
    AquariumStore? aquarium,
    this.place = DemoPlace.fallback,
    CatalogCache? data,
  }) : aquarium = aquarium ?? AquariumStore(),
       data = data ?? CatalogCache();

  /// 시연 장소 (영도 동삼어촌체험휴양마을).
  final DemoPlace place;

  /// 서버에서 가져온 가게·낚시터·예상 비용.
  final CatalogCache data;

  /// 폰에 저장되는 나의 어항.
  final AquariumStore aquarium;
  List<AquariumRecord> get records => aquarium.records;

  /// 마지막으로 보여 준 지도 — 전체 화면 지도가 같은 내용을 크게 보여 준다.
  MapSpec? lastMap;

  /// lastMap이 어느 화면의 지도였는지 ('rental-map', 'spots', 'photo-map').
  String? lastMapRoute;

  /// 홈의 "장소 추천"으로 들어왔는지 (그러면 단계 표시가 1단계부터).
  bool spotsFromHome = false;

  /// 지금 판별 결과를 어항에 이미 담았는지 (두 번 담기지 않게).
  bool saved = false;

  /// 백엔드가 판별한 결과 (어종·위험도·주의사항·누끼).
  FishResult? fish;

  final choices = <String, int>{};

  /// Party size once "함께 가요" is chosen.
  int groupSize = 2;

  /// Rental cart in the order items were added: gear name → quantity.
  final cart = <String, int>{};

  /// Whether the shop has approved the reservation (simulated).
  bool confirmed = false;

  int rating = 0;
  String review = '';

  /// The last photo taken with the camera, shown on the result screen.
  Uint8List? photo;

  static const minGroup = 2, maxGroup = 6;

  int get party => (choices['party'] ?? 0) == 1 ? groupSize : 1;
  bool get ownsGear => (choices['owned-gear'] ?? 0) == 1;

  /// 선택한 가게가 알려 준 대여 가격(원). 데이터에 없으면 null(문의), 무료면 0.
  int? priceOf(Gear gear) => data.priceSource?.priceWon(gear.name);

  /// 화면에 보여 줄 가격 문구 (금액·무료·문의).
  String priceLabel(Gear gear, {bool short = false}) =>
      data.priceSource?.priceFor(gear.name, short: short) ?? (short ? '문의' : '가게에 문의');

  /// What to rent for this party: the rod this shop actually lists (else a
  /// starter set), or only life jackets for visitors who bring their own rod.
  Gear get recommended => gearNamed(
    ownsGear ? '구명조끼' : (priceOf(gearNamed('낚싯대 단품')) != null ? '낚싯대 단품' : '바다용 세트'),
  );

  int defaultQuantity(Gear gear) => gear.personal ? party : 1;

  /// Adds [gear] for the party; an item already in the cart keeps its count.
  void add(Gear gear) =>
      cart.putIfAbsent(gear.name, () => defaultQuantity(gear));

  void setQuantity(String name, int quantity) {
    if (quantity <= 0) {
      cart.remove(name);
    } else {
      cart[name] = quantity;
    }
  }

  /// The cart, or the recommendation while the cart is still empty.
  Map<String, int> get booked =>
      cart.isEmpty ? {recommended.name: defaultQuantity(recommended)} : cart;

  /// The item the shop screens track: the first set, else the first item.
  String get mainItem => booked.keys.firstWhere(
    (name) => name.endsWith('세트'),
    orElse: () => booked.keys.first,
  );
  int get mainQuantity => booked[mainItem]!;

  /// 합계: 가격을 아는 장비만 더한다 (가격을 모르는 장비는 [unpricedKinds]로 따로 알린다).
  int get total => booked.entries.fold(
    0,
    (sum, e) => sum + (priceOf(gearNamed(e.key)) ?? 0) * e.value,
  );
  int get unpricedKinds =>
      booked.keys.where((name) => priceOf(gearNamed(name)) == null).length;
  String get summary =>
      booked.entries.map((e) => '${e.key} × ${e.value}').join(', ');
}
