import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';

/// 핀 모양: 선택됨(이름 말풍선 + 파란 점), 다른 곳(작은 파란 점), 가게(작은 주황 점),
/// 민물 낚시터(작은 초록 점).
enum PinKind { selected, other, shop, fresh }

/// 지도에 꽂는 핀 하나. [id]가 있으면 눌러서 고를 수 있다.
class MapPin {
  const MapPin(this.point, this.label, {this.id, this.kind = PinKind.selected});
  final LatLng point;
  final String label;
  final String? id;
  final PinKind kind;
}

/// 지도에 보여 줄 내용 (가운데 좌표, 확대 단계, 핀들).
class MapSpec {
  const MapSpec(this.center, this.pins, {this.zoom = 15});
  final LatLng center;
  final List<MapPin> pins;
  final double zoom;
}

const _blue = Color(0xff1f6fd0);
const _ink = Color(0xff172a40);

/// OpenStreetMap 실제 지도 (API 키가 필요 없음). 출처 표시(© OpenStreetMap contributors)는
/// 화면 디자인에 이미 들어 있다.
/// [interactive]가 false면 화면 안의 작은 지도라서 두 손가락 확대만 허용한다
/// (한 손가락으로 끌면 지도가 아니라 화면이 스크롤되도록). 핀 누르기는 항상 된다.
class OsmMap extends StatelessWidget {
  const OsmMap({
    super.key,
    required this.spec,
    this.interactive = false,
    this.onPinTap,
  });
  final MapSpec spec;
  final bool interactive;
  final void Function(String id)? onPinTap;

  @override
  Widget build(BuildContext context) {
    // 선택된 핀이 맨 위에 그려지도록 마지막에 둔다.
    final pins = [
      ...spec.pins.where((p) => p.kind != PinKind.selected),
      ...spec.pins.where((p) => p.kind == PinKind.selected),
    ];
    return FlutterMap(
      key: ValueKey('${spec.center}-${spec.pins.length}-$interactive'),
      options: MapOptions(
        initialCenter: spec.center,
        initialZoom: spec.zoom,
        minZoom: 6,
        maxZoom: 18,
        interactionOptions: InteractionOptions(
          flags: interactive
              ? InteractiveFlag.all & ~InteractiveFlag.rotate
              : InteractiveFlag.pinchZoom | InteractiveFlag.doubleTapZoom,
        ),
      ),
      children: [
        TileLayer(
          urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
          userAgentPackageName: 'com.example.first_fishing',
        ),
        MarkerLayer(
          markers: [
            for (final pin in pins)
              if (pin.kind == PinKind.selected)
                Marker(
                  point: pin.point,
                  width: 170,
                  height: _Pin.height,
                  // 상자 가운데가 좌표이므로, 파란 점의 중심이 가운데에 오도록 위로 올려 그린다.
                  alignment: Alignment.center,
                  child: Transform.translate(
                    offset: Offset(0, -(_Pin.dotCenter - _Pin.height / 2)),
                    child: _Pin(pin.label),
                  ),
                )
              else
                Marker(
                  point: pin.point,
                  width: 40,
                  height: 40,
                  child: GestureDetector(
                    behavior: HitTestBehavior.opaque,
                    onTap: pin.id == null ? null : () => onPinTap?.call(pin.id!),
                    child: Center(child: _Dot(pin.kind)),
                  ),
                ),
          ],
        ),
      ],
    );
  }
}

class _Dot extends StatelessWidget {
  const _Dot(this.kind);
  final PinKind kind;

  @override
  Widget build(BuildContext context) => Container(
    width: 14,
    height: 14,
    decoration: BoxDecoration(
      color: switch (kind) {
        PinKind.shop => const Color(0xffe8833a),
        PinKind.fresh => const Color(0xff2e9e5b),
        _ => _blue,
      },
      shape: BoxShape.circle,
      border: Border.all(color: Colors.white, width: 2.5),
      boxShadow: const [BoxShadow(color: Color(0x55000000), blurRadius: 3)],
    ),
  );
}

class _Pin extends StatelessWidget {
  const _Pin(this.label);
  final String label;

  static const _bubble = 32.0, _gap = 3.0, _dot = 12.0;

  /// 핀 전체 높이와 파란 점 중심의 위치(위에서부터).
  static const height = _bubble + _gap + _dot;
  static const dotCenter = _bubble + _gap + _dot / 2;

  @override
  Widget build(BuildContext context) => Column(
    mainAxisSize: MainAxisSize.min,
    children: [
      Container(
        height: _bubble,
        alignment: Alignment.center,
        padding: const EdgeInsets.symmetric(horizontal: 10),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(14),
          boxShadow: const [
            BoxShadow(color: Color(0x33000000), blurRadius: 6, offset: Offset(0, 2)),
          ],
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.phishing, size: 16, color: _blue),
            const SizedBox(width: 5),
            Flexible(
              child: Text(
                label,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  fontFamily: 'Noto Sans KR',
                  fontSize: 13,
                  fontWeight: FontWeight.w700,
                  color: _ink,
                ),
              ),
            ),
          ],
        ),
      ),
      const SizedBox(height: _gap),
      Container(
        width: _dot,
        height: _dot,
        decoration: BoxDecoration(
          color: _blue,
          shape: BoxShape.circle,
          border: Border.all(color: Colors.white, width: 2.5),
          boxShadow: const [BoxShadow(color: Color(0x44000000), blurRadius: 3)],
        ),
      ),
    ],
  );
}
