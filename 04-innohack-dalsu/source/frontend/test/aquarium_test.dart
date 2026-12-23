import 'package:first_fishing/aquarium.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  test('어항에서 물고기를 지우면 저장된 기록에서도 사라진다', () async {
    SharedPreferences.setMockInitialValues({});
    final store = AquariumStore();
    AquariumRecord record(String id) =>
        AquariumRecord(id: id, nameKo: '가자미류', caughtAt: DateTime(2026, 11, 28));
    await store.add(record('a'));
    await store.add(record('b'));
    await store.remove('a');
    expect(store.records.map((r) => r.id), ['b']);

    final reloaded = AquariumStore();
    await reloaded.load();
    expect(reloaded.records.map((r) => r.id), ['b']);
  });
}
