import 'package:flutter/material.dart';

import 'kit.dart';

enum FishingWaterType { freshwater, sea }

enum FishingGuideKind { bream, surfcasting }

class SetupWaterScreen extends StatefulWidget {
  const SetupWaterScreen({super.key});

  @override
  State<SetupWaterScreen> createState() => _SetupWaterScreenState();
}

class _SetupWaterScreenState extends State<SetupWaterScreen> {
  FishingWaterType? selected;

  @override
  Widget build(BuildContext context) => DesignFrame(
    header: const FlowHeader(crumb: '장비 세팅 / 낚시 환경', step: 1, total: 3),
    body: ListView(
      padding: const EdgeInsets.fromLTRB(20, 16, 20, 28),
      children: [
        label('어디에서 낚시할까요?', 25, weight: FontWeight.w700, line: 36),
        const SizedBox(height: 4),
        label('여행 일정에 맞는 낚시 환경을 골라 주세요.', 14, color: Palette.sub, line: 22),
        const SizedBox(height: 16),
        const _OtterTip(message: '동남권에서는 강과 저수지, 바다에서 낚시를 즐길 수 있어요.'),
        const SizedBox(height: 20),
        _WaterCard(
          title: '민물낚시',
          subtitle: '강 · 저수지',
          art: 'water-fresh.png',
          selected: selected == FishingWaterType.freshwater,
          onTap: () => setState(() => selected = FishingWaterType.freshwater),
        ),
        const SizedBox(height: 12),
        _WaterCard(
          title: '바다낚시',
          subtitle: '방파제 · 바닷가',
          art: 'water-sea.png',
          selected: selected == FishingWaterType.sea,
          onTap: () => setState(() => selected = FishingWaterType.sea),
        ),
      ],
    ),
    footer: FooterBar(
      children: [
        AppButton(
          selected == null ? '낚시 환경을 선택해 주세요' : '선택하고 다음으로',
          onTap: selected == null
              ? null
              : () => Navigator.of(context).pushNamed(
                  selected == FishingWaterType.freshwater
                      ? '/setup-freshwater'
                      : '/setup-sea',
                ),
        ),
      ],
    ),
  );
}

class _WaterCard extends StatelessWidget {
  const _WaterCard({
    required this.title,
    required this.subtitle,
    required this.art,
    required this.selected,
    required this.onTap,
  });

  final String title, subtitle, art;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Material(
    color: selected ? Palette.primary50 : Colors.white,
    shape: RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(18),
      side: BorderSide(
        color: selected ? Palette.primary : const Color(0xffdfe8ef),
        width: selected ? 2 : 1,
      ),
    ),
    clipBehavior: Clip.antiAlias,
    child: InkWell(
      onTap: onTap,
      child: SizedBox(
        height: 132,
        child: Row(
          children: [
            Padding(
              padding: const EdgeInsets.all(10),
              child: ClipRRect(
                borderRadius: BorderRadius.circular(13),
                child: Image.asset(
                  'assets/art/setup/$art',
                  width: 132,
                  height: 110,
                  fit: BoxFit.cover,
                  excludeFromSemantics: true,
                ),
              ),
            ),
            const SizedBox(width: 4),
            Expanded(
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  label(
                    title,
                    19,
                    weight: FontWeight.w700,
                    color: Palette.title,
                    line: 28,
                  ),
                  const SizedBox(height: 3),
                  _Pill(text: subtitle),
                ],
              ),
            ),
            Padding(
              padding: const EdgeInsets.only(left: 4, right: 14),
              child: Icon(
                selected ? Icons.check_circle_rounded : Icons.chevron_right,
                size: 26,
                color: selected ? Palette.primary : const Color(0xff64809b),
              ),
            ),
          ],
        ),
      ),
    ),
  );
}

class SetupMethodScreen extends StatefulWidget {
  const SetupMethodScreen({super.key, required this.water});

  final FishingWaterType water;

  @override
  State<SetupMethodScreen> createState() => _SetupMethodScreenState();
}

class _SetupMethodScreenState extends State<SetupMethodScreen> {
  _FishingMethodOption? selected;

  bool get isSea => water == FishingWaterType.sea;

  FishingWaterType get water => widget.water;

