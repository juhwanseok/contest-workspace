import 'package:flutter/material.dart';
import 'aquarium.dart';
import 'booking.dart';
import 'data_api.dart';
import 'demo_place.dart';
import 'design.dart';
import 'fishing_setup.dart';
import 'screen.dart';
import 'setup_guide.dart';
import 'trip.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  // 폰에 저장해 둔 어항 기록을 먼저 읽어 온다.
  final aquarium = AquariumStore();
  await aquarium.load();
  // 시연 장소(영도 동삼어촌체험휴양마을)를 서버에서 가져온다. 실패하면 기본값.
  final place = await loadDemoPlace();
  // 가게 목록을 서버에서 받아 둔다 (실패하면 시연 가게 하나로 동작).
  final data = CatalogCache();
  await data.loadShops();
  runApp(FishingApp(aquarium: aquarium, place: place, data: data));
}

class FishingApp extends StatefulWidget {
  FishingApp({
    super.key,
    AquariumStore? aquarium,
    this.place = DemoPlace.fallback,
    this.data,
  }) : aquarium = aquarium ?? AquariumStore();
  final AquariumStore aquarium;
  final DemoPlace place;
  final CatalogCache? data;
  @override
  State<FishingApp> createState() => _FishingAppState();
}

class _FishingAppState extends State<FishingApp> {
  final catalog = DesignCatalog();
  late final trip = FishingTrip(
    aquarium: widget.aquarium,
    place: widget.place,
    data: widget.data,
  );

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: '달수',
    debugShowCheckedModeBanner: false,
    theme: ThemeData(
      fontFamily: 'Noto Sans KR',
      colorSchemeSeed: const Color(0xff1f6fd0),
    ),
    onGenerateRoute: (settings) {
      final name = (settings.name ?? '/').split('/').last;
      final route = name.isEmpty ? 'home' : name;
      final step = route.startsWith('setup-step-')
          ? int.tryParse(route.substring('setup-step-'.length))
          : null;
      return MaterialPageRoute<void>(
        settings: settings,
        builder: (_) => switch (route) {
          // The interactive flows are built in code; remaining routes use Figma JSON.
          'booking' => BookingScreen(trip: trip),
          'setup' => const SetupWaterScreen(),
          'setup-freshwater' => const SetupMethodScreen(
            water: FishingWaterType.freshwater,
          ),
          'setup-sea' => const SetupMethodScreen(water: FishingWaterType.sea),
          'setup-guide-bream' => const SetupMethodGuideScreen(
            kind: FishingGuideKind.bream,
          ),
          'setup-guide-cast' => const SetupMethodGuideScreen(
            kind: FishingGuideKind.surfcasting,
          ),
          _ when step != null => SetupStepScreen(index: step, trip: trip),
          _ => FishingScreen(route: route, catalog: catalog, trip: trip),
        },
      );
    },
  );
}
