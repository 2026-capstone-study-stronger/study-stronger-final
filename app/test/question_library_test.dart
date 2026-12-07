import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/api/study_api.dart';
import 'package:study_stronger/data/api_study_repository.dart';
import 'package:study_stronger/data/api_question_repository.dart';
import 'package:study_stronger/data/question_repository.dart';
import 'package:study_stronger/features/questions/question_library_controller.dart';
import 'package:study_stronger/features/questions/question_library_page.dart';
import 'package:study_stronger/features/questions/question_history_page.dart';
import 'package:study_stronger/features/review/session_review_page.dart';
import 'package:study_stronger/features/review/session_recall_page.dart';
import 'package:study_stronger/models/study.dart';

import 'api010_fixtures.dart';

http.Response json(Object data) => http.Response(
  jsonEncode(data),
  200,
  headers: {'content-type': 'application/json; charset=utf-8'},
);
ApiClient client(Future<http.Response> Function(http.Request) handler) {
  final c = ApiClient(
    config: const ApiConfig(baseUrl: serverBase),
    accessToken: () => 'owned',
    client: MockClient(handler),
  );
  addTearDown(c.close);
  return c;
}

const courses = [
  {
    'courseId': userId,
    'name': '수학',
    'questionCount': 2,
    'units': [
      {'unitId': unitId, 'name': '미분', 'questionCount': 2},
    ],
  },
];
Map<String, dynamic> bank() => {
  ...questionJson(),
  'title': '대표 기출',
  'difficultyLabel': '쉬움',
  'recommendationReasons': ['미분 개념 연습', '아직 풀지 않은 문제예요.'],
  'progress': {'attempts': 0},
};
StudySession session() => StudySession(
  id: 'local-session',
  subject: StudySubject(
    id: userId,
    serverSubjectId: userId,
    name: '수학',
    units: const [StudyUnit(id: unitId, serverId: unitId, name: '미분')],
  ),
  units: const [StudyUnit(id: unitId, serverId: unitId, name: '미분')],
  startedAt: DateTime(2026),
  endedAt: DateTime(2026),
  studyDuration: Duration.zero,
  totalDuration: Duration.zero,
  timeMeasured: false,
);

class Discovery implements QuestionDiscoveryRepository {
  final calls = <String>[];
  Completer<QuestionPage>? delayed;
  @override
  Future<Map<String, dynamic>> catalog() async => {'courses': courses};
  @override
  Future<Map<String, dynamic>> collections({
    String? courseId,
    String? unitId,
  }) async => {'items': []};
  @override
  Future<QuestionPage> explore({
    String? courseId,
    String? unitId,
    String difficulty = 'ALL',
    String? collectionKey,
    int offset = 0,
  }) async {
    calls.add('$unitId/$difficulty/$collectionKey/$offset');
    if (difficulty == 'HARD') return delayed!.future;
    return QuestionPage([
      BankQuestion({...bank(), 'sourceKey': difficulty}),
    ]);
  }
}