  void _continue() {
    final method = selected;
    if (method == null) return;
    final route = method.route;
    if (route != null) {
      Navigator.of(context).pushNamed('/$route');
      return;
    }
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => _FishingKnotPickerScreen(methodName: method.name),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final methods = isSea ? _seaMethods : _freshwaterMethods;
    final waterName = isSea ? '바다' : '민물';

    return DesignFrame(
      header: FlowHeader(crumb: '장비 세팅 / $waterName 방법', step: 2, total: 3),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(20, 16, 20, 28),
        children: [
          label(
            '어떤 $waterName 낚시를 할까요?',
            24,
            weight: FontWeight.w700,
            line: 36,
          ),
          const SizedBox(height: 4),
          label(
            '낚시 방법을 고르면 필요한 연결 매듭도 함께 볼 수 있어요.',
            14,
            color: Palette.sub,
            line: 22,
          ),
          const SizedBox(height: 14),
          const _OtterTip(message: '대여 장비에 맞는 방법을 고르면 달수가 처음 세팅부터 같이 할게요!'),
          const SizedBox(height: 16),
          for (final method in methods) ...[
            _MethodCard(
              method: method,
              selected: selected == method,
              onTap: () => setState(() => selected = method),
            ),
            const SizedBox(height: 10),
          ],
        ],
      ),
      footer: FooterBar(
        children: [
          AppButton(
            selected == null ? '낚시 방법을 선택해 주세요' : '${selected!.name} 시작하기',
            onTap: selected == null ? null : _continue,
          ),
        ],
      ),
    );
  }
}

class _FishingMethodOption {
  const _FishingMethodOption({
    required this.name,
    required this.description,
    required this.art,
    this.route,
  });

  final String name, description, art;
  final String? route;
}

const _freshwaterMethods = [
  _FishingMethodOption(
    name: '붕어대낚시',
    description: '찌와 봉돌로 수심을 맞춰 붕어 입질을 기다려요.',
    art: 'method-fresh-1.png',
    route: 'setup-guide-bream',
  ),
  _FishingMethodOption(
    name: '릴 던질낚시',
    description: '릴로 미끼 채비를 던져 바닥층을 노려요.',
    art: 'method-fresh-2.png',
  ),
  _FishingMethodOption(
    name: '견지낚시',
    description: '줄을 물 흐름에 맡겨 미끼를 자연스럽게 흘려요.',
    art: 'method-fresh-3.png',
  ),
  _FishingMethodOption(
    name: '민물 루어낚시',
    description: '루어를 던지고 감아 움직이며 어종을 찾아요.',
    art: 'method-fresh-4.png',
  ),
  _FishingMethodOption(
    name: '플라이낚시',
    description: '가벼운 털바늘을 물 위나 아래로 흘려요.',
    art: 'method-fresh-5.png',
  ),
];

const _seaMethods = [
  _FishingMethodOption(
    name: '원투낚시',
    description: '봉돌 채비를 멀리 던져 바닥층을 탐색해요.',
    art: 'method-sea-1.png',
    route: 'setup-guide-cast',
  ),
  _FishingMethodOption(
    name: '릴찌낚시',
    description: '찌로 수심을 맞추고 미끼를 조류에 흘려요.',
    art: 'method-sea-2.png',
  ),
  _FishingMethodOption(
    name: '민장대낚시',
    description: '릴 없이 고정 채비로 가까운 포인트를 노려요.',
    art: 'method-sea-3.png',
  ),
  _FishingMethodOption(
    name: '루어낚시',
    description: '루어를 움직여 연안 어종의 입질을 유도해요.',
    art: 'method-sea-4.png',
  ),
  _FishingMethodOption(
    name: '선상 외줄낚시',
    description: '배에서 봉돌 채비를 내려 바닥층을 공략해요.',
    art: 'method-sea-5.png',
  ),
];

class _MethodCard extends StatelessWidget {
  const _MethodCard({
    required this.method,
    required this.selected,
    required this.onTap,
  });

