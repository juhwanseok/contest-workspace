import 'dart:async';
import 'dart:math' as math;
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:image_picker/image_picker.dart';
import 'package:latlong2/latlong.dart';
import 'aquarium.dart';
import 'data_api.dart';
import 'demo_banner.dart';
import 'design.dart';
import 'fish_api.dart';
import 'home_button.dart';
import 'kit.dart';
import 'knot_guide_screen.dart';
import 'osm_map.dart';
import 'trip.dart';

/// Draws one screen exported from Figma (`assets/screens/<route>.json`).
class FishingScreen extends StatefulWidget {
  const FishingScreen({
    super.key,
    required this.route,
    required this.catalog,
    required this.trip,
  });
  final String route;
  final DesignCatalog catalog;
  final FishingTrip trip;
  @override
  State<FishingScreen> createState() => _FishingScreenState();
}

class _FishingScreenState extends State<FishingScreen> {
  static const ink = Palette.ink;

  /// Screens that describe the one reservation (HN-1128), so they follow the
  /// cart instead of the Figma sample (바다용 세트 × 2 out of 3 in stock).
  static const bookingRoutes = {
    'reservation',
    'reservation-done',
    'return-guide',
    'review',
    'review-complete',
    'shop',
    'approve',
    'pickup',
    'check-return',
    'return-complete',
  };
  static const stock = 8;

  /// 실제로는 예약·승인·반납이 이루어지지 않는 시연용 화면들 (예약 흐름 전체).
  static const demoRoutes = {...bookingRoutes, 'equipment'};

  /// Chapter progress in each header as (step, total); null hides it.
  static const progress = <String, (int, int)?>{
    'welcome': null,
    'party': null,
    'owned-gear': null,
    'setup': null,
    'rental-map': (1, 5),
    'catalog': (2, 5),
    'equipment': (2, 5),
    'starter-set': (2, 5),
    'float-set': (2, 5),
    'rod': (2, 5),
    'reel': (2, 5),
    'life-jacket': (2, 5),
    'net': (2, 5),
    'spots': (3, 5),
    'photo-map': null, // 사진 지도(내 기록)에는 단계 표시를 하지 않는다
    'reservation': (5, 5),
    'reservation-done': (5, 5),
  };

  static const icons = {
    'camera': Icons.photo_camera_outlined,
    'guide': Icons.tips_and_updates_outlined,
    'expand': Icons.open_in_full,
    'knot': Icons.gesture,
  };

  FishingTrip get trip => widget.trip;
  String get route => widget.route;

  /// The fullscreen aquarium reuses the home screen's tank.
  String get source => route == 'aquarium' ? 'home' : route;
  int get party => trip.party;
  String get unit => trip.mainItem.endsWith('세트') ? '세트' : '개';

  /// The rental item a detail page is about.
  Gear? get gear => gearAt(route);

  bool get stepsHidden =>
      progress.containsKey(route) && progressFor(route) == null;

  /// The first card's selection frame, reused so every selected card looks
  /// the same as the one Figma draws for card 0.
  DesignLayer? selectionFrame;

  /// Simulated approval by the shop while "예약을 요청했어요" is shown.
  Timer? approval;

  (int, int)? progressFor(String route) => route == 'spots'
      ? (trip.spotsFromHome ? (1, 3) : (trip.cart.isEmpty ? null : (3, 5)))
      : trip.spotsFromHome &&
            (route == 'reservation' || route == 'reservation-done')
      ? (3, 3) // 홈의 장소 추천 흐름은 3단계: 장소 → 예약 확인 → 예약 요청
      : progress[route];

  @override
  void initState() {
    super.initState();
    if (route == 'aquarium') {
      SystemChrome.setPreferredOrientations([
        DeviceOrientation.landscapeLeft,
        DeviceOrientation.landscapeRight,
      ]);
      SystemChrome.setEnabledSystemUIMode(SystemUiMode.immersiveSticky);
    }
    if (route == 'reservation' && !trip.confirmed) {
      approval = Timer(const Duration(seconds: 3), confirm);
    }
    if (route == 'map-fullscreen' && trip.lastMapRoute == 'browse') {
      trip.data.loadAllSpots().then((_) {
        if (mounted) setState(() {});
      });
    }
    loadScreenData();
  }

