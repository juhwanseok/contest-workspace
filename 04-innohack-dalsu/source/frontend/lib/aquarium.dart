import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart';
import 'package:geolocator/geolocator.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import 'fish_api.dart';

/// "나의 어항"에 담기는 기록 한 건. 형식은 data/README.md의 '나의 어항 기록'과 같다.
/// 폰(브라우저) 안에만 저장하고 서버에는 보내지 않는다.
class AquariumRecord {
  AquariumRecord({
    required this.id,
    required this.nameKo,
    required this.caughtAt,
    this.classId,
    this.danger,
    this.cutoutPng,
    this.lat,
    this.lng,
    this.spotId,
    this.spotName,
    this.memo = '',
  });

  final String id, nameKo;
  final String? classId, danger, spotId, spotName;
  final DateTime caughtAt;

  /// 배경을 지운 물고기 (작게 줄인 투명 PNG). 배경 제거에 실패하면 null.
  final Uint8List? cutoutPng;
  final double? lat, lng;
  final String memo;

  factory AquariumRecord.fromJson(Map<String, dynamic> j) => AquariumRecord(
    id: j['id'],
    nameKo: j['name_ko'],
    classId: j['class_id'],
    danger: j['danger'],
    caughtAt: DateTime.parse(j['caught_at']),
    cutoutPng: j['cutout_png_base64'] == null
        ? null
        : base64Decode(j['cutout_png_base64']),
    lat: (j['lat'] as num?)?.toDouble(),
    lng: (j['lng'] as num?)?.toDouble(),
    spotId: j['spot_id'],
    spotName: j['spot_name'],
    memo: j['memo'] ?? '',
  );

  Map<String, dynamic> toJson() => {
    'id': id,
    'class_id': classId,
    'name_ko': nameKo,
    'danger': danger,
    'cutout_png_base64': cutoutPng == null ? null : base64Encode(cutoutPng!),
    'caught_at': caughtAt.toIso8601String(),
    'lat': lat,
    'lng': lng,
    'spot_id': spotId,
    'spot_name': spotName,
    'memo': memo,
  };

  /// "11월 28일 15:20"
  String get when =>
      '${caughtAt.month}월 ${caughtAt.day}일 '
      '${caughtAt.hour.toString().padLeft(2, '0')}:'
      '${caughtAt.minute.toString().padLeft(2, '0')}';

  /// 어종을 모르는 기록은 '위험 없음'이라고 하면 안 된다 (독 있는 어종과 닮았을 수 있다).
  String get dangerLabel => classId == null
      ? '위험 여부를 알 수 없어요'
      : switch (danger) {
          'poison' => '먹으면 위험해요',
          'spine' => '가시 조심',
          _ => '특별한 위험은 없어요',
        };
}

/// 폰 안에 저장된 어항 기록 (최신순). 앱을 껐다 켜도 유지된다.
class AquariumStore {
  static const _key = 'aquarium_v1';
  static const maxRecords = 30;
  final records = <AquariumRecord>[];

  Future<void> load() async {
    try {
      final raw = (await SharedPreferences.getInstance()).getString(_key);
      if (raw == null) return;
      records
        ..clear()
        ..addAll([
          for (final j in jsonDecode(raw) as List)
            AquariumRecord.fromJson(j as Map<String, dynamic>),
        ]);
    } catch (_) {
      // 저장된 값이 깨졌으면 비어 있는 어항으로 시작한다.
    }
  }

  Future<void> add(AquariumRecord r) async {
    records.insert(0, r);
    if (records.length > maxRecords) records.removeRange(maxRecords, records.length);
    await _persist();
  }

  /// 어항에서 물고기 한 마리를 지운다.
  Future<void> remove(String id) async {
    records.removeWhere((r) => r.id == id);
    await _persist();
  }

  Future<void> _persist() async {
    try {
      await (await SharedPreferences.getInstance()).setString(
        _key,
        jsonEncode([for (final x in records) x.toJson()]),
      );
    } catch (_) {
      // 저장 공간이 부족하면 이번 기록은 이 실행 동안만 보인다.
    }
  }
}

/// 어항에 오래 두기 위해 누끼를 작게 줄인다 (긴 변 320px, 투명 배경 유지).
Future<Uint8List> shrinkPng(Uint8List png, {int maxSide = 320}) async {
  try {
    final probe = await ui.instantiateImageCodec(png);
    final frame = await probe.getNextFrame();
    final w = frame.image.width, h = frame.image.height;
    frame.image.dispose();
    if (math.max(w, h) <= maxSide) return png;
    final small = await ui.instantiateImageCodec(
      png,
      targetWidth: w >= h ? maxSide : null,
      targetHeight: h > w ? maxSide : null,
    );
    final image = (await small.getNextFrame()).image;
    final data = await image.toByteData(format: ui.ImageByteFormat.png);
    image.dispose();
    return data?.buffer.asUint8List() ?? png;
  } catch (_) {
    return png;
  }
}

/// 폰의 현재 위치. 권한이 없거나 시간이 오래 걸리면 null (기록은 위치 없이도 저장된다).
Future<({double lat, double lng})?> currentPosition() async {
  try {
    var permission = await Geolocator.checkPermission();
    if (permission == LocationPermission.denied) {
      permission = await Geolocator.requestPermission();
    }
    if (permission == LocationPermission.denied ||
        permission == LocationPermission.deniedForever) {
      return null;
    }
    final p = await Geolocator.getCurrentPosition(
      locationSettings: const LocationSettings(accuracy: LocationAccuracy.medium),
    ).timeout(const Duration(seconds: 8));
    return (lat: p.latitude, lng: p.longitude);
  } catch (_) {
    return null;
  }
}

/// 좌표에서 가장 가까운 낚시터 (3km 안일 때만). 서버의 `GET /spots`를 쓴다.
Future<({String id, String name})?> nearestSpot(double lat, double lng) async {
  try {
    final response = await http
        .get(Uri.parse('$apiBase/spots'))
        .timeout(const Duration(seconds: 6));
    if (response.statusCode != 200) return null;
    final spots = jsonDecode(utf8.decode(response.bodyBytes))['spots'] as List;
    ({String id, String name})? best;
    var bestKm = 3.0;
    for (final s in spots) {
      if (s['lat'] == null || s['lng'] == null) continue;
      final km = _km(lat, lng, (s['lat'] as num).toDouble(), (s['lng'] as num).toDouble());
      if (km < bestKm) {
        bestKm = km;
        best = (id: s['id'] as String, name: s['name'] as String);
      }
    }
    return best;
  } catch (_) {
    return null;
  }
}

double _km(double lat1, double lng1, double lat2, double lng2) {
  double rad(double d) => d * math.pi / 180;
  final a =
      math.pow(math.sin(rad(lat2 - lat1) / 2), 2) +
      math.cos(rad(lat1)) *
          math.cos(rad(lat2)) *
          math.pow(math.sin(rad(lng2 - lng1) / 2), 2);
  return 12742 * math.asin(math.sqrt(a));
}