  final _FishingMethodOption method;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: Colors.transparent,
      borderRadius: BorderRadius.circular(16),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Container(
          decoration: BoxDecoration(
            color: selected ? Palette.primary50 : Colors.white,
            borderRadius: BorderRadius.circular(16),
            border: Border.all(
              color: selected ? const Color(0xff9dc8f4) : Palette.cardBorder,
              width: selected ? 1.5 : 1,
            ),
          ),
          child: Padding(
            padding: const EdgeInsets.all(9),
            child: Row(
              children: [
                ClipRRect(
                  borderRadius: BorderRadius.circular(11),
                  child: Image.asset(
                    'assets/art/setup/${method.art}',
                    width: 108,
                    height: 76,
                    fit: BoxFit.cover,
                    excludeFromSemantics: true,
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      label(
                        method.name,
                        16,
                        weight: FontWeight.w700,
                        color: Palette.title,
                        line: 24,
                      ),
                      const SizedBox(height: 3),
                      label(
                        method.description,
                        12,
                        color: Palette.sub,
                        line: 18,
                      ),
                    ],
                  ),
                ),
                Icon(
                  selected ? Icons.check_circle_rounded : Icons.chevron_right,
                  size: 23,
                  color: selected ? Palette.primary : const Color(0xff64809b),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _Pill extends StatelessWidget {
  const _Pill({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
    decoration: BoxDecoration(
      color: Palette.primary100,
      borderRadius: BorderRadius.circular(999),
    ),
    child: label(
      text,
      12,
      weight: FontWeight.w600,
      color: Palette.primary700,
      line: 18,
    ),
  );
}

class _KnotInstructionStep {
  const _KnotInstructionStep({
    required this.title,
    required this.say,
    required this.icon,
    this.image,
  });

  final String title, say;
  final IconData icon;
  final String? image;
}

class _KnotAdvice {
  const _KnotAdvice({
    required this.name,
    required this.use,
    required this.source,
    required this.steps,
  });

  final String name, use, source;
  final List<_KnotInstructionStep> steps;
}

const _palomarKnot = _KnotAdvice(
  name: '팔로마 매듭',
  use: '바늘·스냅·도래를 본줄 끝에 묶을 때, 특히 합사에 쓰기 좋아요.',
  source: 'Take Me Fishing · Palomar Knot',
  steps: [
    _KnotInstructionStep(
      title: '줄을 두 겹으로 접어요',
      say: '줄 끝을 10~15cm 정도 접어 두 줄을 만들어요.',
      icon: Icons.compare_arrows_rounded,
      image: 'assets/art/knot-step-01.png',
    ),
    _KnotInstructionStep(
      title: '접은 고리를 바늘귀에 넣어요',
      say: '접힌 고리 쪽을 바늘귀에 통과시켜요.',
      icon: Icons.input_rounded,
      image: 'assets/art/knot-step-02.png',
    ),
    _KnotInstructionStep(
      title: '두 줄로 느슨한 매듭을 만들어요',
      say: '바늘 위쪽에 접은 줄로 느슨한 한 번 매듭을 만들어요.',
      icon: Icons.all_inclusive_rounded,
      image: 'assets/art/knot-step-03.png',
    ),
    _KnotInstructionStep(
      title: '큰 고리를 바늘 위로 넘겨요',
      say: '접힌 고리를 바늘 전체에 걸어 통과시켜요.',
      icon: Icons.swipe_rounded,
      image: 'assets/art/knot-step-04.png',
    ),
    _KnotInstructionStep(
      title: '고리를 천천히 당겨요',
      say: '줄을 물로 적신 다음 본줄과 끝줄을 천천히 당겨요.',
      icon: Icons.water_drop_outlined,
      image: 'assets/art/knot-step-05.png',
    ),
    _KnotInstructionStep(
      title: '매듭을 조이고 확인해요',
      say: '매듭이 바늘귀에 붙으면 양쪽을 당겨 확인하고 남은 줄을 잘라요.',
      icon: Icons.check_circle_outline_rounded,
      image: 'assets/art/knot-step-06.png',
    ),
    _KnotInstructionStep(
      title: '팔로마 매듭 완성!',
      say: '바늘이나 도래가 빠지지 않는지 한 번 더 당겨 봐요.',
      icon: Icons.verified_outlined,
      image: 'assets/art/knot-step-07.png',
    ),
  ],
);

const _improvedClinchKnot = _KnotAdvice(
  name: '개량 클린치 매듭',
  use: '나일론·카본 줄 끝에 바늘, 도래, 스냅을 고정할 때 써요.',
  source: 'Take Me Fishing · Improved Clinch Knot',
  steps: [
    _KnotInstructionStep(
      title: '줄을 고리 안으로 넣어요',
      say: '줄 끝을 바늘귀나 도래 고리에 통과시키고 여유를 남겨요.',
      icon: Icons.input_rounded,
    ),
    _KnotInstructionStep(
      title: '본줄에 5~6번 감아요',
      say: '짧은 줄 끝을 본줄 둘레에 일정하게 감아요.',
      icon: Icons.refresh_rounded,
    ),
    _KnotInstructionStep(
      title: '처음 생긴 고리에 통과해요',
      say: '감은 줄 끝을 바늘귀 가까이에 생긴 작은 고리로 넣어요.',
      icon: Icons.subdirectory_arrow_right_rounded,
    ),
    _KnotInstructionStep(
      title: '큰 고리에도 넣어요',
      say: '끝줄을 방금 생긴 큰 고리로 다시 통과시켜요.',
      icon: Icons.redo_rounded,
    ),
    _KnotInstructionStep(
      title: '적신 뒤 천천히 조여요',
      say: '줄을 적시고 본줄을 당겨 매듭을 붙인 뒤, 빠짐을 확인해요.',
      icon: Icons.water_drop_outlined,
    ),
  ],
);

const _uniKnot = _KnotAdvice(
  name: '유니 매듭',
  use: '바늘·루어·도래 연결이나 릴 스풀에 원줄을 묶을 때 두루 써요.',
  source: 'Take Me Fishing · Uni Knot',
  steps: [
    _KnotInstructionStep(
      title: '줄을 고리에 통과해요',
      say: '바늘귀나 도래 고리에 줄을 넣고 끝을 넉넉히 남겨요.',
      icon: Icons.input_rounded,
    ),
    _KnotInstructionStep(
      title: '끝줄로 고리를 만들어요',
      say: '끝줄을 본줄 옆으로 되돌려 작은 고리를 만들어요.',
      icon: Icons.gesture_rounded,
    ),
    _KnotInstructionStep(
      title: '고리 안으로 5~6번 감아요',
      say: '끝줄을 두 줄과 고리 안쪽으로 통과시키며 감아요.',
      icon: Icons.refresh_rounded,
    ),
    _KnotInstructionStep(
      title: '끝줄을 당겨 코일을 모아요',
      say: '줄을 살짝 적시고 끝줄을 당겨 감은 부분을 가지런히 해요.',
      icon: Icons.water_drop_outlined,
    ),
    _KnotInstructionStep(
      title: '본줄을 당겨 고리에 붙여요',
      say: '본줄을 당겨 매듭을 고리 가까이 밀고 남은 끝을 정리해요.',
      icon: Icons.check_circle_outline_rounded,
    ),
  ],
);

const _doubleUniKnot = _KnotAdvice(
  name: '더블 유니 매듭',
  use: '합사 본줄과 쇼크리더처럼 두 줄을 이어야 할 때 써요.',
  source: 'Take Me Fishing · Double Uni Knot',
  steps: [
    _KnotInstructionStep(
      title: '두 줄을 겹쳐 놓아요',
      say: '본줄과 리더를 20cm 정도 겹쳐 잡아요.',
      icon: Icons.compare_arrows_rounded,
    ),
    _KnotInstructionStep(
      title: '첫 번째 유니 고리를 만들어요',
      say: '한쪽 끝으로 고리를 만들고 겹친 줄 둘레를 5번 감아요.',
      icon: Icons.all_inclusive_rounded,
    ),
    _KnotInstructionStep(
      title: '첫 매듭을 살짝 조여요',
      say: '코일을 모으되 두 매듭이 만날 수 있게 너무 세게 조이지 않아요.',
      icon: Icons.compress_rounded,
    ),
    _KnotInstructionStep(
      title: '반대쪽도 같은 방식으로 묶어요',
      say: '다른 줄 끝으로 반대 방향의 유니 매듭을 만들어요.',
      icon: Icons.swap_horiz_rounded,
    ),
    _KnotInstructionStep(
      title: '적시고 양쪽 본줄을 당겨요',
      say: '두 매듭이 서로 맞닿을 때까지 양쪽 본줄을 천천히 당겨요.',
      icon: Icons.water_drop_outlined,
    ),
    _KnotInstructionStep(
      title: '양쪽 끝을 정리해요',
      say: '짧은 끝줄을 남기고 자른 뒤 연결부를 당겨 확인해요.',
      icon: Icons.check_circle_outline_rounded,
    ),
  ],
);

const _dropperLoopKnot = _KnotAdvice(
  name: '드롭퍼 루프',
  use: '원줄 중간에 가지바늘이나 봉돌을 달아 바닥 채비를 만들 때 써요.',
  source: 'Take Me Fishing · Dropper Loop Knot',
  steps: [
    _KnotInstructionStep(
      title: '원줄 중간에 고리를 만들어요',
      say: '가지바늘을 달 위치에서 줄을 접어 고리를 만들어요.',
      icon: Icons.gesture_rounded,
    ),
    _KnotInstructionStep(
      title: '겹친 줄을 여러 번 감아요',
      say: '고리를 잡은 채 겹친 줄을 5번 이상 감아요.',
      icon: Icons.refresh_rounded,
    ),
    _KnotInstructionStep(
      title: '처음 만든 고리를 가운데로 빼요',
      say: '처음 만든 고리를 감긴 줄 가운데 구멍으로 통과시켜요.',
      icon: Icons.subdirectory_arrow_right_rounded,
    ),
    _KnotInstructionStep(
      title: '양쪽 줄을 당겨 모양을 잡아요',
      say: '양쪽을 반대 방향으로 당겨 고리를 세우고, 고리에 바늘을 연결해요.',
      icon: Icons.check_circle_outline_rounded,
    ),
  ],
);

const _nonSlipLoopKnot = _KnotAdvice(
  name: '논슬립 루프 매듭',
  use: '루어가 고정되지 않고 자연스럽게 움직이게 연결할 때 써요.',
  source: 'Take Me Fishing · Non-Slip Loop Knot',
  steps: [
    _KnotInstructionStep(
      title: '줄 끝에서 한 번 매듭을 만들어요',
      say: '줄 끝에서 10cm쯤 안쪽에 느슨한 한 번 매듭을 만들어요.',
      icon: Icons.gesture_rounded,
    ),
    _KnotInstructionStep(
      title: '루어 고리에 넣고 되돌려요',
      say: '끝줄을 루어 고리에 통과한 뒤 방금 만든 매듭 고리로 되돌려요.',
      icon: Icons.input_rounded,
    ),
    _KnotInstructionStep(
      title: '본줄을 3~5번 감아요',
      say: '끝줄을 본줄 둘레에 감아 주고 다시 매듭 고리로 가져와요.',
      icon: Icons.refresh_rounded,
    ),
    _KnotInstructionStep(
      title: '매듭 고리를 다시 통과해요',
      say: '끝줄을 매듭 고리로 통과시켜 고정해요.',
      icon: Icons.redo_rounded,
    ),
    _KnotInstructionStep(
      title: '고리 크기를 남기고 조여요',
      say: '줄을 적신 뒤 본줄과 끝줄을 당겨 원하는 고리를 남기고 확인해요.',
      icon: Icons.water_drop_outlined,
    ),
  ],
);

List<_KnotAdvice> _knotsForMethod(String methodName) {
  if (methodName.contains('루어')) {
    return [_nonSlipLoopKnot, _improvedClinchKnot, _doubleUniKnot];
  }
  if (methodName.contains('원투') || methodName.contains('릴 던질')) {
    return [_improvedClinchKnot, _dropperLoopKnot, _doubleUniKnot];
  }
  if (methodName.contains('선상')) {
    return [_dropperLoopKnot, _uniKnot, _doubleUniKnot];
  }
  if (methodName.contains('플라이')) {
    return [_improvedClinchKnot, _doubleUniKnot, _nonSlipLoopKnot];
  }
  if (methodName.contains('릴찌') || methodName.contains('민장대')) {
    return [_palomarKnot, _uniKnot, _doubleUniKnot];
  }
  if (methodName.contains('견지')) {
    return [_uniKnot, _doubleUniKnot, _dropperLoopKnot];
  }
  return [_palomarKnot, _uniKnot, _dropperLoopKnot];
}

class _FishingKnotPickerScreen extends StatelessWidget {
  const _FishingKnotPickerScreen({required this.methodName});

  final String methodName;

  @override
  Widget build(BuildContext context) {
    final knots = _knotsForMethod(methodName);
    return DesignFrame(
      header: FlowHeader(crumb: '$methodName / 매듭 선택', step: 3, total: 3),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(20, 16, 20, 24),
        children: [
          label('어떤 연결이 필요할까요?', 24, weight: FontWeight.w700, line: 36),
          const SizedBox(height: 4),
          label(
            '채비 상황을 고르면 달수가 매듭 순서를 한 장씩 보여줘요.',
            14,
            color: Palette.sub,
            line: 22,
          ),
          const SizedBox(height: 12),
          _OtterTip(
            message: '$methodName에 자주 쓰이는 연결법이에요. 줄 종류와 채비에 맞는 것을 골라요!',
          ),
          const SizedBox(height: 14),
          SoftCard(
            color: Palette.warningBg,
            padding: const EdgeInsets.all(12),
            child: label(
              '매듭은 줄을 적신 뒤 천천히 조이고, 출발 전에 양쪽을 당겨 풀리지 않는지 확인해요.',
              12,
              color: Palette.warning,
              line: 19,
            ),
          ),
          const SizedBox(height: 14),
          for (final knot in knots) ...[
            _KnotAdviceCard(knot: knot),
            const SizedBox(height: 10),
          ],
          const SizedBox(height: 4),
          label(
            '참고 사이트: Take Me Fishing — 매듭별 용도와 묶는 순서를 바탕으로 초보자용 문장으로 정리했어요.',
            11,
            color: Palette.sub,
            line: 17,
          ),
        ],
      ),
      footer: FooterBar(
        children: [
          AppButton(
            '방식 선택으로',
            secondary: true,
            onTap: () => Navigator.of(context).pop(),
          ),
        ],
      ),
    );
  }
}

class _KnotAdviceCard extends StatelessWidget {
  const _KnotAdviceCard({required this.knot});

  final _KnotAdvice knot;

  @override
  Widget build(BuildContext context) => Container(
    decoration: BoxDecoration(
      color: Colors.white,
      border: Border.all(color: Palette.cardBorder),
      borderRadius: BorderRadius.circular(16),
    ),
    child: Padding(
      padding: const EdgeInsets.all(14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          label(
            knot.name,
            16,
            weight: FontWeight.w700,
            color: Palette.title,
            line: 24,
          ),
          const SizedBox(height: 4),
          label(knot.use, 12, color: Palette.sub, line: 18),
          const SizedBox(height: 10),
          Row(
            children: [
              Expanded(
                child: label(
                  '자료: ${knot.source}',
                  10,
                  color: Palette.sub,
                  line: 15,
                ),
              ),
              TextButton(
                onPressed: () => Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => _FishingKnotSlidesScreen(knot: knot),
                  ),
                ),
                child: const Text('순서 보기'),
              ),
            ],
          ),
        ],
      ),
    ),
  );
}

class _FishingKnotSlidesScreen extends StatefulWidget {
  const _FishingKnotSlidesScreen({required this.knot});

  final _KnotAdvice knot;

  @override
  State<_FishingKnotSlidesScreen> createState() =>
      _FishingKnotSlidesScreenState();
}

class _FishingKnotSlidesScreenState extends State<_FishingKnotSlidesScreen> {
  late final PageController _pageController;
  var _index = 0;

  @override
  void initState() {
    super.initState();
    _pageController = PageController();
  }

  @override
  void dispose() {
    _pageController.dispose();
    super.dispose();
  }

  void _move(int next) {
    _pageController.animateToPage(
      next,
      duration: const Duration(milliseconds: 260),
      curve: Curves.easeOutCubic,
    );
  }

  @override
  Widget build(BuildContext context) => DesignFrame(
    header: FlowHeader(
      crumb: '${widget.knot.name} / ${_index + 1}단계',
      step: _index + 1,
      total: widget.knot.steps.length,
    ),
    body: Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 8, 20, 8),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              label(
                widget.knot.name,
                23,
                weight: FontWeight.w700,
                color: Palette.title,
                line: 32,
              ),
              const SizedBox(height: 3),
              label(
                '달수와 함께 한 장씩 따라 해요. 왼쪽으로 밀면 다음 단계예요.',
                12,
                color: Palette.sub,
                line: 18,
              ),
            ],
          ),
        ),
        Expanded(
          child: PageView.builder(
            controller: _pageController,
            itemCount: widget.knot.steps.length,
            onPageChanged: (index) => setState(() => _index = index),
            itemBuilder: (context, index) =>
                _KnotSlide(step: widget.knot.steps[index], index: index),
          ),
        ),
      ],
    ),
    footer: FooterBar(
      flex: const [1, 2],
      children: [
        AppButton(
          '이전',
          secondary: true,
          onTap: _index == 0 ? null : () => _move(_index - 1),
        ),
        AppButton(
          _index == widget.knot.steps.length - 1 ? '매듭 목록으로' : '다음 단계',
          onTap: () => _index == widget.knot.steps.length - 1
              ? Navigator.of(context).pop()
              : _move(_index + 1),
        ),
      ],
    ),
  );
}

