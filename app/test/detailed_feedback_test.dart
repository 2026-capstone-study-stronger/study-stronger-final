import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/feedback_repository.dart';
import 'package:study_stronger/data/example_feedback_repository.dart';
import 'package:study_stronger/features/feedback/detailed_feedback_page.dart';
import 'package:study_stronger/features/feedback/feedback_controller.dart';
import 'package:study_stronger/features/feedback/feedback_source.dart';
import 'package:study_stronger/features/feedback/feedback_visuals.dart';
import 'package:study_stronger/models/detailed_feedback.dart';
import 'package:study_stronger/theme/app_theme.dart';

Map<String, dynamic> sample() =>
    jsonDecode(File('assets/examples/feedback_live.json').readAsStringSync())
        as Map<String, dynamic>;
const query = FeedbackQuery(submissionId: 'feedback-example', itemIndex: 0);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  test('team live contract retains diagnostics, null verification and source distinctions', () {
    final f = DetailedFeedback.fromJson(sample());
    expect(f.itemIndex, 0);
    expect(f.concept!.code, 'MATH-2022-CAL1-DIFF-006');
    expect(f.model!.fixed.single.verified, isNull);
    expect(f.summary.levelEstimate, isNull);
    expect(f.similarQuestions.every((q) => !q.hasRealRate), isTrue);
    expect(f.visuals.single.intervals.length, 3);
    final j = sample();
    j['contractVersion'] = 'UNKNOWN';
    expect(() => DetailedFeedback.fromJson(j), throwsFormatException);
  });
  test(
    'malformed coordinates, nonfinite graphs and guessed rates cannot pass',
    () {
      expect(
        () => FeedbackBlock(id: 'x', page: 1, text: '', bbox: [.8, .1, .2, .5]),
        throwsFormatException,
      );
      expect(
        () => FeedbackVisual.fromJson({
          'kind': 'function_plot',
          'points': [
            [double.nan, 1],
          ],
        }),
        throwsFormatException,
      );
      final unknown = RelatedQuestion.fromJson({
        'sourceKey': 'official',
        'correctRate': .5,
        'rateSource': 'AI 추정',
      });
      expect(unknown.hasRealRate, isFalse);
      expect(
        () => RelatedQuestion.fromJson({
          'sourceKey': 'official',
          'correctRate': 1.2,
        }),
        throwsFormatException,
      );
      final j = sample();
      (j['modelFeedback']['fixedLines'] as List).first['verified'] = false;
      expect(DetailedFeedback.fromJson(j).model!.fixed, isEmpty);
    },
  );
  test(
    'preview refuses unrelated submission and UI never receives fake real data',
    () async {
      expect(
        await ExampleFeedbackRepository().load(
          const FeedbackQuery(submissionId: 'real-submission', itemIndex: 0),
        ),
        isNull,
      );
    },
  );
  test(
    'late loads cannot overwrite new request or notify after disposal',
    () async {
      final first = Completer<FeedbackBundle?>(),
          second = Completer<FeedbackBundle?>();
      var count = 0;
      final c = FeedbackController(
        CallbackFeedbackRepository(
          (_) => ++count == 1 ? first.future : second.future,
        ),
        query,
      );
      final one = c.load();
      final two = c.load();
      second.complete(
        FeedbackBundle(feedback: DetailedFeedback.fromJson(sample())),
      );
      await two;
      first.complete(null);
      await one;
      expect(c.state, FeedbackLoadState.ready);
      c.dispose();
    },
  );
  for (final size in [
    const Size(320, 568),
    const Size(390, 844),
    const Size(1200, 850),
  ]) {
    testWidgets(
      'complete feedback is responsive, hints progressive, fake rates absent $size',
      (tester) async {
        await tester.binding.setSurfaceSize(size);
        addTearDown(() => tester.binding.setSurfaceSize(null));
        // Asset I/O uses real asynchronous work; don't wait for it in the fake
        // animation clock while an indeterminate progress indicator is running.
        final bundle = await tester.runAsync(
          () => ExampleFeedbackRepository().load(query),
        );
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.light,
            home: DetailedFeedbackPage(
              repository: CallbackFeedbackRepository((_) async => bundle),
              query: query,
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
        expect(find.text('첨삭 화면 예시'), findsOneWidget);
        final j = sample();
        // A custom DefaultTextStyle must retain the bundled Korean family;
        // otherwise the release web build may rely on an unavailable fallback.
        final summaryContext = tester.element(
          find.text(j['summary']['headline']),
        );
        expect(
          DefaultTextStyle.of(summaryContext).style.fontFamily,
          'Noto Sans KR',
        );
        expect(find.text(j['hints'][1]['text']), findsNothing);
        expect(find.text('시험용 가짜 값 (팀 예시 문항이라 실제 정답률 없음)'), findsNothing);
        expect(find.textContaining('62.0%'), findsNothing);
        await tester.ensureVisible(find.text('2단계 힌트'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('2단계 힌트'));
        await tester.pumpAndSettle();
        expect(find.text(j['hints'][1]['text']), findsOneWidget);
        expect(
          find.text(j['modelFeedback']['selfExplainPrompt']),
          findsNothing,
        );
        await tester.ensureVisible(
          find.byKey(const ValueKey('reveal-model-feedback')),
        );
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('reveal-model-feedback')));
        await tester.pumpAndSettle();
        expect(
          find.text(j['modelFeedback']['selfExplainPrompt']),
          findsOneWidget,
        );
        await tester.ensureVisible(find.text('그림으로 이해하기'));
        await tester.pumpAndSettle();
        expect(find.byType(FeedbackVisualView), findsOneWidget);
        await tester.ensureVisible(find.text('다음 학습으로 이어가기'));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
        final rect = tester.getRect(find.byType(FeedbackSource));
        expect(rect.width, lessThanOrEqualTo(350));
      },
    );
  }
  testWidgets('error retry, empty state and review flag are honest', (
    tester,
  ) async {
    var calls = 0;
    final repo = CallbackFeedbackRepository((_) async {
      if (++calls == 1) throw Exception('private error');
      return null;
    });
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light,
        home: DetailedFeedbackPage(repository: repo, query: query),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('첨삭을 불러오지 못했어요'), findsOneWidget);
    await tester.tap(find.text('다시 불러오기'));
    await tester.pumpAndSettle();
    expect(find.text('아직 상세 첨삭이 없어요'), findsOneWidget);
    final j = sample();
    j['needsReview'] = true;
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light,
        home: DetailedFeedbackPage(
          key: const ValueKey('review'),
          repository: CallbackFeedbackRepository(
            (_) async => FeedbackBundle(feedback: DetailedFeedback.fromJson(j)),
          ),
          query: query,
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('확인이 필요한 첨삭'), findsOneWidget);
    expect(find.text('선생님 확인 중'), findsNothing);
  });
  testWidgets('missing block positions do not invent an image highlight', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: FeedbackSource(
            bundle: FeedbackBundle(
              feedback: DetailedFeedback.fromJson(sample()),
              pages: [
                FeedbackSourcePage(
                  number: 1,
                  width: 600,
                  height: 400,
                  isIllustration: true,
                ),
              ],
            ),
            page: 1,
            onMark: (_) {},
          ),
        ),
      ),
    );
    expect(find.textContaining('일부 표시의 위치 정보가 없어요'), findsOneWidget);
    expect(find.byKey(const ValueKey('mark-p1-b3')), findsNothing);
    expect(tester.takeException(), isNull);
  });
}
