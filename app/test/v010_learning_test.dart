import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/api/study_api.dart';
import 'package:study_stronger/data/api_learning_repository.dart';
import 'package:study_stronger/data/api_study_repository.dart';
import 'package:study_stronger/features/auth/b3_app.dart';
import 'package:study_stronger/features/review/session_review_controller.dart';
import 'package:study_stronger/features/review/session_review_page.dart';
import 'package:study_stronger/models/learning_context.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/theme/app_theme.dart';

import 'api010_fixtures.dart';

http.Response json(Object data, [int code = 200]) => http.Response(
  jsonEncode(data),
  code,
  headers: {'content-type': 'application/json; charset=utf-8'},
);
Map<String, dynamic> contextJson([String id = runId]) => {
  'sessionId': id,
  'status': 'NOT_CLASSIFIED',
  'concepts': [],
  'submissions': [],
  'learningItems': [],
  'masteryInferred': false,
};
Map<String, dynamic> candidatesJson({String id = runId, int count = 0}) => {
  'sessionId': id,
  'classificationStatus': 'NOT_CLASSIFIED',
  'availableCount': count,
  'items': [],
  'counts': {'EASY': 0, 'MEDIUM': 0, 'HARD': 0, 'UNKNOWN': 0},
};
ApiClient clientFor(Future<http.Response> Function(http.Request) handler) {
  final client = ApiClient(
    config: const ApiConfig(baseUrl: serverBase),
    accessToken: () => 'fake-token',
    client: MockClient(handler),
  );
  addTearDown(client.close);
  return client;
}

class StudyFixture extends ApiStudyRepository {
  StudyFixture(super.api);
  @override
  final sessions = [
    StudySession(
      id: runId,
      subject: StudySubject(id: unitId, name: '미적분Ⅰ', units: []),
      units: const [],
      startedAt: DateTime(2026, 11, 13),
      endedAt: DateTime(2026, 11, 13),
      studyDuration: Duration.zero,
      totalDuration: Duration.zero,
      timeMeasured: false,
    ),
  ];
}

