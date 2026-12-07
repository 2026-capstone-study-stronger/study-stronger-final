import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_math_fork/flutter_math.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/study_api.dart';
import 'package:study_stronger/data/api_study_repository.dart';
import 'package:study_stronger/data/feedback_repository.dart';
import 'package:study_stronger/data/review_repository.dart';
import 'package:study_stronger/features/feedback/detailed_feedback_page.dart';
import 'package:study_stronger/features/review/review_pages.dart';
import 'package:study_stronger/features/review/review_schedule_controller.dart';
import 'package:study_stronger/features/submissions/b3_evaluation_page.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/theme/app_theme.dart';
import 'package:study_stronger/theme/b3_layout.dart';

import 'api010_fixtures.dart';

http.Response json(Object data, [int status = 200]) => http.Response(
  jsonEncode(data),
  status,
  headers: {'content-type': 'application/json; charset=utf-8'},
);

class ReviewFixture extends ApiStudyRepository {
  ReviewFixture(super.api);
  @override
  bool get supportsServiceFeatures => true;
  @override
  final sessions = [
    StudySession(
      id: userId,
      subject: StudySubject(id: unitId, name: '미적분Ⅰ', units: []),
      units: const [],
      startedAt: DateTime(2026, 11, 16),
      endedAt: DateTime(2026, 11, 16),
      studyDuration: Duration.zero,
      totalDuration: Duration.zero,
      timeMeasured: false,
    ),
  ];
}

ReviewFixture fixture(Future<http.Response> Function(http.Request) handler) {
  final client = ApiClient(
    config: const ApiConfig(baseUrl: serverBase),
    accessToken: () => 'synthetic-runtime-token',
    client: MockClient(handler),
  );
  final repo = ReviewFixture(StudyApi(client));
  addTearDown(repo.dispose);
  return repo;
}

Map<String, dynamic> task(String id, String name, String due) => {
  'reviewId': id,
  'conceptId': unitId,
  'conceptName': name,
  'dueAt': due,
  'stageIndex': 1,
  'status': 'SCHEDULED',
};
StudySubmission record(ReviewFixture repo, String id, DateTime createdAt) =>
    StudySubmission(
      id: id,
      session: repo.sessions.single,
      title: '합성 풀이',
      content: '',
      type: OutputType.solution,
      attachments: [],
      createdAt: createdAt,
      status: SubmissionStatus.completed,
      isExample: false,
      evaluation: const ExampleEvaluation(
        summary: '검증',
        strength: '검증',
        nextAction: '검증',
        items: [
          FeedbackItem(
            '검증',
            '검증',
            '조건을 다시 확인해요.',
            conceptCode: 'CAL-A',
            conceptName: '극값 조건',
          ),
        ],
      ),
    );
Future<void> show(
  WidgetTester tester,
  ReviewFixture repo, {
  double scale = 1,
}) async {
  await tester.binding.setSurfaceSize(const Size(320, 568));
  addTearDown(() => tester.binding.setSurfaceSize(null));
  await tester.pumpWidget(
    MaterialApp(
      theme: AppTheme.light,
      builder: (_, child) => MediaQuery(
        data: MediaQueryData(textScaler: TextScaler.linear(scale)),
        child: child!,
      ),
      home: ReviewListPage(repository: repo),
    ),
  );
  await tester.pumpAndSettle();
}

