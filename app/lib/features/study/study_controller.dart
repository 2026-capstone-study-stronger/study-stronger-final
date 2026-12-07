import 'dart:async';

import 'package:flutter/foundation.dart';

import '../../data/study_repository.dart';
import '../../models/study.dart';

enum StudyStep { subjects, units, ready, timer, complete }

class StudyController extends ChangeNotifier {
  StudyController({
    required this.repository,
    Duration Function()? elapsedClock,
    DateTime Function()? now,
  }) : _now = now ?? DateTime.now {
    final stopwatch = Stopwatch()..start();
    _clock = elapsedClock ?? () => stopwatch.elapsed;
  }

  final StudyRepository repository;
  final DateTime Function() _now;
  late final Duration Function() _clock;
  final Set<String> _unitIds = {};
  StudyStep _step = StudyStep.subjects;
  StudySubject? _subject;
  int? _goalMinutes;
  bool _customGoal = false;
  String _customGoalText = '';
  Timer? _ticker;
  DateTime? _startedAt;
  Duration _sessionStart = Duration.zero;
  Duration? _runningSince;
  Duration _accumulated = Duration.zero;
  StudySession? _result;
  StudySession? _pendingResult;
  int _sequence = 0;
  bool _saving = false;
  bool _disposed = false;
  String? _error;

  StudyStep get step => _step;
  StudySubject? get subject => _subject;
  int? get goalMinutes => _goalMinutes;
  bool get customGoal => _customGoal;
  String get customGoalText => _customGoalText;
  bool get validGoal => !_customGoal || _goalMinutes != null;
  List<StudySubject> get subjects => repository.subjects;
  List<StudyUnit> get selectedUnits => List.unmodifiable(
    _subject?.units.where((unit) => _unitIds.contains(unit.id)) ??
        <StudyUnit>[],
  );
  bool get isRunning => _runningSince != null;
  bool get saving => _saving;
  String? get error => _error;
  StudySession? get result => _result;
  Duration get studyDuration =>
      _accumulated +
      (_runningSince == null ? Duration.zero : _clock() - _runningSince!);

  void selectSubject(StudySubject subject) {
    if (_step != StudyStep.subjects && _step != StudyStep.units) return;
    if (!subjects.contains(subject)) return;
    if (_subject?.id != subject.id) {
      _unitIds.clear();
      _goalMinutes = null;
      _customGoal = false;
      _customGoalText = '';
    }
    _subject = subject;
    _step = StudyStep.units;
    notifyListeners();
  }

  void toggleUnit(StudyUnit unit) {
    if (_step != StudyStep.units || !_subject!.units.contains(unit)) return;
    if (!repository.isDemo) _unitIds.clear();
    if (!_unitIds.remove(unit.id)) _unitIds.add(unit.id);
    notifyListeners();
  }

  void prepare() {
    if (_step != StudyStep.units || _unitIds.isEmpty) return;
    _step = StudyStep.ready;
    notifyListeners();
  }

  void setGoal(int? minutes) {
    if (_step != StudyStep.ready) return;
    if (minutes != null && ![15, 25, 50].contains(minutes)) return;
    _customGoal = false;
    _customGoalText = '';
    _goalMinutes = minutes;
    notifyListeners();
  }

  void selectCustomGoal() {
    if (_step != StudyStep.ready || _saving) return;
    _customGoal = true;
    _customGoalText = '';
    _goalMinutes = null;
    notifyListeners();
  }

  void setCustomGoal(String text) {
    if (_step != StudyStep.ready || !_customGoal || _saving) return;
    _customGoalText = text;
    final minutes = int.tryParse(text);
    _goalMinutes = minutes != null && minutes >= 1 && minutes <= 1440
        ? minutes
        : null;
    notifyListeners();
  }

  void back() {
    if (_saving) return;
    if (_step == StudyStep.units) {
      _step = StudyStep.subjects;
    } else if (_step == StudyStep.ready) {
      _step = StudyStep.units;
      _pendingResult = null;
      _error = null;
    } else {
      return;
    }
    notifyListeners();
  }

