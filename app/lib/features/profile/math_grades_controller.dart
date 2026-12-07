import 'package:flutter/foundation.dart';

import '../../api/api_failure.dart';
import '../../data/math_grades_repository.dart';
import '../../models/math_grades.dart';

class MathGradeDraft {
  MathGradeDraft(MathGrade? initial, MathExamType type)
    : enabled = initial != null,
      scale = initial?.scale ?? (type == MathExamType.mock ? 9 : null),
      grade = initial?.grade,
      date = initial?.examDate ?? '';
  bool enabled;
  int? scale, grade;
  String date;
}

class MathGradesController extends ChangeNotifier {
  MathGradesController(this.repository);
  final MathGradesRepository repository;
  MathGrades? original;
  Map<MathExamType, MathGradeDraft> drafts = {};
  bool busy = false,
      pending = false,
      unavailable = false,
      showErrors = false,
      _disposed = false;
  String? error;
  MathGradesPatch? _frozen;
  int revision = 0;
  bool get ready => original != null && !unavailable;
  bool get editable => ready && !busy && !pending;
  Map<String, String> errors(MathExamType type) {
    final d = drafts[type];
    if (d == null || !d.enabled) return {};
    return {
      if (d.scale == null) 'scale': '5등급제 또는 9등급제를 선택해주세요.',
      if (d.grade == null || d.grade! < 1 || d.grade! > (d.scale ?? 0))
        'grade': '등급을 선택해주세요.',
      if (d.date.trim().isNotEmpty && !validMathExamDate(d.date.trim()))
        'date': '실제 날짜를 YYYY-MM-DD로 입력해주세요.',
    };
  }

  MathGrade? value(MathExamType type) {
    final d = drafts[type]!;
    return !d.enabled
        ? null
        : MathGrade(
            grade: d.grade!,
            scale: d.scale!,
            examDate: d.date.trim().isEmpty ? null : d.date.trim(),
          );
  }

  bool get dirty =>
      pending ||
      (ready &&
          MathExamType.editable.any((t) {
            final d = drafts[t]!, o = original![t];
            if (!d.enabled) return o != null;
            return o == null ||
                o.grade != d.grade ||
                o.scale != d.scale ||
                (o.examDate ?? '') != d.date.trim();
          }));
  bool get deletingSavedSchool =>
      ready &&
      original!.school != null &&
      !drafts[MathExamType.school]!.enabled;
  List<MathExamType> get deletions => ready
      ? MathExamType.editable
            .where((t) => original![t] != null && !drafts[t]!.enabled)
            .toList()
      : [];
  MathGradesPatch patch() => MathGradesPatch({
    for (final t in MathExamType.editable)
      if (value(t) != original![t]) t: value(t),
  });
  void _accept(MathGrades grades) {
    original = grades;
    drafts = {
      for (final t in MathExamType.editable) t: MathGradeDraft(grades[t], t),
    };
    pending = false;
    _frozen = null;
    unavailable = false;
    revision++;
    showErrors = false;
  }

  Future<void> load() async {
    if (busy || _disposed || dirty) return;
    busy = true;
    error = null;
    notifyListeners();
    try {
      final next = await repository.load();
      if (!_disposed) _accept(next);
    } catch (e) {
      if (!_disposed) {
        error = mathGradesError(e);
        unavailable =
            e is ApiFailure &&
            (e.kind == ApiFailureKind.integrationWaiting ||
                [404, 405].contains(e.statusCode));
      }
    } finally {
      if (!_disposed) {
        busy = false;
        notifyListeners();
      }
    }
  }

  void change(MathExamType type, void Function(MathGradeDraft) action) {
    if (!editable) return;
    action(drafts[type]!);
    error = null;
    notifyListeners();
  }

  void enable(MathExamType type, bool enabled) =>
      change(type, (d) => d.enabled = enabled);
  void scale(MathExamType type, int scale) => change(type, (d) {
    if (type != MathExamType.school || ![5, 9].contains(scale)) return;
    d.scale = scale;
    if ((d.grade ?? 0) > scale) d.grade = null;
  });
  void grade(MathExamType type, int grade) => change(type, (d) {
    if (d.scale != null && grade >= 1 && grade <= d.scale!) d.grade = grade;
  });
  void date(MathExamType type, String date) =>
      change(type, (d) => d.date = date);
  Future<MathGrades?> save() async {
    if (!ready || busy || _disposed) return null;
    showErrors = true;
    if (!pending && MathExamType.editable.any((t) => errors(t).isNotEmpty)) {
      notifyListeners();
      return null;
    }
    _frozen ??= patch();
    if (_frozen!.isEmpty) return original;
    final reconcile = pending;
    pending = true;
    busy = true;
    error = null;
    notifyListeners();
    try {
      if (reconcile) {
        final stored = await repository.load();
        if (_disposed) return null;
        if (_frozen!.matches(stored)) {
          _accept(stored);
          return stored;
        }
      }
      final saved = await repository.save(_frozen!);
      if (_disposed) return null;
      if (!_frozen!.matches(saved)) throw const FormatException('성적 저장 결과 불일치');
      _accept(saved);
      return saved;
    } catch (e) {
      if (!_disposed) {
        error = mathGradesError(e);
        if (e is ApiFailure &&
            e.kind == ApiFailureKind.rejected &&
            (e.statusCode ?? 0) < 500) {
          pending = false;
          _frozen = null;
        }
      }
      return null;
    } finally {
      if (!_disposed) {
        busy = false;
        notifyListeners();
      }
    }
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
