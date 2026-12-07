import 'pdf_fixture.dart';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/api/study_api.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/data/evaluation_fixtures.dart';
import 'package:study_stronger/data/submission_store.dart';
import 'package:study_stronger/features/submissions/record_pages.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/models/submission.dart';

class StatusStore extends SubmissionStore {
  StatusStore(this.record);
  final StudySubmission record;
  @override
  StudySubmission get(String id) => record;
}

void main() {
  test(
    'remote stage is parsed without treating unknown values as completion',
    () {
      expect(
        ProcessingSnapshot.fromJson({
          'status': 'PROCESSING',
          'stage': 'TRANSCRIBING',
        }).stage,
        RemoteProcessingStage.transcribing,
      );
      expect(
        ProcessingSnapshot.fromJson({
          'status': 'PROCESSING',
          'stage': 'WAITING_CONFIRM',
        }).stage,
        RemoteProcessingStage.waitingConfirm,
      );
      expect(
        ProcessingSnapshot.fromJson({
          'status': 'PROCESSING',
          'stage': 'EVALUATING',
        }).stage,
        RemoteProcessingStage.evaluating,
      );
      final unknown = ProcessingSnapshot.fromJson({
        'status': 'PROCESSING',
        'stage': 'NEW_STAGE',
      });
      expect(unknown.stage, RemoteProcessingStage.unknown);
      expect(unknown.rawStage, 'NEW_STAGE');
      expect(
        ProcessingSnapshot.fromJson({'status': 'PROCESSING'}).stage,
        isNull,
      );
      expect(
        () => ProcessingSnapshot.fromJson({'stage': 7}),
        throwsA(isA<ApiFailure>()),
      );
    },
  );

  test('confirmation stops processing, resumes evaluation and does not retry unreadable files', () async {
    final repo = InMemoryStudyRepository(
      submissionStore: SubmissionStore(
        saveDelay: Duration.zero,
        service: const DummyEvaluationService(delay: Duration(milliseconds: 1)),
      ),
    );
    addTearDown(repo.dispose);
    final now = DateTime(2026, 10, 28);
    StudySession session(String id) => StudySession(
      id: id,
      subject: repo.subjects.first,
      units: [repo.subjects.first.units.first],
      startedAt: now,
      endedAt: now,
      studyDuration: Duration.zero,
      totalDuration: Duration.zero,
    );
    Future<StudySubmission> submit(String id, DemoScenario scenario) =>
        repo.submissions.submit(
          session: session(id),
          title: id,
          content: '',
          type: OutputType.solution,
          attachments: [
            StudyAttachment(id: id, name: 'work.pdf', bytes: samplePdf()),
          ],
          scenario: scenario,
        );
    final record = await submit('confirm', DemoScenario.transcriptionCheck);
    final pending = repo.submissions.evaluate(record.id);
    expect(
      repo.submissions.get(record.id).evaluationStage,
      EvaluationStage.transcribing,
    );
    await pending;
    expect(
      repo.submissions.get(record.id).status,
      SubmissionStatus.needsConfirm,
    );
    expect(repo.submissions.get(record.id).evaluationStage, isNull);
    final draft = repo.submissions.transcription(record.id)!;
    repo.submissions.updateTranscription(
      record.id,
      draft.copyWith(readingConfirmed: true, finalAnswer: '5'),
    );
    final resuming = repo.submissions.confirmTranscription(record.id);
    expect(
      repo.submissions.get(record.id).evaluationStage,
      EvaluationStage.evaluating,
    );
    await resuming;
    expect(repo.submissions.get(record.id).status, SubmissionStatus.analyzing);
    await Future<void>.delayed(const Duration(milliseconds: 5));
    expect(repo.submissions.get(record.id).status, SubmissionStatus.completed);
    final failed = await submit('unreadable', DemoScenario.recognitionFailure);
    await repo.submissions.evaluate(failed.id);
    await repo.submissions.evaluate(failed.id, retry: true);
    expect(
      repo.submissions.get(failed.id).status,
      SubmissionStatus.recognitionFailed,
    );
    final blurry = await submit('blurry', DemoScenario.blurryPhoto);
    await repo.submissions.evaluate(blurry.id);
    expect(repo.submissions.get(blurry.id).status, SubmissionStatus.completed);
  });

  for (final size in [const Size(320, 568), const Size(390, 844)]) {
    testWidgets(
      'unreadable status offers guidance without a misleading retry $size',
      (tester) async {
        await tester.binding.setSurfaceSize(size);
        addTearDown(() => tester.binding.setSurfaceSize(null));
        final seed = InMemoryStudyRepository(withDemoRecords: true);
        final record = seed.submissions
            .get('demo-submission-0')
            .withStatus(SubmissionStatus.recognitionFailed);
        final repo = InMemoryStudyRepository(
          submissionStore: StatusStore(record),
        );
        addTearDown(seed.dispose);
        addTearDown(repo.dispose);
        await tester.pumpWidget(
          MaterialApp(
            home: EvaluationPage(repository: repo, id: record.id),
          ),
        );
        expect(find.textContaining('선명한 사진을 다시 준비'), findsOneWidget);
        expect(find.text('정상 예시로 다시 시도'), findsNothing);
        expect(find.text('첨부 파일이 없어 교체할 수 없어요.'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  }
  testWidgets('blurry example warns without preventing completed result', (
    tester,
  ) async {
    final seed = InMemoryStudyRepository(withDemoRecords: true);
    final original = seed.submissions.get('demo-submission-0');
    final record = StudySubmission(
      id: 'blur',
      session: original.session,
      title: '사진 예시',
      content: '',
      type: original.type,
      attachments: [],
      createdAt: original.createdAt,
      scenario: DemoScenario.blurryPhoto,
      status: SubmissionStatus.completed,
      evaluation: generalEvaluation,
    );
    final repo = InMemoryStudyRepository(submissionStore: StatusStore(record));
    addTearDown(seed.dispose);
    addTearDown(repo.dispose);
    await tester.pumpWidget(
      MaterialApp(
        home: EvaluationPage(repository: repo, id: record.id),
      ),
    );
    expect(find.textContaining('다시 찍으면 더 정확해요'), findsOneWidget);
    expect(find.text('예시 평가가 완료됐어요'), findsOneWidget);
  });
}