Future<void> press(WidgetTester tester, String label) async {
  final finder = find.text(label);
  await tester.ensureVisible(finder);
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

void main() {
  test('derived concept retains newest source submission without creating a practice question', () {
    final repo = fixture((_) async => json({}));
    repo.submissions.publish(record(repo, runId, DateTime(2026, 11, 16)));
    repo.submissions.publish(record(repo, itemId, DateTime(2026, 11, 15)));
    final concept = ReviewRepository(repo).concepts.single;
    expect(concept.sourceSubmissionId, runId);
    expect(concept.question, isNull);
  });

  test('schedule refresh sorts server dates, keeps old entries after errors, and ignores disposal', () async {
    var calls = 0;
    final gate = Completer<http.Response>();
    final repo = fixture((r) async {
      calls++;
      expect(r.url.queryParameters['offset'], '0');
      if (calls == 2) return json({}, 503);
      if (calls == 3) return gate.future;
      return json({
        'items': [
          task(runId, '나중 복습', '2026-11-20T00:00:00Z'),
          task(itemId, '먼저 복습', '2026-11-16T00:00:00Z'),
        ],
        'hasMore': false,
      });
    });
    final controller = ReviewScheduleController(repo.questionBank);
    await controller.load();
    expect(controller.tasks.map((t) => t.id), [itemId, runId]);
    await controller.load(reset: true);
    expect(controller.error, isNotNull);
    expect(controller.tasks.length, 2);
    final pending = controller.load();
    controller.dispose();
    gate.complete(json({'items': [], 'hasMore': false}));
    await pending;
    expect(controller.tasks.length, 2);
  });

  for (final scale in [1.0, 2.0]) {
    testWidgets(
      'scheduled review reaches server verdict and returns without completing schedule at scale $scale',
      (tester) async {
        var scheduleReads = 0, starts = 0, answers = 0;
        final repo = fixture((r) async {
          expect(r.headers['authorization'], 'Bearer synthetic-runtime-token');
          expect(r.headers['x-study-token'], isNull);
          if (r.url.path.endsWith('/reviews')) {
            scheduleReads++;
            return json({
              'items': [task(runId, '오늘 살펴볼 개념', '2026-11-16T00:00:00Z')],
              'hasMore': false,
            });
          }
          if (r.url.path.endsWith('/reviews/$runId/questions')) {
            return json({
              'items': [questionJson()],
              'hasMore': false,
              'reviewId': runId,
            });
          }
          if (r.method == 'POST' && r.url.path.endsWith('/question-runs')) {
            starts++;
            final body = jsonDecode(r.body) as Map;
            expect(body['reviewId'], runId);
            expect(body['sourceSubmissionId'], isNull);
            expect(body['questionIds'], [questionId]);
            return json(runJson());
          }
          if (r.url.path.endsWith('/answers')) {
            answers++;
            expect((jsonDecode(r.body)['answers'] as List).single, {
              'itemId': itemId,
              'answer': 'option-five',
            });
            return json(runJson(completed: true));
          }
          throw StateError('Unexpected ${r.method} ${r.url.path}');
        });
        await show(tester, repo, scale: scale);
        expect(find.text('첫 번째 개념 복습하기'), findsNothing);
        await press(tester, '복습 문제 보기 ›');
        await press(tester, '기출 문제');
        await press(tester, '5');
        await press(tester, '정답 확인하기');
        expect(find.text('정답이에요'), findsOneWidget);
        await press(tester, '목록으로 돌아가기');
        await tester.tap(find.byTooltip('뒤로'));
        await tester.pumpAndSettle();
        expect(find.text('복습할 내용'), findsOneWidget);
        expect(scheduleReads, 2);
        expect(starts, 1);
        expect(answers, 1);
        expect(find.text('복습 완료'), findsNothing);
        expect(tester.takeException(), isNull);
      },
    );
  }

  testWidgets(
    'immediate review uses the evaluated bank ID without consuming a scheduled review',
    (tester) async {
      var graded = false, reads = 0, starts = 0;
      final repo = fixture((r) async {
        if (r.url.path.endsWith('/reviews/immediate-questions')) {
          expect(r.method, 'GET');
          expect(r.url.queryParameters['offset'], '0');
          reads++;
          return json({
            'items': [
              if (!graded)
                {...questionJson(), 'sourceSubmissionId': userId, 'title': '추천 기출'},
            ],
            'hasMore': false,
          });
        }
        if (r.url.path.endsWith('/question-runs')) {
          final body = jsonDecode(r.body) as Map;
          expect(body['sourceSubmissionId'], userId);
          expect(body['questionIds'], [questionId]);
          expect(body.containsKey('reviewId'), isFalse);
          starts++;
          return json(runJson());
        }
        if (r.url.path.endsWith('/answers')) {
          expect(jsonDecode(r.body)['answers'], [
            {'itemId': itemId, 'answer': 'option-five'},
          ]);
          graded = true;
          return json(runJson(completed: true));
        }
        return json({'items': [], 'hasMore': false});
      });
      repo.sessions.clear(); // Immediate review is not gated by local session history.
      await show(tester, repo);
      await press(tester, '문제로 복습하기');
      expect(starts, 0);
      await press(tester, '추천 기출 · 바로 풀기');
      expect(tester.widget<Math>(find.byType(Math)).parseError, isNull);
      await press(tester, '5');
      await press(tester, '정답 확인하기');
      expect(find.text('정답이에요'), findsOneWidget);
      expect(find.text('2와 3을 더하면 5입니다.'), findsOneWidget);
      await press(tester, '목록으로 돌아가기');
      expect(find.text('아직 풀지 않은 유사 문항이 없어요.'), findsOneWidget);
      expect((reads, starts), (2, 1));
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'completed evaluation lists published questions and opens the review list',
    (tester) async {
      var reads = 0;
      final repo = fixture((request) async {
        expect(request.method, 'GET');
        expect(
          request.url.path,
          endsWith('/submissions/$itemId/review-questions'),
        );
        expect(request.url.queryParameters, isEmpty);
        reads++;
        return json({
          'items': [questionJson()..['title'] = '평가 추천 문제'],
        });
      });
      repo.submissions.publish(record(repo, itemId, DateTime(2026, 11, 24)));
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: B3EvaluationPage(repository: repo, id: itemId),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('평가 추천 문제 · 바로 풀기'), findsOneWidget);
      await press(tester, '복습 문제로 보기');
      expect(find.text('복습 문제'), findsOneWidget);
      expect(find.text('평가 추천 문제'), findsOneWidget);
      expect(reads, 2);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'item feedback can solve a scoped recommendation with the source submission',
    (tester) async {
      var starts = 0;
      final repo = fixture((request) async {
        if (request.url.path.endsWith(
          '/submissions/$itemId/review-questions',
        )) {
          expect(request.url.queryParameters['itemIndex'], '2');
          return json({
            'items': [questionJson()..['title'] = '문항 추천 문제'],
          });
        }
        if (request.url.path.endsWith('/question-runs')) {
          starts++;
          final body = jsonDecode(request.body) as Map;
          expect(body['sourceSubmissionId'], itemId);
          expect(body['questionIds'], [questionId]);
          return json(runJson());
        }
        if (request.url.path.endsWith('/answers')) {
          expect((jsonDecode(request.body)['answers'] as List).single, {
            'itemId': itemId,
            'answer': 'option-five',
          });
          return json(runJson(completed: true));
        }
        throw StateError(request.url.path);
      });
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          builder: (_, child) =>
              B3Scope(repository: repo, enabled: true, child: child!),
          home: DetailedFeedbackPage(
            repository: CallbackFeedbackRepository((_) async => null),
            query: const FeedbackQuery(submissionId: itemId, itemIndex: 2),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(starts, 0);
      await press(tester, '문항 추천 문제 · 바로 풀기');
      await press(tester, '5');
      await press(tester, '정답 확인하기');
      expect(find.text('정답이에요'), findsOneWidget);
      expect(starts, 1);
      await press(tester, '목록으로 돌아가기');
      expect(find.text('문항별 첨삭'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'feedback concept keeps original submission and shows empty recommendation without demo fallback',
    (tester) async {
      var recommendations = 0;
      final repo = fixture((r) async {
        if (r.url.path.endsWith('/reviews')) {
          return json({'items': [], 'hasMore': false});
        }
        if (r.url.path.endsWith('/submissions/$itemId/review-questions')) {
          recommendations++;
          return json({'items': [], 'hasMore': false});
        }
        throw StateError(r.url.path);
      });
      repo.submissions.publish(record(repo, itemId, DateTime(2026, 11, 16)));
      await show(tester, repo);
      await press(tester, '이 풀이의 추천 문제 보기 ›');
      expect(recommendations, 1);
      expect(find.textContaining('지금 연결할 수 있는 복습 문제가 없어요.'), findsOneWidget);
      expect(find.text('도함수의 부호 · 극대와 극소'), findsNothing);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'review choices reach learning selection and recall without automatic AI or writes',
    (tester) async {
      final calls = <String>[];
      final repo = fixture((r) async {
        calls.add('${r.method} ${r.url.path}');
        if (r.url.path.endsWith('/learning-context')) {
          return json({
            'sessionId': userId,
            'status': 'NOT_CLASSIFIED',
            'concepts': [],
          });
        }
        if (r.url.path.endsWith('/review-candidates')) {
          return json({
            'sessionId': userId,
            'classificationStatus': 'NOT_CLASSIFIED',
            'availableCount': 0,
            'items': [],
          });
        }
        return json({'items': [], 'hasMore': false});
      });
      await show(tester, repo, scale: 2);
      await press(tester, '문제로 복습하기');
      expect(find.text('학습 범위 분류 대기 중'), findsOneWidget);
      await tester.tap(find.byTooltip('뒤로'));
      await tester.pumpAndSettle();
      await press(tester, '기억 꺼내기');
      expect(find.text('기억 꺼내기 시작'), findsOneWidget);
      expect(calls.every((c) => c.startsWith('GET ')), isTrue);
      expect(tester.takeException(), isNull);
    },
  );
}
