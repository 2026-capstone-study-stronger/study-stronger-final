import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/data/api_question_repository.dart';
import 'package:study_stronger/data/question_repository.dart';
import 'package:study_stronger/features/questions/question_bank_page.dart';
import 'package:study_stronger/widgets/math_text.dart';

Map<String, dynamic> question() => {
  'questionId': 'qid',
  'questionVersionId': 'vid',
  'version': 1,
  'sourceKey': 'synthetic',
  'format': 'INTEGER',
  'prompt': '2 + 5 = ?',
  'choices': [],
  'correctRate': 0.37,
  'correctRateSource': 'synthetic',
  'correctRateSourceUrl': 'https://example.test/rate',
  'promptImages': [],
};

class FakeQuestions implements QuestionRepository {
  String? submission;
  String? startedFromSubmission;
  final answers = <String>[];
  int starts = 0;
  ApiFailure? fail;
  bool choiceRun = false;
  Map<String, dynamic> run({bool done = false}) => {
    'runId': 'run',
    'status': done ? 'COMPLETED' : 'IN_PROGRESS',
    'items': [
      {
        ...question(),
        if (choiceRun) ...{
          'format': 'CHOICE',
          'choices': [
            {'id': 'A', 'text': r'$\frac12$'},
            {'id': 'B', 'text': 'choice B'},
          ],
        },
        'itemId': 'item',
        if (done) ...{
          'isCorrect': true,
          'correctAnswer': '7',
          'explanation': choiceRun ? r'계산하면 \[\frac24=\frac12\]' : '2 + 5 = 7',
        },
      },
    ],
  };
  @override
  Future<QuestionPage> list({int offset = 0}) async =>
      QuestionPage([BankQuestion(question())]);
  @override
  Future<QuestionPage> forSubmission(String id) async {
    submission = id;
    return list();
  }

  @override
  Future<QuestionPage> forReview(String id) async =>
      QuestionPage([BankQuestion(question())], reviewId: id);
  @override
  Future<Map<String, dynamic>> start(
    String q,
    String request, {
    String? reviewId,
    String? sourceSubmissionId,
  }) async {
    starts++;
    startedFromSubmission = sourceSubmissionId;
    return run();
  }

  @override
  Future<Map<String, dynamic>> answer(
    String runId,
    String item,
    String value,
  ) async {
    answers.add(value);
    final error = fail;
    fail = null;
    if (error != null) throw error;
    return run(done: true);
  }

  @override
  Future<Uint8List> image(String path) async => Uint8List(0);
}

