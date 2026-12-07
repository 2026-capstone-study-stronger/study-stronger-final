import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/data/submission_store.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/features/submissions/record_pages.dart';

import 'submission_flow_test.dart' as flow;
import 'pdf_fixture.dart';

void main() {
  test(
    'confirmation payload preserves version, changed edits and ASK item ids',
    () {
      var draft = TranscriptionDraft.multipleExample();
      for (final c in draft.checks) {
        draft = draft.updateReading(c.key, confirmed: true);
      }
      expect(draft.isComplete, isFalse);
      draft = draft.answerQuestion(0, '5').answerQuestion(1, '3');
      expect(draft.toConfirmationJson(), {
        'version': 1,
        'edits': [],
        'answers': [
          {'itemIndex': 0, 'finalAnswer': '5'},
          {'itemIndex': 1, 'finalAnswer': '3'},
        ],
      });
      draft = draft.updateReading(
        draft.checks[1].key,
        reading: 'x² = 16',
        confirmed: false,
      );
      expect(() => draft.toConfirmationJson(), throwsStateError);
      draft = draft.updateReading(draft.checks[1].key, confirmed: true);
      expect((draft.toConfirmationJson()['edits'] as List).single, {
        'blockId': 'p2-b1',
        'content': 'x² = 16',
      });
      expect(draft.version, 1);
    },
  );
  test(
    'check-only and answer-only confirmations do not invent missing questions',
    () {
      var draft = TranscriptionDraft(
        checks: [
          ReadingCheck(blockId: 'p1-b1', originalReading: 'x', confirmed: true),
        ],
        questions: [],
      );
      expect(draft.isComplete, isTrue);
      expect(draft.toConfirmationJson()['answers'], isEmpty);
      draft = TranscriptionDraft(
        checks: [],
        questions: [
          FinalAnswerCheck(
            itemIndex: 7,
            question: '풀이 확인',
            choices: [],
            answer: '3',
          ),
        ],
      );
      expect(draft.toConfirmationJson()['edits'], isEmpty);
      expect(
        () => TranscriptionDraft(
          checks: List.generate(
            4,
            (i) => ReadingCheck(blockId: 'p1-b$i', originalReading: 'x'),
          ),
          questions: [],
        ),
        throwsFormatException,
      );
    },
  );
  for (final size in [const Size(320, 568), const Size(390, 844)]) {
    testWidgets('all three readings and two ASK answers are required $size', (
      tester,
    ) async {
      await tester.binding.setSurfaceSize(size);
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final repo = InMemoryStudyRepository(
        submissionStore: SubmissionStore(
          saveDelay: Duration.zero,
          service: const DummyEvaluationService(delay: Duration.zero),
        ),
      );
      addTearDown(repo.dispose);
      final record = (await tester.runAsync(() async {
        final r = await repo.submissions.submit(
          session: flow.sessionFor(repo),
          title: '여러 곳',
          content: '',
          type: OutputType.solution,
          scenario: DemoScenario.multipleChecks,
          attachments: [
            StudyAttachment(
              id: 'f',
              name: 'book.pdf',
              bytes: samplePdf(pages: 3),
            ),
          ],
        );
        await repo.submissions.evaluate(r.id);
        return r;
      }))!;
      await tester.pumpWidget(
        MaterialApp(
          home: EvaluationPage(repository: repo, id: record.id),
        ),
      );
      await flow.tap(tester, '읽은 내용 확인');
      final button = find.byKey(const ValueKey('transcription-submit'));
      for (var i = 0; i < 3; i++) {
        final check = find.byKey(
          ValueKey(
            i == 0
                ? 'transcription-confirm-reading'
                : 'transcription-confirm-reading-$i',
          ),
        );
        await tester.ensureVisible(check);
        await tester.tap(check);
        await tester.pump();
      }
      expect(tester.widget<FilledButton>(button).onPressed, isNull);
      await flow.tap(tester, '37');
      expect(tester.widget<FilledButton>(button).onPressed, isNull);
      await flow.tap(tester, '-3');
      await tester.ensureVisible(button);
      await tester.tap(button);
      await tester.pumpAndSettle();
      expect(
        repo.submissions.get(record.id).status,
        SubmissionStatus.completed,
      );
      expect(repo.submissions.transcription(record.id)!.version, 2);
      expect(tester.takeException(), isNull);
    });
  }
}