  @override
  void dispose() {
    approval?.cancel();
    if (route == 'aquarium') {
      SystemChrome.setPreferredOrientations([]);
      SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge);
    }
    super.dispose();
  }

  void confirm() {
    approval?.cancel();
    if (!mounted || !(ModalRoute.of(context)?.isCurrent ?? false)) return;
    trip.confirmed = true;
    Navigator.of(context).pushReplacementNamed('/reservation-done');
  }

  /// 이 화면에 필요한 가게·낚시터·예상 비용을 서버에서 받아 온다 (받으면 화면을 다시 그린다).
  Future<void> loadScreenData() async {
    final data = trip.data;
    final shopId = data.selectedShopId;
    if (shopId == null) return;
    const needsShop = {
      'rental-map',
      'spots',
      'catalog',
      'starter-set',
      'float-set',
      'rod',
      'reel',
      'life-jacket',
      'net',
    };
    if (!needsShop.contains(route)) return;
    await data.loadDetail(shopId);
    if (route == 'spots') {
      final spots = data.detail?.spots ?? const <SpotInfo>[];
      data.selectedSpotId ??= spots.isEmpty ? null : spots.first.id;
      if (mounted) setState(() {});
      await loadSpotData();
      // 조사한 낚시터 전체도 지도에 찍는다.
      await data.loadAllSpots();
      if (mounted) setState(() {});
    } else if (mounted) {
      setState(() {});
    }
  }

  Future<void> loadSpotData() async {
    final data = trip.data;
    final shopId = data.selectedShopId, spotId = data.selectedSpotId;
    if (shopId == null || spotId == null) return;
    await data.loadSpot(spotId);
    await data.loadEstimate(shopId, spotId);
    if (mounted) setState(() {});
  }

  /// 사진 지도에서 골라 둔 기록 (없으면 가장 최근 기록).
  String? photoSelectedId;

  AquariumRecord? get shownRecord {
    final records = trip.records;
    if (records.isEmpty) return null;
    return records.firstWhere(
      (r) => r.id == photoSelectedId,
      orElse: () => records.first,
    );
  }

  /// 둘러보는 지도에서 이름을 펼쳐 둔 가게.
  String? browseSelected;

  /// 지도에서 핀을 눌렀을 때: 대여점 지도에서는 가게를, 장소 추천에서는 낚시터를 고른다.
  void onPinTap(String id) {
    final data = trip.data;
    if (route == 'photo-map') {
      // 지도의 물고기를 누르면 아래 카드에 그 물고기를 잡은 때·곳을 보여 준다.
      setState(() => photoSelectedId = id);
      return;
    }
    if (route == 'map-fullscreen' && trip.lastMapRoute == 'browse') {
      // 그냥 둘러보는 지도: 눌러도 다른 화면으로 가지 않고 가게 이름만 보여 준다.
      setState(() => browseSelected = browseSelected == id ? null : id);
      return;
    }
    if (route == 'map-fullscreen') {
      // 전체 화면 지도에서 고르면 원래 화면으로 돌아가 그 가게·낚시터가 선택된 채로 보여 준다.
      if (trip.lastMapRoute == 'rental-map') {
        data.selectShop(id);
      } else if (trip.lastMapRoute == 'spots') {
        data.selectedSpotId = id;
        // 고른 낚시터의 요금·예상 비용을 받아 둔 뒤 돌아간다.
        final nav = Navigator.of(context);
        final shopId = data.selectedShopId;
        data.loadSpot(id).then((_) async {
          if (shopId != null) await data.loadEstimate(shopId, id);
          if (nav.canPop()) nav.pop();
        });
        return;
      } else {
        return;
      }
      Navigator.of(context).pop();
      return;
    }
    if (route == 'rental-map') {
      setState(() => data.selectShop(id));
      data.loadDetail(id).then((_) {
        if (mounted) setState(() {});
      });
    } else if (route == 'spots') {
      setState(() => data.selectedSpotId = id);
      loadSpotData();
    }
  }

  void move(String target) {
    final nav = Navigator.of(context);
    // 홈의 "장소 추천"으로 들어오면 단계 표시가 1단계부터 시작한다.
    if (route == 'home') trip.spotsFromHome = target == 'spots';
    switch (target) {
      case 'capture':
        askGuide();
        return;
      case 'back':
        if (nav.canPop()) {
          nav.pop();
        } else {
          nav.pushReplacementNamed('/');
        }
        return;
      case 'home':
        nav.pushNamedAndRemoveUntil('/', (_) => false);
        return;
      case 'map-browse':
        // 홈 아래의 "지도": 예약 단계 없이 바로 전체 화면 지도(가게 위치만)를 보여 준다.
        trip.lastMapRoute = 'browse';
        browseSelected = null;
        nav.pushNamed('/map-fullscreen');
        return;
      case 'checkout':
        if (trip.cart.isEmpty) trip.add(trip.recommended);
        nav.pushNamed('/spots');
        return;
      case 'spot-next':
        // 홈의 장소 추천 흐름: 장비를 안 골랐으면 추천 장비로 예약 확인(2/3단계)으로 간다.
        if (trip.spotsFromHome && trip.cart.isEmpty) trip.add(trip.recommended);
        nav.pushNamed(trip.cart.isEmpty ? '/rental-map' : '/booking');
        return;
      case 'reservation-done':
        confirm();
        return;
      case 'photo-map'
          when route == 'estimate' && trip.fish?.identified == false:
        // 판독하지 못한 사진은 어항에 담지 않고 다시 찍게 한다.
        trip.fish = null;
        trip.photo = null;
        nav.pop();
        return;
      case 'photo-map'
          when route == 'estimate' && trip.fish != null && !trip.saved:
        saveToAquarium();
        return;
      case 'review-complete' when trip.rating == 0:
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(const SnackBar(content: Text('별점을 선택해 주세요.')));
        return;
      case 'reservation' when route == 'equipment':
        // Menu "장비 선택": rent the chosen item, then pick a spot.
        final choice = trip.choices['equipment'] ?? 0;
        trip.add(gearNamed(const ['바다용 세트', '민물용 세트', '낚싯대 단품'][choice]));
        nav.pushNamed('/spots');
        return;
    }
    nav.pushNamed('/$target');
  }

  void addToCart(Gear gear) {
    setState(() => trip.add(gear));
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(
            '장바구니에 담았어요  ·  ${gear.name} ${trip.cart[gear.name]}개'
            '  (모두 ${trip.cart.length}종)',
          ),
        ),
      );
  }

  /// Asks whether to see the photo guide before opening the camera.
  Future<void> askGuide() async {
    final choice = await showModalBottomSheet<String>(
      context: context,
      backgroundColor: Colors.white,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (context) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 12, 20, 20),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Center(
                child: Container(
                  width: 40,
                  height: 4,
                  decoration: BoxDecoration(
                    color: const Color(0xffdde2e8),
                    borderRadius: BorderRadius.circular(2),
                  ),
                ),
              ),
              const SizedBox(height: 16),
              Row(
                children: [
                  Image.asset(
                    'assets/art/37-로고-원화.png',
                    width: 56,
                    height: 56,
                    excludeFromSemantics: true,
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: label(
                      '촬영 가이드를 먼저 볼까요?',
                      20,
                      weight: FontWeight.w700,
                      color: Palette.title,
                      line: 28,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 8),
              label(
                '물고기를 바닥에 놓고 위에서 찍는 방법을 보면 어종을 더 잘 알아볼 수 있어요.',
                15,
                color: Palette.sub,
                line: 22,
              ),
              const SizedBox(height: 20),
              AppButton(
                '가이드 보고 찍기',
                onTap: () => Navigator.pop(context, 'guide'),
              ),
              const SizedBox(height: 10),
              AppButton(
                '바로 촬영하기',
                secondary: true,
                onTap: () => Navigator.pop(context, 'camera'),
              ),
            ],
          ),
        ),
      ),
    );
    if (!mounted) return;
    if (choice == 'guide') move('photo-guide');
    if (choice == 'camera') capture();
  }

  /// Opens the device camera, sends the photo to the backend for
  /// identification, then shows the result on the estimate screen.
  Future<void> capture() async {
    final messenger = ScaffoldMessenger.of(context);
    final nav = Navigator.of(context);
    final Uint8List photo;
    try {
      final shot = await ImagePicker().pickImage(
        source: ImageSource.camera,
        maxWidth: 1600,
      );
      if (shot == null) return;
      photo = await shot.readAsBytes();
    } on PlatformException {
      messenger.showSnackBar(
        const SnackBar(content: Text('카메라를 열 수 없어요. 카메라 권한을 확인해 주세요.')),
      );
      return;
    }
    if (!mounted) return;
    showLoading('물고기를 살펴보는 중이에요…');
    try {
      final fish = await identifyFish(photo);
      trip
        ..photo = photo
        ..fish = fish
        ..saved = false;
      nav.pop();
      if (mounted) move('estimate');
    } on FishApiException catch (e) {
      nav.pop();
      messenger.showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  void showLoading(String message) => showDialog<void>(
    context: context,
    barrierDismissible: false,
    builder: (_) => PopScope(
      canPop: false,
      child: AlertDialog(
        content: Row(
          children: [
            const CircularProgressIndicator(),
            const SizedBox(width: 20),
            Expanded(child: Text(message)),
          ],
        ),
      ),
    ),
  );

  /// 판별 결과를 나의 어항에 담는다: 현재 위치(GPS)와 가장 가까운 낚시터를 함께 기록한다.
  Future<void> saveToAquarium() async {
    final fish = trip.fish!;
    final nav = Navigator.of(context);
    showLoading('내 어항에 담는 중이에요…');
    final position = await currentPosition();
    final spot = position == null
        ? null
        : await nearestSpot(position.lat, position.lng);
    final cutout = fish.cutout == null ? null : await shrinkPng(fish.cutout!);
    final now = DateTime.now();
    await trip.aquarium.add(
      AquariumRecord(
        id: now.microsecondsSinceEpoch.toString(),
        nameKo: fish.identified ? fish.title : '확인되지 않은 어종',
        classId: fish.classId,
        danger: fish.danger,
        caughtAt: now,
        cutoutPng: cutout,
        lat: position?.lat,
        lng: position?.lng,
        spotId: spot?.id,
        spotName: spot?.name,
      ),
    );
    trip.saved = true;
    photoSelectedId = null;
    nav.pop();
    if (mounted) move('photo-map');
  }

  /// 홈의 "내 어항 N마리"와 사진 지도의 기록 카드를 저장된 기록으로 채운다.
  String? aquariumLabel(DesignLayer n) {
    final records = trip.records;
    if (source == 'home' && n.id == '17:74') return '${records.length}마리';
    if (route != 'photo-map') return null;
    final latest = shownRecord;
    return switch (n.id) {
      '12:206' =>
        latest == null
            ? '아직 남긴 기록이 없어요'
            : (records.any((r) => r.lat != null)
                  ? '${records.length}마리  ·  지도의 물고기를 눌러 보세요'
                  : '${records.length}마리  ·  내가 담은 기록'),
      '12:217' =>
        latest == null
            ? '첫 기록을 남겨 보세요'
            : (latest.spotName ??
                  (latest.lat == null ? '위치는 저장되지 않았어요' : '등록된 낚시터 밖에서 잡았어요')),
      '12:218' =>
        latest == null ? '물고기를 찍으면 여기에 쌓여요' : latest.nameKo.split('(').first,
      '12:219' =>
        latest == null ? '' : '${latest.when}에 잡음  ·  ${latest.dangerLabel}',
      _ => null,
    };
  }

  /// 어항 수조에서 헤엄치는 물고기 자리 (수조 350x202 안, 낚싯줄 오른쪽).
  static const fishSlots = [
    Offset(178, 76),
    Offset(244, 104),
    Offset(160, 124),
    Offset(238, 58),
    Offset(200, 146),
  ];

  /// 물고기를 눌렀을 때 보여 줄 글: 이름, 잡은 때, 잡은 곳.
  String catchInfo(AquariumRecord r) {
    final where =
        r.spotName ?? (r.lat == null ? '잡은 곳은 저장되지 않았어요' : '등록된 낚시터 밖');
    return '${r.nameKo.split('(').first}\n${r.when} 잡음\n$where';
  }

  /// 세로 화면의 어항 전체 화면: 어항 그림 가장자리를 화면 크기에 맞춰 늘리는 중인가.
  bool tankPortrait = false;

  /// 세로 화면에서 어항 전체를 헤엄치는 물고기 (화면 너비·높이에 맞춰 흩어 놓는다).
  List<Widget> portraitFish(Size size, double top) {
    const w = 112.0, h = 64.0;
    final bottom = size.height * 0.78 - h; // 아래 모래는 피한다
    const starts = [
      (0.55, 0.30),
      (0.10, 0.50),
      (0.60, 0.62),
      (0.05, 0.22),
      (0.45, 0.85),
    ];
    return [
      for (var i = 0; i < math.min(starts.length, trip.records.length); i++)
        if (trip.records[i].cutoutPng != null)
          Positioned(
            left: starts[i].$1 * (size.width - w),
            top: top + starts[i].$2 * (bottom - top),
            width: w,
            height: h,
            child: _SwimmingFish(
              seed: trip.records[i].id.hashCode,
              info: catchInfo(trip.records[i]),
              xRange: (
                -starts[i].$1 * (size.width - w),
                (1 - starts[i].$1) * (size.width - w),
              ),
              yRange: (
                -starts[i].$2 * (bottom - top),
                (1 - starts[i].$2) * (bottom - top),
              ),
              child: Image.memory(
                trip.records[i].cutoutPng!,
                fit: BoxFit.contain,
              ),
            ),
          ),
    ];
  }

  List<Widget> aquariumFish() => [
    for (var i = 0; i < math.min(fishSlots.length, trip.records.length); i++)
      if (trip.records[i].cutoutPng != null)
        Positioned(
          left: fishSlots[i].dx,
          top: fishSlots[i].dy,
          width: 80,
          height: 45,
          child: _SwimmingFish(
            seed: trip.records[i].id.hashCode,
            // 수조 안(낚싯줄 오른쪽, 물 가운데)에서만 돌아다닌다.
            info: catchInfo(trip.records[i]),
            infoFontSize: 7, // 수조 그림이 화면에 맞춰 크게 늘어나므로 작게 잡는다
            xRange: (100 - fishSlots[i].dx, 268 - fishSlots[i].dx),
            yRange: (22 - fishSlots[i].dy, 92 - fishSlots[i].dy),
            child: Image.memory(
              trip.records[i].cutoutPng!,
              fit: BoxFit.contain,
            ),
          ),
        ),
  ];

  /// Estimate screen: the sample texts (감성돔 추정 · 약 24 cm) are replaced
  /// with what the backend actually identified.
  String? fishLabel(DesignLayer n) {
    final fish = trip.fish;
    if (route != 'estimate' || fish == null) return null;
    final percent = '확신 ${(fish.confidence * 100).round()}%';
    return switch (n.id) {
      '12:165' =>
        fish.identified ? '사진으로 어종을 판별했어요.' : '물고기가 아니거나 사진이 흐려서 판독할 수 없어요.',
      '12:167' => fish.identified ? fish.title.split('(').first : '판독할 수 없어요',
      '12:195' =>
        fish.identified
            ? '${fish.dangerLabel}  ·  $percent'
            : '비슷한 후보  ·  ${fish.candidateText}',
      '12:197' => fish.noticeTitle,
      '12:198' => fish.notice,
      '12:199' => 'AI 판별 결과라 실제와 다를 수 있어요',
      'I12:200;12:9' =>
        !fish.identified ? '다시 찍기' : (trip.saved ? '사진 지도 보기' : '내 어항에 담기'),
      _ => null,
    };
  }

  Future<void> menu() async {
    final next = await showModalBottomSheet<String>(
      context: context,
      builder: (context) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            for (final entry in {
              'welcome': '출조 준비',
              'equipment': '장비 선택',
              'shop': '업소 현황',
            }.entries)
              ListTile(
                title: Text(entry.value),
                onTap: () => Navigator.pop(context, entry.key),
              ),
          ],
        ),
      ),
    );
    if (mounted && next != null) move(next);
  }

  @override
  Widget build(BuildContext context) => route == 'knot-guide'
      ? const KnotGuideScreen()
      : Scaffold(
          backgroundColor: route == 'aquarium'
              ? const Color(0xff0f2740)
              : Palette.page,
          body: FutureBuilder<DesignLayer>(
            future: widget.catalog.load(source),
            builder: (context, snapshot) {
              if (snapshot.hasError) {
                return Center(
                  child: TextButton(
                    onPressed: () => move('home'),
                    child: const Text('홈으로 돌아가기'),
                  ),
                );
              }
              if (!snapshot.hasData) {
                return const Center(child: CircularProgressIndicator());
              }
              final screen = snapshot.requireData;
              if (route == 'aquarium') return aquarium(screen);
              selectionFrame = findLayer(screen, '선택 테두리');
              return AnnotatedRegion<SystemUiOverlayStyle>(
                value: SystemUiOverlayStyle.dark,
                child: SafeArea(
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
                                color: Palette.page,
                                child: Column(
                                  children:
                                      [
                                        for (final section in screen.children)
                                          // 디자인에 그려진 가짜 상태 표시줄(9:41, 와이파이)은 그리지 않는다.
                                          if (section.name != '시스템 상태바')
                                            sectionWidget(section),
                                      ]..insert(
                                        0,
                                        demoRoutes.contains(route)
                                            ? const DemoBanner()
                                            : const SizedBox.shrink(),
                                      ),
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
            },
          ),
        );

  /// 어항에 담은 물고기 목록: 하나씩 지울 수 있다.
  Future<void> manageFish() => showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    builder: (sheet) => StatefulBuilder(
      builder: (sheet, setSheet) => SafeArea(
        child: ConstrainedBox(
          constraints: BoxConstraints(
            maxHeight: MediaQuery.of(sheet).size.height * 0.8,
          ),
          child: trip.records.isEmpty
              ? const Padding(
                  padding: EdgeInsets.all(32),
                  child: Text('어항이 비었어요.', textAlign: TextAlign.center),
                )
              : ListView(
                  shrinkWrap: true,
                  padding: const EdgeInsets.symmetric(vertical: 8),
                  children: [
                    for (final r in trip.records.toList())
                      ListTile(
                        leading: SizedBox(
                          width: 56,
                          height: 40,
                          child: r.cutoutPng == null
                              ? const Icon(Icons.phishing)
                              : Image.memory(r.cutoutPng!, fit: BoxFit.contain),
                        ),
                        title: Text(r.nameKo.split('(').first),
                        subtitle: Text(r.when),
                        trailing: IconButton(
                          tooltip: '${r.nameKo.split('(').first} 지우기',
                          icon: const Icon(Icons.delete_outline),
                          onPressed: () async {
                            final ok = await showDialog<bool>(
                              context: sheet,
                              builder: (d) => AlertDialog(
                                title: const Text('이 물고기를 지울까요?'),
                                content: const Text('어항에서 지우면 되돌릴 수 없어요.'),
                                actions: [
                                  TextButton(
                                    onPressed: () => Navigator.pop(d, false),
                                    child: const Text('취소'),
                                  ),
                                  TextButton(
                                    onPressed: () => Navigator.pop(d, true),
                                    child: const Text('지우기'),
                                  ),
                                ],
                              ),
                            );
                            if (ok != true) return;
                            await trip.aquarium.remove(r.id);
                            if (!mounted) return;
                            setState(() {});
                            setSheet(() {});
                          },
                        ),
                      ),
                  ],
                ),
        ),
      ),
    ),
  );

  /// "내 어항" on its own, as large as the landscape screen allows.
  Widget aquarium(DesignLayer home) {
    final tank = findLayer(home, '내 어항 · 수조')!.children.first;
    final size = MediaQuery.sizeOf(context);
    tankPortrait = size.aspectRatio < 1;
    return Stack(
      children: [
        if (tankPortrait) ...[
          // 세로 화면: 바다 바탕을 화면 전체로 늘리고, 위쪽에 수달·낚싯줄, 나머지는 물고기가 헤엄친다.
          Positioned.fill(
            child: Image.asset('assets/art/19-햇빛과-바닥-모래.png', fit: BoxFit.fill),
          ),
          Positioned(
            left: 0,
            right: 0,
            top: 0,
            child: FittedBox(
              fit: BoxFit.fitWidth,
              child: SizedBox(
                width: tank.box.width,
                height: tank.box.height,
                // 수조의 둥근 물색 바탕은 빼고 속 그림(하늘·수달·낚싯줄)만 얹어 물이 자연스럽게 이어지게 한다.
                child: Stack(
                  clipBehavior: Clip.none,
                  children: [
                    for (final c in tank.children)
                      Positioned.fromRect(
                        rect: boxOf(tank, c),
                        child: layer(c),
                      ),
                  ],
                ),
              ),
            ),
          ),
          ...portraitFish(size, size.width / tank.box.width * 90),
        ] else
          // 수조가 화면을 꽉 채우도록 크게 맞춘다 (남는 가장자리는 잘라 낸다).
          Positioned.fill(
            child: FittedBox(
              // 가로 화면이면 꽉 채우고(아래 모래만 잘림), 세로 화면이면 통째로 보여 준다.
              fit: MediaQuery.sizeOf(context).aspectRatio >= 1
                  ? BoxFit.cover
                  : BoxFit.contain,
              alignment: Alignment.topCenter,
              clipBehavior: Clip.hardEdge,
              child: SizedBox(
                width: tank.box.width,
                height: tank.box.height,
                child: layer(tank),
              ),
            ),
          ),
        Positioned(
          left: 24,
          right: 24,
          bottom: 12,
          child: Center(
            child: DecoratedBox(
              decoration: BoxDecoration(
                color: const Color(0x99102a43),
                borderRadius: BorderRadius.circular(16),
              ),
              child: Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: 14,
                  vertical: 6,
                ),
                child: label(
                  trip.records.isEmpty
                      ? '내 어항  ·  아직 담은 물고기가 없어요'
                      : '내 어항  ·  ${trip.records.length}마리  ·  '
                            '${trip.records.first.nameKo.split('(').first}  ·  ${trip.records.first.when}',
                  14,
                  weight: FontWeight.w500,
                  color: Colors.white,
                  align: TextAlign.center,
                  line: 22,
                ),
              ),
            ),
          ),
        ),
        if (trip.records.isNotEmpty)
          Positioned(
            top: 24,
            right: 80,
            child: Semantics(
              button: true,
              label: '물고기 정리',
              child: Material(
                color: Colors.white,
                borderRadius: BorderRadius.circular(24),
                child: InkWell(
                  borderRadius: BorderRadius.circular(24),
                  onTap: manageFish,
                  child: const Padding(
                    padding: EdgeInsets.symmetric(horizontal: 16, vertical: 12),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(
                          Icons.delete_outline,
                          size: 20,
                          color: Palette.ink,
                        ),
                        SizedBox(width: 6),
                        Text(
                          '물고기 정리',
                          style: TextStyle(
                            fontFamily: 'Noto Sans KR',
                            fontSize: 14,
                            fontWeight: FontWeight.w700,
                            color: Palette.ink,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
        Positioned(
          top: 20,
          right: 20,
          child: Semantics(
            button: true,
            label: '전체 화면 닫기',
            child: Material(
              color: Colors.white,
              shape: const CircleBorder(),
              child: InkWell(
                customBorder: const CircleBorder(),
                onTap: () => Navigator.of(context).pop(),
                child: const SizedBox.square(
                  dimension: 48,
                  child: Icon(Icons.close, color: Palette.ink),
                ),
              ),
            ),
          ),
        ),
      ],
    );
  }

  Widget sectionWidget(DesignLayer section) {
    if (section.name.contains('세로 스크롤')) {
      final content = section.children.first;
      return Expanded(
        child: SingleChildScrollView(
          child: SizedBox(
            width: 390,
            height: content.box.height,
            child: layer(content),
          ),
        ),
      );
    }
    if (route == 'map-fullscreen' && section.art != null) {
      // 지도는 화면 크기 그대로 꽉 채워 그리고(찌그러지지 않게), 제목·닫기 버튼 등은 가장자리에 붙인다.
      return Expanded(
        child: Stack(
          children: [
            Positioned.fill(
              child: OsmMap(
                spec: mapSpec(),
                interactive: true,
                onPinTap: onPinTap,
              ),
            ),
            for (final c in section.children)
              // 흰 제목 상자는 쓰지 않고, 제목·색 안내를 지도 위에 바로 놓는다.
              if (c.id != '54:870')
                Positioned(
                  // 디자인(390 너비)에서 오른쪽에 있던 것은 오른쪽에, 아래에 있던 것은 아래에 붙인다.
                  left: c.box.center.dx > section.box.width / 2
                      ? null
                      : c.box.left,
                  right: c.box.center.dx > section.box.width / 2
                      ? section.box.width - c.box.right
                      : null,
                  top: c.box.center.dy > section.box.height / 2
                      ? null
                      : c.box.top,
                  bottom: c.box.center.dy > section.box.height / 2
                      ? section.box.height - c.box.bottom
                      : null,
                  width: c.box.width,
                  height: c.box.height,
                  child: layer(c),
                ),
            if (trip.lastMapRoute == 'browse' ||
                trip.lastMapRoute == 'spots') ...[
              const Positioned(left: 20, top: 18, child: _MapLegend()),
            ] else ...[
              Positioned(
                left: 20,
                top: 26,
                child: _LegendRow(
                  const Color(0xff1f6fd0),
                  switch (trip.lastMapRoute) {
                    'rental-map' => '대여점 지도',
                    'spots' => '낚시터 지도',
                    _ => '사진 지도',
                  },
                ),
              ),
            ],
          ],
        ),
      );
    }
    if (section.name.contains('푸터')) {
      if (footer() case final footer?) return footer;
      // 디자인의 고정 푸터: 맨 왼쪽에 네모난 홈 버튼을 두고, 원래 버튼은 남은 너비로 줄인다.
      final buttons = section.children.where((c) => c.target != null).toList();
      final goesHome = buttons.any((b) => b.target == 'home');
      if (!section.name.contains('하단 탐색') && buttons.length == 1 && !goesHome) {
        final b = buttons.single;
        const left = 20.0 + 52 + 10;
        final width = section.box.width - left - 20;
        return SizedBox(
          width: section.box.width,
          height: section.box.height,
          child: Stack(
            children: [
              Positioned.fill(
                child: layer(
                  section.withWidth(section.box.width).withoutChildren(),
                ),
              ),
              Positioned(
                left: 20,
                top: b.box.top,
                child: const FooterHomeButton(),
              ),
              Positioned(
                left: left,
                top: b.box.top,
                width: width,
                height: b.box.height,
                child: layer(b.withWidth(width)),
              ),
            ],
          ),
        );
      }
    }
    if (section.name.startsWith('챕터')) {
      // 뒤로 가기(20~68)와 진행 표시(147~) 사이의 빈 자리에 홈 버튼
      return SizedBox(
        width: section.box.width,
        height: section.box.height,
        child: Stack(
          clipBehavior: Clip.none,
          children: [Positioned.fill(child: layer(section))],
        ),
      );
    }
    return SizedBox(
      width: section.box.width,
      height: section.box.height,
      child: layer(section),
    );
  }

  /// Footers whose buttons are not in the Figma file.
  Widget? footer() {
    if (gear case final gear?) {
      final inCart = trip.cart.containsKey(gear.name);
      return FooterBar(
        flex: const [2, 3],
        children: [
          AppButton(
            inCart ? '담았어요 ✓' : '장바구니 담기',
            secondary: true,
            onTap: () => addToCart(gear),
          ),
          AppButton(
            '예약하기',
            onTap: () {
              trip.add(gear);
              move('spots');
            },
          ),
        ],
      );
    }
    return switch (route) {
      'camera' => FooterBar(children: [AppButton('카메라 촬영하기', onTap: capture)]),
      'setup' => FooterBar(
        home: false,
        children: [AppButton('세팅 마치고 홈으로', onTap: () => move('home'))],
      ),
      _ => null,
    };
  }

  static DesignLayer? findLayer(DesignLayer n, String name) {
    if (n.name == name) return n;
    for (final child in n.children) {
      final found = findLayer(child, name);
      if (found != null) return found;
    }
    return null;
  }

  /// 화면에 그릴 글자: 판별 결과·어항·서버 데이터로 채우고, 나머지는 샘플 문구를 시연 장소로 바꾼다.
  String text(DesignLayer n) {
    if (fishLabel(n) case final t?) return t;
    if (aquariumLabel(n) case final t?) return t;
    if (dataLabel(n) case final t?) return t;
    return place(rawText(n));
  }

  String rawText(DesignLayer n) {
    final text = n.text ?? '';
    if ((n.id == '12:245' || n.id == '12:260') && trip.rating > 0) {
      return '${trip.rating}점';
    }
    if (n.id == '12:263') {
      return trip.review.trim().isEmpty ? '남긴 한 줄 후기가 없어요.' : trip.review;
    }
    final recommended = trip.recommended;
    final count = trip.defaultQuantity(recommended);
    switch (text) {
      case '2명 이상' when (trip.choices['party'] ?? 0) == 1:
        return '${trip.groupSize}명';
      case '출조 준비 마치기':
        return '장비 빌리러 가기';
      case '처음이라면 세트부터 살펴보세요.':
        if (trip.ownsGear) return '장비가 있다면 구명조끼만 빌려도 돼요.';
        return party == 1
            ? '처음이라면 ${recommended.name} 하나면 충분해요.'
            : '$party명이면 ${recommended.name} $count개를 추천해요.';
      case '1일 대여료 · 예시':
        return '1일 대여료 · 1인 기준';
      case '대여점 지도 보기':
        return trip.cart.isEmpty
            ? '${recommended.name} $count개로 예약하기'
            : '담은 장비 ${trip.cart.length}종 예약하기';
      case '찌와 미끼까지 들어 있어요.\n이 세트로 빌려볼까요?' when party > 1:
        return '$party명이면 $party세트를 추천해요.\n찌와 미끼까지 들어 있어요.';
      case '1일 대여료' when gear != null:
        return gear!.personal ? '1일 대여료 · 1인 기준' : '1일 대여료 · 1개 기준';
      case '시연용 가격  ·  미포 앞 대여점에서 수령' when gear != null:
        final price = trip.priceOf(gear!);
        return price != null && price > 0 && gear!.personal && party > 1
            ? '$party명이면 ${won(price * party)}  ·  미포 앞 대여점에서 수령'
            : '시연용 가격  ·  미포 앞 대여점에서 수령';
      case '장비 세팅 시작하기':
        return trip.cart.isEmpty ? '장비 빌리러 가기' : '이 장소로 예약하기';
      case '카메라 열기':
        return '다음 안내 보기';
      case '근처 낚시 장소 보기' when route == 'reservation':
        return '예약 확정 확인하기';
    }
    return booking(text);
  }

  /// Figma 샘플의 해운대 문구를 시연 장소(영도 동삼)로 바꾼다.
  String place(String text) => text
      .replaceAll('미포 앞 대여점', shopName)
      .replaceAll('해운대 실내 낚시카페', trip.place.spotShort)
      .replaceAll('해운대 미포', '영도 동삼')
      .replaceAll('해운대구', trip.place.district)
      .replaceAll('시연용 가격', '가게 안내 기준')
      .replaceAll('1일 대여료 · 예시', '대여료 · 가게 안내 기준');

  /// 지금 고른 가게 이름 (서버에서 못 받았으면 시연 장소).
  String get shopName =>
      trip.data.selectedShop?.shortName ?? trip.place.shortName;

  /// 서버 데이터로 채우는 글자. 해당 없으면 null.
  String? dataLabel(DesignLayer n) {
    final data = trip.data;
    final shop = data.selectedShop;
    final detail = data.detail;
    if (route == 'map-fullscreen' && n.id == '54:871') {
      return switch (trip.lastMapRoute) {
        'browse' => '', // 둘러보는 지도는 제목 대신 색 안내(범례)를 보여 준다.
        'rental-map' => '대여점 지도',
        'spots' => '낚시터 지도',
        _ => '사진 지도',
      };
    }
    if (route == 'home' && n.id == 'I35:946;17:50') {
      return data.shops.isEmpty ? null : '대여 가능 지점 ${data.shops.length}곳';
    }
    switch (route) {
      case 'rental-map':
        if (shop == null) return null;
        final rents = detail?.priceFor('낚싯대 단품') ?? '가게에 문의';
        return switch (n.id) {
          '12:61' => shop.shortName,
          '12:62' =>
            shop.featured
                ? '낚싯대 $rents  ·  구명조끼 ${detail?.priceFor('구명조끼') ?? '문의'}'
                : '대여 여부는 가게에 확인해 주세요',
          '12:63' =>
            shop.reviewCount > 0
                ? '${shop.address}  ·  후기 ${shop.reviewCount}개'
                : shop.address,
          _ => null,
        };
      case 'spots':
        final spot = data.selectedSpot;
        if (spot == null) return null;
        final e = data.estimate;
        return switch (n.id) {
          '12:115' => spot.name,
          '12:116' =>
            '${spot.waterKo}  ·  ${spot.fee}'
                '${spot.distanceKm == null ? '' : '  ·  ${spot.distanceLabel}'}',
          '12:117' =>
            e != null
                ? (shop?.featured == true
                      ? '오늘 예상 비용 ${won(e.total)}  ·  장비는 빌리면 돼요'
                      : '오늘 예상 비용 약 ${won(e.total)}  ·  대여료는 참고값')
                : (spot.mainFish ?? '주요 어종 정보 없음'),
          _ => null,
        };
      default:
        break;
    }
    // 장비 목록·상세의 가격: 가게가 알려 준 것(낚싯대, 구명조끼)만 보여 주고 나머지는 문의.
    if (RegExp(r'^[\d,]+원$').hasMatch(n.text ?? '')) {
      final item = gear?.name ?? catalogItem(n.id);
      if (item != null) {
        return trip.priceLabel(gearNamed(item), short: route == 'catalog');
      }
    }
    return null;
  }

  /// 장비 목록 화면에서 가격 글자가 어느 장비 카드에 있는지.
  static const catalogCards = {
    'I35:1070': '바다용 세트',
    'I35:1083': '민물용 세트',
    'I35:1096': '낚싯대 단품',
    'I35:1109': '스피닝 릴',
    'I35:1122': '구명조끼',
    'I35:1135': '뜰채',
  };

  String? catalogItem(String id) {
    for (final e in catalogCards.entries) {
      if (id.startsWith(e.key)) return e.value;
    }
    return null;
  }

  /// 이 화면의 지도에 보여 줄 내용. 전체 화면 지도는 직전에 본 지도를 크게 보여 준다.
  MapSpec mapSpec() {
    final demo = LatLng(trip.place.lat, trip.place.lng);
    final MapSpec spec;
    switch (route) {
      case 'photo-map':
        final located = trip.records.where((r) => r.lat != null).toList();
        spec = MapSpec(
          located.isEmpty
              ? demo
              : (shownRecord?.lat != null
                    ? LatLng(shownRecord!.lat!, shownRecord!.lng!)
                    : LatLng(located.first.lat!, located.first.lng!)),
          [
            // 오래된 기록부터 그려서 가장 최근 기록의 핀이 맨 위에 보이게 한다.
            for (final r in located.take(8).toList().reversed)
              MapPin(
                LatLng(r.lat!, r.lng!),
                r.nameKo.split('(').first,
                id: r.id,
                kind: r.id == shownRecord?.id
                    ? PinKind.selected
                    : PinKind.other,
              ),
          ],
        );
      case 'spots':
        final shop = trip.data.selectedShop;
        final spots = trip.data.detail?.spots ?? const <SpotInfo>[];
        final located = spots.where((s) => s.lat != null).toList();
        if (shop == null || located.isEmpty) {
          spec = MapSpec(demo, [MapPin(demo, trip.place.spotShort)]);
        } else {
          final shopPoint = LatLng(shop.lat, shop.lng);
          final selected = trip.data.selectedSpotId;
          // 가게와 추천 낚시터가 모두 보이도록 가운데와 확대 단계를 정한다.
          final points = [
            shopPoint,
            for (final s in located) LatLng(s.lat!, s.lng!),
          ];
          final center = LatLng(
            points.map((p) => p.latitude).reduce((a, b) => a + b) /
                points.length,
            points.map((p) => p.longitude).reduce((a, b) => a + b) /
                points.length,
          );
          final far = points
              .map((p) => const Distance().as(LengthUnit.Kilometer, center, p))
              .reduce(math.max);
          spec = MapSpec(
            center,
            [
              // 우리가 조사한 낚시터 전체 (바다 파랑, 민물 초록). 추천 낚시터는 아래에서 다시 그린다.
              for (final s in trip.data.allSpots)
                if (s.lat != null &&
                    s.lng != null &&
                    !located.any((l) => l.id == s.id))
                  MapPin(
                    LatLng(s.lat!, s.lng!),
                    s.name,
                    id: s.id,
                    kind: s.id == selected
                        ? PinKind.selected
                        : (s.waterType == 'sea' ? PinKind.other : PinKind.fresh),
                  ),
              MapPin(shopPoint, shop.shortName, kind: PinKind.shop),
              for (final s in located)
                MapPin(
                  LatLng(s.lat!, s.lng!),
                  s.name,
                  id: s.id,
                  kind: s.id == selected ? PinKind.selected : PinKind.other,
                ),
            ],
            zoom: far < 0.6
                ? 15
                : far < 1.5
                ? 14
                : far < 3
                ? 13
                : far < 6
                ? 12
                : far < 12
                ? 11
                : 10,
          );
        }
      case 'rental-map':
        final shops = trip.data.shops;
        if (shops.isEmpty) {
          spec = MapSpec(demo, [MapPin(demo, trip.place.shortName)]);
        } else {
          final selected = trip.data.selectedShopId;
          const dist = Distance();
          spec = MapSpec(demo, [
            for (final s in shops)
              // 시연 장소에서 8km 안의 가게만 지도에 찍는다.
              if (s.id == selected ||
                  dist.as(LengthUnit.Kilometer, demo, LatLng(s.lat, s.lng)) <=
                      8)
                MapPin(
                  LatLng(s.lat, s.lng),
                  s.shortName,
                  id: s.id,
                  kind: s.id == selected ? PinKind.selected : PinKind.other,
                ),
          ], zoom: 13);
        }
      case 'map-fullscreen':
        if (trip.lastMapRoute == 'browse') {
          // 가게·낚시터 위치를 모두 찍는다 (눌러서 이름만 확인).
          // 처음 화면은 모든 점이 한눈에 들어오도록 점들의 가운데에서 넓게 본다.
          final all = [
            for (final s in trip.data.shops) LatLng(s.lat, s.lng),
            for (final s in trip.data.allSpots)
              if (s.lat != null && s.lng != null) LatLng(s.lat!, s.lng!),
          ];
          final center = all.isEmpty
              ? demo
              : LatLng(
                  all.map((p) => p.latitude).reduce(math.min) / 2 +
                      all.map((p) => p.latitude).reduce(math.max) / 2,
                  all.map((p) => p.longitude).reduce(math.min) / 2 +
                      all.map((p) => p.longitude).reduce(math.max) / 2,
                );
          return MapSpec(center, [
            // 바다 낚시터는 파란색, 민물 낚시터는 초록색, 대여점은 주황색
            for (final s in trip.data.allSpots)
              if (s.lat != null && s.lng != null)
                MapPin(
                  LatLng(s.lat!, s.lng!),
                  s.name,
                  id: s.id,
                  kind: s.id == browseSelected
                      ? PinKind.selected
                      : (s.waterType == 'sea' ? PinKind.other : PinKind.fresh),
                ),
            for (final s in trip.data.shops)
              MapPin(
                LatLng(s.lat, s.lng),
                s.shortName,
                id: s.id,
                kind: s.id == browseSelected ? PinKind.selected : PinKind.shop,
              ),
            if (trip.data.shops.isEmpty) MapPin(demo, trip.place.shortName),
          ], zoom: all.length > 1 ? 9 : 12);
        }
        final last = trip.lastMap;
        if (trip.lastMapRoute == 'spots' && last != null && last.pins.length > 2) {
          // 낚시터 지도 전체 화면: 조사한 낚시터가 모두 보이도록 넓게 본다.
          final lats = last.pins.map((p) => p.point.latitude);
          final lngs = last.pins.map((p) => p.point.longitude);
          return MapSpec(
            LatLng(
              (lats.reduce(math.min) + lats.reduce(math.max)) / 2,
              (lngs.reduce(math.min) + lngs.reduce(math.max)) / 2,
            ),
            last.pins,
            zoom: 9,
          );
        }
        return last ?? MapSpec(demo, [MapPin(demo, trip.place.shortName)]);
      default:
        spec = MapSpec(demo, [MapPin(demo, trip.place.shortName)]);
    }
    trip.lastMap = spec;
    trip.lastMapRoute = route;
    return spec;
  }

  static bool isMapArt(String? art) =>
      art == '31-해운대-미포-실제-지도-핀은-시연-예시.png' || art == '64-해운대-미포-전체-지도.png';

  /// Replaces the Figma sample booking with the visitor's party and cart.
  String booking(String text) {
    if (route == 'rental-map' || route == 'equipment' || route == 'home') {
      return text
          .replaceAll(RegExp(r'·   2명$'), '·   $party명')
          .replaceAll('3세트', '$stock세트');
    }
    if (!bookingRoutes.contains(route)) return text;
    final quantity = trip.mainQuantity;
    return text
        .replaceAllMapped(
          RegExp(r'바다용 세트( × \d)?'),
          (m) => m[1] == null ? trip.mainItem : trip.summary,
        )
        .replaceAllMapped(RegExp(r'(대여 가능 )?(\d)세트'), (m) {
          final count = switch (int.parse(m[2]!)) {
            2 => quantity,
            1 when m[1] != null => math.max(stock - quantity, 0),
            3 => stock,
            final sample => sample,
          };
          return '${m[1] ?? ''}$count$unit';
        });
  }

  /// Where a child sits in its parent; the chapter title moves up to the
  /// back button's line when the step progress above it is hidden.
  /// Centred button labels get the whole button, since some are now longer
  /// than the Figma sample text.
  Rect boxOf(DesignLayer parent, DesignLayer item) {
    if (parent.name == '챕터 안내' && item.text != null && stepsHidden) {
      return item.box.shift(const Offset(0, -12.5));
    }
    if (parent.name == '버튼 면' && item.text != null && item.align == 'CENTER') {
      return Rect.fromLTWH(
        12,
        item.box.top,
        parent.box.width - 24,
        item.box.height,
      );
    }
    // Replaced left-aligned text may run past its Figma box: let it use the
    // rest of the row rather than shrink.
    if (item.text != null && item.align == 'LEFT' && text(item) != item.text) {
      return Rect.fromLTWH(
        item.box.left,
        item.box.top,
        math.max(item.box.width, parent.box.width - item.box.left),
        item.box.height,
      );
    }
    return item.box;
  }

  Widget layer(DesignLayer n, {int? star, bool hideDefault = false}) {
    final isChoice =
        RegExp(r'^선택 [012]$').hasMatch(n.name) &&
        n.box.top > 0 &&
        n.children.any((child) => child.name == n.name);
    final choice = isChoice ? int.parse(n.name.split(' ').last) : null;
    final selected = choice != null && (trip.choices[route] ?? 0) == choice;
    // Setup guide: the old "완료 체크" buttons now open each step's guide.
    final setupButton =
        RegExp(r'^체크 [0-4]$').hasMatch(n.name) && n.id.startsWith('11:');
    final setupStep = setupButton ? int.parse(n.name.split(' ').last) : null;
    star = RegExp(r'^[1-5]점$').hasMatch(n.name) ? int.parse(n.name[0]) : star;
    hideDefault = hideDefault || (isChoice && (trip.choices[route] ?? 0) != 0);
    if (hideDefault && (n.name == '선택 테두리' || n.text == '✓')) {
      return const SizedBox.shrink();
    }
    // The mascot's white outline is a Figma vector exported without its path,
    // so it would draw as a white rectangle behind the otter.
    if (n.name == '캐릭터 윤곽') return const SizedBox.shrink();
    // 지도 위의 샘플 핀은 실제 지도의 핀으로 대신한다.
    if (n.name.startsWith('플로팅 선택 핀') || n.id == '54:872') {
      return const SizedBox.shrink();
    }
    // 홈의 '해운대 앞바다' 날씨 카드는 가짜 예시 관측값이고 날씨는 서비스 범위가 아니라 숨긴다.
    if (source == 'home' && n.id == '35:314') return const SizedBox.shrink();
    // 홈 수조: Figma 샘플 물고기는 항상 숨기고, 내가 잡아서 담은 물고기만 헤엄치게 한다.
    if (source == 'home' && n.id == 'I17:201;17:178') {
      return const SizedBox.shrink();
    }
    // 세로 화면 어항: 수조 바탕 그림은 화면 전체에 따로 깔기 때문에 여기서는 그리지 않는다.
    if (tankPortrait && n.id == '17:77') return const SizedBox.shrink();
    if (n.name == '크게 보기' && route == 'aquarium') {
      return const SizedBox.shrink();
    }
    if (n.name == '진행바와 수치' && progress.containsKey(route)) {
      final p = progressFor(route);
      return p == null
          ? const SizedBox.shrink()
          : StepProgress(step: p.$1, total: p.$2);
    }
    if (n.widget == 'party-count') return partyCount();
    final art = n.selectedArt != null && (star ?? 6) <= trip.rating
        ? n.selectedArt
        : n.art;
    final fontWeight = switch (n.weight) {
      'Bold' => FontWeight.w700,
      'Medium' => FontWeight.w500,
      'SemiBold' || 'Semi Bold' => FontWeight.w600,
      _ => FontWeight.w400,
    };
    Widget child;
    if (icons[n.icon] case final icon?) {
      child = Icon(icon, size: n.box.shortestSide, color: n.fill ?? ink);
    } else if (setupStep != null) {
      child = DecoratedBox(
        decoration: BoxDecoration(
          color: Palette.primary50,
          borderRadius: BorderRadius.circular(n.radius),
        ),
        child: Center(
          child: label(
            '단계별로 따라 하기  ›',
            15,
            weight: FontWeight.w700,
            color: Palette.primary700,
            line: 23,
          ),
        ),
      );
    } else if (n.id == '12:168' && trip.photo != null) {
      // Estimate screen: the background-removed fish (or the photo if the
      // cutout failed) replaces the sample drawing.
      final cutout = trip.fish?.cutout;
      child = ClipRRect(
        borderRadius: BorderRadius.circular(12),
        child: cutout != null
            ? Image.memory(cutout, fit: BoxFit.contain)
            : Image.memory(trip.photo!, fit: BoxFit.cover),
      );
    } else if (n.id == '12:248') {
      child = TextFormField(
        initialValue: trip.review,
        onChanged: (value) => trip.review = value,
        style: TextStyle(fontSize: n.size, color: ink),
        decoration: InputDecoration(
          isCollapsed: true,
          hintText: n.text,
          border: InputBorder.none,
        ),
      );
    } else if (n.text != null) {
      // Text with its own line breaks keeps them and shrinks to fit instead
      // of wrapping again into a line the box has no room for.
      final wraps =
          n.box.height > (n.line ?? n.size * 1.45) * 1.6 &&
          n.id != '17:42' &&
          !n.text!.contains('\n');
      child = Text(
        keepAll(text(n)),
        textScaler: TextScaler.noScaling,
        softWrap: wraps,
        overflow: TextOverflow.visible,
        textAlign: switch (n.align) {
          'CENTER' => TextAlign.center,
          'RIGHT' => TextAlign.right,
          _ => TextAlign.left,
        },
        style: TextStyle(
          fontSize: n.size,
          height: (n.line ?? n.size * 1.45) / n.size,
          fontFamily: 'Noto Sans KR',
          fontWeight: fontWeight,
          fontVariations: [FontVariation('wght', fontWeight.value.toDouble())],
          color: n.fill ?? ink,
        ),
      );
      if (!wraps) {
        child = FittedBox(
          fit: BoxFit.scaleDown,
          alignment: switch (n.align) {
            'CENTER' => Alignment.topCenter,
            'RIGHT' => Alignment.topRight,
            _ => Alignment.topLeft,
          },
          child: child,
        );
      }
    } else {
      child = Stack(
        clipBehavior: Clip.none,
        children: [
          if (art != null)
            Positioned.fill(
              child: isMapArt(art)
                  // 해운대 지도 그림 대신 실제 OpenStreetMap 지도
                  ? OsmMap(
                      spec: mapSpec(),
                      interactive: route == 'map-fullscreen',
                      onPinTap: onPinTap,
                    )
                  : Image.asset(
                      'assets/art/$art',
                      fit: BoxFit.fill,
                      excludeFromSemantics: true,
                    ),
            ),
          for (final item in n.children)
            Positioned.fromRect(
              rect: boxOf(n, item),
              child: layer(item, star: star, hideDefault: hideDefault),
            ),
          if (source == 'home' && n.id == '17:201' && !tankPortrait)
            ...aquariumFish(),
          // 지도 전체 화면 버튼 (사진 지도와 같은 모양)
          if ((route == 'rental-map' || route == 'spots') && isMapArt(art))
            Positioned(
              left: 273,
              top: 74,
              width: 74,
              height: 23,
              child: Semantics(
                button: true,
                label: '지도 전체 화면',
                child: InkWell(
                  onTap: () => move('map-fullscreen'),
                  borderRadius: BorderRadius.circular(12),
                  child: Container(
                    alignment: Alignment.center,
                    decoration: BoxDecoration(
                      color: Colors.white,
                      borderRadius: BorderRadius.circular(12),
                      boxShadow: const [
                        BoxShadow(color: Color(0x33000000), blurRadius: 4),
                      ],
                    ),
                    child: const Text(
                      '전체 화면',
                      style: TextStyle(
                        fontFamily: 'Noto Sans KR',
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                        color: Color(0xff1f6fd0),
                      ),
                    ),
                  ),
                ),
              ),
            ),
          // 사진 지도: 가장 최근에 담은 물고기 사진을 카드 오른쪽에 보여 준다.
          if (route == 'photo-map' &&
              n.id == '12:216' &&
              shownRecord?.cutoutPng != null)
            Positioned(
              right: 14,
              top: 10,
              width: 108,
              height: 72,
              // 누르면 다음 기록으로 넘어간다 (위치가 저장되지 않은 기록도 볼 수 있게).
              child: GestureDetector(
                onTap: () => setState(() {
                  final records = trip.records;
                  final i = records.indexWhere((r) => r.id == shownRecord?.id);
                  photoSelectedId = records[(i + 1) % records.length].id;
                }),
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    color: Colors.white,
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(color: const Color(0xffdbe6f3)),
                  ),
                  child: Padding(
                    padding: const EdgeInsets.all(6),
                    child: Image.memory(
                      shownRecord!.cutoutPng!,
                      fit: BoxFit.contain,
                    ),
                  ),
                ),
              ),
            ),
          if (selected && choice != 0 && selectionFrame != null)
            for (final card in n.children.where((c) => c.name == n.name))
              Positioned.fromRect(
                rect: card.box,
                child: IgnorePointer(child: layer(selectionFrame!)),
              ),
        ],
      );
      if (n.fill != null || n.border != null || n.gradient != null) {
        child = DecoratedBox(
          decoration: BoxDecoration(
            // 화면 바탕·머리글·아래 바의 흰색은 앱 배경색(F5F5F5)으로 맞춘다.
            color:
                n.fill == Colors.white &&
                    (n.name.startsWith('챕터 헤더') ||
                        n.name.startsWith('고정 푸터') ||
                        (n.box.width >= 380 && n.box.height >= 700))
                ? Palette.page
                : n.fill,
            gradient: n.gradient == null
                ? null
                : LinearGradient(
                    begin: Alignment.topCenter,
                    end: Alignment.bottomCenter,
                    colors: n.gradient!,
                  ),
            borderRadius: BorderRadius.circular(n.radius),
          ),
          child: child,
        );
        if (n.border != null) {
          child = DecoratedBox(
            position: DecorationPosition.foreground,
            decoration: BoxDecoration(
              border: Border.all(
                color: n.border!,
                width: n.name == '선택 테두리' ? 2 : 1,
              ),
              borderRadius: BorderRadius.circular(n.radius),
            ),
            child: child,
          );
        }
      }
      if (n.clip) {
        child = ClipRRect(
          borderRadius: BorderRadius.circular(n.radius),
          child: child,
        );
      }
    }
    VoidCallback? action;
    if (n.target != null && !(route == 'aquarium' && n.target == 'aquarium')) {
      action = () => move(n.target!);
    }
    if (choice != null) {
      action = () => setState(() => trip.choices[route] = choice);
    }
    if (setupStep != null) action = () => move('setup-step-$setupStep');
    if ((route == 'rental-map' || route == 'spots') &&
        n.name == '지도를 들여다보는 수달') {
      action = () => move('map-fullscreen');
    }
    if (n.id == '17:42') action = menu;
    if (route == 'review' && RegExp(r'^[1-5]점$').hasMatch(n.name)) {
      final rating = star!;
      action = () => setState(() => trip.rating = rating);
    }
    if (action == null) return child;
    return Semantics(
      button: true,
      label: n.name,
      child: InkWell(onTap: action, child: child),
    );
  }

  /// "함께 가요": how many people, including the visitor.
  Widget partyCount() {
    if ((trip.choices['party'] ?? 0) != 1) return const SizedBox.shrink();
    return SoftCard(
      padding: const EdgeInsets.fromLTRB(18, 14, 14, 14),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                label(
                  '함께 가는 인원',
                  17,
                  weight: FontWeight.w700,
                  color: Palette.title,
                  line: 26,
                ),
                label('나를 포함해 골라 주세요.', 13, color: Palette.sub, line: 20),
              ],
            ),
          ),
          CountStepper(
            value: trip.groupSize,
            unit: '명',
            min: FishingTrip.minGroup,
            max: FishingTrip.maxGroup,
            onChanged: (value) => setState(() => trip.groupSize = value),
          ),
        ],
      ),
    );
  }
}

/// 어항 속 물고기 한 마리. 마리마다 속도·방향·움직임 범위가 다르게 (기록 id로 정한 무작위 값)
/// 수조 안을 이리저리 돌아다니고, 가는 쪽을 바라본다.
/// 물방울 모양 작은 동그라미 (정보 방울 아래에 달린다).
class _Bubble extends StatelessWidget {
  const _Bubble(this.size);
  final double size;

  @override
  Widget build(BuildContext context) => Container(
    width: size,
    height: size,
    decoration: BoxDecoration(
      shape: BoxShape.circle,
      color: const Color(0x66ffffff),
      border: Border.all(color: const Color(0xccffffff), width: size * .12),
    ),
  );
}

/// 둘러보는 지도의 색 안내: 주황 = 대여점, 파랑 = 낚시터. 흰 상자 없이 지도 위에 바로 세로로 놓는다.
class _MapLegend extends StatelessWidget {
  const _MapLegend();

  @override
  Widget build(BuildContext context) => const Column(
    mainAxisSize: MainAxisSize.min,
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      _LegendRow(Color(0xffe8833a), '대여점'),
      SizedBox(height: 8),
      _LegendRow(Color(0xff1f6fd0), '바다 낚시터'),
      SizedBox(height: 8),
      _LegendRow(Color(0xff2e9e5b), '민물 낚시터'),
    ],
  );
}

