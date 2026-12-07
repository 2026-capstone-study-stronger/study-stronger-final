import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/data/api_question_repository.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/features/practice/server_practice_pages.dart';
import 'package:study_stronger/models/server_practice.dart';
import 'package:study_stronger/theme/app_theme.dart';

import 'api010_fixtures.dart';

http.Response response(Object value, [int status = 200]) => http.Response(
  jsonEncode(value),
  status,
  headers: {'content-type': 'application/json; charset=utf-8'},
);
const promptPath = '/api/v1/question-runs/$runId/items/$itemId/assets/prompt';
const explanationPath =
    '/api/v1/question-runs/$runId/items/$itemId/assets/explanation';
Map<String, dynamic> bankQuestion() => {
  ...questionJson(integer: true),
  'sourceMetadata': {'schoolYear': 2026, 'number': 1, 'exam': '합성 검증'},
  'assets': [
    {
      'role': 'PROMPT',
      'contentUrl': '/api/v1/questions/$questionId/assets/prompt',
    },
  ],
  'correctRate': null,
};
Map<String, dynamic> pinnedRun({bool complete = false}) {
  final data = runJson(completed: complete, integer: true);
  data['items'] = [
    {
      ...bankQuestion(),
      ...(data['items'] as List).single as Map<String, dynamic>,
      'promptImages': [
        {
          'position': 1,
          'url': '/api/v1/questions/$questionId/versions/legacy/prompt/1',
        },
      ],
      if (complete)
        'explanationImages': [
          {
            'position': 1,
            'url':
                '/api/v1/questions/$questionId/versions/legacy/explanation/1',
          },
        ],
      'assets': [
        {'role': 'PROMPT', 'contentUrl': promptPath},
        if (complete) {'role': 'EXPLANATION', 'contentUrl': explanationPath},
      ],
    },
  ];
  return data;
}

void main() {
  test('typed model separates prompt and explanation assets and keeps unknown rates null', () {
    final run = ServerQuestionRun.fromJson(pinnedRun(complete: true));
    expect(run.items.single.question.promptImages, [promptPath]);
    expect(run.items.single.explanationImages, [explanationPath]);
    expect(run.items.single.question.correctRate, isNull);
  });

  for (final scale in [1.0, 2.0]) {
    testWidgets(
      'B3 linked review pins original images and submission and reveals explanations only after answering at scale $scale',
      (tester) async {
        await tester.binding.setSurfaceSize(const Size(320, 568));
        addTearDown(() => tester.binding.setSurfaceSize(null));
        final calls = <http.Request>[];
        final png = File('test/fixtures/sample-study.png').readAsBytesSync();
        final client = ApiClient(
          config: const ApiConfig(baseUrl: serverBase),
          accessToken: () => 'synthetic-bearer',
          client: MockClient((req) async {
            calls.add(req);
            expect(req.headers['authorization'], 'Bearer synthetic-bearer');
            expect(req.headers['x-study-token'], isNull);
            if (req.url.path.contains('/assets/')) {
              return http.Response.bytes(
                png,
                200,
                headers: {'content-type': 'image/png'},
              );
            }
            if (req.url.path.endsWith('/review-questions')) {
              return response({
                'items': [bankQuestion()],
                'hasMore': false,
                'reviewId': unitId,
              });
            }
            if (req.method == 'POST' &&
                req.url.path.endsWith('/question-runs')) {
              final body = jsonDecode(req.body) as Map;
              expect(body['sourceSubmissionId'], userId);
              expect(body.containsKey('reviewId'), isFalse);
              expect(body['questionIds'], [questionId]);
              expect(body.containsKey('ratingMode'), isFalse);
              return response(pinnedRun());
            }
            if (req.url.path.endsWith('/answers')) {
              return response(pinnedRun(complete: true));
            }
            throw StateError(
              'Unexpected request: ${req.method} ${req.url.path}',
            );
          }),
        );
        addTearDown(client.close);
        final study = InMemoryStudyRepository();
        addTearDown(study.dispose);
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.light,
            builder: (context, child) => MediaQuery(
              data: MediaQuery.of(context)
                  .copyWith(textScaler: TextScaler.linear(scale)),
              child: child!,
            ),
            home: ServerQuestionBankPage(
              repository: ApiQuestionRepository(client),
              study: study,
              sourceSubmissionId: userId,
            ),
          ),
        );
        await tester.pumpAndSettle();
        final open = find.text('정수 단답형 · 풀기 ›');
        await tester.ensureVisible(open);
        await tester.tap(open);
        await tester.pumpAndSettle();
        expect(calls.where((r) => r.url.path == promptPath).length, 1);
        expect(calls.any((r) => r.url.path == explanationPath), isFalse);
        expect(find.text('정답: 5'), findsNothing);
        expect(find.text('연습 · Rating 미반영'), findsOneWidget);
        await tester.ensureVisible(find.byType(TextFormField));
        await tester.enterText(find.byType(TextFormField), '5');
        await tester.pump();
        await tester.ensureVisible(find.text('정답 확인하기'));
        await tester.tap(find.text('정답 확인하기'));
        await tester.pumpAndSettle();
        expect(find.text('정답이에요'), findsOneWidget);
        expect(calls.any((r) => r.url.path == explanationPath), isTrue);
        expect(tester.takeException(), isNull);
      },
    );
  }

  testWidgets('optional coverage failure does not block bank questions', (
    tester,
  ) async {
    final client = ApiClient(
      config: const ApiConfig(baseUrl: serverBase),
      accessToken: () => 'test',
      client: MockClient((req) async {
        if (req.url.path.endsWith('/coverage')) {
          return response({'message': 'not ready'}, 503);
        }
        return response({
          'items': [bankQuestion()],
          'hasMore': false,
        });
      }),
    );
    addTearDown(client.close);
    final study = InMemoryStudyRepository();
    addTearDown(study.dispose);
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light,
        home: ServerQuestionBankPage(
          repository: ApiQuestionRepository(client),
          study: study,
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('정수 단답형 · 풀기 ›'), findsOneWidget);
    expect(find.text('다시 불러오기'), findsNothing);
  });
}
