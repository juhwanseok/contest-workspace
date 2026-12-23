import 'package:flutter/material.dart';
import 'kit.dart';
import 'trip.dart';

/// One way of doing a setup step, e.g. assembling a telescopic rod.
class Method {
  const Method(this.name, this.steps, {this.gear = const {}, this.caution});
  final String name;
  final List<String> steps;

  /// Rental items that come with this kind of rod, float or bait.
  final Set<String> gear;
  final String? caution;
}

class SetupStep {
  const SetupStep(this.title, this.art, this.methods);
  final String title, art;
  final List<Method> methods;
}

const setupSteps = [
  SetupStep('낚싯대 조립', '03-낚싯대-조립-그림.png', [
    Method(
      '꽂기식 (마디 끼우기)',
      [
        '손잡이가 달린 굵은 마디를 한 손에 잡아요.',
        '가는 마디를 굵은 마디 구멍에 똑바로 밀어 넣어요.',
        '마디마다 달린 줄 고리(줄이 지나가는 작은 고리)를 한 줄로 맞춰요.',
        '손잡이의 릴 자리에 릴 다리를 넣고 고정 링을 돌려 조여요.',
      ],
      gear: {'바다용 세트'},
      caution: '마디를 비틀면서 억지로 끼우면 빠지지 않을 수 있어요. 곧게 밀어 넣으세요.',
    ),
    Method(
      '뽑기식 (접이식)',
      [
        '손잡이의 릴 자리에 릴 다리를 넣고 고정 링을 돌려 조여요.',
        '접힌 낚싯대 끝의 가장 가는 마디부터 하나씩 뽑아요.',
        '마디를 뽑을 때마다 줄 고리를 한 줄로 맞추고 살짝 당겨 고정해요.',
        '끝마개가 단단히 잠겼는지 확인해요.',
      ],
      gear: {'민물용 세트', '낚싯대 단품'},
      caution: '끝 마디는 아주 가늘어요. 손으로 세게 당기거나 휘지 마세요.',
    ),
  ]),
  SetupStep('줄 연결', '04-줄-연결-그림.png', [
    Method(
      '스피닝 릴',
      [
        '릴의 베일(줄을 감는 반원 손잡이)을 젖혀 열어요.',
        '줄 끝을 손잡이 쪽 큰 고리부터 끝의 작은 고리까지 차례로 통과시켜요.',
        '고리를 하나도 빠뜨리지 않았는지 끝에서 줄을 당겨 확인해요.',
        '베일을 다시 닫고 줄을 1m쯤 늘어뜨려 둬요.',
      ],
      gear: {'바다용 세트', '민물용 세트', '스피닝 릴'},
    ),
  ]),
  SetupStep('찌 연결', '05-찌-연결-그림.png', [
    Method(
      '구멍찌 (둥근 찌)',
      [
        '찌멈춤 고무(깊이를 정하는 작은 고무)를 줄에 먼저 끼워요.',
        '구멍찌의 가운데 구멍으로 줄을 통과시켜요.',
        '줄 끝을 연결 고리(도래)에 두세 번 감아 단단히 묶어요.',
        '찌멈춤 고무를 밀어 처음엔 2m 깊이쯤에 맞춰요.',
      ],
      gear: {'바다용 세트'},
    ),
    Method(
      '막대찌 (길쭉한 찌)',
      [
        '찌멈춤 고무를 줄에 먼저 끼워요.',
        '막대찌 아래쪽 고리에 줄을 통과시켜요.',
        '찌 아래에 봉돌(바늘을 가라앉히는 작은 추)을 달아 찌가 바로 서게 해요.',
        '줄 끝을 연결 고리(도래)에 묶고 찌멈춤 고무로 깊이를 맞춰요.',
      ],
      gear: {'민물용 세트'},
    ),
  ]),
  SetupStep('미끼 조합', '06-미끼-조합-그림.png', [
    Method(
      '크릴 (작은 새우)',
      [
        '크릴의 꼬리 끝을 떼어 내요.',
        '꼬리 쪽에서 바늘을 넣어 등을 따라 꿰어요.',
        '바늘 끝이 등 쪽으로 살짝 나오게 해요.',
      ],
      gear: {'바다용 세트'},
      caution: '바늘 끝이 손가락 쪽을 향하지 않게 잡으세요.',
    ),
    Method('갯지렁이', [
      '갯지렁이를 3~4cm 길이로 잘라요.',
      '자른 쪽에서 바늘을 넣어 몸통을 따라 꿰어요.',
      '바늘 끝만 살짝 나오게 하고 남는 꼬리는 1cm쯤 남겨요.',
    ], caution: '바늘 끝이 손가락 쪽을 향하지 않게 잡으세요.'),
  ]),
  SetupStep('채비 완성', '07-채비-완성-그림.png', [
    Method('던지기 전 확인', [
      '마디가 모두 단단히 연결됐나요?',
      '줄이 모든 고리를 지나가나요?',
      '찌와 바늘, 미끼가 빠지지 않게 달렸나요?',
      '던지기 전에 뒤와 옆에 사람이 없는지 둘러봐요.',
    ]),
  ]),
];

