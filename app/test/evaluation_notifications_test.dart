import 'pdf_fixture.dart';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/data/submission_store.dart';
import 'package:study_stronger/features/notifications/evaluation_inbox.dart';
import 'package:study_stronger/features/submissions/record_pages.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/navigation/app_shell.dart';

Future<StudySubmission> makeRecord(
  InMemoryStudyRepository repo,
  String id, {
  DemoScenario scenario = DemoScenario.normal,
}) async {
  final now = DateTime(2026, 10, 27);
  final session = StudySession(
    id: id,
    subject: repo.subjects.first,
    units: [repo.subjects.first.units.first],
    startedAt: now,
    endedAt: now,
    studyDuration: const Duration(minutes: 10),
    totalDuration: const Duration(minutes: 10),
  );
  await repo.saveSession(session);
  return repo.submissions.submit(
    session: session,
    title: '기록 $id',
    content: '',
    type: OutputType.solution,
    attachments: [
      StudyAttachment(id: '$id-file', name: 'study.pdf', bytes: samplePdf()),
    ],
    scenario: scenario,
  );
}

void main() {
  test(
    'seeded results are silent, each finished attempt has one notice',
    () async {
      final repo = InMemoryStudyRepository(
        withDemoRecords: true,
        submissionStore: SubmissionStore(
          saveDelay: Duration.zero,
          service: const DummyEvaluationService(delay: Duration.zero),
        ),
      );
      final inbox = EvaluationInbox(repo.submissions);
      addTearDown(repo.dispose);
      addTearDown(inbox.dispose);
      expect(inbox.notices, isEmpty);
      final a = await makeRecord(repo, 'a');
      final b = await makeRecord(
        repo,
        'b',
        scenario: DemoScenario.evaluationFailure,
      );
      await Future.wait([
        repo.submissions.evaluate(a.id),
        repo.submissions.evaluate(b.id),
      ]);
      expect(inbox.notices.length, 2);
      expect(inbox.unreadCount, 2);
      expect(
        inbox.notices.any((n) => n.status == SubmissionStatus.failed),
        isTrue,
      );
      await repo.submissions.refreshEvaluation(a.id);
      await repo.submissions.evaluate(a.id);
      expect(inbox.notices.length, 2);
      await repo.submissions.evaluate(b.id, retry: true);
      expect(inbox.notices.length, 3);
      inbox.markAllRead();
      expect(inbox.unreadCount, 0);
    },
  );
  for (final size in [const Size(390, 844), const Size(320, 568)]) {
    testWidgets(
      '35 second grading continues on another tab and notice opens exact result $size',
      (tester) async {
        await tester.binding.setSurfaceSize(size);
        addTearDown(() => tester.binding.setSurfaceSize(null));
        final repo = InMemoryStudyRepository(
          submissionStore: SubmissionStore(saveDelay: Duration.zero),
        );
        addTearDown(repo.dispose);
        late StudySubmission record;
        await tester.runAsync(() async {
          record = await makeRecord(repo, 'long');
        });
        await tester.pumpWidget(MaterialApp(home: AppShell(repository: repo)));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('app-tab-home')));
        await tester.pumpAndSettle();
        final task = repo.submissions.evaluate(record.id);
        await tester.pump();
        expect(find.text('채점 중 1건 · 예시'), findsOneWidget);
        await tester.pump(const Duration(seconds: 30));
        expect(
          repo.submissions.get(record.id).status,
          SubmissionStatus.analyzing,
        );
        await tester.pump(const Duration(seconds: 6));
        await tester.pump();
        await task;
        expect(
          repo.submissions.get(record.id).status,
          SubmissionStatus.completed,
        );
        expect(find.text('알림 1개'), findsOneWidget);
        expect(find.text('채점이 완료됐어요.'), findsOneWidget);
        await tester.tap(find.byTooltip('완료 팝업 닫기'));
        await tester.pump();
        expect(find.text('오늘의 학습'), findsOneWidget);
        await tester.tap(find.byKey(const ValueKey('evaluation-inbox-button')));
        await tester.pumpAndSettle();
        await tester.tap(find.widgetWithText(ListTile, '채점이 완료됐어요 · 예시'));
        await tester.pumpAndSettle();
        expect(find.byType(EvaluationPage), findsOneWidget);
        expect(find.text(record.title), findsOneWidget);
        expect(find.text('알림 0개'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  }
  testWidgets(
    'over 40 seconds is still running; opening inbox never resubmits',
    (tester) async {
      final repo = InMemoryStudyRepository(
        submissionStore: SubmissionStore(
          saveDelay: Duration.zero,
          service: const DummyEvaluationService(delay: Duration(seconds: 65)),
        ),
      );
      addTearDown(repo.dispose);
      late StudySubmission record;
      await tester.runAsync(() async {
        record = await makeRecord(repo, 'slow');
      });
      await tester.pumpWidget(MaterialApp(home: AppShell(repository: repo)));
      await tester.pumpAndSettle();
      final task = repo.submissions.evaluate(record.id);
      await tester.pump();
      await tester.pump(const Duration(seconds: 45));
      expect(
        repo.submissions.get(record.id).status,
        SubmissionStatus.analyzing,
      );
      await tester.tap(find.byKey(const ValueKey('evaluation-inbox-button')));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(ListTile, '기록 slow'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 500));
      expect(
        find.descendant(
          of: find.byType(EvaluationPage),
          matching: find.text('채점 중 · 예시'),
        ),
        findsOneWidget,
      );
      expect(find.text('다른 화면 이용하기'), findsNothing);
      expect(find.text('기록 목록 보기'), findsOneWidget);
      expect(repo.submissions.records.length, 1);
      await tester.pump(const Duration(seconds: 25));
      await tester.pump();
      await task;
      await tester.pumpWidget(const SizedBox());
      expect(tester.takeException(), isNull);
    },
  );
}
