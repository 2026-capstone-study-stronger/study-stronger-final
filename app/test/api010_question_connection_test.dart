import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/data/api_question_repository.dart';
import 'package:study_stronger/features/practice/server_practice_controller.dart';
import 'package:study_stronger/models/server_practice.dart';

import 'api010_fixtures.dart';

http.Response json(Object value, [int status = 200]) => http.Response(
  jsonEncode(value),
  status,
  headers: {'content-type': 'application/json; charset=utf-8'},
);

ApiQuestionRepository repository(
  Future<http.Response> Function(http.Request) handler,
) {
  final client = ApiClient(
    client: MockClient(handler),
    config: const ApiConfig(baseUrl: serverBase),
    accessToken: () => 'test-service',
  );
  addTearDown(client.close);
  return ApiQuestionRepository(client);
}

void main() {
  test(
    'public questions use UUID filters, pagination and actual choice IDs',
    () async {
      final repo = repository((r) async {
        expect(r.url.path, '/api/v1/questions');
        expect(r.url.queryParameters, {
          'limit': '10',
          'offset': '20',
          'subjectId': userId,
          'unitId': unitId,
        });
        expect(r.headers['authorization'], 'Bearer test-service');
        expect(r.headers['x-study-token'], isNull);
        return json({
          'items': [questionJson()],
          'hasMore': false,
        });
      });
      final page = await repo.questions(
        subjectId: userId,
        unitId: unitId,
        limit: 10,
        offset: 20,
      );
      expect(page.items.single.choices.first.id, 'option-five');
      expect(page.hasMore, false);
    },
  );

  test('run creation and choice grading match 0.10 request names', () async {
    final repo = repository((r) async {
      expect(r.method, 'POST');
      if (r.url.path.endsWith('/answers')) {
        expect(r.url.path, '/api/v1/question-runs/$runId/answers');
        expect(jsonDecode(r.body), {
          'answers': [
            {'itemId': itemId, 'answer': 'option-five'},
          ],
        });
        return json(runJson(completed: true));
      }
      expect(jsonDecode(r.body), {
        'clientRequestId': userId,
        'questionIds': [questionId],
      });
      return json(runJson());
    });
    final run = await repo.startRun(
      clientRequestId: userId,
      questionIds: [questionId],
    );
    final result = await repo.submit(run, {itemId: 'option-five'});
    expect(result.items.single.isCorrect, true);
    expect(result.ratingStatus, 'NOT_CONFIGURED');
    expect(result.items.single.explanation, isNotEmpty);
  });

  test('bad choice index, integer formulas, partial/mismatched answers do not send', () async {
    var sent = 0;
    final repo = repository((r) async {
      sent++;
      return json({});
    });
    final run = ServerQuestionRun.fromJson(runJson());
    for (final answers in [
      <String, String>{},
      {itemId: '1'},
      {questionId: 'option-five'},
    ]) {
      await expectLater(repo.submit(run, answers), throwsA(isA<ApiFailure>()));
    }
    final integerRun = ServerQuestionRun.fromJson(runJson(integer: true));
    await expectLater(
      repo.submit(integerRun, {itemId: '1/2'}),
      throwsA(isA<ApiFailure>()),
    );
    expect(sent, 0);
  });

  test('an uncertain create retries with the same request ID', () async {
    final ids = <String>[];
    final repo = repository((r) async {
      ids.add((jsonDecode(r.body) as Map)['clientRequestId'] as String);
      if (ids.length == 1) throw http.ClientException('offline');
      return json(runJson());
    });
    final controller = ServerPracticeController(repo, [questionId]);
    addTearDown(controller.dispose);
    await controller.start();
    expect(controller.error, isNotNull);
    await controller.start();
    expect(ids.length, 2);
    expect(ids.toSet().length, 1);
    expect(controller.run!.id, runId);
  });

  test(
    'uncertain answers freeze edits; read back or resend exactly the same body',
    () async {
      final bodies = <String>[];
      final repo = repository((r) async {
        if (r.url.path.endsWith('/answers')) {
          bodies.add(r.body);
          if (bodies.length == 1) throw http.ClientException('offline');
          return json(runJson(completed: true));
        }
        return json(runJson());
      });
      final controller = ServerPracticeController(repo, [questionId]);
      addTearDown(controller.dispose);
      await controller.start();
      controller.answer(itemId, 'option-five');
      await controller.submit();
      expect(controller.error, isNotNull);
      controller.answer(itemId, 'option-six');
      expect(controller.answers[itemId], 'option-five');
      await controller.reload();
      await controller.submit();
      expect(controller.completed, true);
      expect(bodies.length, 2);
      expect(bodies.toSet().length, 1);
    },
  );

  test(
    'review schedules are read, not invented completed tasks or XP',
    () async {
      final repo = repository((r) async {
        expect(r.method, 'GET');
        expect(r.url.path, '/api/v1/reviews');
        expect(r.url.queryParameters, {'limit': '50', 'offset': '0'});
        return json({
          'items': [
            {
              'reviewId': runId,
              'conceptId': 'MATH-2022-CAL1-DIF-001',
              'conceptName': '미분계수',
              'dueAt': '2035-01-03T00:00:00Z',
              'status': 'SCHEDULED',
              'stageIndex': 1,
              'policyVersion': 'test-policy',
            },
          ],
          'hasMore': false,
        });
      });
      expect((await repo.reviews()).items.single.conceptName, '미분계수');
    },
  );

  test(
    'rated retries freeze both payloads and consume the stored zero-delta result',
    () async {
      final starts = <String>[], answers = <String>[];
      final repo = repository((r) async {
        expect(r.headers['authorization'], 'Bearer test-service');
        final isStart = r.url.path == '/api/v1/question-runs';
        if (!isStart) {
          expect(r.url.path, '/api/v1/question-runs/$runId/answers');
        }
        final writes = isStart ? starts : answers;
        writes.add(r.body);
        if (writes.length == 1) throw http.ClientException('response lost');
        return json({
          ...ratedRunJson(completed: !isStart, delta: 0),
          'reused': true,
        });
      });
      final ids = [questionId, otherQuestionId];
      final c = ServerPracticeController(repo, ids, rated: true);
      addTearDown(c.dispose);
      await c.start();
      ids.clear();
      await c.reload();
      expect(starts, hasLength(2));
      expect(starts.last, starts.first);
      expect(jsonDecode(starts.last), {
        'clientRequestId': c.requestId,
        'questionIds': [questionId, otherQuestionId],
        'ratingMode': 'RATED',
      });
      c.answer(itemId, '-12');
      c.answer(otherItemId, '7');
      await c.submit();
      c.answer(itemId, '8');
      await c.submit();
      expect(answers, hasLength(2));
      expect(answers.last, answers.first);
      expect(jsonDecode(answers.last), {
        'answers': [
          {'itemId': itemId, 'answer': '-12'},
          {'itemId': otherItemId, 'answer': '7'},
        ],
      });
      expect(c.completed, isTrue);
      expect(
        c.run!.items.first.ratingResult!.label,
        'Rating 반영 완료 · 1000 → 1000점 (0점 · 점수 변동 없음)',
      );
      expect(c.run!.items.last.ratingResult!.reason, 'ALREADY_ATTEMPTED');
    },
  );

  test(
    'rated 422 retains editable answers; a final-answer conflict reads the same run',
    () async {
      final paths = <String>[];
      final repo = repository((r) async {
        paths.add('${r.method} ${r.url.path}');
        if (r.method == 'GET') return json(ratedRunJson(completed: true));
        if (paths.length == 1) return json(ratedRunJson());
        return paths.length == 2
            ? json({
                'detail': {'errorCode': 'INTEGER_ANSWER_REQUIRED'},
              }, 422)
            : json({
                'detail': {'errorCode': 'ANSWERS_ALREADY_FINAL'},
              }, 409);
      });
      final c = ServerPracticeController(repo, [
        questionId,
        otherQuestionId,
      ], rated: true);
      addTearDown(c.dispose);
      await c.start();
      c.answer(itemId, '0');
      c.answer(otherItemId, '7');
      await c.submit();
      expect(c.error, contains('정수'));
      expect(c.submitted, isFalse);
      expect(c.answers[otherItemId], '7');
      c.answer(itemId, '5');
      await c.submit();
      expect(paths, [
        'POST /api/v1/question-runs',
        'POST /api/v1/question-runs/$runId/answers',
        'POST /api/v1/question-runs/$runId/answers',
        'GET /api/v1/question-runs/$runId',
      ]);
      expect(c.completed, isTrue);
      expect(c.run!.items.first.ratingResult!.after, 1018);
    },
  );

  test(
    'recall answers use questionNo and remain submitted, not locally graded',
    () async {
      final recall = {
        'recallId': runId,
        'status': 'READY',
        'questions': [
          {
            'questionNo': 1,
            'question': '배운 개념을 설명해보세요.',
            'answer': null,
            'isCorrect': null,
            'feedback': null,
          },
        ],
      };
      final repo = repository((r) async {
        if (r.method == 'POST') {
          expect(r.url.path, '/api/v1/recalls/$runId/answers');
          expect(jsonDecode(r.body), {
            'answers': [
              {'questionNo': 1, 'answer': '답변'},
            ],
          });
          return json({...recall, 'status': 'SUBMITTED'});
        }
        return json(recall);
      });
      final data = await repo.recall(runId);
      final submitted = await repo.submitRecall(data, {1: '답변'});
      expect(submitted.status, 'SUBMITTED');
      expect(submitted.questions.single.isCorrect, isNull);
    },
  );

  test(
    '404 never falls back to dev routes, demo or an invented result',
    () async {
      var requests = 0;
      final repo = repository((r) async {
        requests++;
        expect(r.url.path, '/api/v1/questions');
        return json({'errorCode': 'NOT_FOUND'}, 404);
      });
      await expectLater(repo.questions(), throwsA(isA<ApiFailure>()));
      expect(requests, 1);
    },
  );

  test(
    'all readback and reference routes use the public 0.10 namespace',
    () async {
      final paths = <String>[];
      final repo = repository((r) async {
        paths.add(r.url.path);
        if (r.url.path.endsWith('/learning-references')) {
          return json({'items': []});
        }
        if (r.url.path == '/api/v1/question-runs') {
          return json({
            'items': [runJson()],
            'hasMore': false,
          });
        }
        if (r.url.path == '/api/v1/recalls') {
          return json({'items': [], 'hasMore': false});
        }
        if (r.url.path.contains('/question-runs/')) return json(runJson());
        return json(questionJson());
      });
      await repo.question(questionId);
      await repo.runs();
      await repo.run(runId);
      await repo.learningReferences(questionId);
      await repo.recalls();
      expect(paths, [
        '/api/v1/questions/$questionId',
        '/api/v1/question-runs',
        '/api/v1/question-runs/$runId',
        '/api/v1/questions/$questionId/learning-references',
        '/api/v1/recalls',
      ]);
    },
  );
}
