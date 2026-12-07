import 'pdf_fixture.dart';

import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/preview_load.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/data/submission_store.dart';
import 'package:study_stronger/features/submissions/submission_controller.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/api/api_failure.dart';

void main() {
  test(
    'partial uploads preserve successful file and request ids on retry',
    () async {
      final repo = InMemoryStudyRepository(
        transferDelay: Duration.zero,
        submissionStore: SubmissionStore(
          saveDelay: Duration.zero,
          service: const DummyEvaluationService(delay: Duration.zero),
        ),
      );
      final c = SubmissionController(repo);
      addTearDown(c.dispose);
      addTearDown(repo.dispose);
      final now = DateTime(2026, 10, 26);
      final session = StudySession(
        id: 's',
        subject: repo.subjects.first,
        units: [repo.subjects.first.units.first],
        startedAt: now,
        endedAt: now,
        studyDuration: Duration.zero,
        totalDuration: Duration.zero,
      );
      final files = List.generate(
        2,
        (i) => StudyAttachment(id: 'f$i', name: '$i.pdf', bytes: samplePdf()),
      );
      c.selectPreview(TransferPreview.fileFailure);
      Future<StudySubmission?> send() => c.submit(
        session: session,
        title: '제목',
        type: OutputType.solution,
        files: files,
      );
      expect(await send(), isNull);
      expect(c.uploads['f0']!.phase, UploadPhase.completed);
      expect(c.uploads['f1']!.phase, UploadPhase.failed);
      final uploadId = c.uploads['f0']!.uploadedId;
      final requestId = c.clientRequestId;
      final saved = await send();
      expect(saved, isNotNull);
      expect(c.clientRequestId, requestId);
      expect(c.uploads['f0']!.uploadedId, uploadId);
      expect(saved!.clientRequestId, requestId);
      expect(repo.submissions.records.length, 1);
    },
  );
  test('unknown response uses readback, never creates second record', () async {
    final repo = InMemoryStudyRepository(
      transferDelay: Duration.zero,
      submissionStore: SubmissionStore(
        saveDelay: Duration.zero,
        service: const DummyEvaluationService(delay: Duration.zero),
      ),
    );
    final c = SubmissionController(repo);
    addTearDown(c.dispose);
    addTearDown(repo.dispose);
    final now = DateTime(2026, 10, 26);
    final session = StudySession(
      id: 's',
      subject: repo.subjects.first,
      units: [repo.subjects.first.units.first],
      startedAt: now,
      endedAt: now,
      studyDuration: Duration.zero,
      totalDuration: Duration.zero,
    );
    final files = [
      StudyAttachment(id: 'f', name: 'study.pdf', bytes: samplePdf()),
    ];
    c.selectPreview(TransferPreview.unknownOutcome);
    c.selectScenario(DemoScenario.integrationWaiting);
    expect(
      await c.submit(
        session: session,
        title: '제목',
        type: OutputType.solution,
        files: files,
      ),
      isNull,
    );
    expect(c.outcomeUnknown, isTrue);
    expect(repo.submissions.records.length, 1);
    final saved = await c.reconcile();
    expect(saved!.clientRequestId, c.clientRequestId);
    expect(c.outcomeUnknown, isFalse);
    expect(repo.submissions.records.length, 1);
    await expectLater(
      repo.submissions.submit(
        session: session,
        title: '다른 제목',
        scenario: DemoScenario.integrationWaiting,
        content: '',
        type: OutputType.solution,
        attachments: files,
        clientRequestId: c.clientRequestId,
      ),
      throwsA(isA<ApiFailure>()),
    );
    await repo.submissions.evaluate(saved.id);
    expect(
      repo.submissions.get(saved.id).status,
      SubmissionStatus.waitingIntegration,
    );
    await repo.submissions.refreshEvaluation(saved.id);
    expect(
      repo.submissions.get(saved.id).status,
      SubmissionStatus.waitingIntegration,
    );
  });
  test(
    'preview failure/empty/timeout recover without altering stored data',
    () async {
      final load = PreviewLoad(delay: Duration.zero);
      addTearDown(load.dispose);
      final pending = load.load(PreviewLoadScenario.failure);
      expect(load.phase, PreviewLoadPhase.loading);
      await pending;
      expect(load.phase, PreviewLoadPhase.failed);
      await load.load();
      expect(load.phase, PreviewLoadPhase.ready);
      await load.load(PreviewLoadScenario.empty);
      expect(load.phase, PreviewLoadPhase.empty);
      await load.load(PreviewLoadScenario.timeout);
      expect(load.error!.kind, ApiFailureKind.timeout);
    },
  );
}
