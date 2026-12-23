import 'package:flutter/material.dart';
import 'home_button.dart';
import 'package:flutter/services.dart';

/// Native building blocks that match the screens exported from Figma, for
/// screens that are built in code rather than from `assets/screens`.
abstract final class Palette {
  static const ink = Color(0xff172a40);
  static const title = Color(0xff12283b);
  static const sub = Color(0xff526579);
  static const body = Color(0xff344758);
  static const primary = Color(0xff1f6fd0);
  static const primary700 = Color(0xff1858aa);
  static const primary50 = Color(0xffeef6ff);
  static const primary100 = Color(0xffdbedff);
  static const cardBorder = Color(0xffe6eaf0);
  static const divider = Color(0xffdfe7e7);
  static const page = Color(0xfff5f5f5);
  static const success = Color(0xff1a6e3e);
  static const successBg = Color(0xffe8f6ee);
  static const warning = Color(0xff845008);
  static const warningBg = Color(0xfffff6e7);
  static const cardGradient = [Color(0x73f5f5f5), Color(0x87dbedff)];
}

/// Lets Korean wrap only at spaces, as Figma does, instead of mid-word.
String keepAll(String text) {
  bool hangul(int c) => c >= 0xac00 && c <= 0xd7a3;
  final out = StringBuffer();
  for (var i = 0; i < text.length; i++) {
    final c = text.codeUnitAt(i);
    if (i > 0) {
      final p = text.codeUnitAt(i - 1);
      final joined = text[i].trim().isNotEmpty && text[i - 1].trim().isNotEmpty;
      // U+2060 WORD JOINER: no line break here.
      if (joined && (hangul(c) || hangul(p))) out.writeCharCode(0x2060);
    }
    out.writeCharCode(c);
  }
  return out.toString();
}

TextStyle textStyle(
  double size, {
  FontWeight weight = FontWeight.w400,
  Color color = Palette.ink,
  double? line,
}) => TextStyle(
  fontSize: size,
  height: (line ?? size * 1.5) / size,
  fontFamily: 'Noto Sans KR',
  fontWeight: weight,
  fontVariations: [FontVariation('wght', weight.value.toDouble())],
  color: color,
);

Widget label(
  String text,
  double size, {
  FontWeight weight = FontWeight.w400,
  Color color = Palette.ink,
  double? line,
  TextAlign align = TextAlign.left,
}) => Text(
  keepAll(text),
  textAlign: align,
  textScaler: TextScaler.noScaling,
  style: textStyle(size, weight: weight, color: color, line: line),
);

/// The 390-wide white page used by every screen, centred on wider devices.
class DesignFrame extends StatelessWidget {
  const DesignFrame({
    super.key,
    required this.header,
    required this.body,
    this.footer,
  });
  final Widget header, body;
  final Widget? footer;

  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: Palette.page,
    body: AnnotatedRegion<SystemUiOverlayStyle>(
      value: SystemUiOverlayStyle.dark,
      child: SafeArea(
        child: Center(
          child: SizedBox(
            width: 390,
            child: ColoredBox(
              color: Palette.page,
              child: Column(
                children: [
                  header,
                  Expanded(child: body),
                  ?footer,
                ],
              ),
            ),
          ),
        ),
      ),
    ),
  );
}

/// Segmented progress like the Figma chapter header ("2 / 5단계").
class StepProgress extends StatelessWidget {
  const StepProgress({super.key, required this.step, required this.total});
  final int step, total;

  static const _shades = [
    Color(0xff1858aa),
    Color(0xff1d64b1),
    Color(0xff2370b8),
    Color(0xff287bbf),
    Color(0xff2d87c6),
    Color(0xff3292cd),
  ];

  /// The Figma header gives progress and its label 223 points together.
  @override
  Widget build(BuildContext context) => SizedBox(
    width: 223,
    height: 20,
    child: Row(
      children: [
        Expanded(
          child: Row(
            children: [
              for (var i = 0; i < total; i++) ...[
                if (i > 0) const SizedBox(width: 4),
                Expanded(
                  child: Container(
                    height: 6,
                    decoration: BoxDecoration(
                      color: i < step ? null : Palette.primary100,
                      gradient: i < step
                          ? LinearGradient(
                              colors: [
                                _shades[i % _shades.length],
                                _shades[(i + 1) % _shades.length],
                              ],
                            )
                          : null,
                      borderRadius: BorderRadius.circular(3),
                    ),
                  ),
                ),
              ],
            ],
          ),
        ),
        const SizedBox(width: 8),
        label(
          '$step / $total단계',
          13,
          weight: FontWeight.w700,
          color: Palette.primary700,
          line: 20,
        ),
      ],
    ),
  );
}

class FlowHeader extends StatelessWidget {
  const FlowHeader({super.key, required this.crumb, this.step, this.total});
  final String crumb;
  final int? step, total;

  @override
  Widget build(BuildContext context) => SizedBox(
    height: 72,
    child: Padding(
      padding: const EdgeInsets.fromLTRB(20, 12, 20, 12),
      child: Row(
        children: [
          SizedBox.square(
            dimension: 48,
            child: InkWell(
              borderRadius: BorderRadius.circular(16),
              onTap: () => Navigator.of(context).maybePop(),
              child: Semantics(
                button: true,
                label: '이전 화면',
                child: Center(
                  child: Image.asset(
                    'assets/art/02-왼쪽-화살표.png',
                    width: 24,
                    height: 24,
                  ),
                ),
              ),
            ),
          ),
          const Spacer(),
          Column(
            mainAxisAlignment: MainAxisAlignment.center,
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              if (step != null) StepProgress(step: step!, total: total!),
              if (step != null) const SizedBox(height: 5),
              label(
                crumb,
                13,
                weight: FontWeight.w500,
                color: const Color(0xff4e5866),
                line: 20,
              ),
            ],
          ),
        ],
      ),
    ),
  );
}

