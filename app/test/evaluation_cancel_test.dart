import 'pdf_fixture.dart';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/data/submission_store.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/navigation/app_shell.dart';

Future<void> press(WidgetTester tester, String text) async {
  final target = find.text(text);
  await tester.ensureVisible(target);
  await tester.tap(target);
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

Future<StudySubmission> createFailed(
  InMemoryStudyRepository repo,
  StudySession session,
) async {
  final record = await repo.submissions.submit(
    session: session,
    title: '취소 검사',
    content: '',
    type: OutputType.solution,
    attachments: [
      StudyAttachment(id: 'file', name: 'study.pdf', bytes: samplePdf()),
    ],
    scenario: DemoScenario.recognitionFailure,
  );
  await repo.submissions.evaluate(record.id);
  return repo.submissions.get(record.id);
}

void main() {
  for (final size in [const Size(320, 568), const Size(390, 844)]) {
    testWidgets(
      'cancel unreadable evaluation confirms and starts new study $size',
      (tester) async {
        await tester.binding.setSurfaceSize(size);
        addTearDown(() => tester.binding.setSurfaceSize(null));
        final repo = InMemoryStudyRepository(
          submissionStore: SubmissionStore(
            saveDelay: Duration.zero,
            service: const DummyEvaluationService(delay: Duration.zero),
          ),
        );
        addTearDown(repo.dispose);
        await tester.pumpWidget(MaterialApp(home: AppShell(repository: repo)));
        await tester.pumpAndSettle();
        await finishStudy(tester);
        final record = (await tester.runAsync(
          () => createFailed(repo, repo.sessions.single),
        ))!;
        await tester.pumpAndSettle();
        if (find.byTooltip('완료 팝업 닫기').evaluate().isNotEmpty) {
          await tester.tap(find.byTooltip('완료 팝업 닫기'));
          await tester.pumpAndSettle();
        }
        await press(tester, '제출한 산출물 보기');
        await press(tester, '평가 결과 확인');
        await press(tester, '사진 확인 및 교체');
        await press(tester, '평가 취소');
        expect(find.text('평가를 취소할까요?'), findsOneWidget);
        await press(tester, '계속 확인');
        expect(find.text('사진 확인 및 교체'), findsOneWidget);
        expect(
          repo.submissions.get(record.id).status,
          SubmissionStatus.recognitionFailed,
        );
        await press(tester, '평가 취소');
        await press(tester, '평가 취소하기');
        expect(
          repo.submissions.get(record.id).status,
          SubmissionStatus.cancelled,
        );
        expect(
          repo.submissions.get(record.id).attachments.single.name,
          'study.pdf',
        );
        expect(repo.sessions.length, 1);
        expect(find.text('학습 과목 선택'), findsOneWidget);
        await tester.tap(find.byKey(const ValueKey('app-tab-history')));
        await tester.pumpAndSettle();
        expect(find.text('평가 취소 · 예시'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  }
  testWidgets(
    'cancelling an old evaluation preserves a newer study selection',
    (tester) async {
      final repo = InMemoryStudyRepository(
        submissionStore: SubmissionStore(
          saveDelay: Duration.zero,
          service: const DummyEvaluationService(delay: Duration.zero),
        ),
      );
      addTearDown(repo.dispose);
      await tester.pumpWidget(MaterialApp(home: AppShell(repository: repo)));
      await tester.pumpAndSettle();
      await finishStudy(tester);
      final record = (await tester.runAsync(
        () => createFailed(repo, repo.sessions.single),
      ))!;
      await tester.pumpAndSettle();
      if (find.byTooltip('완료 팝업 닫기').evaluate().isNotEmpty) {
        await tester.tap(find.byTooltip('완료 팝업 닫기'));
        await tester.pumpAndSettle();
      }
      await press(tester, '새 학습 시작');
      await press(tester, '공통수학1');
      expect(find.text('학습 단원 선택'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('app-tab-history')));
      await tester.pumpAndSettle();
      await press(tester, '기록 상세 보기');
      await press(tester, '평가 결과 확인');
      await press(tester, '평가 취소');
      await press(tester, '평가 취소하기');
      expect(
        repo.submissions.get(record.id).status,
        SubmissionStatus.cancelled,
      );
      expect(find.text('학습 단원 선택'), findsOneWidget);
      expect(find.textContaining('공통수학1 · 여러 단원을 선택'), findsOneWidget);
    },
  );
  test('cancel is restricted to latest unreadable submission', () async {
    final repo = InMemoryStudyRepository(
      submissionStore: SubmissionStore(
        saveDelay: Duration.zero,
        service: const DummyEvaluationService(delay: Duration.zero),
      ),
    );
    addTearDown(repo.dispose);
    final date = DateTime(2026, 10, 28);
    final session = StudySession(
      id: 's',
      subject: repo.subjects.first,
      units: [repo.subjects.first.units.first],
      startedAt: date,
      endedAt: date,
      studyDuration: Duration.zero,
      totalDuration: Duration.zero,
    );
    final record = await createFailed(repo, session);
    expect(
      await repo.submissions.cancelUnrecognizedEvaluation(record.id),
      isTrue,
    );
    expect(
      await repo.submissions.cancelUnrecognizedEvaluation(record.id),
      isFalse,
    );
    expect(repo.submissions.get(record.id).status, SubmissionStatus.cancelled);
    await repo.submissions.evaluate(record.id, retry: true);
    expect(repo.submissions.get(record.id).status, SubmissionStatus.cancelled);
  });
}
