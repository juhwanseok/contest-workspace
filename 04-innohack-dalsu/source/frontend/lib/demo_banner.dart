import 'package:flutter/material.dart';

/// "시연 화면" 띠: 서비스의 핵심(가게 위치 확인 → 대여 → 낚시터 → 채비 → 어항)이 아니라
/// 예약 흐름을 보여 주는 화면이라는 것을 알린다 (실제 예약은 이루어지지 않는다).
class DemoBanner extends StatelessWidget {
  const DemoBanner({super.key});

  @override
  Widget build(BuildContext context) => Container(
    width: double.infinity,
    height: 26,
    color: const Color(0xfffff3d6),
    alignment: Alignment.center,
    child: const Text(
      '시연 화면  ·  실제 예약은 이루어지지 않아요',
      style: TextStyle(
        fontFamily: 'Noto Sans KR',
        fontSize: 12,
        fontWeight: FontWeight.w700,
        color: Color(0xff8a5a00),
      ),
    ),
  );
}
