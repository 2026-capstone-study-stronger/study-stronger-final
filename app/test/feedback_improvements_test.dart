import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/history_data.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/data/submission_store.dart';
import 'package:study_stronger/features/history/history_controller.dart';
import 'package:study_stronger/features/submissions/record_pages.dart';
import 'package:study_stronger/models/submission.dart';

Future<void> press(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

class ResultStore extends SubmissionStore {
  ResultStore(this.record);
  final StudySubmission record;
  @override
  StudySubmission get(String id) => record;
}

void main() {
  test(
    'concept evidence uses completed feedback and filters with statistics',
    () {
      final repo = InMemoryStudyRepository(withDemoRecords: true);
      final c = HistoryController(repo);
      addTearDown(c.dispose);
      addTearDown(repo.dispose);
      expect(c.improvementConcepts.length, 2);
      expect(c.improvementConcepts.first.submission.id, 'demo-submission-0');
      expect(
        c.improvementConcepts.first.feedback.conceptCode,
        'MATH-2022-CAL1-DIFF-001',
      );
      expect(c.improvementConcepts.last.submission.id, 'demo-submission-1');
      c.setType(OutputType.solution);
      expect(c.improvementConcepts.single.feedback.conceptName, '등비수열과 합');
      expect(c.improvementConcepts.single.submission.id, 'demo-submission-1');
      final future = HistoryController(
        repo,
        today: DateTime.now().add(const Duration(days: 40)),
      );
      addTearDown(future.dispose);
      expect(future.improvementConcepts, isEmpty);
      future.setPeriod(false);
      expect(future.improvementConcepts.length, 2);
      final entry = historyEntries(repo).firstWhere(
        (e) => e.submission?.status == SubmissionStatus.insufficient,
      );
      expect(conceptEvidence([entry]), isEmpty);
    },
  );

  for (final size in [const Size(390, 844), const Size(320, 568)]) {
    testWidgets(
      'statistics evidence opens correct record and feedback, returns to statistics $size',
      (tester) async {
        await tester.binding.setSurfaceSize(size);
        addTearDown(() => tester.binding.setSurfaceSize(null));
        final repo = InMemoryStudyRepository(withDemoRecords: true);
        addTearDown(repo.dispose);
        await tester.pumpWidget(
          MaterialApp(home: HistoryPage(repository: repo)),
        );
        await press(
          tester,
          find.byKey(const ValueKey('history-tab-statistics')),
        );
        expect(find.text('보완이 필요한 개념'), findsOneWidget);
        await press(
          tester,
          find.byKey(const ValueKey('concept-evidence-demo-submission-1-0')),
        );
        expect(find.text('등비수열 풀이 · 예시'), findsOneWidget);
        expect(
          find.text('보완해보기: 공비가 1일 때의 합과 그 외의 합 공식을 각각 적어보세요.'),
          findsOneWidget,
        );
        expect(find.textContaining('두 점 사이의 간격'), findsNothing);
        await press(tester, find.text('1. 등비수열의 합 적용 조건'));
        expect(find.textContaining('보완해보기:'), findsNothing);
        await press(tester, find.text('2. 등호와 기호 표기'));
        expect(find.textContaining('보완해보기:'), findsOneWidget);
        await tester.tap(find.byTooltip('뒤로'));
        await tester.pumpAndSettle();
        expect(find.text('보완이 필요한 개념'), findsOneWidget);
        expect(find.text('학습 통계'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  }

  testWidgets('summary omits missing improvement without inventing criticism', (
    tester,
  ) async {
    final seeded = InMemoryStudyRepository(withDemoRecords: true);
    final original = seeded.submissions.get('demo-submission-0');
    final record = original.withStatus(
      SubmissionStatus.completed,
      evaluation: const ExampleEvaluation(
        summary: '좋은 풀이 예시',
        strength: '조건과 근거를 빠짐없이 설명했어요.',
        nextAction: '배운 개념을 다른 예시에 적용해보세요.',
        items: [],
      ),
    );
    final repo = InMemoryStudyRepository(submissionStore: ResultStore(record));
    addTearDown(seeded.dispose);
    addTearDown(repo.dispose);
    await tester.pumpWidget(
      MaterialApp(
        home: EvaluationPage(repository: repo, id: record.id),
      ),
    );
    expect(find.text('잘한 점'), findsOneWidget);
    expect(find.text('보완할 점'), findsNothing);
    expect(find.text('다음에 할 일'), findsOneWidget);
    expect(find.text('조건과 근거를 빠짐없이 설명했어요.'), findsOneWidget);
  });
}
