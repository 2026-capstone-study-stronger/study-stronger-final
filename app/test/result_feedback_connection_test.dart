import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/api/study_api.dart';
import 'package:study_stronger/data/api_evaluation_feedback_repository.dart';
import 'package:study_stronger/data/api_study_repository.dart';
import 'package:study_stronger/data/api_submission_repository.dart';
import 'package:study_stronger/data/feedback_repository.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/features/feedback/detailed_feedback_page.dart';
import 'package:study_stronger/features/submissions/record_pages.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/theme/app_theme.dart';
import 'package:study_stronger/main_result_feedback_preview.dart' as preview;

Map<String, dynamic> fixture(String name) =>
    jsonDecode(File('assets/examples/$name.json').readAsStringSync())
        as Map<String, dynamic>;
final resultId = fixture('evaluation_result')['submissionId'] as String;
final query = FeedbackQuery(submissionId: resultId, itemIndex: 0);
http.Response jsonResponse(Object value, [int status = 200]) => http.Response(
  jsonEncode(value),
  status,
  headers: {'content-type': 'application/json; charset=utf-8'},
);

StudyApi fakeApi({
  Map<String, dynamic>? result,
  Map<String, dynamic>? transcription,
  List<http.Request>? requests,
  bool imageAvailable = false,
  int resultStatus = 200,
  int transcriptionStatus = 200,
}) => StudyApi(
  ApiClient(
    config: const ApiConfig(
      baseUrl: 'http://localhost/api/v1',
      developmentToken: 'test-token',
    ),
    client: MockClient((r) async {
      requests?.add(r);
      if (r.url.path.endsWith('/result')) {
        return jsonResponse(
          result ?? fixture('evaluation_result'),
          resultStatus,
        );
      }
      if (r.url.path.endsWith('/transcription')) {
        return jsonResponse(
          transcription ?? fixture('evaluation_transcription'),
          transcriptionStatus,
        );
      }
      if (imageAvailable && r.url.path.endsWith('/image')) {
        return http.Response.bytes(
          File('test/fixtures/sample-study.png').readAsBytesSync(),
          200,
        );
      }
      return jsonResponse({}, 404);
    }),
  ),
);

