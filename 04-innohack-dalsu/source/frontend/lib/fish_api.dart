import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

/// 백엔드 주소. 빌드할 때 `--dart-define=API_BASE=https://...`로 바꿀 수 있다.
/// 지정하지 않으면 웹에서는 지금 열린 페이지와 같은 주소(백엔드가 웹 화면을 함께
/// 제공할 때)를, 안드로이드 에뮬레이터에서는 PC의 8000번 포트를 쓴다.
const _apiBaseDefine = String.fromEnvironment('API_BASE');

String get apiBase {
  if (_apiBaseDefine.isNotEmpty) return _apiBaseDefine;
  if (kIsWeb) return Uri.base.origin;
  return 'http://10.0.2.2:8000';
}

/// `POST /fish/identify` 응답 (백엔드 backend/README.md 참고).
class FishResult {
  FishResult(Map<String, dynamic> j)
    : identified = j['status'] == 'identified',
      classId = j['class_id'],
      nameKo = j['name_ko'],
      confidence = (j['confidence'] as num?)?.toDouble() ?? 0,
      danger = j['danger'],
      features = j['features'],
      cautions = [for (final c in j['cautions'] ?? const []) c as String],
      warning = j['warning'],
      candidates = [
        for (final c in j['candidates'] ?? const [])
          FishCandidate(
            ((c['name_ko'] ?? c['class_id']) as String).split('(').first,
            c['danger'] as String?,
          ),
      ],
      cutout = j['cutout_png_base64'] == null
          ? null
          : base64Decode(j['cutout_png_base64']);

  final bool identified;
  final String? classId, nameKo, danger, features, warning;
  final double confidence;
  final List<String> cautions;
  final List<FishCandidate> candidates;

  /// 배경을 지운 물고기 사진(투명 PNG). 배경 제거에 실패하면 null.
  final Uint8List? cutout;

  /// 후보 중 가시·독이 있는 어종 (있으면 사용자에게 꼭 알려 준다).
  FishCandidate? get riskyCandidate {
    for (final c in candidates) {
      if (c.danger == 'poison' || c.danger == 'spine') return c;
    }
    return null;
  }

  /// "비슷한 후보 · 독가시치, 복어류"에 쓰는 후보 이름 (최대 2개).
  String get candidateText => candidates.take(2).map((c) => c.name).join(', ');

  /// 주의 카드의 제목.
  String get noticeTitle {
    if (!identified) {
      final r = riskyCandidate;
      return r == null ? '조심해 주세요' : '${r.name}일 수도 있어요';
    }
    return (danger == null || danger == 'none') && warning == null
        ? '이렇게 다뤄 주세요'
        : '주의하세요';
  }

  String get title => identified ? (nameKo ?? classId ?? '어종 확인됨') : '확인되지 않음';

  String get dangerLabel => switch (danger) {
    'poison' => '먹으면 위험해요',
    'spine' => '가시 조심',
    _ => '특별한 위험은 없어요',
  };

  /// 결과 카드에 보여 줄 가장 중요한 안내 (카드에 들어가도록 짧게).
  String get notice {
    if (!identified) {
      final r = riskyCandidate;
      final extra = r == null
          ? ''
          : (r.danger == 'poison' ? ' 독이 있을 수 있어요.' : ' 가시에 찔릴 수 있어요.');
      return '함부로 만지거나 먹지 마세요.$extra';
    }
    // 어종은 알았지만 위험한 어종과 헷갈릴 수 있으면 서버 경고를 먼저 보여 준다.
    final text = (danger == null || danger == 'none') && warning != null
        ? warning!
        : (cautions.isNotEmpty ? cautions.first : (features ?? ''));
    return text.trim().isEmpty
        ? '물고기를 다룰 때 지느러미 가시를 조심하세요.'
        : _brief(text.trim());
  }
}

/// 문장 단위로 끊어 [max]자 안쪽으로 줄인다 (첫 문장은 길어도 그대로 둔다).
String _brief(String text, {int max = 52}) {
  var out = '';
  for (final part in text.split(RegExp(r'(?<=[.!?])\s+'))) {
    if (out.isEmpty) {
      out = part;
    } else if ('$out $part'.length <= max) {
      out = '$out $part';
    } else {
      break;
    }
  }
  return out;
}

class FishCandidate {
  const FishCandidate(this.name, this.danger);
  final String name;
  final String? danger;
}

class FishApiException implements Exception {
  FishApiException(this.message);
  final String message;
  @override
  String toString() => message;
}

/// 사진을 백엔드로 보내 어종을 판별한다.
Future<FishResult> identifyFish(Uint8List photo) async {
  final request = http.MultipartRequest('POST', Uri.parse('$apiBase/fish/identify'))
    ..files.add(http.MultipartFile.fromBytes('file', photo, filename: 'photo.jpg'));
  final http.Response response;
  try {
    response = await http.Response.fromStream(
      await request.send().timeout(const Duration(seconds: 60)),
    );
  } catch (_) {
    throw FishApiException('서버에 연결할 수 없어요. 인터넷 연결을 확인해 주세요.');
  }
  final body = utf8.decode(response.bodyBytes);
  if (response.statusCode != 200) {
    String message = '사진을 판별하지 못했어요. (${response.statusCode})';
    try {
      final detail = jsonDecode(body)['detail'];
      if (detail is String) message = detail;
    } catch (_) {}
    throw FishApiException(message);
  }
  return FishResult(jsonDecode(body) as Map<String, dynamic>);
}
