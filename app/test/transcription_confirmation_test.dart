import 'pdf_fixture.dart';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/data/submission_store.dart';
import 'package:study_stronger/features/notifications/evaluation_inbox.dart';
import 'package:study_stronger/features/submissions/record_pages.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/models/submission.dart';

void main() {
  testWidgets(
    'confirmation preserves edits, requires answers and resumes once',
    (tester) async {
      tester.view.physicalSize = const Size(320, 700);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final store = SubmissionStore(
        service: const DummyEvaluationService(delay: Duration.zero),
        saveDelay: Duration.zero,
      );
      final repository = InMemoryStudyRepository(submissionStore: store);
      final inbox = EvaluationInbox(store);
      addTearDown(() {
        inbox.dispose();
        repository.dispose();
      });
      final end = DateTime(2026, 10, 27);
      final session = StudySession(
        id: 'confirmation-session',
        subject: repository.subjects.first,
        units: [repository.subjects.first.units.first],
        startedAt: end.subtract(const Duration(minutes: 1)),
        endedAt: end,
        studyDuration: const Duration(minutes: 1),
        totalDuration: const Duration(minutes: 1),
      );
      final record = (await tester.runAsync(() async {
        final record = await store.submit(
          session: session,
          title: '전사 테스트',
          content: '',
          type: OutputType.solution,
          scenario: DemoScenario.transcriptionCheck,
          attachments: [
            StudyAttachment(id: 'p', name: 'study.pdf', bytes: samplePdf()),
          ],
        );
        await store.evaluate(record.id);
        return record;
      }))!;
      expect(store.get(record.id).status, SubmissionStatus.needsConfirm);
      expect(inbox.notices.single.status, SubmissionStatus.needsConfirm);
      await tester.pumpWidget(
        MaterialApp(
          home: EvaluationPage(repository: repository, id: record.id),
        ),
      );
      await tester.tap(find.text('읽은 내용 확인').last);
      await tester.pumpAndSettle();
      expect(find.textContaining('고정 예시'), findsOneWidget);
      final button = find.byKey(const ValueKey('transcription-submit'));
      expect(tester.widget<FilledButton>(button).onPressed, isNull);
      await tester.enterText(
        find.byKey(const ValueKey('transcription-reading')),
        '5 + k = 12',
      );
      await tester.tap(
        find.byKey(const ValueKey('transcription-confirm-reading')),
      );
      await tester.pump();
      await tester.tap(find.byTooltip('뒤로').last);
      await tester.pumpAndSettle();
      await tester.tap(find.text('읽은 내용 확인').last);
      await tester.pumpAndSettle();
      expect(find.text('5 + k = 12'), findsOneWidget);
      expect(store.transcription(record.id)!.readingConfirmed, isTrue);
      await tester.ensureVisible(find.text('37'));
      await tester.tap(find.text('37'));
      await tester.pump();
      await tester.ensureVisible(button);
      expect(tester.widget<FilledButton>(button).onPressed, isNotNull);
      await tester.tap(button);
      await tester.pumpAndSettle();
      expect(store.get(record.id).status, SubmissionStatus.completed);
      expect(store.transcription(record.id)!.reading, '5 + k = 12');
      expect(store.transcription(record.id)!.finalAnswer, '37');
      expect(store.transcription(record.id)!.version, 2);
      expect(inbox.notices.length, 2);
      expect(inbox.notices.first.status, SubmissionStatus.completed);
      await store.confirmTranscription(record.id);
      expect(inbox.notices.length, 2);
      expect(tester.takeException(), isNull);
    },
  );
}