void main() {
  test('unit difficulty filters and stale network responses preserve current selection', () async {
    final repo = Discovery();
    final c = QuestionLibraryController(repo);
    addTearDown(c.dispose);
    await c.initialize();
    expect(c.unitId, unitId);
    repo.delayed = Completer<QuestionPage>();
    final old = c.select(level: 'HARD');
    await c.select(level: 'EASY');
    repo.delayed!.complete(
      QuestionPage([
        BankQuestion({...bank(), 'sourceKey': 'STALE'}),
      ]),
    );
    await old;
    expect(c.difficulty, 'EASY');
    expect(c.questions.single.json['sourceKey'], 'EASY');
    expect(repo.calls.last, contains('/EASY/'));
  });
  testWidgets(
    'newly saved local study ID is resolved for review and recall HTTP calls',
    (t) async {
      final paths = <String>[];
      final repo = ApiStudyRepository(
        StudyApi(
          client((r) async {
            paths.add(r.url.path);
            if (r.method == 'POST') return json({'sessionId': runId});
            if (r.url.path.endsWith('/recall-options')) {
              return json({
                'sessionId': runId,
                'types': [
                  {'type': 'CONCEPT_EXPLANATION', 'availableCount': 0},
                ],
              });
            }
            if (r.url.path.endsWith('/recalls')) return json({'items': []});
            return json({
              'sessionId': runId,
              'status': 'NOT_CLASSIFIED',
              'classificationStatus': 'NOT_CLASSIFIED',
              'concepts': [],
              'submissions': [],
              'learningItems': [],
              'masteryInferred': false,
              'availableCount': 0,
              'items': [],
              'counts': {'EASY': 0, 'MEDIUM': 0, 'HARD': 0, 'UNKNOWN': 0},
            });
          }),
        ),
      );
      addTearDown(repo.dispose);
      await repo.saveUntimedSession(session());
      expect(repo.serverSessionId('local-session'), runId);
      expect(
        () => repo.serverSessionId('unmapped-local'),
        throwsA(isA<ApiFailure>()),
      );
      await t.pumpWidget(
        MaterialApp(home: SessionReviewPage(repository: repo)),
      );
      await t.pumpAndSettle();
      expect(find.text('서버에서 받은 식별자가 필요해요.'), findsNothing);
      expect(paths, contains('/api/v1/sessions/$runId/review-candidates'));
      await t.pumpWidget(
        MaterialApp(home: SessionRecallPage(repository: repo)),
      );
      await t.pumpAndSettle();
      expect(paths, contains('/api/v1/sessions/$runId/recall-options'));
      expect(find.text('학습 범위 다시 확인'), findsOneWidget);
    },
  );
  test(
    'timed local study ID also maps to the finished server session',
    () async {
      final repo = ApiStudyRepository(
        StudyApi(client((r) async => json({'sessionId': runId}))),
      );
      addTearDown(repo.dispose);
      final s = session();
      await repo.beginSession(s.subject, s.units);
      await repo.saveSession(s);
      expect(repo.serverSessionId(s.id), runId);
    },
  );
  testWidgets(
    'library shows recommendation reasons and representative collection progress',
    (t) async {
      final c = client((r) async {
        if (r.url.path.endsWith('/catalog')) return json({'courses': courses});
        if (r.url.path.endsWith('/coverage')) {
          return json({
            'total': 2167,
            'withCorrectRate': 2167,
            'approved': 2144,
            'published': 2144,
            'withCorrectRatePercent': 100,
            'approvedPercent': 98.94,
            'publishedPercent': 98.94,
          });
        }
        if (r.url.path.endsWith('/collections')) {
          return json({
            'items': [
              {
                'collectionKey': 'DIFF',
                'title': '미분 핵심 개념 문제집',
                'description': '개념 다양성',
                'completedCount': 1,
                'questionCount': 2,
                'conceptCount': 2,
              },
            ],
          });
        }
        return json({
          'items': [bank()],
          'hasMore': false,
        });
      });
      await t.pumpWidget(
        MaterialApp(
          home: QuestionLibraryPage(repository: ApiQuestionRepository(c)),
        ),
      );
      await t.pumpAndSettle();
      expect(find.textContaining('미분 개념 연습'), findsOneWidget);
      expect(find.textContaining('전체 2167문항'), findsOneWidget);
      await t.ensureVisible(find.text('핵심 문제집'));
      await t.tap(find.text('핵심 문제집'));
      await t.pumpAndSettle();
      expect(find.text('미분 핵심 개념 문제집'), findsOneWidget);
      expect(find.textContaining('1 / 2문항 풀이'), findsOneWidget);
    },
  );
  testWidgets(
    'history requests only completed own runs and opens pinned server results',
    (t) async {
      final c = client((r) async {
        expect(r.url.path, '/api/v1/question-runs');
        expect(r.url.queryParameters['status'], 'COMPLETED');
        return json({
          'items': [
            {
              ...runJson(completed: true),
              'startedAt': '2026-11-15T00:00:00Z',
              'submittedAt': '2026-11-15T00:01:00Z',
            },
          ],
          'hasMore': false,
        });
      });
      await t.pumpWidget(
        MaterialApp(
          home: QuestionHistoryPage(repository: ApiQuestionRepository(c)),
        ),
      );
      await t.pumpAndSettle();
      await t.tap(find.text('문제·답안·해설 다시 보기 ›'));
      await t.pumpAndSettle();
      expect(find.textContaining('정답'), findsWidgets);
      expect(find.text('답안 제출'), findsNothing);
    },
  );

  testWidgets('풀기 starts a rated run for one choice question', (t) async {
    final requests = <Map<String, dynamic>>[];
    var ratingReads = 0;
    final c = client((request) async {
      final path = request.url.path;
      if (path.endsWith('/ratings')) {
        ratingReads++;
        return json({'items': []});
      }
      if (path.endsWith('/catalog')) return json({'courses': courses});
      if (path.endsWith('/explore')) {
        return json({
          'items': [bank()],
        });
      }
      if (request.method == 'POST') {
        requests.add(jsonDecode(request.body) as Map<String, dynamic>);
        final completed = path.endsWith('/answers');
        final run = runJson(completed: completed);
        final item = (run['items'] as List).single as Map<String, dynamic>;
        return json({
          ...run,
          'ratingMode': 'RATED',
          'ratingStatus': completed ? 'APPLIED' : 'PENDING',
          'items': [
            {
              ...item,
              'ratingResult': completed
                  ? {
                      'status': 'APPLIED',
                      'before': 1000,
                      'after': 1008,
                      'delta': 8,
                    }
                  : {'status': 'PENDING'},
            },
          ],
        });
      }
      return json({'items': []});
    });
    Future<void> press(String label) async {
      final finder = find.text(label);
      await t.ensureVisible(finder);
      await t.tap(finder);
      await t.pumpAndSettle();
    }

    await t.pumpWidget(
      MaterialApp(
        home: QuestionLibraryPage(repository: ApiQuestionRepository(c)),
      ),
    );
    await t.pumpAndSettle();
    await press('풀기');
    expect(requests.single['questionIds'], [questionId]);
    expect(requests.single['ratingMode'], 'RATED');
    expect(find.text('Rating 반영 예정'), findsOneWidget);
    await press('5');
    await press('정답 확인하기');
    expect(requests.last['answers'], [
      {'itemId': itemId, 'answer': 'option-five'},
    ]);
    expect(find.text('Rating 반영 완료 · 1000 → 1008점 (+8점)'), findsOneWidget);
    expect(ratingReads, 2);
  });

  testWidgets(
    'library opts into a mixed rated run and reloads authoritative course scores',
    (t) async {
      int reads = 0;
      final writes = <Map>[];
      final c = client((r) async {
        final path = r.url.path;
        if (path.endsWith('/ratings')) {
          reads++;
          return json({
            'items': [
              {
                'courseCode': 'CAL2',
                'courseName': '미적분Ⅱ',
                'rating': reads == 1 ? 1000 : 1042,
              },
            ],
          });
        }
        if (path.endsWith('/catalog')) return json({'courses': courses});
        if (path.endsWith('/explore')) {
          return json({
            'items': [
              {
                ...bank(),
                'questionRating': {'value': 3105},
              },
              {...bank(), 'questionId': otherQuestionId},
            ],
          });
        }
        if (r.method == 'POST') {
          writes.add(jsonDecode(r.body) as Map);
          return json(
            ratedRunJson(
              completed: path.endsWith('/answers'),
              secondExclusion: 'RATING_NOT_ESTIMATED',
            ),
          );
        }
        return json({'items': []});
      });
      Future<void> press(Finder finder) async {
        await t.ensureVisible(finder);
        await t.tap(finder);
        await t.pumpAndSettle();
      }

      await t.pumpWidget(
        MaterialApp(
          home: QuestionLibraryPage(repository: ApiQuestionRepository(c)),
        ),
      );
      await t.pumpAndSettle();
      await press(find.text('내 과목별 Rating'));
      expect(find.text('미적분Ⅱ'), findsOneWidget);
      expect(find.text('1000점'), findsOneWidget);
      expect(find.text('문항 Rating 미산정'), findsOneWidget);
      expect(find.text('문항 Rating 3105점'), findsOneWidget);
      await press(find.text('독립 평가 문항 선택'));
      await press(find.byType(CheckboxListTile).at(0));
      await press(find.byType(CheckboxListTile).at(1));
      expect(writes, isEmpty);
      await press(find.text('독립 평가 시작 (2문항)'));
      expect(writes.single['ratingMode'], 'RATED');
      expect(find.text('Rating 반영 예정'), findsOneWidget);
      final excluded = find.text('Rating 미반영 · 문항 Rating이 미산정이에요.');
      expect(excluded, findsOneWidget);
      expect(find.textContaining('제출한 답:'), findsNothing);
      for (final id in [itemId, otherItemId]) {
        final input = find.byKey(ValueKey(id));
        await t.ensureVisible(input);
        await t.enterText(input, '5');
      }
      await t.pump();
      await press(find.text('정답 확인하기'));
      expect(find.text('Rating 반영 완료 · 1000 → 1018점 (+18점)'), findsOneWidget);
      expect(excluded, findsOneWidget);
      expect(find.text('정답이에요'), findsWidgets);
      expect(reads, 2);
      await press(find.text('목록으로 돌아가기'));
      expect(find.text('1042점'), findsOneWidget);
    },
  );

  testWidgets(
    'active recall selects one grounded type and waits for server feedback',
    (t) async {
      var submitted = false;
      final question = {
        'questionNo': 1,
        'question': '미분계수를 설명해보세요.',
        'answer': null,
        'feedback': null,
      };
      final recall = {
        'recallId': itemId,
        'status': 'READY',
        'questions': [question],
      };
      final repo = ApiStudyRepository(
        StudyApi(
          client((r) async {
            if (r.url.path.endsWith('/sessions')) {
              return json({'sessionId': runId});
            }
            if (r.url.path.endsWith('/recall-options')) {
              return json({
                'sessionId': runId,
                'types': [
                  {'type': 'CONCEPT_EXPLANATION', 'availableCount': 1},
                ],
              });
            }
            if (r.url.path.endsWith('/answers')) {
              submitted = true;
              expect((jsonDecode(r.body) as Map)['answers'], [
                {'questionNo': 1, 'answer': '순간 변화율입니다.'},
              ]);
              return json({
                ...recall,
                'status': 'SUBMITTED',
                'evaluationStatus': 'QUEUED',
              });
            }
            if (r.url.path.endsWith('/result')) {
              return json({
                ...recall,
                'status': 'EVALUATED',
                'questions': [
                  {
                    ...question,
                    'answer': '순간 변화율입니다.',
                    'feedback': '극한의 존재 조건도 확인해요.',
                    'result': {'verdict': 'PARTIAL'},
                  },
                ],
              });
            }
            if (r.method == 'POST') {
              expect(jsonDecode(r.body)['countsByType'], {
                'CONCEPT_EXPLANATION': 1,
              });
              expect(jsonDecode(r.body)['sessionId'], runId);
              return json(recall);
            }
            return json({'items': []});
          }),
        ),
      );
      addTearDown(repo.dispose);
      await repo.saveUntimedSession(session());
      await t.pumpWidget(
        MaterialApp(home: SessionRecallPage(repository: repo)),
      );
      await t.pumpAndSettle();
      await t.tap(find.text('회상 질문 만들기'));
      await t.pumpAndSettle();
      await t.enterText(find.byType(TextFormField), '순간 변화율입니다.');
      await t.pump();
      await t.tap(find.text('답변 제출하고 피드백 받기'));
      await t.pump();
      expect(submitted, true);
      await t.pump(const Duration(seconds: 2));
      await t.pumpAndSettle();
      expect(find.text('극한의 존재 조건도 확인해요.'), findsOneWidget);
      expect(find.text('확인 결과: 일부 내용을 더 확인해요'), findsOneWidget);
      await t.pumpWidget(const SizedBox());
    },
  );
}
