import 'dart:convert';
import 'dart:io';

import 'package:first_fishing/main.dart';
import 'package:first_fishing/design.dart';
import 'package:first_fishing/trip.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  // Reads the files directly: going through rootBundle here would cache
  // futures that the widget test below then awaits in another zone.
  test('Tappable layers lie inside their parents, so taps reach them', () {
    final tappable = RegExp(r'^(선택 [01]|체크 [0-4]|[1-5]점)$');
    final outside = <String>[];
    for (final file in Directory(
      'assets/screens',
    ).listSync().whereType<File>()) {
      void walk(DesignLayer n, List<DesignLayer> ancestors) {
        if (n.target != null || tappable.hasMatch(n.name)) {
          var rect = n.box;
          for (final parent in ancestors.reversed) {
            // A scroll view holds content taller than itself.
            if (parent.name.contains('세로 스크롤')) break;
            final bounds = Offset.zero & parent.box.size;
            if (!bounds.inflate(0.5).contains(rect.topLeft) ||
                !bounds.inflate(0.5).contains(rect.bottomRight)) {
              outside.add('${file.path}: ${n.name} is outside ${parent.name}');
              break;
            }
            rect = rect.shift(parent.box.topLeft);
          }
        }
        for (final child in n.children) {
          walk(child, [...ancestors, n]);
        }
      }

      walk(DesignLayer(jsonDecode(file.readAsStringSync())), []);
    }
    expect(outside, isEmpty);
  });
  test('The cart follows the party size and prices come from the shop data', () {
    // 서버에 연결하지 못하면 시연 가게(낚싯대 5,000원, 구명조끼 무료)로 계산한다.
    final trip = FishingTrip()
      ..choices['party'] = 1
      ..groupSize = 3;
    // 이 가게가 가격을 알려 주는 낚싯대를 추천한다 (바다용 세트는 가격 정보가 없다).
    expect(trip.summary, '낚싯대 단품 × 3');
    expect(trip.priceLabel(gearNamed('낚싯대 단품')), '5,000원');
    expect(trip.priceLabel(gearNamed('구명조끼')), '무료');
    expect(trip.priceLabel(gearNamed('바다용 세트')), '가게에 문의');
    trip
      ..add(gearNamed('구명조끼'))
      ..add(gearNamed('뜰채'));
    expect(trip.cart, {'구명조끼': 3, '뜰채': 1});
    // 무료인 구명조끼와 가격을 모르는 뜰채는 합계가 0원이고, 모르는 장비는 따로 센다.
    expect(trip.total, 0);
    expect(trip.unpricedKinds, 1);
    trip.add(gearNamed('낚싯대 단품'));
    expect(trip.total, 5000 * 3);
    // Shop screens track the set even when something else went in first.
    trip.add(gearNamed('바다용 세트'));
    expect((trip.mainItem, trip.mainQuantity), ('바다용 세트', 3));
    trip
      ..setQuantity('바다용 세트', 0)
      ..setQuantity('낚싯대 단품', 0)
      ..setQuantity('구명조끼', 0);
    expect(trip.summary, '뜰채 × 1');
  });
  testWidgets('Every design route renders with its bundled artwork', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(390, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    tester.platformDispatcher.accessibilityFeaturesTestValue =
        const FakeAccessibilityFeatures(disableAnimations: true);
    addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);
    final manifest = await AssetManifest.loadFromAssetBundle(rootBundle);
    final files = manifest
        .listAssets()
        .where((p) => p.startsWith('assets/screens/'))
        .toList();
    expect(files, hasLength(30));
    final catalog = DesignCatalog();
    final images = <String>{};
    void inspect(DesignLayer node) {
      for (final art in [node.art, node.selectedArt].nonNulls) {
        images.add('assets/art/$art');
      }
      for (final child in node.children) {
        inspect(child);
      }
    }

    await tester.pumpWidget(FishingApp());
    for (final file in files) {
      final route = file.split('/').last.split('.').first;
      inspect(await catalog.load(route));
      final navigator = tester.state<NavigatorState>(find.byType(Navigator));
      navigator.pushReplacementNamed('/$route');
      await tester.pumpAndSettle();
      // 디자인에 그려진 가짜 상태 표시줄은 보이지 않는다.
      expect(find.text('9:41'), findsNothing, reason: route);
      // 홈을 뺀 모든 화면에 아래 바 왼쪽 홈 버튼이 하나 있다.
      expect(
        find.byTooltip('홈으로'),
        // 예약 확정 화면은 큰 '홈으로' 버튼이 홈 버튼 역할을 한다.
        // 지도 전체 화면은 닫기 버튼만 둔다.
        route == 'home' ||
                route == 'reservation-done' ||
                route == 'map-fullscreen'
            ? findsNothing
            : findsOneWidget,
        reason: route,
      );
      expect(tester.takeException(), isNull, reason: route);
    }
    // Screens built in code rather than exported from Figma.
    for (final route in [
      'booking',
      for (var i = 0; i < 5; i++) 'setup-step-$i',
      'aquarium',
    ]) {
      final navigator = tester.state<NavigatorState>(find.byType(Navigator));
      navigator.pushReplacementNamed('/$route');
      await tester.pumpAndSettle();
      // 어항 전체 화면은 닫기 버튼만 둔다.
      expect(
        find.byTooltip('홈으로'),
        route == 'aquarium' ? findsNothing : findsOneWidget,
        reason: route,
      );
      expect(tester.takeException(), isNull, reason: route);
    }
    for (final image in images) {
      expect(
        (await rootBundle.load(image)).lengthInBytes,
        greaterThan(0),
        reason: image,
      );
    }
  });
}
