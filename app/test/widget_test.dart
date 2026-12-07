import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/app.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/features/study/study_controller.dart';
import 'package:study_stronger/features/study/study_flow.dart';

Future<void> tapText(WidgetTester tester, String text) async {
  final finder = find.text(text);
  await tester.ensureVisible(finder);
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('app opens subject selection', (tester) async {
    await tester.pumpWidget(
      MyApp(
        createRepository: () => InMemoryStudyRepository(withDemoRecords: true),
      ),
    );
    expect(find.text('학습 과목 선택'), findsOneWidget);
    expect(find.text('공통수학1'), findsOneWidget);
    expect(find.text('미적분Ⅱ'), findsOneWidget);
  });

  for (final size in [
    const Size(390, 844),
    const Size(320, 568),
    const Size(1200, 900),
  ]) {
    testWidgets('full flow, pause, cancel finish, result at $size', (
      tester,
    ) async {
      await tester.binding.setSurfaceSize(size);
      addTearDown(() => tester.binding.setSurfaceSize(null));
      var clock = Duration.zero;
      final repository = InMemoryStudyRepository();
      final controller = StudyController(
        repository: repository,
        elapsedClock: () => clock,
      );
      addTearDown(controller.dispose);
      await tester.pumpWidget(
        MaterialApp(
          home: StudyFlow(repository: repository, controller: controller),
        ),
      );
      await tapText(tester, '미적분Ⅰ');
      expect(
        tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,
        isNull,
      );
      await tapText(tester, '미분');
      await tapText(tester, '적분');
      await tapText(tester, '2개 단원 선택 완료');
      expect(find.text('선택한 학습 단원'), findsOneWidget);
      await tapText(tester, '타이머로 학습 시작');
      clock += const Duration(seconds: 5);
      await tester.pump(const Duration(seconds: 1));
      expect(find.text('00:00:05'), findsOneWidget);
      await tapText(tester, '일시정지');
      clock += const Duration(seconds: 10);
      await tester.pump(const Duration(seconds: 1));
      expect(find.text('00:00:05'), findsOneWidget);
      await tapText(tester, '학습 재개');
      clock += const Duration(seconds: 2);
      await tapText(tester, '학습 종료');
      await tapText(tester, '계속 학습하기');
      expect(controller.isRunning, isTrue);
      await tapText(tester, '학습 종료');
      await tapText(tester, '종료하기');
      expect(find.text('공부 타이머 종료'), findsOneWidget);
      expect(
        repository.sessions.single.studyDuration,
        const Duration(seconds: 7),
      );
      expect(
        repository.sessions.single.pausedDuration,
        const Duration(seconds: 10),
      );
      expect(tester.takeException(), isNull);
      await tapText(tester, '새 학습 시작');
      expect(find.text('학습 과목 선택'), findsOneWidget);
      expect(repository.sessions.length, 1);
    });
  }
}