class _LegendRow extends StatelessWidget {
  const _LegendRow(this.color, this.label);
  final Color color;
  final String label;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Container(
        width: 14,
        height: 14,
        decoration: BoxDecoration(color: color, shape: BoxShape.circle),
      ),
      const SizedBox(width: 8),
      Text(
        label,
        style: const TextStyle(
          fontFamily: 'Noto Sans KR',
          fontSize: 16,
          fontWeight: FontWeight.w800,
          color: Color(0xff172a40),
          decoration: TextDecoration.none,
          // 지도 위에서도 잘 읽히도록 글자 둘레에 흰 테두리 효과
          shadows: [
            Shadow(color: Colors.white, blurRadius: 3),
            Shadow(color: Colors.white, blurRadius: 3),
            Shadow(color: Colors.white, blurRadius: 6),
          ],
        ),
      ),
    ],
  );
}

class _SwimmingFish extends StatefulWidget {
  const _SwimmingFish({
    required this.child,
    required this.seed,
    required this.xRange,
    required this.yRange,
    required this.info,
    this.infoFontSize = 13,
  });
  final Widget child;
  final int seed;

  /// 물고기를 누르면 약 5초간 물고기 위에 보여 줄 글 (언제·어디서 잡았는지).
  final String info;
  final double infoFontSize;