  Future<void> start() async {
    if (_step != StudyStep.ready ||
        selectedUnits.isEmpty ||
        _saving ||
        !validGoal) {
      return;
    }
    if (!repository.isDemo) {
      _saving = true;
      _error = null;
      notifyListeners();
      try {
        await repository.beginSession(_subject!, selectedUnits);
      } catch (e) {
        _error = '학습 시작을 확인하지 못했어요. 같은 선택으로 다시 시도해주세요.';
        return;
      } finally {
        _saving = false;
        if (!_disposed) notifyListeners();
      }
      if (_disposed) return;
    }
    _startedAt = _now();
    _sessionStart = _clock();
    _runningSince = _sessionStart;
    _accumulated = Duration.zero;
    _result = null;
    _pendingResult = null;
    _error = null;
    _step = StudyStep.timer;
    _ticker = Timer.periodic(
      const Duration(seconds: 1),
      (_) => notifyListeners(),
    );
    notifyListeners();
  }

  Future<bool> prepareSubmissionWithoutTimer() async {
    if (_step != StudyStep.ready || selectedUnits.isEmpty || _saving) {
      return false;
    }
    final now = _now();
    _pendingResult ??= StudySession(
      id: 'untimed-${now.microsecondsSinceEpoch}-${++_sequence}',
      subject: _subject!,
      units: selectedUnits,
      startedAt: now,
      endedAt: now,
      studyDuration: Duration.zero,
      totalDuration: Duration.zero,
      timeMeasured: false,
    );
    _saving = true;
    _error = null;
    notifyListeners();
    try {
      await repository.saveUntimedSession(_pendingResult!);
      if (_disposed) return false;
      _result = _pendingResult;
      _step = StudyStep.complete;
      return true;
    } catch (_) {
      if (!_disposed) _error = '제출용 학습을 저장하지 못했어요. 같은 선택으로 다시 시도해주세요.';
      return false;
    } finally {
      if (!_disposed) {
        _saving = false;
        notifyListeners();
      }
    }
  }

  Future<void> pauseOrResume() async {
    if (_step != StudyStep.timer || _saving) return;
    if (!repository.isDemo) {
      _saving = true;
      notifyListeners();
      try {
        await repository.changeTimer(isRunning ? 'pause' : 'resume');
      } catch (e) {
        _error = '서버 타이머 상태를 확인하지 못했어요. 다시 시도해주세요.';
        return;
      } finally {
        _saving = false;
        if (!_disposed) notifyListeners();
      }
      if (_disposed) return;
    }
    _pendingResult = null;
    _error = null;
    if (isRunning) {
      _pause();
    } else {
      _runningSince = _clock();
    }
    notifyListeners();
  }

  void _pause() {
    if (_runningSince == null) return;
    _accumulated += _clock() - _runningSince!;
    _runningSince = null;
  }

  Future<void> finish() async {
    if (_step != StudyStep.timer || _saving) return;
    _pause();
    _pendingResult ??= StudySession(
      id: 'local-${_startedAt!.microsecondsSinceEpoch}-${++_sequence}',
      subject: _subject!,
      units: selectedUnits,
      startedAt: _startedAt!,
      endedAt: _now(),
      studyDuration: studyDuration,
      totalDuration: _clock() - _sessionStart,
      goalMinutes: _goalMinutes,
    );
    _saving = true;
    _error = null;
    notifyListeners();
    try {
      await repository.saveSession(_pendingResult!);
      if (_disposed) return;
      _result = _pendingResult;
      _step = StudyStep.complete;
      _ticker?.cancel();
    } catch (_) {
      if (_disposed) return;
      _error = '학습 내용을 저장하지 못했어요. 학습 종료를 눌러 다시 시도해주세요.';
    } finally {
      if (!_disposed) {
        _saving = false;
        notifyListeners();
      }
    }
  }

  void newStudy() {
    if (_step != StudyStep.complete) return;
    _subject = null;
    _unitIds.clear();
    _goalMinutes = null;
    _customGoal = false;
    _customGoalText = '';
    _step = StudyStep.subjects;
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _ticker?.cancel();
    super.dispose();
  }
}

String formatStudyTime(Duration duration) {
  String two(int value) => value.toString().padLeft(2, '0');
  return '${two(duration.inHours)}:${two(duration.inMinutes.remainder(60))}:'
      '${two(duration.inSeconds.remainder(60))}';
}