void main() {
  test('observed rates, coverage and authenticated image requests use the same client', () async {
    final calls = <http.Request>[];
    final client = ApiClient(
      config: const ApiConfig(
        baseUrl: 'https://example.test/api/v1',
        accessToken: 'synthetic-session',
      ),
      client: MockClient((r) async {
        calls.add(r);
        if (r.url.path.endsWith('/coverage')) {
          return http.Response(
            jsonEncode({
              'total': 2167,
              'withCorrectRate': 2167,
              'published': 2144,
            }),
            200,
          );
        }
        if (r.url.path.endsWith('/prompt/1')) {
          return http.Response.bytes([1, 2, 3], 200);
        }
        return http.Response(
          jsonEncode({
            'items': [question()],
            'hasMore': false,
          }),
          200,
        );
      }),
    );
    final repository = ApiQuestionRepository(client);
    final page = await repository.list();
    expect(page.items.single.correctRate, .37);
    expect(page.items.single.rateSource, 'synthetic');
    expect(page.coverage?['total'], 2167);
    expect(
      await repository.image('/api/v1/questions/qid/versions/vid/prompt/1'),
      [1, 2, 3],
    );
    expect(
      calls.every(
        (r) => r.headers['Authorization'] == 'Bearer synthetic-session',
      ),
      isTrue,
    );
    expect(calls.last.url.path, '/api/v1/questions/qid/versions/vid/prompt/1');
    client.close();
  });

  test(
    'a lost answer response is resolved by reading the existing run',
    () async {
      var posts = 0;
      final client = ApiClient(
        client: MockClient((r) async {
          if (r.method == 'POST') {
            posts++;
            throw http.ClientException('synthetic lost response');
          }
          return http.Response(
            jsonEncode({'runId': 'run', 'status': 'COMPLETED', 'items': []}),
            200,
          );
        }),
      );
      final result = await ApiQuestionRepository(client)
          .answer('run', 'item', '7');
      expect(result['status'], 'COMPLETED');
      expect(posts, 1);
      client.close();
    },
  );

  test('missing rates are not replaced with an AI guess', () {
    final raw = question()..remove('correctRate');
    raw['aiDifficultyEstimate'] = {'value': 'MEDIUM'};
    expect(BankQuestion(raw).correctRate, isNull);
  });

  testWidgets('bank question starts a pinned run and shows the server grade', (
    tester,
  ) async {
    final repo = FakeQuestions();
    await tester.pumpWidget(
      MaterialApp(home: QuestionBankPage(repository: repo)),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('풀기'));
    await tester.pumpAndSettle();
    expect(find.text('2 + 5 = ?'), findsOneWidget);
    expect(find.text('정답: 7'), findsNothing);
    await tester.enterText(find.byType(TextField), '7');
    await tester.tap(find.text('답안 제출'));
    await tester.pumpAndSettle();
    expect(find.text('정답입니다'), findsOneWidget);
    expect(find.text('정답: 7'), findsOneWidget);
    expect(repo.starts, 1);
    expect(repo.answers, ['7']);
  });

  testWidgets('review entry preserves the submitted artifact id', (
    tester,
  ) async {
    final repo = FakeQuestions();
    await tester.pumpWidget(
      MaterialApp(
        home: QuestionBankPage(
          repository: repo,
          submissionId: 'owned-submission',
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(repo.submission, 'owned-submission');
    expect(find.text('복습 문제'), findsOneWidget);
    await tester.tap(find.text('풀기'));
    await tester.pumpAndSettle();
    expect(repo.startedFromSubmission, 'owned-submission');
    expect(find.text('문제 풀이'), findsOneWidget);
  });

  testWidgets(
    'an uncertain submission keeps the answer fixed during an explicit retry',
    (tester) async {
      final repo = FakeQuestions()
        ..fail = const ApiFailure(ApiFailureKind.outcomeUnknown, 'synthetic');
      await tester.pumpWidget(
        MaterialApp(
          home: QuestionSolvePage(
            repository: repo,
            question: BankQuestion(question()),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), '7');
      await tester.tap(find.text('답안 제출'));
      await tester.pumpAndSettle();
      expect(tester.widget<TextField>(find.byType(TextField)).enabled, isFalse);
      await tester.tap(find.text('답안 제출'));
      await tester.pumpAndSettle();
      expect(repo.answers, ['7', '7']);
      expect(repo.starts, 1);
      expect(find.text('정답입니다'), findsOneWidget);
    },
  );

  testWidgets('the pinned run format is used if the bank version changed', (
    tester,
  ) async {
    final repo = FakeQuestions()..choiceRun = true;
    await tester.pumpWidget(
      MaterialApp(
        home: QuestionSolvePage(
          repository: repo,
          question: BankQuestion(question()),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byType(TextField), findsNothing);
    await tester.tap(
      find.byWidgetPredicate((w) => w is Formula && w.tex == r'\frac12'),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('답안 제출'));
    await tester.pumpAndSettle();
    expect(repo.answers, ['A']);
    expect(
      find.byWidgetPredicate(
        (w) => w is Formula && w.tex == r'\frac24=\frac12',
      ),
      findsOneWidget,
    );
  });

  testWidgets('a rejected invalid answer remains editable', (tester) async {
    final repo = FakeQuestions()
      ..fail = const ApiFailure(ApiFailureKind.rejected, '정수를 입력하세요');
    await tester.pumpWidget(
      MaterialApp(
        home: QuestionSolvePage(
          repository: repo,
          question: BankQuestion(question()),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'bad');
    await tester.tap(find.text('답안 제출'));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byType(TextField)).enabled, isTrue);
    await tester.enterText(find.byType(TextField), '7');
    await tester.tap(find.text('답안 제출'));
    await tester.pumpAndSettle();
    expect(repo.answers, ['bad', '7']);
    expect(find.text('정답입니다'), findsOneWidget);
  });
}
