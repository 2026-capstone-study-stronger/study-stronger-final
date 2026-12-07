import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/study_api.dart';
import 'package:study_stronger/data/api_evaluation_feedback_repository.dart';
import 'package:study_stronger/data/api_submission_repository.dart';
import 'package:study_stronger/data/feedback_repository.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/features/feedback/detailed_feedback_page.dart';
import 'package:study_stronger/features/feedback/feedback_source.dart';
import 'package:study_stronger/features/submissions/evaluation_progress.dart';
import 'package:study_stronger/models/detailed_feedback.dart';
import 'package:study_stronger/models/evaluation_progress.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/theme/app_theme.dart';
import 'package:study_stronger/theme/b3_layout.dart';

Map<String, dynamic> fixture(String name) =>
    jsonDecode(File('assets/examples/$name.json').readAsStringSync());
Map<String, dynamic> item(int index, {bool advisory = false}) {
  final result = fixture('evaluation_result');
  result['evaluation']['itemIndex'] = index;
  if (advisory) {
    result['evaluation']['errors'] = [
      {
        'type': 'REASONING',
        'description': '결론 문장을 덧붙여요.',
        'evidenceBlockIds': ['p1-b1'],
        'advisory': true,
        'omissionKind': 'CONCLUSION_SENTENCE',
      },
    ];
  }
  return {'itemIndex': index, 'status': 'COMPLETED', 'result': result};
}

StudySubmission record() {
  final demo = InMemoryStudyRepository(withDemoRecords: true);
  final seed = demo.submissions.records.first;
  demo.dispose();
  return StudySubmission(
    id: fixture('evaluation_result')['submissionId'],
    session: seed.session,
    title: '합성 검사',
    content: '',
    type: OutputType.solution,
    attachments: [],
    createdAt: DateTime(2026, 11, 26),
    status: SubmissionStatus.analyzing,
    isExample: false,
  );
}

http.Response jsonResponse(Object value) => http.Response(
  jsonEncode(value),
  200,
  headers: {'content-type': 'application/json; charset=utf-8'},
);

