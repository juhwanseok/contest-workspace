import 'package:flutter/material.dart';
import 'demo_banner.dart';
import 'kit.dart';
import 'trip.dart';

/// "예약": review the cart and the chosen spot, then request the reservation.
class BookingScreen extends StatefulWidget {
  const BookingScreen({super.key, required this.trip});
  final FishingTrip trip;

  @override
  State<BookingScreen> createState() => _BookingScreenState();
}

class _BookingScreenState extends State<BookingScreen> {
  FishingTrip get trip => widget.trip;

  /// 지금 고른 가게와 낚시터 (서버에서 못 받았으면 시연 장소).
  String get shopName =>
      trip.data.selectedShop?.shortName ?? trip.place.shortName;

  @override
  void initState() {
    super.initState();
    _prepare();
  }

  /// 가게 가격을 받은 뒤에 추천 장비를 담는다 (가격을 받기 전에 정하면 엉뚱한 장비가 담긴다).
  Future<void> _prepare() async {
    final id = trip.data.selectedShopId;
    if (id != null) await trip.data.loadDetail(id);
    // 낚시터를 골랐으면 이용료·미끼 등 그 밖의 비용도 받아 둔다.
    final spotId = trip.data.selectedSpotId;
    if (id != null && spotId != null) await trip.data.loadEstimate(id, spotId);
    if (!mounted) return;
    setState(() {
      if (trip.cart.isEmpty) trip.add(trip.recommended);
    });
  }

