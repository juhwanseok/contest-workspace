import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'home_button.dart';

class KnotGuideScreen extends StatefulWidget {
  const KnotGuideScreen({super.key});

  @override
  State<KnotGuideScreen> createState() => _KnotGuideScreenState();
}

class _KnotGuideScreenState extends State<KnotGuideScreen> {
  final _scrollController = ScrollController();
  final _stepKeys = List.generate(7, (_) => GlobalKey());

  static const _steps = <_KnotStep>[
    _KnotStep(
      title: '접은 줄고리를 바늘귀에 통과',
      speech: '줄을 반으로 접어 바늘귀에 쏙 넣어요!',
      image: 'assets/art/knot-step-01.png',
    ),
    _KnotStep(
      title: '고리를 본줄 뒤로 넘기기',
      speech: '접힌 고리를 본줄 뒤로 넘겨요!',
      image: 'assets/art/knot-step-02.png',
    ),
    _KnotStep(
      title: '고리 둘레로 감기',
      speech: '고리를 본줄 둘레로 차근차근 감아요!',
      image: 'assets/art/knot-step-03.png',
    ),
    _KnotStep(
      title: '고리를 바늘에 꿰우기',
      speech: '만든 고리를 바늘귀 쪽으로 통과해요!',
      image: 'assets/art/knot-step-04.png',
    ),
    _KnotStep(
      title: '고리를 위로 끌어올리기',
      speech: '고리를 위로 천천히 끌어올려요!',
      image: 'assets/art/knot-step-05.png',
    ),
    _KnotStep(
      title: '본줄을 천천히 당기기',
      speech: '본줄을 살살 당겨 매듭을 조여요!',
      image: 'assets/art/knot-step-06.png',
    ),
    _KnotStep(
      title: '매듭 완성!',
      speech: '잘했어요! 바늘에 단단히 묶였는지 확인해요.',
      image: 'assets/art/knot-step-07.png',
    ),
  ];

  static const _ink = Color(0xff202b3b);
  static const _blue = Color(0xff376fd0);
  var _currentStep = 1;
  var _progressUpdateQueued = false;

  @override
  void initState() {
    super.initState();
    _scrollController.addListener(_queueProgressUpdate);
  }

  @override
  void dispose() {
    _scrollController
      ..removeListener(_queueProgressUpdate)
      ..dispose();
    super.dispose();
  }

