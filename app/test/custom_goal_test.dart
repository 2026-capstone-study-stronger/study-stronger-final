import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/features/study/study_controller.dart';
import 'package:study_stronger/features/study/study_flow.dart';

void main() {
  testWidgets('custom goal validates, survives navigation and is saved', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(390, 844));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final repo = InMemoryStudyRepository();
    final controller = StudyController(repository: repo);
    addTearDown(() {
      controller.dispose();
      repo.dispose();
    });
    controller.selectSubject(repo.subjects.first);
    controller.toggleUnit(repo.subjects.first.units.first);
    controller.prepare();
    await tester.pumpWidget(
      MaterialApp(
        home: StudyFlow(repository: repo, controller: controller),
      ),
    );
    await tester.tap(find.text('직접 설정'));
    await tester.pump();
    final input = find.byKey(const ValueKey('custom-goal-minutes'));
    final start = find.widgetWithText(FilledButton, '타이머로 학습 시작');
    expect(tester.widget<FilledButton>(start).onPressed, isNull);
    await tester.enterText(input, '1441');
    await tester.pump();
    expect(tester.widget<FilledButton>(start).onPressed, isNull);
    await tester.enterText(input, '0');
    await tester.pump();
    expect(tester.widget<FilledButton>(start).onPressed, isNull);
    await tester.enterText(input, '65');
    await tester.pump();
    expect(controller.goalMinutes, 65);
    controller.back();
    controller.prepare();
    await tester.pump();
    expect(controller.customGoalText, '65');
    expect(tester.widget<FilledButton>(start).onPressed, isNotNull);
    await tester.ensureVisible(start);
    await tester.tap(start);
    await tester.pump();
    expect(find.text('목표 65분'), findsOneWidget);
    await controller.finish();
    await tester.pump();
    expect(controller.result!.goalMinutes, 65);
    controller.newStudy();
    expect(controller.goalMinutes, isNull);
    expect(controller.customGoal, isFalse);
  });
  test('choosing a preset clears custom state and invalid custom input cannot start', () async {
    final repo = InMemoryStudyRepository();
    final c = StudyController(repository: repo);
    addTearDown(() {
      c.dispose();
      repo.dispose();
    });
    c.selectSubject(repo.subjects.first);
    c.toggleUnit(repo.subjects.first.units.first);
    c.prepare();
    c.setGoal(50);
    c.selectCustomGoal();
    await c.start();
    expect(c.step, StudyStep.ready);
    expect(c.goalMinutes, isNull);
    c.setCustomGoal('25');
    expect(c.goalMinutes, 25);
    expect(c.customGoal, isTrue);
    c.setGoal(15);
    expect(c.goalMinutes, 15);
    expect(c.customGoal, isFalse);
    c.setGoal(null);
    expect(c.goalMinutes, isNull);
    expect(c.validGoal, isTrue);
  });
}