class _KnotSlide extends StatelessWidget {
  const _KnotSlide({required this.step, required this.index});

  final _KnotInstructionStep step;
  final int index;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(20, 8, 20, 16),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Container(
          width: double.infinity,
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            color: Colors.white,
            borderRadius: BorderRadius.circular(20),
            border: Border.all(color: const Color(0xffdce8f6)),
          ),
          child: Column(
            children: [
              Row(
                children: [
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 5,
                    ),
                    decoration: BoxDecoration(
                      color: Palette.primary100,
                      borderRadius: BorderRadius.circular(99),
                    ),
                    child: label(
                      '${index + 1}단계',
                      12,
                      weight: FontWeight.w700,
                      color: Palette.primary700,
                      line: 18,
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: label(
                      step.title,
                      16,
                      weight: FontWeight.w700,
                      color: Palette.title,
                      line: 23,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              Container(
                height: 245,
                width: double.infinity,
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  color: const Color(0xfff7fbff),
                  borderRadius: BorderRadius.circular(16),
                ),
                child: step.image == null
                    ? Icon(step.icon, size: 86, color: Palette.primary)
                    : Image.asset(
                        step.image!,
                        fit: BoxFit.contain,
                        filterQuality: FilterQuality.high,
                      ),
              ),
              const SizedBox(height: 12),
              _OtterTip(message: step.say),
              const SizedBox(height: 4),
              label('왼쪽으로 밀어 다음 단계', 11, color: Palette.sub, line: 16),
            ],
          ),
        ),
      ],
    ),
  );
}

