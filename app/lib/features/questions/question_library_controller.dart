import 'package:flutter/foundation.dart';

import '../../api/api_failure.dart';
import '../../data/question_repository.dart';

class QuestionLibraryController extends ChangeNotifier {
  QuestionLibraryController(this.repository);
  final QuestionDiscoveryRepository repository;
  List<Map<String, dynamic>> courses = [], sets = [];
  List<BankQuestion> questions = [];
  String? courseId, unitId, collectionKey, error;
  Map<String, dynamic>? coverage;
  String difficulty = 'ALL';
  bool busy = false, hasMore = false, _disposed = false;
  int _generation = 0;
  List<Map<String, dynamic>> get units => [
    for (final c in courses)
      if (c['courseId'] == courseId)
        for (final u in c['units'] as List) Map<String, dynamic>.from(u as Map),
  ];
  Future<void> initialize() async {
    busy = true;
    notifyListeners();
    try {
      final data = await repository.catalog();
      if (_disposed) return;
      courses = [
        for (final c in data['courses'] as List)
          Map<String, dynamic>.from(c as Map),
      ];
      coverage = data['coverage'] as Map<String, dynamic>?;
      if (courses.isNotEmpty) {
        courseId = courses.first['courseId'] as String;
        unitId = units.firstOrNull?['unitId'] as String?;
      }
    } catch (e) {
      if (!_disposed) {
        error = e is ApiFailure ? e.message : '단원 목록을 불러오지 못했어요.';
        busy = false;
        notifyListeners();
      }
      return;
    }
    if (_disposed) return;
    busy = false;
    await load();
  }

  Future<void> select({
    String? course,
    String? unit,
    String? level,
    String? collection,
    bool clearCollection = false,
  }) async {
    if (course != null && course != courseId) {
      courseId = course;
      unitId = units.firstOrNull?['unitId'] as String?;
    }
    if (unit != null) unitId = unit;
    if (level != null) difficulty = level;
    collectionKey = clearCollection ? null : collection;
    await load();
  }

  Future<void> load({bool more = false}) async {
    if (_disposed || (more && busy)) return;
    final generation = ++_generation;
    busy = true;
    error = null;
    if (!more) questions = [];
    notifyListeners();
    try {
      final page = await repository.explore(
        courseId: courseId,
        unitId: unitId,
        difficulty: difficulty,
        collectionKey: collectionKey,
        offset: more ? questions.length : 0,
      );
      final groups = more
          ? null
          : await repository.collections(courseId: courseId, unitId: unitId);
      if (_disposed || generation != _generation) return;
      questions = [if (more) ...questions, ...page.items];
      hasMore = page.hasMore;
      if (groups != null) {
        sets = [
          for (final x in groups['items'] as List)
            Map<String, dynamic>.from(x as Map),
        ];
      }
    } catch (e) {
      if (!_disposed && generation == _generation) {
        error = e is ApiFailure ? e.message : '문제를 불러오지 못했어요. 다시 확인해주세요.';
      }
    } finally {
      if (!_disposed && generation == _generation) {
        busy = false;
        notifyListeners();
      }
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _generation++;
    super.dispose();
  }
}