Map<String, dynamic> arrayResult(List<Map<String, dynamic>> rawItems) => {
  'submissionId': resultId,
  'contractVersion': 'AI_20261027',
  'status': 'COMPLETED',
  'items': [
    for (final raw in rawItems)
      {
        'itemIndex': raw['evaluation']['itemIndex'],
        'attemptNo': 1,
        'status': 'COMPLETED',
        'result': raw,
      },
  ],
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  testWidgets(
    'offline preview starts with bundled assets and stays explicitly labelled',
    (tester) async {
      await tester.runAsync(preview.main);
      await tester.pumpAndSettle();
      expect(find.text('서버 응답 연결 예시 · 실제 서버 호출/AI 분석이 아닙니다.'), findsOneWidget);
      final open = find.text('1번 문항 피드백 보기');
      await tester.ensureVisible(open);
      await tester.tap(open);
      await tester.pumpAndSettle();
      expect(
        find.text('서버 응답 형식으로 연결한 화면 예시입니다. 실제 제출물의 AI 분석 결과가 아니에요.'),
        findsOneWidget,
      );
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );
  test('real adapter uses only authenticated reads, preserves grading and decoded image size', () async {
    final requests = <http.Request>[];
    final api = fakeApi(requests: requests, imageAvailable: true);
    addTearDown(api.client.close);
    final b = (await ApiEvaluationFeedbackRepository(api).load(query))!;
    expect(b.isExample, isFalse);
    expect(b.feedback.grade, 'B');
    expect(b.feedback.needsReview, isTrue);
    expect(b.feedback.hints, isEmpty);
    expect(b.feedback.model, isNull);
    expect(b.feedback.similarQuestions, isEmpty);
    expect(b.evaluationDetails!.criteria.length, 3);
    expect(
      b.evaluationDetails!.concepts.single.code,
      'MATH-2022-CAL1-DIFF-006',
    );
    expect(b.feedback.marks.single.blockId, 'p1-b3');
    expect(b.pages.single.width, greaterThan(0));
    expect(b.pages.single.isIllustration, isFalse);
    expect(b.sourceNotice, isNull);
    expect(requests.map((r) => r.url.path), [
      '/api/v1/submissions/$resultId/result',
      '/api/v1/submissions/$resultId/transcription',
      '/api/v1/submissions/$resultId/pages/1/image',
    ]);
    expect(
      requests.every(
        (r) =>
            r.method == 'GET' &&
            r.headers['X-Study-Local'] == '1' &&
            r.headers['X-Study-Token'] == 'test-token',
      ),
      isTrue,
    );
  });
  test('same display label selects by itemIndex and never borrows another question blocks', () async {
    final first = fixture('evaluation_result'),
        second = fixture('evaluation_result');
    first['evaluation']['itemLabel'] = '중복';
    second['evaluation']['itemIndex'] = 1;
    second['evaluation']['itemLabel'] = '중복';
    second['evaluation']['feedback'] = '두 번째 풀이의 실제 응답';
    final t = fixture('evaluation_transcription');
    t['items'].add({
      'itemLabel': '중복',
      'printedBlocks': [],
      'studentBlocks': [
        {
          'blockId': 'p1-b9',
          'page': 1,
          'content': '두 번째 풀이',
          'bbox': [.1, .1, .5, .3],
        },
      ],
    });
    second['evaluation']['errors'][0]['evidenceBlockIds'] = ['p1-b9', 'p1-b3'];
    final api = fakeApi(result: arrayResult([first, second]), transcription: t);
    addTearDown(api.client.close);
    final b = (await ApiEvaluationFeedbackRepository(api)
        .load(FeedbackQuery(submissionId: resultId, itemIndex: 1)))!;
    expect(b.feedback.itemIndex, 1);
    expect(b.itemLabel, '중복');
    expect(b.feedback.summary.headline, '두 번째 풀이의 실제 응답');
    expect(b.blocks.map((b) => b.id), ['p1-b9']);
    expect(b.feedback.marks.single.blockId, 'p1-b9');
    expect(b.feedback.diagnoses.single.quote, '두 번째 풀이');
  });
  test('duplicate indexes, nested identity mismatch and wrong submission are rejected', () async {
    final first = fixture('evaluation_result');
    for (final data in [
      arrayResult([first, first]),
      {...first, 'submissionId': 'other'},
      {
        'submissionId': resultId,
        'contractVersion': 'AI_20261027',
        'items': [
          {
            'itemIndex': 0,
            'status': 'COMPLETED',
            'result': {
              ...first,
              'evaluation': {...first['evaluation'], 'itemIndex': 1},
            },
          },
        ],
      },
    ]) {
      final api = fakeApi(result: data);
      addTearDown(api.client.close);
      await expectLater(
        ApiEvaluationFeedbackRepository(api).load(query),
        throwsFormatException,
      );
    }
  });
  test('stale transcription never overlays current image, image failure preserves text', () async {
    final t = fixture('evaluation_transcription');
    t['version'] = 3;
    final requests = <http.Request>[];
    final stale = fakeApi(transcription: t, requests: requests);
    addTearDown(stale.client.close);
    final b = (await ApiEvaluationFeedbackRepository(stale).load(query))!;
    expect(b.feedback.grade, 'B');
    expect(b.blocks, isEmpty);
    expect(b.feedback.marks, isEmpty);
    expect(requests.length, 2);
    expect(b.sourceNotice, contains('버전'));
    final failed = fakeApi();
    addTearDown(failed.client.close);
    final noImage = (await ApiEvaluationFeedbackRepository(failed)
        .load(query))!;
    expect(noImage.pages, isEmpty);
    expect(noImage.blocks, isNotEmpty);
    expect(noImage.feedback.grade, 'B');
    expect(noImage.sourceNotice, contains('이미지'));
  });
  test(
    'not ready is empty, transport rejection fails, no sample fallback',
    () async {
      final absent = fakeApi(
        result: {
          'detail': {'errorCode': 'RESULT_NOT_READY'},
        },
        resultStatus: 409,
      );
      addTearDown(absent.client.close);
      expect(await ApiEvaluationFeedbackRepository(absent).load(query), isNull);
      final denied = fakeApi(resultStatus: 401);
      addTearDown(denied.client.close);
      await expectLater(
        ApiEvaluationFeedbackRepository(denied).load(query),
        throwsA(isA<ApiFailure>()),
      );
      final missing = fakeApi(result: arrayResult([]));
      addTearDown(missing.client.close);
      expect(
        await ApiEvaluationFeedbackRepository(missing).load(query),
        isNull,
      );
    },
  );
  test(
    'grading parser accepts both persisted single result and item array',
    () {
      final raw = fixture('evaluation_result');
      expect(parseResult(raw).questions.single.itemIndex, 0);
      expect(
        parseResult(arrayResult([raw])).questions.single.feedback!.strength,
        raw['evaluation']['feedbackSummary']['strength'],
      );
    },
  );
  testWidgets(
    'failed result read retries GET only and does not request another evaluation',
    (tester) async {
      var reads = 0;
      final methods = <String>[];
      final api = StudyApi(
        ApiClient(
          client: MockClient((request) async {
            methods.add(request.method);
            if (request.url.path.endsWith('/result')) {
              reads++;
              return reads == 1
                  ? jsonResponse({}, 503)
                  : jsonResponse(fixture('evaluation_result'));
            }
            return jsonResponse({}, 404);
          }),
        ),
      );
      addTearDown(api.client.close);
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: DetailedFeedbackPage(
            repository: ApiEvaluationFeedbackRepository(api),
            query: query,
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('첨삭을 불러오지 못했어요'), findsOneWidget);
      await tester.tap(find.text('다시 불러오기'));
      await tester.pumpAndSettle();
      expect(find.text('1번 문항의 피드백'), findsOneWidget);
      expect(reads, 2);
      expect(methods.every((m) => m == 'GET'), isTrue);
      expect(tester.takeException(), isNull);
    },
  );
  testWidgets(
    'a missing second page remains selectable and shows its own transcription',
    (tester) async {
      final t = fixture('evaluation_transcription');
      t['pages'].add({...t['pages'][0], 'page': 2});
      t['items'][0]['studentBlocks'].add({
        'blockId': 'p2-b1',
        'page': 2,
        'content': '두 번째 쪽의 풀이',
        'bbox': [.1, .1, .5, .3],
      });
      final api = fakeApi(transcription: t);
      addTearDown(api.client.close);
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: DetailedFeedbackPage(
            repository: ApiEvaluationFeedbackRepository(api),
            query: query,
          ),
        ),
      );
      await tester.pumpAndSettle();
      final page = find.text('2쪽');
      await tester.ensureVisible(page);
      await tester.tap(page);
      await tester.pumpAndSettle();
      expect(find.text('두 번째 쪽의 풀이'), findsOneWidget);
      expect(find.byKey(const ValueKey('source-text-p1-b3')), findsNothing);
      expect(tester.takeException(), isNull);
    },
  );
  for (final size in [const Size(320, 568), const Size(390, 844)]) {
    testWidgets(
      'actual result opens matching new feedback and returns to same result at $size',
      (tester) async {
        await tester.binding.setSurfaceSize(size);
        addTearDown(() => tester.binding.setSurfaceSize(null));
        final api = fakeApi();
        final repo = ApiStudyRepository(api);
        addTearDown(repo.dispose);
        final seed = InMemoryStudyRepository(withDemoRecords: true);
        addTearDown(seed.dispose);
        repo.submissions.publish(
          StudySubmission(
            id: resultId,
            session: seed.sessions.first,
            title: '실제 응답 연결 시험',
            content: '',
            type: OutputType.solution,
            attachments: [],
            createdAt: DateTime.now(),
            status: SubmissionStatus.completed,
            evaluation: parseResult(fixture('evaluation_result')),
            isExample: false,
          ),
        );
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.light,
            home: EvaluationPage(repository: repo, id: resultId),
          ),
        );
        final open = find.text('1번 문항 피드백 보기');
        await tester.ensureVisible(open);
        await tester.tap(open);
        await tester.pumpAndSettle();
        expect(find.byType(DetailedFeedbackPage), findsOneWidget);
        expect(find.text('1번 문항의 피드백'), findsOneWidget);
        expect(find.text('첨삭 화면 예시'), findsNothing);
        expect(find.textContaining('모의 HTTP'), findsNothing);
        expect(find.text('확인이 필요한 첨삭'), findsOneWidget);
        final evidence = find.text('근거가 된 풀이 보기').first;
        await tester.ensureVisible(evidence);
        await tester.tap(evidence);
        await tester.pumpAndSettle();
        expect(find.byKey(const ValueKey('source-text-p1-b3')), findsOneWidget);
        final back = find.text('평가 결과로 돌아가기');
        await tester.ensureVisible(back);
        await tester.tap(back);
        await tester.pumpAndSettle();
        expect(find.byType(EvaluationPage), findsOneWidget);
        expect(find.text('실제 응답 연결 시험'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  }
}