void main() {
  test('legacy counts are absent, inconsistent server counts are rejected', () {
    expect(EvaluationCounts.fromJson({}).total, isNull);
    expect(
      () => EvaluationCounts.fromJson({
        'itemCount': 2,
        'processedItemCount': 1,
        'completedItemCount': 2,
      }),
      throwsFormatException,
    );
    expect(
      () => EvaluationCounts.fromJson({'itemCount': 1.5}),
      throwsFormatException,
    );
  });
  test('out of order completed items remain sorted while overall job runs; failure preserves them', () async {
    final seed = record();
    var completed = 1, resultReads = 0, failRead = false, state = 'PROCESSING';
    final store = ApiSubmissionRepository(
      StudyApi(
        ApiClient(
          config: const ApiConfig(baseUrl: 'https://test.invalid/api/v1'),
          client: MockClient((request) async {
            if (request.url.path.endsWith('/status')) {
              return jsonResponse({
                'status': state,
                'stage': 'EVALUATING',
                'itemCount': 4,
                'processedItemCount': completed,
                'completedItemCount': completed,
              });
            }
            if (request.url.path.endsWith('/result')) {
              resultReads++;
              if (failRead) return http.Response('{}', 503);
              return jsonResponse({
                'items': [item(2), if (completed > 1) item(0)],
              });
            }
            return jsonResponse({
              'excludedItems': [
                {
                  'itemLabel': '6',
                  'reason': 'CUT_OFF',
                  'note': '문제 일부가 잘렸어요.',
                  'pages': [1],
                },
              ],
            });
          }),
        ),
      ),
    );
    addTearDown(store.dispose);
    store.publish(seed);
    await store.refreshEvaluation(seed.id);
    expect(store.get(seed.id).status, SubmissionStatus.analyzing);
    expect(store.get(seed.id).evaluation!.questions.single.itemIndex, 2);
    expect(
      store.get(seed.id).excludedItems.single.explanation,
      contains('사진 경계'),
    );
    await store.refreshEvaluation(seed.id);
    expect(resultReads, 1);
    completed = 2;
    failRead = true;
    await store.refreshEvaluation(seed.id);
    expect(store.get(seed.id).evaluation!.questions.length, 1);
    failRead = false;
    await store.refreshEvaluation(seed.id);
    expect(store.get(seed.id).evaluation!.questions.map((q) => q.itemIndex), [
      0,
      2,
    ]);
    state = 'FAILED';
    await store.refreshEvaluation(seed.id);
    expect(store.get(seed.id).status, SubmissionStatus.failed);
    expect(store.get(seed.id).evaluation!.questions.length, 2);
  });
  test('advisory and real errors have distinct mark kinds without modifying grades', () {
    final raw =
        item(0, advisory: true)['result']['evaluation'] as Map<String, dynamic>;
    final feedback = evaluationFeedbackBundle(
      raw,
      0,
      blocks: [
        FeedbackBlock(
          id: 'p1-b1',
          page: 1,
          text: '답은 3',
          bbox: [.1, .1, .3, .2],
        ),
      ],
    ).feedback;
    expect(feedback.marks.single.kind, 'CHECK');
    expect(feedback.diagnoses.single.isAdvisory, isTrue);
    expect(feedback.grade, raw['grade']);
    expect(markColor('CHECK'), isNot(markColor('ERROR')));
  });
  test(
    'optional alternative solution is backwards compatible and verified only',
    () {
      final json = fixture('feedback_live');
      expect(DetailedFeedback.fromJson(json).alternative, isNull);
      json['alternativeSolution'] = {
        'method': '인수분해',
        'whyDifferent': '다른 접근',
        'steps': [
          {'text': r'$x=3$', 'verified': true},
        ],
        'answer': '3',
        'verified': true,
      };
      expect(DetailedFeedback.fromJson(json).alternative!.steps, [r'$x=3$']);
      json['alternativeSolution']['steps'][0]['verified'] = false;
      expect(DetailedFeedback.fromJson(json).alternative, isNull);
      expect(DetailedFeedback.fromJson(json).summary.headline, isNotEmpty);
    },
  );
  for (final scale in [1.0, 2.0]) {
    testWidgets(
      'partial result cards keep pending items disabled at 320px scale $scale',
      (tester) async {
        await tester.binding.setSurfaceSize(const Size(320, 568));
        addTearDown(() => tester.binding.setSurfaceSize(null));
        int? opened;
        final seed = record().withStatus(
          SubmissionStatus.analyzing,
          evaluation: parseResult({
            'items': [item(2)],
          }),
          evaluationCounts: const EvaluationCounts(
            total: 4,
            processed: 1,
            completed: 1,
          ),
        );
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.light,
            home: MediaQuery(
              data: MediaQueryData(
                size: const Size(320, 568),
                textScaler: TextScaler.linear(scale),
              ),
              child: Scaffold(
                body: SingleChildScrollView(
                  child: Padding(
                    padding: const EdgeInsets.all(20),
                    child: EvaluationItemProgress(
                      record: seed,
                      onQuestion: (i) => opened = i,
                    ),
                  ),
                ),
              ),
            ),
          ),
        );
        expect(find.text('채점 중'), findsNWidgets(3));
        await tester.ensureVisible(
          find.byKey(const ValueKey('progress-item-2')),
        );
        await tester.tap(find.byKey(const ValueKey('progress-item-2')));
        expect(opened, 2);
        expect(tester.takeException(), isNull);
      },
    );
  }
  testWidgets(
    'B3 alternative answer stays collapsed until tapped after hints',
    (tester) async {
      final appRepository = InMemoryStudyRepository();
      addTearDown(appRepository.dispose);
      final json = fixture('feedback_live');
      json['alternativeSolution'] = {
        'method': '다른 방법',
        'whyDifferent': '인수분해로 계산해요.',
        'steps': [
          {'text': '검산된 다른 단계', 'verified': true},
        ],
        'answer': '133',
        'verified': true,
      };
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: B3Scope(
            enabled: true,
            repository: appRepository,
            child: DetailedFeedbackPage(
              repository: CallbackFeedbackRepository(
                (_) async =>
                    FeedbackBundle(feedback: DetailedFeedback.fromJson(json)),
              ),
              query: const FeedbackQuery(submissionId: 'fixture', itemIndex: 0),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('검산된 다른 단계'), findsNothing);
      await tester.ensureVisible(find.byKey(const Key('alternative-solution')));
      await tester.tap(find.text('다른 풀이 보기'));
      await tester.pumpAndSettle();
      expect(find.text('검산된 다른 단계'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );
}
