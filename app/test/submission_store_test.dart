import 'pdf_fixture.dart';

import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/data/submission_store.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/models/submission.dart';

void main() {
  for (final scenario in DemoScenario.values) {
    test('fixture outcome for $scenario, no duplicate evaluation', () async {
      final store = SubmissionStore(
        service: const DummyEvaluationService(delay: Duration.zero),
        saveDelay: Duration.zero,
      );
      final repo = InMemoryStudyRepository(submissionStore: store);
      addTearDown(repo.dispose);
      final end = DateTime(2026, 10, 24);
      final session = StudySession(
        id: 'session',
        subject: repo.subjects.first,
        units: [repo.subjects.first.units.first],
        startedAt: end.subtract(const Duration(minutes: 20)),
        endedAt: end,
        studyDuration: const Duration(minutes: 20),
        totalDuration: const Duration(minutes: 20),
      );
      await repo.saveSession(session);
      final file = StudyAttachment(
        id: 'file',
        name: 'study.pdf',
        bytes: samplePdf(),
      );
      final record = await store.submit(
        session: session,
        title: '  제목  ',
        content: '',
        type: OutputType.concept,
        attachments: [file],
        scenario: scenario,
      );
      expect(record.session.id, session.id);
      expect(record.title, '제목');
      expect(record.attachments.single.bytes, file.bytes);
      expect(record.status, SubmissionStatus.saved);
      final duplicate = await store.submit(
        session: session,
        title: '새 제목',
        content: '새 내용',
        type: OutputType.solution,
        attachments: [],
        scenario: scenario,
      );
      expect(duplicate.id, record.id);
      expect(store.records.length, 1);
      final evaluation = store.evaluate(record.id);
      expect(store.get(record.id).status, SubmissionStatus.analyzing);
      await store.evaluate(record.id);
      await evaluation;
      final expected = switch (scenario) {
        DemoScenario.normal => SubmissionStatus.completed,
        DemoScenario.transcriptionCheck ||
        DemoScenario.multipleChecks => SubmissionStatus.needsConfirm,
        DemoScenario.blurryPhoto => SubmissionStatus.completed,
        DemoScenario.insufficient => SubmissionStatus.insufficient,
        DemoScenario.recognitionFailure => SubmissionStatus.recognitionFailed,
        DemoScenario.evaluationFailure => SubmissionStatus.failed,
        DemoScenario.integrationWaiting => SubmissionStatus.waitingIntegration,
      };
      expect(store.get(record.id).status, expected);
      expect(
        store.get(record.id).evaluation != null,
        scenario == DemoScenario.normal || scenario == DemoScenario.blurryPhoto,
      );
      expect(store.get(record.id).session.id, session.id);
      if (scenario == DemoScenario.evaluationFailure) {
        await store.evaluate(record.id, retry: true);
        expect(store.get(record.id).status, SubmissionStatus.completed);
        expect(store.records.length, 1);
      }
    });
  }
  test(
    'seed fixtures are distinguishable and fresh stores have no user records',
    () {
      final repo = InMemoryStudyRepository(withDemoRecords: true);
      final fresh = InMemoryStudyRepository();
      addTearDown(repo.dispose);
      addTearDown(fresh.dispose);
      expect(repo.sessions.length, 4);
      expect(repo.submissions.records.length, 3);
      expect(repo.submissions.records.every((r) => r.seeded), isTrue);
      expect(
        repo.submissions.records
            .where((r) => r.status == SubmissionStatus.insufficient)
            .length,
        1,
      );
      expect(fresh.submissions.records, isEmpty);
    },
  );
}