class _GuideStep {
  const _GuideStep({
    required this.title,
    required this.art,
    required this.instruction,
    required this.say,
    this.caution,
  });

  final String title, art, instruction, say;
  final String? caution;
}

class _GuideDefinition {
  const _GuideDefinition({required this.name, required this.steps});

  final String name;
  final List<_GuideStep> steps;
}

const _breamGuide = _GuideDefinition(
  name: '붕어대낚시',
  steps: [
    _GuideStep(
      title: '마개를 열고 초릿대를 찾아요',
      art: 'fresh-step-1.png',
      instruction: '손잡이 끝 마개를 열고 낚싯대 마디와 줄 고리를 확인해요.',
      say: '먼저 마개를 열어 안에 든 마디를 확인해 볼까요?',
    ),
    _GuideStep(
      title: '초릿대부터 마디를 펴요',
      art: 'fresh-step-2.png',
      instruction: '가장 가는 초릿대부터 차례로 뽑아 곧게 펴 주세요.',
      say: '가는 끝마디부터 하나씩 펴고, 고리를 한 방향으로 맞춰요.',
    ),
    _GuideStep(
      title: '원줄 고리를 초릿대에 연결해요',
      art: 'fresh-step-3.png',
      instruction: '원줄 끝의 연결 고리를 초릿대 끝 고리에 끼워 단단히 조여요.',
      say: '작은 연결 고리에 줄 고리를 걸고 빠지지 않게 당겨 주세요.',
    ),
    _GuideStep(
      title: '찌채비를 달고 확인해요',
      art: 'fresh-step-4.png',
      instruction: '찌와 봉돌, 바늘을 차례로 연결한 뒤 낚시터에 맞는 채비인지 확인해요.',
      say: '마지막으로 찌채비를 연결하면 붕어대 세팅이 끝나요!',
      caution: '바늘 끝이 사람을 향하지 않도록 조심히 다뤄 주세요.',
    ),
  ],
);

