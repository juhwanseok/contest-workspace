import 'package:first_fishing/main.dart';
import 'package:first_fishing/screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

// 지도 화면이 남기는 타일 재시도가 다른 테스트에 영향을 주지 않도록 별도 파일로 둔다.
void main() {
  testWidgets('The home button returns to the home screen from any depth', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(390, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    tester.platformDispatcher.accessibilityFeaturesTestValue =
        const FakeAccessibilityFeatures(disableAnimations: true);
    addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);
    await tester.pumpWidget(FishingApp());
    final navigator = tester.state<NavigatorState>(find.byType(Navigator));
    // 홈 → 출조 준비 → 장비 목록 → 낚싯대 → 예약 확인 → 장비 세팅 단계
    for (final route in ['welcome', 'catalog', 'rod', 'booking', 'setup-step-2']) {
      navigator.pushNamed('/$route');
      await tester.pumpAndSettle();
    }
    expect(navigator.canPop(), isTrue);
    await tester.tap(find.byTooltip('홈으로'));
    await tester.pumpAndSettle();
    // 쌓인 화면이 모두 닫히고 홈만 남는다.
    expect(navigator.canPop(), isFalse);
    expect(find.byTooltip('홈으로'), findsNothing);
    // 글자는 줄바꿈용 연결 문자가 끼어 있어 화면 종류로 홈인지 확인한다.
    expect(tester.widget<FishingScreen>(find.byType(FishingScreen)).route, 'home');
    expect(tester.takeException(), isNull);
  });
}
