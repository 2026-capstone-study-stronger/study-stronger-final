import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/data/recall_repository.dart';
import 'package:study_stronger/features/recall/recall_controller.dart';
import 'package:study_stronger/features/recall/recall_pages.dart';
import 'package:study_stronger/models/server_practice.dart';
import 'package:study_stronger/theme/app_theme.dart';

class UncertainRecall extends ExampleRecallRepository {
  final requestIds = <String>[];
  final payloads = <Map<int, String>>[];
  bool failCreate = false;
  bool failSubmit = true;
  @override
  Future<ServerRecall> create(String sessionId, String requestId) async {
    requestIds.add(requestId);
    if (failCreate) {
      failCreate = false;
      throw const ApiFailure(ApiFailureKind.timeout, '응답 지연');
    }
    return super.create(sessionId, requestId);
  }

  @override
  Future<ServerRecall> submit(
    ServerRecall recall,
    Map<int, String> answers,
  ) async {
    payloads.add(Map.of(answers));
    final saved = await super.submit(recall, answers);
    if (failSubmit) {
      failSubmit = false;
      throw const ApiFailure(ApiFailureKind.timeout, '응답 지연');
    }
    return saved;
  }
}

Future<void> press(WidgetTester tester, String label) async {
  final f = find.text(label);
  await tester.ensureVisible(f);
  await tester.tap(f);
  await tester.pumpAndSettle();
}

void main() {
  test('unknown create reuses UUID and unknown submit freezes original answers until readback', () async {
    final repo = UncertainRecall()..failCreate = true;
    final c = RecallController(repo, 'session');
    addTearDown(c.dispose);
    await c.start();
    expect(c.error, isNotNull);
    await c.start();
    expect(repo.requestIds[0], repo.requestIds[1]);
    c.answer(1, '정의와 조건');
    c.answer(2, '조건부터 확인');
    await c.submit();
    expect(c.saved, isFalse);
    expect(c.pendingWrite, isTrue);
    c.answer(1, '변경 시도');
    expect(c.answers[1], '정의와 조건');
    await c.refresh();
    expect(c.saved, isTrue);
    expect(c.completed, isFalse);
    expect(c.recall!.evaluationStatus, 'NOT_CONFIGURED');
    expect(c.answers[1], '정의와 조건');
    await c.submit();
    expect(repo.payloads.length, 1);
  });

  test('explicit same-payload retry does not create a second recall', () async {
    final repo = UncertainRecall();
    final c = RecallController(repo, 'session');
    addTearDown(c.dispose);
    await c.start();
    c.answer(1, '첫 답변');
    c.answer(2, '두 번째 답변');
    await c.submit();
    await c.submit();
    expect(repo.payloads[0], repo.payloads[1]);
    expect(repo.requestIds.length, 1);
    expect(c.saved, isTrue);
  });

  test('NOT_CONFIGURED and partial results stay distinct from incorrect or complete', () {
    final r = ServerRecall.fromJson({
      'recallId': '11111111-1111-4111-8111-111111111111',
      'status': 'SUBMITTED',
      'evaluationStatus': 'NOT_CONFIGURED',
      'questions': [
        {
          'questionNo': 1,
          'question': '정의를 설명하세요',
          'questionType': 'CONCEPT_EXPLANATION',
          'answer': '답변',
          'result': {'verdict': 'PARTIAL'},
        },
      ],
    });
    expect(r.evaluationStatus, 'NOT_CONFIGURED');
    expect(r.questions.single.verdict, 'PARTIAL');
    expect(r.questions.single.isCorrect, isNull);
  });

  for (final scale in [1.0, 2.0]) {
    testWidgets(
      'B3 recall retains answers across questions and shows saved-only result at 320px scale $scale',
      (tester) async {
        await tester.binding.setSurfaceSize(const Size(320, 568));
        addTearDown(() => tester.binding.setSurfaceSize(null));
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.light,
            builder: (context, child) => MediaQuery(
              data: MediaQuery.of(context)
                  .copyWith(textScaler: TextScaler.linear(scale)),
              child: child!,
            ),
            home: RecallPage(
              repository: ExampleRecallRepository(),
              sessionId: 'preview',
            ),
          ),
        );
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.byType(TextFormField));
        await tester.enterText(find.byType(TextFormField), '개념의 뜻과 조건을 설명합니다.');
        await press(tester, '다음 질문');
        await tester.ensureVisible(find.byType(TextFormField));
        await tester.enterText(
          find.byType(TextFormField),
          '조건을 확인한 뒤 풀이를 시작합니다.',
        );
        await press(tester, '이전');
        expect(
          tester.widget<TextFormField>(find.byType(TextFormField)).initialValue,
          '개념의 뜻과 조건을 설명합니다.',
        );
        await press(tester, '다음 질문');
        await press(tester, '답변 제출하기');
        expect(find.text('답변을 잘 남겼어요'), findsOneWidget);
        expect(find.text('답변은 저장됐어요. 현재는 평가 연결을 기다리고 있어요.'), findsOneWidget);
        expect(find.text('잘 떠올렸어요'), findsNothing);
        await press(tester, '결과 새로고침');
        expect(tester.takeException(), isNull);
      },
    );
  }

  testWidgets('unsent recall asks before discarding typed answers', (
    tester,
  ) async {
    final nav = GlobalKey<NavigatorState>();
    await tester.pumpWidget(
      MaterialApp(
        navigatorKey: nav,
        theme: AppTheme.light,
        home: const Scaffold(body: Text('목록')),
      ),
    );
    nav.currentState!.push(
      MaterialPageRoute<void>(
        builder: (_) => RecallPage(
          repository: ExampleRecallRepository(),
          sessionId: 'preview',
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextFormField), '아직 작성 중');
    await tester.tap(find.byTooltip('뒤로'));
    await tester.pumpAndSettle();
    expect(find.text('작성을 멈출까요?'), findsOneWidget);
    await press(tester, '계속 작성');
    expect(
      tester.widget<TextFormField>(find.byType(TextFormField)).initialValue,
      '아직 작성 중',
    );
    await tester.tap(find.byTooltip('뒤로'));
    await tester.pumpAndSettle();
    await press(tester, '나가기');
    expect(find.text('목록'), findsOneWidget);
  });
}
