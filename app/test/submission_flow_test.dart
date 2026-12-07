import 'pdf_fixture.dart';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/attachment_service.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/data/submission_store.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/features/submissions/submission_form.dart';
import 'package:study_stronger/features/submissions/record_pages.dart';

class FakeAttachments extends AttachmentService {
  @override
  Future<List<StudyAttachment>> pick() async => [
    StudyAttachment(id: 'pdf', name: 'study.pdf', bytes: samplePdf()),
  ];
}

Future<void> tap(WidgetTester tester, String label) async {
  final target = find.text(label);
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
  await tester.tap(target);
  await tester.pumpAndSettle();
}

StudySession sessionFor(InMemoryStudyRepository repo) => StudySession(
  id: 'user-session',
  subject: repo.subjects[3],
  units: [repo.subjects[3].units[0], repo.subjects[3].units[1]],
  startedAt: DateTime(2026, 10, 24, 12),
  endedAt: DateTime(2026, 10, 24, 12, 25),
  studyDuration: const Duration(minutes: 25),
  totalDuration: const Duration(minutes: 25),
);

void main() {
  for (final size in [const Size(390, 844), const Size(320, 568)]) {
    testWidgets(
      'submit attachments, leave analyzing, reopen result and feedback $size',
      (tester) async {
        await tester.binding.setSurfaceSize(size);
        addTearDown(() => tester.binding.setSurfaceSize(null));
        final repo = InMemoryStudyRepository(
          submissionStore: SubmissionStore(
            saveDelay: const Duration(milliseconds: 200),
            service: const DummyEvaluationService(delay: Duration(seconds: 5)),
          ),
        );
        addTearDown(repo.dispose);
        final session = sessionFor(repo);
        await repo.saveSession(session);
        await tester.pumpWidget(
          MaterialApp(
            home: SubmissionForm(
              repository: repo,
              session: session,
              attachmentService: FakeAttachments(),
            ),
          ),
        );
        await tap(tester, '산출물 제출하기');
        expect(find.text('제목을 입력해주세요.'), findsOneWidget);
        await tester.ensureVisible(find.byType(TextFormField).first);
        await tester.enterText(find.byType(TextFormField).first, '직접 작성한 제목');
        expect(find.byType(TextFormField), findsOneWidget);
        FocusManager.instance.primaryFocus?.unfocus();
        await tester.pumpAndSettle();
        await tap(tester, '산출물 제출하기');
        expect(find.text('사진이나 PDF를 1개 이상 첨부해주세요.'), findsOneWidget);
        expect(repo.submissions.records, isEmpty);
        await tap(tester, '사진 · PDF 첨부');
        expect(find.text('study.pdf'), findsOneWidget);
        await tap(tester, 'study.pdf 삭제');
        expect(find.text('study.pdf'), findsNothing);
        await tap(tester, '사진 · PDF 첨부');
        await tester.ensureVisible(find.text('산출물 제출하기'));
        await tester.tap(find.text('산출물 제출하기'));
        await tester.pump();
        expect(find.text('제출 저장 중…'), findsOneWidget);
        final back = find.byType(IconButton);
        await tester.tap(back);
        await tester.pump();
        expect(find.byType(SubmissionForm), findsOneWidget);
        await tester.pumpAndSettle();
        expect(find.text('채점 기록 상세'), findsOneWidget);
        expect(
          repo.submissions.records.single.attachments.single.name,
          'study.pdf',
        );
        expect(repo.submissions.records.single.content, isEmpty);
        await tester.ensureVisible(find.text('평가받기'));
        await tester.tap(find.text('평가받기'));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 700));
        expect(
          repo.submissions.records.single.status,
          SubmissionStatus.analyzing,
        );
        await tester.ensureVisible(find.text('기록 목록 보기'));
        await tester.pump(const Duration(milliseconds: 100));
        await tester.tap(find.text('기록 목록 보기'));
        await tester.pumpAndSettle();
        expect(find.text('채점 중 · 예시'), findsOneWidget);
        await tester.pump(const Duration(seconds: 5));
        expect(find.text('예시 평가 완료'), findsOneWidget);
        await tap(tester, '기록 상세 보기');
        await tap(tester, '평가 결과 확인');
        expect(find.text('예시 평가가 완료됐어요'), findsOneWidget);
        await tap(tester, '1번 문항 피드백 보기');
        expect(find.textContaining('보완해보기:'), findsOneWidget);
        await tap(tester, '2. 풀이 과정 · 예시');
        await tap(tester, '3. 정확성 · 예시');
        expect(find.textContaining('보완해보기:'), findsNWidgets(3));
        expect(tester.takeException(), isNull);
      },
    );
  }
  testWidgets('dirty form confirms leaving; cancel keeps input', (
    tester,
  ) async {
    final repo = InMemoryStudyRepository();
    addTearDown(repo.dispose);
    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) => TextButton(
            onPressed: () => Navigator.push(
              context,
              MaterialPageRoute<void>(
                builder: (_) =>
                    SubmissionForm(repository: repo, session: sessionFor(repo)),
              ),
            ),
            child: const Text('open'),
          ),
        ),
      ),
    );
    await tap(tester, 'open');
    await tester.enterText(find.byType(TextFormField).first, '남길 내용');
    await tester.tap(find.byType(IconButton));
    await tester.pumpAndSettle();
    expect(find.text('작성을 그만둘까요?'), findsOneWidget);
    await tap(tester, '계속 작성');
    expect(find.text('남길 내용'), findsOneWidget);
    await tester.tap(find.byType(IconButton));
    await tester.pumpAndSettle();
    await tap(tester, '작성 취소');
    expect(find.text('open'), findsOneWidget);
    expect(repo.submissions.records, isEmpty);
  });
  testWidgets('history shows empty state', (tester) async {
    final repo = InMemoryStudyRepository();
    addTearDown(repo.dispose);
    await tester.pumpWidget(MaterialApp(home: HistoryPage(repository: repo)));
    expect(find.text('아직 기록이 없어요'), findsOneWidget);
  });
}