void main() {
  testWidgets(
    '0.9 entry offers only shared development access and never calls guest API',
    (tester) async {
      var guestCalls = 0;
      String? enteredName;
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: WelcomePage(
            preview: false,
            onServiceGuest: () => guestCalls++,
            onEnter: (profile) => enteredName = profile.nickname,
          ),
        ),
      );
      expect(find.text('게스트로 체험하기'), findsNothing);
      final action = find.text('기존 개발 서버로 계속하기');
      expect(action, findsOneWidget);
      await tester.ensureVisible(action);
      await tester.tap(action);
      await tester.pumpAndSettle();
      expect(guestCalls, 0);
      expect(enteredName, '개발 사용자');
    },
  );
  test(
    'review filters send repeated conceptKeys query values and validated UUIDs',
    () async {
      final api = ApiLearningRepository(
        clientFor((r) async {
          expect(r.url.path, '/api/v1/sessions/$runId/review-candidates');
          expect(r.url.queryParametersAll['conceptKeys'], ['CAL-A', 'CAL-B']);
          expect(r.url.queryParameters['difficulty'], 'HARD');
          return json(candidatesJson());
        }),
      );
      final value = await api.candidates(
        runId,
        difficulty: ReviewDifficulty.hard,
        conceptKeys: ['CAL-A', 'CAL-B'],
      );
      expect(value.availableCount, 0);
    },
  );

  test(
    'unclassified scope and empty candidates disable run generation',
    () async {
      var posts = 0;
      final api = ApiLearningRepository(
        clientFor((r) async {
          if (r.method == 'POST') posts++;
          return json(
            r.url.path.endsWith('/learning-context')
                ? contextJson()
                : candidatesJson(),
          );
        }),
      );
      final controller = SessionReviewController(api);
      addTearDown(controller.dispose);
      await controller.select(runId, ReviewDifficulty.all);
      expect(controller.context!.status, 'NOT_CLASSIFIED');
      expect(controller.canStart, false);
      expect(await controller.start(), isNull);
      expect(posts, 0);
    },
  );

  test('server-selected review creation preserves UUID and request after network loss', () async {
    final bodies = <String>[];
    final api = ApiLearningRepository(
      clientFor((r) async {
        if (r.method == 'POST') {
          bodies.add(r.body);
          if (bodies.length == 1) throw http.ClientException('offline');
          return json(runJson());
        }
        return json(
          r.url.path.endsWith('/learning-context')
              ? contextJson()
              : candidatesJson(count: 2),
        );
      }),
    );
    final controller = SessionReviewController(api);
    addTearDown(controller.dispose);
    await controller.select(runId, ReviewDifficulty.easy);
    expect(await controller.start(), isNull);
    await controller.select(itemId, ReviewDifficulty.hard);
    expect(controller.sessionId, runId);
    expect((await controller.start())!.id, runId);
    expect(bodies.toSet().length, 1);
    final body = jsonDecode(bodies.first) as Map;
    expect(body['sessionId'], runId);
    expect(body['difficulty'], 'EASY');
    expect(body['count'], 2);
    expect(body.containsKey('questionIds'), false);
  });

  test(
    'a late previous session response cannot replace the current selection',
    () async {
      final gate = Completer<void>();
      final api = ApiLearningRepository(
        clientFor((r) async {
          final id = r.url.path.contains(runId) ? runId : itemId;
          if (id == runId) await gate.future;
          return json(
            r.url.path.endsWith('/learning-context')
                ? contextJson(id)
                : candidatesJson(id: id),
          );
        }),
      );
      final controller = SessionReviewController(api);
      addTearDown(controller.dispose);
      final old = controller.select(runId, ReviewDifficulty.all);
      await controller.select(itemId, ReviewDifficulty.all);
      gate.complete();
      await old;
      expect(controller.context!.sessionId, itemId);
    },
  );

  test(
    'recall generation/evaluation/result and classification use latest paths',
    () async {
      final paths = <String>[];
      final recall = {'recallId': runId, 'status': 'READY', 'questions': []};
      final api = ApiLearningRepository(
        clientFor((r) async {
          paths.add('${r.method} ${r.url.path}');
          if (r.url.path.endsWith('/recalls')) {
            expect(jsonDecode(r.body), {
              'clientRequestId': itemId,
              'sessionId': runId,
            });
            return json(recall, 201);
          }
          return json(r.url.path.endsWith('/result') ? recall : {});
        }),
      );
      await api.createRecall(requestId: itemId, sessionId: runId);
      await api.evaluateRecall(runId);
      await api.recallResult(runId);
      await api.classification(itemId);
      expect(paths, [
        'POST /api/v1/recalls',
        'POST /api/v1/recalls/$runId/evaluate',
        'GET /api/v1/recalls/$runId/result',
        'GET /api/v1/learning-classifications/$itemId',
      ]);
    },
  );

  for (final entry in {
    'LEARNING_CONTEXT_NOT_READY': '학습 자료의 범위 분류',
    'AI_NOT_CONFIGURED': 'AI 평가 연결 전',
  }.entries) {
    test(
      '${entry.key} is actionable and never automatically resubmitted',
      () async {
        var calls = 0;
        final client = clientFor((r) async {
          calls++;
          return json({'errorCode': entry.key}, 503);
        });
        await expectLater(
          client.request('POST', '/recalls', body: {}),
          throwsA(
            isA<ApiFailure>().having(
              (e) => e.message,
              'message',
              contains(entry.value),
            ),
          ),
        );
        expect(calls, 1);
      },
    );
  }

  testWidgets('0.10 entry never offers legacy development access', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light,
        home: WelcomePage(
          preview: false,
          allowLegacyConnection: false,
          onEnter: (_) {},
        ),
      ),
    );
    expect(find.text('기존 개발 서버로 계속하기'), findsNothing);
    expect(find.text('게스트로 체험하기'), findsOneWidget);
  });

  for (final scale in [1.0, 2.0]) {
    testWidgets(
      'empty session review displays classification wait at text scale $scale',
      (tester) async {
        await tester.binding.setSurfaceSize(const Size(320, 568));
        addTearDown(() => tester.binding.setSurfaceSize(null));
        final client = clientFor(
          (r) async => json(
            r.url.path.endsWith('/learning-context')
                ? contextJson()
                : candidatesJson(),
          ),
        );
        final repo = StudyFixture(StudyApi(client));
        addTearDown(repo.dispose);
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.light,
            builder: (_, child) => MediaQuery(
              data: MediaQueryData(textScaler: TextScaler.linear(scale)),
              child: child!,
            ),
            home: SessionReviewPage(repository: repo),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('학습 범위 분류 대기 중'), findsOneWidget);
        expect(find.text('제공 가능한 복습 문항 0개'), findsOneWidget);
        expect(
          tester
              .widget<InkWell>(find.widgetWithText(InkWell, '복습 문제 시작하기'))
              .onTap,
          isNull,
        );
        expect(tester.takeException(), isNull);
      },
    );
  }
}