const _surfcastingGuide = _GuideDefinition(
  name: '원투낚시',
  steps: [
    _GuideStep(
      title: '낚싯대 마디를 연결해요',
      art: 'sea-step-1.png',
      instruction: '마디를 곧게 끼우고 줄이 지나갈 고리가 일직선이 되게 맞춰요.',
      say: '손잡이 쪽부터 천천히 연결하고 고리도 한 줄로 맞춰요.',
    ),
    _GuideStep(
      title: '릴을 단단히 고정해요',
      art: 'sea-step-2.png',
      instruction: '릴 다리를 릴시트 홈에 끼우고 고정 링을 잠가요.',
      say: '릴이 흔들리지 않도록 고정 링을 꼭 잠가 주세요.',
    ),
    _GuideStep(
      title: '원줄을 가이드에 통과해요',
      art: 'sea-step-3.png',
      instruction: '릴의 베일을 열고 손잡이 쪽 큰 가이드부터 낚싯대 끝까지 줄을 보내요.',
      say: '줄이 중간 고리를 건너뛰지 않았는지 확인해요.',
    ),
    _GuideStep(
      title: '원투채비를 연결해요',
      art: 'sea-step-4.png',
      instruction: '원줄 끝에 도래를 묶고 봉돌과 바늘 채비를 연결해요.',
      say: '매듭과 채비가 단단히 연결됐는지 보면 준비 완료예요!',
      caution: '던지기 전에는 주변에 사람이나 장애물이 없는지 확인해 주세요.',
    ),
  ],
);

