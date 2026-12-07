import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/api/study_api.dart';
import 'package:study_stronger/data/api_study_repository.dart';
import 'package:study_stronger/data/recall_bank_repository.dart';
import 'package:study_stronger/features/recall/recall_bank_controller.dart';
import 'package:study_stronger/features/recall/recall_bank_pages.dart';
import 'package:study_stronger/models/recall_bank.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/theme/app_theme.dart';
import 'package:study_stronger/widgets/math_text.dart';

Map<String, dynamic> fixture(String file) =>
    jsonDecode(File('test/fixtures/recall_bank/$file.json').readAsStringSync())
        as Map<String, dynamic>;
RecallBankAttempt example([String file = '01-ready']) =>
    RecallBankAttempt.fromJson(fixture(file));
RecallBankConfig configuration() => RecallBankConfig.fromJson({
  'available': true,
  'maxQuestions': 10,
  'questionTypes': ['OX', 'CHOICE', 'SHORT', 'ESSAY'],
});

class BankDouble implements RecallBankRepository {
  RecallBankAttempt current = example();
  final requests = <String>[];
  final payloads = <Map<int, String>>[];
  Object? createError, submitError, readError, historyError;
  bool loseSubmitResponse = false, saveOnSubmit = true;
  int reads = 0;
  List<int> offsets = [];
  @override
  Future<RecallBankConfig> config() async => configuration();
  @override
  Future<List<String>> concepts(String sessionId) async => ['POLY-001'];
  @override
  Future<RecallBankAttempt> create(
    String sessionId,
    String requestId,
    Set<RecallBankType> types,
  ) async {
    requests.add(requestId);
    if (createError != null) throw createError!;
    return current;
  }

  @override
  Future<RecallBankAttempt> read(String id) async {
    reads++;
    if (readError != null) throw readError!;
    return current;
  }

  @override
  Future<RecallBankAttempt> submit(
    RecallBankAttempt attempt,
    Map<int, String> answers,
  ) async {
    payloads.add(Map.of(answers));
    if (submitError != null) throw submitError!;
    if (saveOnSubmit) current = example('02-grading');
    if (loseSubmitResponse) {
      throw const ApiFailure(ApiFailureKind.outcomeUnknown, '전송 확인 필요');
    }
    return current;
  }

  @override
  Future<RecallBankHistory> history(String sessionId, {int offset = 0}) async {
    offsets.add(offset);
    if (historyError != null) throw historyError!;
    return RecallBankHistory.fromJson({
      'items': [fixture('03-completed')],
      'hasMore': true,
    });
  }
}

Future<void> tap(WidgetTester t, String label) async {
  await t.ensureVisible(find.text(label).last);
  await t.tap(find.text(label).last);
  await t.pumpAndSettle();
}

