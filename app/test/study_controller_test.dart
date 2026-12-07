import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/features/study/study_controller.dart';
import 'package:study_stronger/models/study.dart';

class DelayedRepository extends InMemoryStudyRepository {
  final completion = Completer<void>();
  int calls = 0;
  @override
  Future<void> saveSession(StudySession session) async {
    calls++;
    await completion.future;
    await super.saveSession(session);
  }
}

class FailingRepository extends InMemoryStudyRepository {
  bool fail = true;
  @override
  Future<void> saveSession(StudySession session) async {
    if (fail) throw StateError('offline');
    await super.saveSession(session);
  }
}

void main() {
  test(
    'requires unit, preserves back edits, clears units on subject change',
    () {
      final c = StudyController(repository: InMemoryStudyRepository());
      addTearDown(c.dispose);
      c.start();
      expect(c.step, StudyStep.subjects);
      c.selectSubject(c.subjects.first);
      c.prepare();
      expect(c.step, StudyStep.units);
      c.toggleUnit(c.subject!.units.first);
      c.toggleUnit(c.subject!.units[1]);
      c.prepare();
      c.setGoal(25);
      c.back();
      expect(c.selectedUnits.length, 2);
      c.toggleUnit(c.subject!.units.first);
      expect(c.selectedUnits.length, 1);
      c.selectSubject(c.subjects[1]);
      expect(c.selectedUnits, isEmpty);
      expect(c.goalMinutes, isNull);
    },
  );

  test('excludes pauses, handles throttled ticks, freezes result', () async {
    var clock = Duration.zero;
    final repository = InMemoryStudyRepository();
    final c = StudyController(
      repository: repository,
      elapsedClock: () => clock,
      now: () => DateTime(2026, 10, 24, 19).add(clock),
    );
    addTearDown(c.dispose);
    c.selectSubject(c.subjects[3]);
    c.toggleUnit(c.subject!.units.first);
    c.toggleUnit(c.subject!.units[1]);
    c.prepare();
    c.start();
    clock += const Duration(minutes: 2);
    c.pauseOrResume();
    clock += const Duration(minutes: 3);
    expect(c.studyDuration, const Duration(minutes: 2));
    c.pauseOrResume();
    clock += const Duration(seconds: 7);
    await c.finish();
    final result = c.result!;
    expect(result.studyDuration, const Duration(minutes: 2, seconds: 7));
    expect(result.totalDuration, const Duration(minutes: 5, seconds: 7));
    expect(result.pausedDuration, const Duration(minutes: 3));
    expect(result.endedAt.difference(result.startedAt), result.totalDuration);
    expect(result.subject.name, '미적분Ⅰ');
    expect(result.units.length, 2);
    expect(result.goalMinutes, isNull);
    clock += const Duration(hours: 2);
    expect(c.result!.studyDuration, result.studyDuration);
    await c.finish();
    expect(repository.sessions.length, 1);
    c.newStudy();
    expect(repository.sessions.single.id, result.id);
    expect(InMemoryStudyRepository().sessions, isEmpty);
  });

  test(
    'goal does not auto-finish, repeated starts and saves blocked',
    () async {
      var clock = Duration.zero;
      final repository = DelayedRepository();
      final c = StudyController(
        repository: repository,
        elapsedClock: () => clock,
      );
      addTearDown(c.dispose);
      c.selectSubject(c.subjects.first);
      c.toggleUnit(c.subject!.units.first);
      c.prepare();
      c.setGoal(15);
      c.start();
      clock += const Duration(minutes: 16);
      c.start();
      expect(c.studyDuration, const Duration(minutes: 16));
      expect(c.step, StudyStep.timer);
      final firstSave = c.finish();
      await c.finish();
      c.pauseOrResume();
      expect(c.saving, isTrue);
      expect(c.isRunning, isFalse);
      expect(repository.calls, 1);
      repository.completion.complete();
      await firstSave;
      expect(c.result!.goalMinutes, 15);
      expect(repository.sessions.length, 1);
    },
  );

  test('failed save retains paused session and supports retry', () async {
    final repository = FailingRepository();
    final c = StudyController(repository: repository);
    addTearDown(c.dispose);
    c.selectSubject(c.subjects.first);
    c.toggleUnit(c.subject!.units.first);
    c.prepare();
    c.start();
    await c.finish();
    expect(c.step, StudyStep.timer);
    expect(c.isRunning, isFalse);
    expect(c.error, isNotNull);
    repository.fail = false;
    await c.finish();
    expect(c.step, StudyStep.complete);
    expect(repository.sessions.length, 1);
  });

  test('time format handles seconds and long sessions', () {
    expect(formatStudyTime(const Duration(seconds: 5)), '00:00:05');
    expect(
      formatStudyTime(const Duration(hours: 101, minutes: 2, seconds: 3)),
      '101:02:03',
    );
  });
}