class SetupStepScreen extends StatefulWidget {
  const SetupStepScreen({super.key, required this.index, required this.trip});
  final int index;
  final FishingTrip trip;

  @override
  State<SetupStepScreen> createState() => _SetupStepScreenState();
}

class _SetupStepScreenState extends State<SetupStepScreen> {
  late final SetupStep step = setupSteps[widget.index];

  /// Rented items that this step has a method for.
  late final rented = {
    for (final m in step.methods)
      for (final g in m.gear)
        if (widget.trip.cart.containsKey(g)) g,
  };
  late Method method = step.methods.firstWhere(
    (m) => m.gear.any(rented.contains),
    orElse: () => step.methods.first,
  );

  bool get last => widget.index == setupSteps.length - 1;

  @override
  Widget build(BuildContext context) {
    final mine = {
      for (final m in step.methods)
        if (m.gear.any(rented.contains)) m.name,
    };
    return DesignFrame(
      header: FlowHeader(
        crumb: '달수 / 장비 세팅',
        step: widget.index + 1,
        total: setupSteps.length,
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(20, 16, 20, 32),
        children: [
          label(
            step.title,
            26,
            weight: FontWeight.w700,
            color: Palette.title,
            line: 40,
          ),
          const SizedBox(height: 4),
          label(_intro(mine), 14, color: Palette.sub, line: 22),
          if (step.methods.length > 1) ...[
            const SizedBox(height: 16),
            ChoiceChips(
              options: [for (final m in step.methods) m.name],
              selected: method.name,
              mine: mine,
              onSelected: (name) => setState(
                () => method = step.methods.firstWhere((m) => m.name == name),
              ),
            ),
          ],
          const SizedBox(height: 16),
          Container(
            height: 120,
            decoration: BoxDecoration(
              color: const Color(0xffebf8f2),
              borderRadius: BorderRadius.circular(16),
            ),
            alignment: Alignment.center,
            child: Image.asset(
              'assets/art/${step.art}',
              height: 105,
              excludeFromSemantics: true,
            ),
          ),
          const SizedBox(height: 20),
          for (final (i, text) in method.steps.indexed) ...[
            _Instruction(number: i + 1, text: text, check: last),
            const SizedBox(height: 12),
          ],
          if (method.caution case final caution?) ...[
            const SizedBox(height: 4),
            SoftCard(
              color: Palette.warningBg,
              padding: const EdgeInsets.fromLTRB(16, 14, 16, 14),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Padding(
                    padding: EdgeInsets.only(top: 1),
                    child: Icon(
                      Icons.warning_amber_rounded,
                      size: 20,
                      color: Color(0xfff59e0b),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: label(caution, 15, color: Palette.warning, line: 22),
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
      footer: FooterBar(
        children: [
          AppButton(
            last ? '세팅 마치고 홈으로' : '다음: ${setupSteps[widget.index + 1].title} ›',
            onTap: () => last
                ? Navigator.of(
                    context,
                  ).pushNamedAndRemoveUntil('/', (_) => false)
                : Navigator.of(
                    context,
                  ).pushReplacementNamed('/setup-step-${widget.index + 1}'),
          ),
        ],
      ),
    );
  }

  String _intro(Set<String> mine) {
    if (last) return '물에 던지기 전에 하나씩 확인해요.';
    if (step.methods.length == 1) {
      return rented.isEmpty
          ? '${method.name} 기준으로 알려드려요.'
          : '빌린 장비(${rented.join(', ')})의 ${method.name} 기준이에요.';
    }
    if (mine.isEmpty) return '내 장비에 맞는 방식을 골라 주세요.';
    return '빌린 ${rented.join(', ')}에 맞춰 골라 뒀어요. 다른 방식도 볼 수 있어요.';
  }
}

class _Instruction extends StatelessWidget {
  const _Instruction({
    required this.number,
    required this.text,
    required this.check,
  });
  final int number;
  final String text;
  final bool check;

  @override
  Widget build(BuildContext context) => Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Container(
        width: 28,
        height: 28,
        alignment: Alignment.center,
        decoration: const BoxDecoration(
          color: Palette.primary100,
          shape: BoxShape.circle,
        ),
        child: check
            ? const Icon(Icons.check, size: 18, color: Palette.primary700)
            : label(
                '$number',
                14,
                weight: FontWeight.w700,
                color: Palette.primary700,
                line: 20,
              ),
      ),
      const SizedBox(width: 12),
      Expanded(
        child: Padding(
          padding: const EdgeInsets.only(top: 2),
          child: label(text, 16, color: Palette.body, line: 24),
        ),
      ),
    ],
  );
}