  /// 제자리에서 움직일 수 있는 가로·세로 범위 (왼쪽·위가 음수).
  final (double, double) xRange, yRange;

  @override
  State<_SwimmingFish> createState() => _SwimmingFishState();
}

class _SwimmingFishState extends State<_SwimmingFish>
    with SingleTickerProviderStateMixin {
  static const seconds = 600;
  late final controller = AnimationController(
    vsync: this,
    duration: const Duration(seconds: seconds),
  );
  late final rng = math.Random(widget.seed);
  // 마리마다 다른 빠르기(주기)와 시작 위치
  late final fx1 = 0.05 + rng.nextDouble() * 0.09;
  late final fx2 = 0.11 + rng.nextDouble() * 0.12;
  late final fy1 = 0.04 + rng.nextDouble() * 0.07;
  late final fy2 = 0.09 + rng.nextDouble() * 0.10;
  late final px1 = rng.nextDouble() * 2 * math.pi;
  late final px2 = rng.nextDouble() * 2 * math.pi;
  late final py1 = rng.nextDouble() * 2 * math.pi;
  late final py2 = rng.nextDouble() * 2 * math.pi;

  Timer? infoTimer;
  bool showInfo = false;

  void toggleInfo() {
    infoTimer?.cancel();
    setState(() => showInfo = !showInfo);
    if (showInfo) {
      infoTimer = Timer(const Duration(seconds: 5), () {
        if (mounted) setState(() => showInfo = false);
      });
    }
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (MediaQuery.disableAnimationsOf(context)) {
      controller.stop();
      controller.value = 0;
    } else if (!controller.isAnimating) {
      controller.repeat();
    }
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: controller,
    child: widget.child,
    builder: (_, child) {
      final t = controller.value * seconds;
      const tau = 2 * math.pi;
      double wave(double f1, double p1, double f2, double p2) =>
          .65 * math.sin(tau * f1 * t + p1) + .35 * math.sin(tau * f2 * t + p2);
      final u = wave(fx1, px1, fx2, px2); // -1..1
      final v = wave(fy1, py1, fy2, py2);
      final vx =
          .65 * fx1 * math.cos(tau * fx1 * t + px1) +
          .35 * fx2 * math.cos(tau * fx2 * t + px2);
      final (x0, x1) = widget.xRange;
      final (y0, y1) = widget.yRange;
      return Transform.translate(
        offset: Offset(
          x0 + (x1 - x0) * (u + 1) / 2,
          y0 + (y1 - y0) * (v + 1) / 2,
        ),
        // 글은 물고기와 같은 움직임 안에 두어 함께 따라다닌다 (뒤집히지는 않는다).
        child: Stack(
          clipBehavior: Clip.none,
          children: [
            Positioned.fill(
              child: GestureDetector(
                behavior: HitTestBehavior.opaque,
                onTap: toggleInfo,
                // 그림은 왼쪽을 보고 있다고 보고, 오른쪽으로 갈 때 뒤집는다.
                child: Transform.flip(flipX: vx > 0, child: child),
              ),
            ),
            if (showInfo)
              Positioned(
                left: -70,
                right: -70,
                top: 0,
                child: IgnorePointer(
                  child: FractionalTranslation(
                    translation: const Offset(0, -1.0),
                    // 물방울 느낌: 투명한 물색 방울 + 아래로 작은 방울 두 개
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        DecoratedBox(
                          decoration: BoxDecoration(
                            gradient: const LinearGradient(
                              begin: Alignment.topLeft,
                              end: Alignment.bottomRight,
                              colors: [Color(0xd9ffffff), Color(0x99bfeaf5)],
                            ),
                            borderRadius: BorderRadius.circular(
                              widget.infoFontSize * 1.8,
                            ),
                            border: Border.all(
                              color: const Color(0xccffffff),
                              width: widget.infoFontSize * .14,
                            ),
                            boxShadow: [
                              BoxShadow(
                                color: const Color(0x552f8fb5),
                                blurRadius: widget.infoFontSize * .8,
                              ),
                            ],
                          ),
                          child: Padding(
                            padding: EdgeInsets.symmetric(
                              horizontal: widget.infoFontSize * 1.1,
                              vertical: widget.infoFontSize * .7,
                            ),
                            child: Text(
                              widget.info,
                              textAlign: TextAlign.center,
                              style: TextStyle(
                                fontFamily: 'Noto Sans KR',
                                fontSize: widget.infoFontSize,
                                height: 1.35,
                                fontWeight: FontWeight.w600,
                                color: const Color(0xff12395a),
                                decoration: TextDecoration.none,
                              ),
                            ),
                          ),
                        ),
                        SizedBox(height: widget.infoFontSize * .25),
                        _Bubble(widget.infoFontSize * .75),
                        SizedBox(height: widget.infoFontSize * .15),
                        _Bubble(widget.infoFontSize * .45),
                      ],
                    ),
                  ),
                ),
              ),
          ],
        ),
      );
    },
  );

  @override
  void dispose() {
    infoTimer?.cancel();
    controller.dispose();
    super.dispose();
  }
}