void main() {
  testWidgets(
    'formula choices display inline but the recall submission keeps the option ID',
    (t) async {
      final json = fixture('01-ready');
      final item = json['questions'][0];
      item['prompt'] = r'다음 중 \(\sqrt{4}\)와 같은 값은?';
      item['choices'][0]['text'] = r'$\frac{4}{2}$';
      json['questions'] = [item];
      final bank = BankDouble()..current = RecallBankAttempt.fromJson(json);
      await t.pumpWidget(
        MaterialApp(
          home: RecallBankAttemptPage(gateway: bank, initial: bank.current),
        ),
      );
      await t.pumpAndSettle();
      expect(
        find.byWidgetPredicate((w) => w is Formula && w.tex == r'\sqrt{4}'),
        findsOneWidget,
      );
      final choice = find.byWidgetPredicate(
        (w) => w is Formula && w.tex == r'\frac{4}{2}',
      );
      await t.ensureVisible(choice);
      await t.tap(choice);
      await t.pumpAndSettle();
      await tap(t, '답안 제출');
      await tap(t, '제출하기');
      expect(
        bank.payloads.single[item['questionNo']],
        item['choices'][0]['id'],
      );
      await t.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'saved grading can leave during a slow status read without waiting for network',
    (t) async {
      final pending = Completer<RecallBankAttempt>();
      final bank = SlowStatusBank(pending.future)
        ..current = example('02-grading');
      await t.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                onPressed: () => Navigator.push<void>(
                  context,
                  MaterialPageRoute(
                    builder: (_) => RecallBankAttemptPage(
                      gateway: bank,
                      initial: bank.current,
                    ),
                  ),
                ),
                child: const Text('회상 열기'),
              ),
            ),
          ),
        ),
      );
      await tap(t, '회상 열기');
      await t.pump(const Duration(seconds: 3));
      await t.pump();
      await tap(t, '복습으로 돌아가기');
      expect(find.text('회상 열기'), findsOneWidget);
      pending.complete(example('03-completed'));
      await t.pumpAndSettle();
      expect(t.takeException(), isNull);
    },
  );

  test('read adapter rejects an unexpected attempt identity', () async {
    final client = ApiClient(
      config: const ApiConfig(baseUrl: 'https://example.test/api/v1'),
      accessToken: () => 'test',
      client: MockClient(
        (_) async => http.Response(
          jsonEncode(fixture('01-ready')),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        ),
      ),
    );
    addTearDown(client.close);
    await expectLater(
      ApiRecallBankRepository(client)
          .read('99999999-9999-4999-8999-999999999999'),
      throwsFormatException,
    );
  });

  testWidgets(
    'approved start defaults to three types, supports four, and resolves local session identity',
    (t) async {
      final bank = BankDouble();
      final study = BankStudy();
      addTearDown(study.dispose);
      await t.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: RecallBankStartPage(
            study: study,
            sessionId: 'local-session',
            gateway: bank,
          ),
        ),
      );
      await t.pumpAndSettle();
      expect(find.text('선택한 유형에서 1문항씩 · 총 3문항'), findsOneWidget);
      expect(find.text('확인된 학습 개념 1개'), findsOneWidget);
      await tap(t, '객관식');
      expect(find.text('선택한 유형에서 1문항씩 · 총 4문항'), findsOneWidget);
      await tap(t, '기억 꺼내기 시작');
      expect(find.text(bank.current.questions.first.prompt), findsOneWidget);
      expect(bank.requests, hasLength(1));
      await t.pumpWidget(const SizedBox());
      await t.pump();
    },
  );

  testWidgets(
    'leaving an unsubmitted attempt requires confirmation and cancel retains the draft',
    (t) async {
      final bank = BankDouble();
      await t.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                onPressed: () => Navigator.push<void>(
                  context,
                  MaterialPageRoute(
                    builder: (_) => RecallBankAttemptPage(
                      gateway: bank,
                      initial: bank.current,
                    ),
                  ),
                ),
                child: const Text('회상 열기'),
              ),
            ),
          ),
        ),
      );
      await tap(t, '회상 열기');
      await tap(t, '다음 문항');
      await t.enterText(find.byType(TextFormField), '남겨둘 답안');
      await t.tap(find.byTooltip('뒤로'));
      await t.pumpAndSettle();
      expect(find.text('아직 제출하지 않은 답안이 있어요'), findsOneWidget);
      await tap(t, '계속 작성');
      expect(find.text('남겨둘 답안'), findsOneWidget);
      await t.tap(find.byTooltip('뒤로'));
      await t.pumpAndSettle();
      await tap(t, '나가기');
      expect(find.text('회상 열기'), findsOneWidget);
      expect(bank.payloads, isEmpty);
    },
  );

  test(
    'bank fixtures preserve nullable review scores and map answer IDs to text',
    () {
      final pending = example('04-needs-review');
      final essay = pending.questions.singleWhere(
        (q) => q.type == RecallBankType.essay,
      );
      expect(essay.result!.score, isNull);
      expect(essay.result!.needsReview, isTrue);
      final choice = example('03-completed').questions.first;
      expect(
        choice.displayAnswer(choice.result!.feedback!.modelAnswer),
        choice.choices
            .singleWhere((c) => c.id == choice.result!.feedback!.modelAnswer)
            .text,
      );
      expect(pending.saved, isTrue);
    },
  );

  test('authenticated adapter sends actual noncontiguous numbers, IDs, blanks and enforces 4000 characters', () async {
    final data = fixture('01-ready');
    final qs = data['questions'] as List;
    for (var i = 0; i < qs.length; i++) {
      qs[i]['questionNo'] = 2 + 3 * i;
    }
    final attempt = RecallBankAttempt.fromJson(data);
    final writes = <Map<String, dynamic>>[];
    final client = ApiClient(
      config: const ApiConfig(baseUrl: 'https://example.test/api/v1'),
      accessToken: () => 'runtime-test-token',
      client: MockClient((r) async {
        expect(r.headers['Authorization'], 'Bearer runtime-test-token');
        expect(r.headers.containsKey('X-Study-Token'), isFalse);
        expect(
          r.url.path,
          '/api/v1/recall-bank/attempts/${attempt.id}/answers',
        );
        writes.add(jsonDecode(r.body) as Map<String, dynamic>);
        return http.Response(
          jsonEncode(data),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }),
    );
    addTearDown(client.close);
    final repo = ApiRecallBankRepository(client);
    final answers = {
      for (final q in attempt.questions)
        q.number: q.hasChoices ? q.choices.last.id : '',
    };
    await repo.submit(attempt, answers);
    expect(writes.single['answers'], [
      for (final q in attempt.questions)
        {'questionNo': q.number, 'answer': answers[q.number]},
    ]);
    answers[attempt.questions.first.number] = 'invented choice';
    await expectLater(
      repo.submit(attempt, answers),
      throwsA(isA<ApiFailure>()),
    );
    answers[attempt.questions.first.number] = '';
    final text = attempt.questions.firstWhere((q) => !q.hasChoices);
    answers[text.number] = 'a' * 4001;
    await expectLater(
      repo.submit(attempt, answers),
      throwsA(isA<ApiFailure>()),
    );
    expect(writes.length, 1);
  });

  test(
    'unknown create including HTTP 503 freezes selection and reuses UUID',
    () async {
      final repo = BankDouble()
        ..createError = const ApiFailure(
          ApiFailureKind.rejected,
          '응답 지연',
          statusCode: 503,
        );
      final c = RecallBankSetupController(repo, repo.current.sessionId);
      addTearDown(c.dispose);
      await c.load();
      await c.create();
      expect(c.uncertain, isTrue);
      c.toggle(RecallBankType.choice);
      expect(c.selected.contains(RecallBankType.choice), isFalse);
      repo.createError = null;
      expect(await c.create(), isNotNull);
      expect(repo.requests[0], repo.requests[1]);
    },
  );

  test(
    'definitive shortage releases type selection and uses a new request',
    () async {
      final repo = BankDouble()
        ..createError = const ApiFailure(
          ApiFailureKind.rejected,
          '문항 부족',
          code: 'RECALL_SOURCE_UNAVAILABLE',
          statusCode: 409,
        );
      final c = RecallBankSetupController(repo, repo.current.sessionId);
      addTearDown(c.dispose);
      await c.load();
      await c.create();
      expect(c.uncertain, isFalse);
      c.toggle(RecallBankType.choice);
      repo.createError = null;
      await c.create();
      expect(repo.requests[0], isNot(repo.requests[1]));
    },
  );

  test('lost submit response reads stored attempt before retry and never mutates frozen draft', () async {
    final repo = BankDouble()..loseSubmitResponse = true;
    final c = RecallBankAttemptController(repo, repo.current);
    addTearDown(c.dispose);
    final essay = c.attempt.questions.firstWhere((q) => !q.hasChoices);
    c.answer(essay.number, '내가 기억한 조건');
    await c.submit();
    expect(c.pending, isTrue);
    c.answer(essay.number, '다르게 바꾸기');
    expect(c.answers[essay.number], '내가 기억한 조건');
    await c.submit();
    expect(repo.reads, 1);
    expect(repo.payloads.length, 1);
    expect(c.attempt.status, 'GRADING');
    expect(c.pending, isFalse);
  });

  test('uncertain submit not stored retries identical answers only after successful readback', () async {
    final repo = BankDouble()
      ..saveOnSubmit = false
      ..loseSubmitResponse = true;
    final c = RecallBankAttemptController(repo, repo.current);
    addTearDown(c.dispose);
    await c.submit();
    repo.readError = const ApiFailure(ApiFailureKind.network, '연결 실패');
    await c.submit();
    expect(repo.payloads.length, 1);
    repo.readError = null;
    repo.saveOnSubmit = true;
    repo.loseSubmitResponse = false;
    await c.submit();
    expect(repo.payloads[0], repo.payloads[1]);
    expect(repo.reads, 2);
  });

  test('409 already submitted reads authoritative result instead of unlocking answers', () async {
    final repo = BankDouble()
      ..submitError = const ApiFailure(
        ApiFailureKind.rejected,
        '기제출',
        code: 'RECALL_ALREADY_SUBMITTED',
        statusCode: 409,
      );
    final c = RecallBankAttemptController(repo, repo.current);
    addTearDown(c.dispose);
    repo.current = example('03-completed');
    await c.submit();
    expect(c.attempt.status, 'COMPLETED');
    expect(c.editing, isFalse);
    expect(repo.reads, 1);
  });

  testWidgets(
    'polling is bounded, hidden route pauses, and dispose stops work',
    (t) async {
      final repo = BankDouble()..current = example('02-grading');
      final c = RecallBankAttemptController(
        repo,
        repo.current,
        pollInterval: const Duration(seconds: 1),
        maxPolls: 2,
      );
      c.setActive(true);
      await t.pump(const Duration(seconds: 1));
      await t.pump();
      expect(repo.reads, 1);
      c.setActive(false);
      await t.pump(const Duration(seconds: 10));
      expect(repo.reads, 1);
      c.setActive(true);
      await t.pump(const Duration(seconds: 1));
      await t.pump();
      await t.pump(const Duration(seconds: 10));
      expect(repo.reads, 2);
      expect(c.pollingExhausted, isTrue);
      c.dispose();
      await t.pump(const Duration(seconds: 10));
      expect(repo.reads, 2);
    },
  );

  test(
    'history refresh failure preserves rows and retries offset zero',
    () async {
      final repo = BankDouble();
      final c = RecallBankHistoryController(repo, repo.current.sessionId);
      addTearDown(c.dispose);
      await c.load();
      expect(c.items, hasLength(1));
      repo.historyError = const ApiFailure(ApiFailureKind.network, '연결 오류');
      await c.load();
      expect(c.items, hasLength(1));
      repo.historyError = null;
      await c.retry();
      expect(repo.offsets, [0, 0, 0]);
    },
  );

  test('disposed setup ignores delayed scope response', () async {
    final deferred = Completer<List<String>>();
    final repo = DelayedBank(deferred.future);
    final c = RecallBankSetupController(repo, repo.current.sessionId);
    final loading = c.load();
    await Future<void>.delayed(Duration.zero);
    c.dispose();
    deferred.complete(['POLY-001']);
    await loading;
    expect(c.concepts, isNull);
  });

  testWidgets(
    'four-type inputs retain answers between questions and confirm blank submissions',
    (t) async {
      t.view.physicalSize = const Size(390, 844);
      t.view.devicePixelRatio = 1;
      addTearDown(t.view.resetPhysicalSize);
      addTearDown(t.view.resetDevicePixelRatio);
      final repo = BankDouble();
      await t.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: RecallBankAttemptPage(gateway: repo, initial: repo.current),
        ),
      );
      await t.pumpAndSettle();
      await tap(t, repo.current.questions.first.choices.first.text);
      await tap(t, '다음 문항');
      await t.enterText(find.byType(TextFormField), '내 말로 설명한 개념');
      await tap(t, '이전');
      await tap(t, '다음 문항');
      expect(find.text('내 말로 설명한 개념'), findsOneWidget);
      await tap(t, '다음 문항');
      await tap(t, '다음 문항');
      await tap(t, '답안 제출');
      expect(find.textContaining('빈 답안 2개'), findsOneWidget);
      await tap(t, '제출하기');
      expect(repo.payloads, hasLength(1));
      expect(find.text('답안을 저장했어요'), findsOneWidget);
      await t.pumpWidget(const SizedBox());
      await t.pump();
    },
  );

  testWidgets(
    'pending result keeps null score and five server feedback sections on small enlarged screen',
    (t) async {
      t.view.physicalSize = const Size(320, 568);
      t.view.devicePixelRatio = 1;
      addTearDown(t.view.resetPhysicalSize);
      addTearDown(t.view.resetDevicePixelRatio);
      final repo = BankDouble()..current = example('04-needs-review');
      await t.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          builder: (_, child) => MediaQuery(
            data: const MediaQueryData(textScaler: TextScaler.linear(2)),
            child: child!,
          ),
          home: RecallBankAttemptPage(gateway: repo, initial: repo.current),
        ),
      );
      await t.pumpAndSettle();
      await t.ensureVisible(find.byTooltip('다음 문항 결과'));
      await t.tap(find.byTooltip('다음 문항 결과'));
      await t.pumpAndSettle();
      expect(find.text('검토 대기 · 점수 미확정'), findsOneWidget);
      expect(find.text('잘 이해한 부분'), findsOneWidget);
      expect(find.text('누락한 부분'), findsOneWidget);
      expect(find.text('잘못 이해한 부분'), findsOneWidget);
      expect(find.text('올바른 개념 설명'), findsOneWidget);
      expect(find.text('다음 학습 질문'), findsOneWidget);
      expect(t.takeException(), isNull);
      await t.pumpWidget(const SizedBox());
      await t.pump();
    },
  );
}

class DelayedBank extends BankDouble {
  DelayedBank(this.scope);
  final Future<List<String>> scope;
  @override
  Future<List<String>> concepts(String sessionId) => scope;
}

class BankStudy extends ApiStudyRepository {
  BankStudy()
    : super(
        StudyApi(
          ApiClient(client: MockClient((_) async => http.Response('{}', 200))),
        ),
      );
  @override
  String serverSessionId(String localId) => example().sessionId;
  @override
  final sessions = [
    StudySession(
      id: 'local-session',
      subject: StudySubject(id: 'course', name: '공통수학1', units: []),
      units: const [StudyUnit(id: 'unit', name: '다항식')],
      startedAt: DateTime(2026, 11, 16),
      endedAt: DateTime(2026, 11, 16),
      studyDuration: Duration.zero,
      totalDuration: Duration.zero,
      timeMeasured: false,
    ),
  ];
}

class SlowStatusBank extends BankDouble {
  SlowStatusBank(this.status);
  final Future<RecallBankAttempt> status;
  @override
  Future<RecallBankAttempt> read(String id) => status;
}