  @override
  Widget build(BuildContext context) => DesignFrame(
    header: FlowHeader(
      crumb: '달수 / 예약',
      // 홈의 장소 추천 흐름은 3단계 중 2단계, 장비 대여 흐름은 5단계 중 4단계
      step: trip.spotsFromHome ? 2 : 4,
      total: trip.spotsFromHome ? 3 : 5,
    ),
    body: ListView(
      padding: const EdgeInsets.fromLTRB(20, 16, 20, 32),
      children: [
        // 예약은 실제로 이루어지지 않는 시연 화면이라는 표시
        ClipRRect(
          borderRadius: BorderRadius.circular(8),
          child: const DemoBanner(),
        ),
        const SizedBox(height: 12),
        label(
          '예약 내용을 확인해 주세요',
          26,
          weight: FontWeight.w700,
          color: Palette.title,
          line: 40,
        ),
        const SizedBox(height: 4),
        label(
          '$shopName   ·   ${trip.party}명',
          14,
          color: Palette.sub,
          line: 22,
        ),
        const SizedBox(height: 20),
        _InfoCard(
          heading: '수령',
          value: '11월 28일 오전 9시',
          note: '$shopName 수령 창구',
        ),
        const SizedBox(height: 12),
        _spotCard(),
        const SizedBox(height: 28),
        Row(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            Expanded(
              child: label(
                '대여 장비',
                20,
                weight: FontWeight.w700,
                color: Palette.title,
                line: 28,
              ),
            ),
            label('1일 대여료 · 1인 기준', 13, color: Palette.sub, line: 20),
          ],
        ),
        const SizedBox(height: 8),
        for (final entry in trip.cart.entries.toList()) _itemRow(entry),
        if (trip.cart.isEmpty)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 16),
            child: label('담은 장비가 없어요.', 15, color: Palette.sub),
          ),
        Align(
          alignment: Alignment.centerLeft,
          child: TextButton.icon(
            onPressed: () async {
              await Navigator.of(context).pushNamed('/catalog');
              if (mounted) setState(() {});
            },
            icon: const Icon(Icons.add, size: 18, color: Palette.primary700),
            label: label(
              '장비 더 담기',
              15,
              weight: FontWeight.w700,
              color: Palette.primary700,
            ),
          ),
        ),
        // 낚시터 이용료·미끼 (장소 추천에서 낚시터를 골랐을 때)
        if (extras.isNotEmpty) ...[
          const SizedBox(height: 12),
          label(
            '낚시터 이용·미끼',
            20,
            weight: FontWeight.w700,
            color: Palette.title,
            line: 28,
          ),
          const SizedBox(height: 4),
          for (final (name, price) in extras)
            Container(
              padding: const EdgeInsets.symmetric(vertical: 12),
              decoration: const BoxDecoration(
                border: Border(bottom: BorderSide(color: Palette.cardBorder)),
              ),
              child: Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        label(name, 16, weight: FontWeight.w700, line: 24),
                        label(
                          '1인 ${won(price)}  ·  ${trip.party}명',
                          13,
                          color: Palette.sub,
                          line: 20,
                        ),
                      ],
                    ),
                  ),
                  label(won(price * trip.party), 16, weight: FontWeight.w700),
                ],
              ),
            ),
        ],
        const Divider(height: 24, color: Palette.cardBorder),
        Row(
          children: [
            Expanded(
              child: label(
                '합계  ·  ${trip.party}명 1일',
                16,
                weight: FontWeight.w500,
                color: Palette.body,
              ),
            ),
            label(
              trip.total == 0 && trip.unpricedKinds > 0 && extras.isEmpty
                  ? '가격 문의'
                  : won(trip.total + extrasTotal),
              22,
              weight: FontWeight.w700,
              line: 32,
            ),
          ],
        ),
        const SizedBox(height: 6),
        label(
          trip.unpricedKinds > 0
              ? '가게가 알려 준 가격 기준이에요. 가격을 모르는 장비 ${trip.unpricedKinds}종은 합계에 들어 있지 않아요.'
              : '가게가 알려 준 가격 기준이에요. 인원에 맞춰 수량을 바꿀 수 있어요.',
          13,
          color: Palette.sub,
          line: 20,
        ),
      ],
    ),
    footer: FooterBar(
      children: [
        AppButton(
          trip.cart.isEmpty ? '장비를 담아 주세요' : '예약 요청하기',
          onTap: trip.cart.isEmpty
              ? null
              : () {
                  trip.confirmed = false;
                  Navigator.of(context).pushNamed('/reservation');
                },
        ),
      ],
    ),
  );

  /// 장비 대여료 말고 드는 비용 (1인 기준 항목·금액). 낚시터를 안 골랐으면 비어 있다.
  List<(String, int)> get extras => trip.data.selectedSpotId == null
      ? const []
      : (trip.data.estimate?.extras ?? const []);

  int get extrasTotal => extras.fold(0, (sum, e) => sum + e.$2 * trip.party);

  /// 장소 추천에서 고른 낚시터 (서버 데이터).
  Widget _spotCard() {
    final spot = trip.data.selectedSpot;
    if (spot == null) {
      return _InfoCard(
        heading: '낚시 장소',
        value: trip.place.spotName,
        note: '장소 추천에서 고른 낚시터',
      );
    }
    return _InfoCard(
      heading: '낚시 장소',
      value: spot.name,
      note:
          '${spot.waterKo}  ·  ${spot.fee}'
          '${spot.distanceKm == null ? '' : '  ·  ${spot.distanceLabel}'}',
    );
  }

  Widget _itemRow(MapEntry<String, int> entry) {
    final gear = gearNamed(entry.key);
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 14),
      decoration: const BoxDecoration(
        border: Border(bottom: BorderSide(color: Palette.cardBorder)),
      ),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                label(gear.name, 17, weight: FontWeight.w700, line: 26),
                label(
                  '${gear.personal ? '1인' : '1개'} ${trip.priceLabel(gear)}'
                  '${(trip.priceOf(gear) ?? 0) > 0 ? '  ·  ${won(trip.priceOf(gear)! * entry.value)}' : ''}',
                  13,
                  color: Palette.sub,
                  line: 20,
                ),
              ],
            ),
          ),
          CountStepper(
            value: entry.value,
            unit: '개',
            onChanged: (q) => setState(() => trip.setQuantity(gear.name, q)),
          ),
        ],
      ),
    );
  }
}

class _InfoCard extends StatelessWidget {
  const _InfoCard({
    required this.heading,
    required this.value,
    required this.note,
  });
  final String heading, value, note;

  @override
  Widget build(BuildContext context) => SoftCard(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        label(
          heading,
          14,
          weight: FontWeight.w700,
          color: const Color(0xff103b70),
          line: 22,
        ),
        const SizedBox(height: 6),
        label(value, 18, weight: FontWeight.w700, line: 28),
        const SizedBox(height: 2),
        label(note, 13, color: Palette.sub, line: 20),
      ],
    ),
  );
}
