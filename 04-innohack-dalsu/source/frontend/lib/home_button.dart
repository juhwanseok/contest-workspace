import 'package:flutter/material.dart';

/// 모든 화면에서 홈으로 바로 가는 버튼. 쌓여 있던 화면을 모두 닫고 홈만 남긴다.
class HomeButton extends StatelessWidget {
  const HomeButton({super.key, this.dark = false});

  /// 어두운 배경(가로 어항 전체 화면) 위에서는 밝게 그린다.
  final bool dark;

  static void goHome(BuildContext context) =>
      Navigator.of(context).pushNamedAndRemoveUntil('/', (_) => false);

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    label: '홈으로',
    child: Tooltip(
      message: '홈으로',
      child: Material(
        color: dark ? Colors.white : const Color(0xffe8f1fc),
        shape: const CircleBorder(),
        child: InkWell(
          customBorder: const CircleBorder(),
          onTap: () => goHome(context),
          child: const SizedBox.square(
            dimension: 40,
            child: Icon(Icons.home_rounded, size: 22, color: Color(0xff1f6fd0)),
          ),
        ),
      ),
    ),
  );
}

/// 아래 고정 바 맨 왼쪽의 네모난 홈 버튼 (모든 흐름 화면에서 같은 자리, 같은 모양).
class FooterHomeButton extends StatelessWidget {
  const FooterHomeButton({super.key});

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    label: '홈으로',
    child: Tooltip(
      message: '홈으로',
      child: Material(
        color: Colors.white,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(16),
          side: const BorderSide(color: Color(0xffcfd8e3)),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: () => HomeButton.goHome(context),
          child: const SizedBox.square(
            dimension: 52,
            child: Icon(Icons.home_outlined, color: Color(0xff1858aa)),
          ),
        ),
      ),
    ),
  );
}