class SetupMethodGuideScreen extends StatefulWidget {
  const SetupMethodGuideScreen({super.key, required this.kind});

  final FishingGuideKind kind;

  @override
  State<SetupMethodGuideScreen> createState() => _SetupMethodGuideScreenState();
}

class _SetupMethodGuideScreenState extends State<SetupMethodGuideScreen> {
  final ScrollController _scrollController = ScrollController();
  int index = 0;

  _GuideDefinition get guide =>
      widget.kind == FishingGuideKind.bream ? _breamGuide : _surfcastingGuide;

  _GuideStep get current => guide.steps[index];

  @override
  void dispose() {
    _scrollController.dispose();
    super.dispose();
  }

  void _changeStep(int next) {
    setState(() => index = next);
    if (_scrollController.hasClients) {
      _scrollController.jumpTo(0);
    }
  }

  @override
  Widget build(BuildContext context) => DesignFrame(
    header: FlowHeader(
      crumb: '${guide.name} / ${index + 1}단계',
      step: index + 1,
      total: guide.steps.length,
    ),
    body: ListView(
      controller: _scrollController,
      padding: const EdgeInsets.fromLTRB(20, 16, 20, 28),
      children: [
        label(
          current.title,
          23,
          weight: FontWeight.w700,
          color: Palette.title,
          line: 34,
        ),
        const SizedBox(height: 4),
        label('그림을 보고 순서대로 따라 해요.', 14, color: Palette.sub, line: 22),
        const SizedBox(height: 16),
        Container(
          height: 210,
          padding: const EdgeInsets.all(8),
          decoration: BoxDecoration(
            color: const Color(0xfff6fbff),
            borderRadius: BorderRadius.circular(18),
            border: Border.all(color: const Color(0xffd9eafd)),
          ),
          alignment: Alignment.center,
          child: Image.asset(
            'assets/art/setup/${current.art}',
            width: double.infinity,
            height: 194,
            fit: BoxFit.contain,
            excludeFromSemantics: true,
          ),
        ),
        const SizedBox(height: 16),
        _OtterTip(message: current.say),
        const SizedBox(height: 14),
        SoftCard(
          color: Palette.primary50,
          padding: const EdgeInsets.fromLTRB(15, 13, 15, 13),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Icon(
                Icons.check_circle_outline,
                size: 20,
                color: Palette.primary700,
              ),
              const SizedBox(width: 9),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    label(
                      '이번 단계에서 할 일',
                      13,
                      weight: FontWeight.w700,
                      color: Palette.primary700,
                      line: 19,
                    ),
                    const SizedBox(height: 3),
                    label(
                      current.instruction,
                      14,
                      color: Palette.body,
                      line: 22,
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
        if (current.caution case final caution?) ...[
          const SizedBox(height: 10),
          SoftCard(
            color: Palette.warningBg,
            padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Icon(
                  Icons.info_outline_rounded,
                  size: 19,
                  color: Palette.warning,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: label(caution, 13, color: Palette.warning, line: 20),
                ),
              ],
            ),
          ),
        ],
        if (index == guide.steps.length - 1) ...[
          const SizedBox(height: 8),
          OutlinedButton.icon(
            onPressed: () => Navigator.of(context).push(
              MaterialPageRoute<void>(
                builder: (_) =>
                    _FishingKnotPickerScreen(methodName: guide.name),
              ),
            ),
            icon: const Icon(Icons.link_rounded),
            label: const Text('상황에 맞는 매듭법 보기'),
          ),
        ],
        const SizedBox(height: 8),
      ],
    ),
    footer: FooterBar(
      flex: [1, 2],
      children: [
        AppButton(
          index == 0 ? '방식 선택' : '이전 단계',
          secondary: true,
          onTap: index == 0
              ? () => Navigator.of(context).pop()
              : () => _changeStep(index - 1),
        ),
        AppButton(
          index == guide.steps.length - 1 ? '가이드 마치기' : '다음 단계',
          onTap: index == guide.steps.length - 1
              ? () => Navigator.of(
                  context,
                ).pushNamedAndRemoveUntil('/', (_) => false)
              : () => _changeStep(index + 1),
        ),
      ],
    ),
  );
}

class _OtterTip extends StatelessWidget {
  const _OtterTip({required this.message});

  final String message;

  @override
  Widget build(BuildContext context) => Row(
    crossAxisAlignment: CrossAxisAlignment.center,
    children: [
      Image.asset(
        'assets/art/setup/otter-guide-cutout.png',
        width: 66,
        height: 66,
        fit: BoxFit.contain,
        excludeFromSemantics: true,
      ),
      const SizedBox(width: 10),
      Expanded(
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 11),
          decoration: BoxDecoration(
            color: const Color(0xfff4f9ff),
            border: Border.all(color: const Color(0xffcfe4fb)),
            borderRadius: BorderRadius.circular(16),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              label(
                '달수 안내',
                11,
                weight: FontWeight.w700,
                color: Palette.primary700,
                line: 16,
              ),
              const SizedBox(height: 2),
              label(
                message,
                13,
                weight: FontWeight.w500,
                color: Palette.body,
                line: 19,
              ),
            ],
          ),
        ),
      ),
    ],
  );
}
