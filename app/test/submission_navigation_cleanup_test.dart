import 'pdf_fixture.dart';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/data/submission_store.dart';
import 'package:study_stronger/features/submissions/record_pages.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/navigation/app_shell.dart';

Future<void> press(WidgetTester tester, String text) async {
  await tester.ensureVisible(find.text(text));
  await tester.tap(find.text(text));
  await tester.pumpAndSettle();
}

Future<void> tab(WidgetTester tester, String name) async {
  await tester.tap(find.byKey(ValueKey('app-tab-$name')));
  await tester.pumpAndSettle();
}

Future<void> finishStudy(WidgetTester tester) async {
  await press(tester, '미적분Ⅰ');
  await press(tester, '미분');
  await press(tester, '1개 단원 선택 완료');
  await press(tester, '타이머로 학습 시작');
  await press(tester, '학습 종료');
  await press(tester, '종료하기');
}

Future<StudySubmission> save(
  InMemoryStudyRepository repo,
  StudySession session,
) => repo.submissions.submit(
  session: session,
  title: '검수 제출',
  content: '',
  type: OutputType.solution,
  attachments: [
    StudyAttachment(id: 'file', name: 'study.pdf', bytes: samplePdf()),
  ],
  scenario: DemoScenario.normal,
);

void main() {
  for (final size in [const Size(390, 844), const Size(320, 568)]) {
    testWidgets('saved detail only shows available actions $size', (
      tester,
    ) async {
      await tester.binding.setSurfaceSize(size);
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final repo = InMemoryStudyRepository(
        submissionStore: SubmissionStore(saveDelay: Duration.zero),
      );
      addTearDown(repo.dispose);
      await tester.pumpWidget(MaterialApp(home: AppShell(repository: repo)));
      await tester.pumpAndSettle();
      await finishStudy(tester);
      expect(find.text('학습 기록 보기'), findsNothing);
      late StudySubmission record;
      await tester.runAsync(() async {
        record = await save(repo, repo.sessions.single);
      });
      await tester.pump();
      await press(tester, '제출한 산출물 보기');
      expect(find.text('평가받기'), findsOneWidget);
      for (final text in [
        '평가 결과 확인',
        '전체 피드백 확인',
        '회상 결과 확인',
        '복습 결과 확인',
        '항목별 등급 · 예시',
      ]) {
        expect(find.text(text), findsNothing);
      }
      expect(find.widgetWithText(FilledButton, '평가받기'), findsOneWidget);
      expect(repo.submissions.get(record.id).status, SubmissionStatus.saved);
      expect(tester.takeException(), isNull);
    });
    testWidgets(
      'history starts grading; study resets only after visible review $size',
      (tester) async {
        await tester.binding.setSurfaceSize(size);
        addTearDown(() => tester.binding.setSurfaceSize(null));
        final repo = InMemoryStudyRepository(
          submissionStore: SubmissionStore(
            saveDelay: Duration.zero,
            service: const DummyEvaluationService(delay: Duration(seconds: 5)),
          ),
        );
        addTearDown(repo.dispose);
        await tester.pumpWidget(MaterialApp(home: AppShell(repository: repo)));
        await tester.pumpAndSettle();
        await finishStudy(tester);
        late StudySubmission record;
        await tester.runAsync(() async {
          record = await save(repo, repo.sessions.single);
        });
        await tester.pump();
        await tab(tester, 'history');
        await tester.ensureVisible(
          find.byKey(ValueKey('history-card-${record.session.id}')),
        );
        await tester.tap(
          find.byKey(ValueKey('history-card-${record.session.id}')),
        );
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('평가받기'));
        await tester.tap(find.text('평가받기'));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 400));
        expect(
          repo.submissions.get(record.id).status,
          SubmissionStatus.analyzing,
        );
        expect(find.text('다른 화면 이용하기'), findsNothing);
        expect(find.text('기록 목록 보기'), findsOneWidget);
        await tester.tap(find.byKey(const ValueKey('app-tab-study')));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 400));
        expect(find.text('공부 타이머 종료'), findsOneWidget);
        await tester.pump(const Duration(seconds: 6));
        await tester.pump();
        expect(
          repo.submissions.get(record.id).status,
          SubmissionStatus.completed,
        );
        if (find.byTooltip('완료 팝업 닫기').evaluate().isNotEmpty) {
          await tester.tap(find.byTooltip('완료 팝업 닫기'));
          await tester.pump();
        }
        await tab(tester, 'study');
        expect(find.text('공부 타이머 종료'), findsOneWidget);
        await tab(tester, 'history');
        expect(find.text('예시 평가가 완료됐어요'), findsOneWidget);
        await tab(tester, 'study');
        expect(find.text('학습 과목 선택'), findsOneWidget);
        expect(find.byType(EvaluationPage), findsNothing);
        expect(repo.sessions.length, 1);
        expect(repo.submissions.records.length, 1);
        // Revisiting that old result must not clear a new unit selection.
        await press(tester, '미적분Ⅰ');
        await press(tester, '미분');
        await tab(tester, 'history');
        await tab(tester, 'study');
        expect(find.text('선택한 단원 1개'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  }
}