class AppButton extends StatelessWidget {
  const AppButton(this.text, {super.key, this.onTap, this.secondary = false});
  final String text;
  final VoidCallback? onTap;
  final bool secondary;

  @override
  Widget build(BuildContext context) {
    final enabled = onTap != null;
    final color = !enabled
        ? const Color(0xffedf0f4)
        : secondary
        ? Colors.white
        : Palette.primary;
    return Semantics(
      button: true,
      enabled: enabled,
      child: Material(
        color: color,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(16),
          side: secondary && enabled
              ? const BorderSide(color: Color(0xffcfd8e3))
              : BorderSide.none,
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: SizedBox(
            height: 52,
            child: Center(
              child: label(
                text,
                16,
                weight: FontWeight.w700,
                line: 25,
                color: !enabled
                    ? const Color(0xff9aa3ae)
                    : secondary
                    ? Palette.primary700
                    : Colors.white,
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// The fixed white bar at the bottom of every flow screen.
class FooterBar extends StatelessWidget {
  const FooterBar({
    super.key,
    required this.children,
    this.flex,
    this.home = true,
  });
  final List<Widget> children;

  /// 맨 왼쪽에 네모난 홈 버튼을 둔다 (기본).
  final bool home;

  /// Relative widths of [children]; equal when null.
  final List<int>? flex;

  @override
  Widget build(BuildContext context) => Container(
    height: 84,
    decoration: const BoxDecoration(
      color: Palette.page,
      border: Border(top: BorderSide(color: Palette.divider)),
    ),
    padding: const EdgeInsets.fromLTRB(20, 12.5, 20, 19.5),
    child: Row(
      children: [
        if (home) ...[const FooterHomeButton(), const SizedBox(width: 10)],
        for (var i = 0; i < children.length; i++) ...[
          if (i > 0) const SizedBox(width: 10),
          Expanded(flex: flex?[i] ?? 1, child: children[i]),
        ],
      ],
    ),
  );
}

/// The soft blue gradient card used across the Figma screens.
class SoftCard extends StatelessWidget {
  const SoftCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(18),
    this.color,
  });
  final Widget child;
  final EdgeInsets padding;
  final Color? color;

  @override
  Widget build(BuildContext context) => Container(
    width: double.infinity,
    padding: padding,
    decoration: BoxDecoration(
      color: color,
      gradient: color == null
          ? const LinearGradient(
              begin: Alignment.topCenter,
              end: Alignment.bottomCenter,
              colors: Palette.cardGradient,
            )
          : null,
      borderRadius: BorderRadius.circular(16),
    ),
    child: child,
  );
}

/// Rounded choice chips; [selected] is highlighted, [mine] gets a "내 장비" tag.
class ChoiceChips extends StatelessWidget {
  const ChoiceChips({
    super.key,
    required this.options,
    required this.selected,
    required this.onSelected,
    this.mine = const {},
  });
  final List<String> options;
  final String selected;
  final Set<String> mine;
  final ValueChanged<String> onSelected;

  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 8,
    runSpacing: 8,
    children: [
      for (final option in options)
        Semantics(
          button: true,
          selected: option == selected,
          child: Material(
            color: option == selected ? Palette.primary100 : Colors.white,
            shape: StadiumBorder(
              side: BorderSide(
                color: option == selected
                    ? Palette.primary700
                    : const Color(0xffdde2e8),
              ),
            ),
            clipBehavior: Clip.antiAlias,
            child: InkWell(
              onTap: () => onSelected(option),
              child: Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: 14,
                  vertical: 7,
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    label(
                      option,
                      14,
                      weight: option == selected
                          ? FontWeight.w700
                          : FontWeight.w500,
                      color: option == selected
                          ? Palette.primary700
                          : const Color(0xff353d48),
                      line: 22,
                    ),
                    if (mine.contains(option)) ...[
                      const SizedBox(width: 6),
                      Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 6,
                          vertical: 1,
                        ),
                        decoration: BoxDecoration(
                          color: Palette.primary700,
                          borderRadius: BorderRadius.circular(999),
                        ),
                        child: label(
                          '내 장비',
                          11,
                          weight: FontWeight.w700,
                          color: Colors.white,
                          line: 16,
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ),
          ),
        ),
    ],
  );
}

/// A "− n +" counter.
class CountStepper extends StatelessWidget {
  const CountStepper({
    super.key,
    required this.value,
    required this.unit,
    required this.onChanged,
    this.min = 0,
    this.max = 99,
  });
  final int value, min, max;
  final String unit;
  final ValueChanged<int> onChanged;

  Widget _button(IconData icon, String name, int next) => Semantics(
    button: true,
    label: name,
    child: InkResponse(
      onTap: next < min || next > max ? null : () => onChanged(next),
      radius: 24,
      child: Container(
        width: 40,
        height: 40,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          color: Colors.white,
          border: Border.all(color: const Color(0xffdde2e8)),
        ),
        child: Icon(
          icon,
          size: 20,
          color: next < min || next > max
              ? const Color(0xff9aa3ae)
              : Palette.primary700,
        ),
      ),
    ),
  );

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      _button(Icons.remove, '줄이기', value - 1),
      SizedBox(
        width: 56,
        child: label(
          '$value$unit',
          17,
          weight: FontWeight.w700,
          align: TextAlign.center,
          line: 24,
        ),
      ),
      _button(Icons.add, '늘리기', value + 1),
    ],
  );
}
