import 'pdf_fixture.dart';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/attachment_service.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/data/submission_store.dart';
import 'package:study_stronger/features/submissions/replace_attachment_page.dart';
import 'package:study_stronger/features/submissions/record_pages.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/models/submission.dart';

class Picker extends AttachmentService {
  Picker(this.picked);
  final List<StudyAttachment> picked;
  @override
  Future<List<StudyAttachment>> pick() async => picked;
}

StudyAttachment file(String id) => StudyAttachment(
  id: id,
  name: '$id.pdf',
  bytes: samplePdf(marker: id.length),
);
StudySession session(InMemoryStudyRepository repo) {
  final now = DateTime(2026, 10, 28);
  return StudySession(
    id: 'replacement-session',
    subject: repo.subjects.first,
    units: [repo.subjects.first.units.first],
    startedAt: now,
    endedAt: now,
    studyDuration: Duration.zero,
    totalDuration: Duration.zero,
  );
}

Future<StudySubmission> makeRecord(
  InMemoryStudyRepository repo,
  DemoScenario scenario,
) async {
  final record = await repo.submissions.submit(
    session: session(repo),
    title: '기록',
    content: '',
    type: OutputType.solution,
    attachments: [file('first'), file('second')],
    scenario: scenario,
  );
  await repo.submissions.evaluate(record.id);
  return repo.submissions.get(record.id);
}

Future<void> press(WidgetTester tester, Finder target) async {
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
  await tester.tap(target);
  await tester.pumpAndSettle();
}

void main() {
  for (final scenario in [
    DemoScenario.blurryPhoto,
    DemoScenario.recognitionFailure,
  ]) {
    test(
      'replacement preserves original and other files for $scenario',
      () async {
        final repo = InMemoryStudyRepository(
          submissionStore: SubmissionStore(
            saveDelay: Duration.zero,
            service: const DummyEvaluationService(delay: Duration.zero),
          ),
        );
        addTearDown(repo.dispose);
        final before = await makeRecord(repo, scenario);
        final after = await repo.submissions.replaceAttachment(
          submissionId: before.id,
          attachmentId: 'first',
          replacement: file('new'),
        );
        expect(after.id, isNot(before.id));
        expect(after.previousSubmissionId, before.id);
        expect(after.attachments.map((f) => f.id), ['new', 'second']);
        expect(repo.submissions.get(before.id).attachments.map((f) => f.id), [
          'first',
          'second',
        ]);
        expect(repo.submissions.get(before.id).status, before.status);
        expect(repo.submissions.forSession(before.session.id)!.id, after.id);
        expect(after.status, SubmissionStatus.saved);
        await expectLater(
          repo.submissions.replaceAttachment(
            submissionId: before.id,
            attachmentId: 'first',
            replacement: file('again'),
          ),
          throwsStateError,
        );
        await repo.submissions.evaluate(after.id);
        expect(
          repo.submissions.get(after.id).status,
          SubmissionStatus.completed,
        );
      },
    );
  }
  testWidgets(
    'shows example target and selected replacement, then starts new evaluation',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 700));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final repo = InMemoryStudyRepository(
        submissionStore: SubmissionStore(
          saveDelay: Duration.zero,
          service: const DummyEvaluationService(
            delay: Duration(milliseconds: 1),
          ),
        ),
      );
      addTearDown(repo.dispose);
      final original = (await tester.runAsync(
        () => makeRecord(repo, DemoScenario.recognitionFailure),
      ))!;
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                onPressed: () => Navigator.push(
                  context,
                  MaterialPageRoute<void>(
                    builder: (_) => ReplaceAttachmentPage(
                      repository: repo,
                      record: original,
                      attachmentService: Picker([file('replacement')]),
                    ),
                  ),
                ),
                child: const Text('열기'),
              ),
            ),
          ),
        ),
      );
      await press(tester, find.text('열기'));
      expect(find.text('first.pdf'), findsOneWidget);
      expect(find.text('확인 대상 · 예시'), findsOneWidget);
      expect(find.text('second.pdf'), findsOneWidget);
      expect(
        find.textContaining('실제 흐림이나 인식 실패를 판별한 결과는 아니에요'),
        findsOneWidget,
      );
      await press(tester, find.text('새 사진 또는 PDF 선택'));
      expect(find.text('replacement.pdf'), findsOneWidget);
      await press(tester, find.text('교체하고 다시 평가하기'));
      await tester.pump(const Duration(milliseconds: 10));
      final current = repo.submissions.forSession(original.session.id)!;
      expect(current.previousSubmissionId, original.id);
      expect(current.attachments.map((f) => f.id), ['replacement', 'second']);
      expect(current.status, SubmissionStatus.completed);
      expect(
        repo.submissions.get(original.id).status,
        SubmissionStatus.recognitionFailed,
      );
      expect(tester.takeException(), isNull);
    },
  );
  testWidgets(
    'recognition failure identifies the example attachment before replacement',
    (tester) async {
      final repo = InMemoryStudyRepository(
        submissionStore: SubmissionStore(
          saveDelay: Duration.zero,
          service: const DummyEvaluationService(delay: Duration.zero),
        ),
      );
      addTearDown(repo.dispose);
      final record = (await tester.runAsync(
        () => makeRecord(repo, DemoScenario.recognitionFailure),
      ))!;
      await tester.pumpWidget(
        MaterialApp(
          home: EvaluationPage(repository: repo, id: record.id),
        ),
      );
      expect(find.text('확인 대상 예시: first.pdf'), findsOneWidget);
      expect(find.text('사진 확인 및 교체'), findsOneWidget);
      expect(find.textContaining('실제로 분석한 결과가 아니에요'), findsOneWidget);
      expect(find.textContaining('PDF는 문제 쪽을 아직 알 수 없어'), findsOneWidget);
    },
  );
}
