import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/evaluation_fixtures.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/data/submission_store.dart';
import 'package:study_stronger/features/submissions/record_pages.dart';
import 'package:study_stronger/models/submission.dart';

class ResultStore extends SubmissionStore {
  ResultStore(this.record);
  final StudySubmission record;
  @override
  StudySubmission get(String id) => record;
}

Future<void> press(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

void main() {
  for (final label in <String?>['같은 번호', null]) {
    testWidgets('feedback identity uses itemIndex with label $label', (
      tester,
    ) async {
      final seed = InMemoryStudyRepository(withDemoRecords: true);
      final record = seed.submissions
          .get('demo-submission-0')
          .withStatus(
            SubmissionStatus.completed,
            evaluation: ExampleEvaluation(
              summary: '',
              strength: '',
              nextAction: '',
              items: [],
              questions: [
                QuestionEvaluation(
                  itemIndex: 10,
                  itemLabel: label,
                  status: QuestionEvaluationStatus.completed,
                  feedback: firstQuestionEvaluation,
                ),
                QuestionEvaluation(
                  itemIndex: 20,
                  itemLabel: label,
                  status: QuestionEvaluationStatus.completed,
                  feedback: secondQuestionEvaluation,
                ),
              ],
            ),
          );
      final repo = InMemoryStudyRepository(
        submissionStore: ResultStore(record),
      );
      addTearDown(seed.dispose);
      addTearDown(repo.dispose);
      await tester.pumpWidget(
        MaterialApp(
          home: EvaluationPage(repository: repo, id: record.id),
        ),
      );
      final target = find.text('${label ?? '21'}번 문항 피드백 보기');
      await press(tester, label == null ? target : target.last);
      expect(find.text('1. 식 세우기 · 예시'), findsOneWidget);
      expect(find.text('1. 개념 이해 · 예시'), findsNothing);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('unknown item index never opens submission-level feedback', (
    tester,
  ) async {
    final seed = InMemoryStudyRepository(withDemoRecords: true);
    final record = seed.submissions
        .get('demo-submission-0')
        .withStatus(SubmissionStatus.completed, evaluation: generalEvaluation);
    final repo = InMemoryStudyRepository(submissionStore: ResultStore(record));
    addTearDown(seed.dispose);
    addTearDown(repo.dispose);
    await tester.pumpWidget(
      MaterialApp(
        home: FeedbackPage(repository: repo, id: record.id, itemIndex: 999),
      ),
    );
    expect(find.text('1. 개념 이해 · 예시'), findsNothing);
    expect(find.text('1. 식 세우기 · 예시'), findsNothing);
  });

  for (final size in [const Size(320, 568), const Size(390, 844)]) {
    testWidgets('each question opens its own feedback $size', (tester) async {
      await tester.binding.setSurfaceSize(size);
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final seed = InMemoryStudyRepository(withDemoRecords: true);
      final record = seed.submissions
          .get('demo-submission-0')
          .withStatus(
            SubmissionStatus.completed,
            evaluation: generalEvaluation,
          );
      final repo = InMemoryStudyRepository(
        submissionStore: ResultStore(record),
      );
      addTearDown(seed.dispose);
      addTearDown(repo.dispose);
      await tester.pumpWidget(
        MaterialApp(
          home: EvaluationPage(repository: repo, id: record.id),
        ),
      );
      expect(find.text('1번 문항 · 예시'), findsOneWidget);
      expect(find.text('2번 문항 · 예시'), findsOneWidget);
      expect(find.text('등급 B'), findsOneWidget);
      expect(find.text('등급 A'), findsOneWidget);
      expect(find.text('핵심 풀이 근거 · 부분충족'), findsOneWidget);
      await press(tester, find.text('2번 문항 피드백 보기'));
      expect(find.text('1. 식 세우기 · 예시'), findsOneWidget);
      expect(find.text('1. 개념 이해 · 예시'), findsNothing);
      await tester.tap(find.byTooltip('뒤로'));
      await tester.pumpAndSettle();
      await press(tester, find.text('1번 문항 피드백 보기'));
      expect(find.text('1. 개념 이해 · 예시'), findsOneWidget);
      expect(find.text('1. 식 세우기 · 예시'), findsNothing);
      expect(tester.takeException(), isNull);
    });
  }
  testWidgets('failed item has no grade or invented feedback', (tester) async {
    final seed = InMemoryStudyRepository(withDemoRecords: true);
    final original = seed.submissions.get('demo-submission-0');
    const partial = ExampleEvaluation(
      summary: '',
      strength: '',
      nextAction: '',
      items: [],
      questions: [
        QuestionEvaluation(
          itemIndex: 0,
          itemLabel: '1',
          status: QuestionEvaluationStatus.completed,
          grade: 'A',
          feedback: secondQuestionEvaluation,
        ),
        QuestionEvaluation(
          itemIndex: 1,
          itemLabel: '2',
          status: QuestionEvaluationStatus.failed,
          grade: 'C',
          feedback: firstQuestionEvaluation,
        ),
      ],
    );
    final record = original.withStatus(
      SubmissionStatus.completed,
      evaluation: partial,
    );
    final repo = InMemoryStudyRepository(submissionStore: ResultStore(record));
    addTearDown(seed.dispose);
    addTearDown(repo.dispose);
    await tester.pumpWidget(
      MaterialApp(
        home: EvaluationPage(repository: repo, id: record.id),
      ),
    );
    expect(find.text('일부 문항의 평가를 확인하지 못했어요'), findsOneWidget);
    expect(find.text('이 문항은 평가 결과를 확인하지 못했어요.'), findsOneWidget);
    expect(find.text('등급 C'), findsNothing);
    expect(find.text('2번 문항 피드백 보기'), findsNothing);
  });
}