  void _queueProgressUpdate() {
    if (_progressUpdateQueued) return;
    _progressUpdateQueued = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _progressUpdateQueued = false;
      if (!mounted) return;
      final markerY = MediaQuery.sizeOf(context).height * .46;
      var nextStep = 1;
      for (var index = 0; index < _stepKeys.length; index++) {
        final renderObject = _stepKeys[index].currentContext
            ?.findRenderObject();
        if (renderObject is RenderBox &&
            renderObject.localToGlobal(Offset.zero).dy <= markerY) {
          nextStep = index + 1;
        }
      }
      if (nextStep != _currentStep) setState(() => _currentStep = nextStep);
    });
  }

  void _scrollToStart() {
    _scrollController.animateTo(
      0,
      duration: const Duration(milliseconds: 450),
      curve: Curves.easeOutCubic,
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xfff5f5f5),
      body: SafeArea(
        child: LayoutBuilder(
          builder: (context, viewport) {
            final scale = math.min(viewport.maxWidth / 390, 1.0);
            final height = viewport.maxHeight / scale;
            return Center(
              child: SizedBox(
                width: 390 * scale,
                height: viewport.maxHeight,
                child: FittedBox(
                  alignment: Alignment.topCenter,
                  fit: BoxFit.fill,
                  child: SizedBox(
                    width: 390,
                    height: height,
                    child: ColoredBox(
                      color: Colors.white,
                      child: Column(
                        children: [
                          _chapterHeader(),
                          Expanded(child: _scrollingSteps()),
                          _bottomAction(),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            );
          },
        ),
      ),
    );
  }

  Widget _chapterHeader() => SizedBox(
    height: 72,
    child: Stack(
      children: [
        Positioned(
          left: 20,
          top: 12,
          width: 48,
          height: 48,
          child: IconButton(
            tooltip: '뒤로',
            onPressed: () {
              final navigator = Navigator.of(context);
              if (navigator.canPop()) {
                navigator.pop();
              } else {
                navigator.pushReplacementNamed('/');
              }
            },
            icon: const Icon(Icons.arrow_back_ios_new_rounded, size: 19),
            color: _ink,
            padding: EdgeInsets.zero,
          ),
        ),
        Positioned(
          left: 147,
          right: 20,
          top: 10,
          height: 48,
          child: Column(
            children: [
              Row(
                children: [
                  for (var index = 0; index < _steps.length; index++) ...[
                    Expanded(
                      child: Container(
                        height: 6,
                        decoration: BoxDecoration(
                          color: index < _currentStep
                              ? _blue
                              : const Color(0xffe3eaf4),
                          borderRadius: BorderRadius.circular(4),
                        ),
                      ),
                    ),
                    if (index < _steps.length - 1) const SizedBox(width: 3),
                  ],
                  const SizedBox(width: 8),
                  Text(
                    '$_currentStep / 7단계',
                    style: const TextStyle(
                      color: _blue,
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 5),
              const Text(
                '달수 / 매듭 묶기',
                textAlign: TextAlign.center,
                style: TextStyle(
                  color: Color(0xff536171),
                  fontSize: 13,
                  fontWeight: FontWeight.w500,
                ),
              ),
            ],
          ),
        ),
      ],
    ),
  );

  Widget _scrollingSteps() => Scrollbar(
    controller: _scrollController,
    thumbVisibility: true,
    interactive: true,
    child: SingleChildScrollView(
      controller: _scrollController,
      padding: const EdgeInsets.fromLTRB(20, 4, 20, 20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            '매듭 묶기',
            style: TextStyle(
              color: _ink,
              fontSize: 26,
              height: 1.45,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 2),
          const Text(
            '달수와 함께 한 단계씩 따라 해요',
            style: TextStyle(
              color: Color(0xff6c7887),
              fontSize: 14,
              height: 1.5,
              fontWeight: FontWeight.w400,
            ),
          ),
          const SizedBox(height: 14),
          for (var index = 0; index < _steps.length; index++)
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: _KnotStepCard(
                key: _stepKeys[index],
                number: index + 1,
                step: _steps[index],
                isCurrent: _currentStep == index + 1,
              ),
            ),
          _completionCard(),
        ],
      ),
    ),
  );

  Widget _completionCard() => Container(
    width: double.infinity,
    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
    decoration: BoxDecoration(
      color: const Color(0xfff5f8fd),
      border: Border.all(color: const Color(0xffe3eaf4)),
      borderRadius: BorderRadius.circular(16),
    ),
    child: const Row(
      children: [
        Icon(Icons.check_circle_rounded, color: _blue, size: 24),
        SizedBox(width: 10),
        Expanded(
          child: Text(
            '매듭 완성! 줄을 살짝 당겨 단단히 고정됐는지 확인해요.',
            style: TextStyle(
              color: _ink,
              fontSize: 14,
              height: 1.4,
              fontWeight: FontWeight.w600,
            ),
          ),
        ),
      ],
    ),
  );

  Widget _bottomAction() => Container(
    height: 84,
    padding: const EdgeInsets.fromLTRB(20, 12, 20, 12),
    decoration: const BoxDecoration(
      color: Colors.white,
      border: Border(top: BorderSide(color: Color(0xffe5e8ee))),
    ),
    child: Row(
      children: [
        const FooterHomeButton(),
        const SizedBox(width: 10),
        Expanded(
          child: SizedBox(
            height: 52,
            child: FilledButton.icon(
              onPressed: _scrollToStart,
              icon: const Icon(Icons.replay_rounded, size: 19),
              label: const Text('처음부터 다시 보기'),
              style: FilledButton.styleFrom(
                backgroundColor: _blue,
                foregroundColor: Colors.white,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(16),
                ),
                textStyle: const TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
          ),
        ),
      ],
    ),
  );
}

class _KnotStep {
  const _KnotStep({
    required this.title,
    required this.speech,
    required this.image,
  });

  final String title;
  final String speech;
  final String image;
}

class _KnotStepCard extends StatelessWidget {
  const _KnotStepCard({
    super.key,
    required this.number,
    required this.step,
    required this.isCurrent,
  });

  final int number;
  final _KnotStep step;
  final bool isCurrent;

  static const _ink = Color(0xff202b3b);
  static const _blue = Color(0xff376fd0);

  @override
  Widget build(BuildContext context) => Container(
    width: double.infinity,
    padding: const EdgeInsets.all(12),
    decoration: BoxDecoration(
      color: isCurrent ? const Color(0xfffbfdff) : Colors.white,
      borderRadius: BorderRadius.circular(16),
      border: Border.all(
        color: isCurrent ? _blue : const Color(0xffe5e8ee),
        width: isCurrent ? 1.5 : 1,
      ),
    ),
    child: Column(
      children: [
        SizedBox(
          height: 35,
          child: Row(
            children: [
              Container(
                padding: const EdgeInsets.symmetric(
                  horizontal: 10,
                  vertical: 5,
                ),
                decoration: BoxDecoration(
                  color: const Color(0xffedf4ff),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Text(
                  '$number단계',
                  style: const TextStyle(
                    color: _blue,
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              const SizedBox(width: 9),
              Expanded(
                child: Text(
                  step.title,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    color: _ink,
                    fontSize: 15,
                    height: 1.2,
                    fontWeight: FontWeight.w700,
                    letterSpacing: -.2,
                  ),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 7),
        SizedBox(
          height: 158,
          child: Row(
            children: [
              SizedBox(
                width: 76,
                height: 158,
                child: Center(
                  child: Image.asset(
                    'assets/art/dalsu-knot-mascot-cutout.png',
                    width: 72,
                    height: 98,
                    fit: BoxFit.contain,
                    filterQuality: FilterQuality.high,
                  ),
                ),
              ),
              const SizedBox(width: 4),
              Expanded(
                child: Column(
                  children: [
                    SizedBox(
                      height: 56,
                      child: Row(
                        children: [
                          Image.asset(
                            'assets/art/38-말풍선-꼬리.png',
                            width: 12,
                            height: 16,
                            fit: BoxFit.contain,
                          ),
                          Expanded(
                            child: Container(
                              height: double.infinity,
                              padding: const EdgeInsets.symmetric(
                                horizontal: 12,
                                vertical: 7,
                              ),
                              alignment: Alignment.centerLeft,
                              decoration: BoxDecoration(
                                color: const Color(0xffeef5ff),
                                borderRadius: BorderRadius.circular(16),
                              ),
                              child: Text(
                                step.speech,
                                maxLines: 2,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                  color: _ink,
                                  fontSize: 13,
                                  height: 1.25,
                                  fontWeight: FontWeight.w500,
                                ),
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 4),
                    Expanded(
                      child: ClipRRect(
                        borderRadius: BorderRadius.circular(12),
                        child: ColoredBox(
                          color: const Color(0xfffafcff),
                          child: _StepDiagram(asset: step.image),
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ],
    ),
  );
}

class _StepDiagram extends StatelessWidget {
  const _StepDiagram({required this.asset});

  final String asset;

  static final Map<String, Future<ui.Image>> _imageCache = {};

  Future<ui.Image> _loadImage() => _imageCache.putIfAbsent(asset, () async {
    final data = await rootBundle.load(asset);
    final bytes = data.buffer.asUint8List(
      data.offsetInBytes,
      data.lengthInBytes,
    );
    final codec = await ui.instantiateImageCodec(bytes);
    final frame = await codec.getNextFrame();
    return frame.image;
  });

  @override
  Widget build(BuildContext context) => FutureBuilder<ui.Image>(
    future: _loadImage(),
    builder: (context, snapshot) {
      if (snapshot.hasError) {
        return const Center(
          child: Icon(
            Icons.image_not_supported_outlined,
            color: Color(0xff9aa5b4),
          ),
        );
      }
      if (!snapshot.hasData) {
        return const Center(
          child: SizedBox(
            width: 20,
            height: 20,
            child: CircularProgressIndicator(strokeWidth: 2),
          ),
        );
      }
      return CustomPaint(
        painter: _StepDiagramPainter(snapshot.data!),
        child: const SizedBox.expand(),
      );
    },
  );
}

class _StepDiagramPainter extends CustomPainter {
  const _StepDiagramPainter(this.image);

  final ui.Image image;

  @override
  void paint(Canvas canvas, Size size) {
    final source = Rect.fromLTWH(
      image.width * .07,
      image.height * .415,
      image.width * .86,
      image.height * .245,
    );
    final destination = Offset.zero & size;
    final fitted = applyBoxFit(BoxFit.contain, source.size, size);
    final sourceRect = Alignment.center.inscribe(fitted.source, source);
    final destinationRect = Alignment.center.inscribe(
      fitted.destination,
      destination,
    );
    canvas.drawImageRect(
      image,
      sourceRect,
      destinationRect,
      Paint()..filterQuality = FilterQuality.high,
    );
  }

  @override
  bool shouldRepaint(covariant _StepDiagramPainter oldDelegate) =>
      oldDelegate.image != image;
}
