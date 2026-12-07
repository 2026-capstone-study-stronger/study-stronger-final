import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/features/history/history_page.dart';
import 'package:study_stronger/features/submissions/learning_widgets.dart';

Future<void> press(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

// Demo sessions may belong to the previous month early in a month.
Future<void> selectCalendarDate(WidgetTester tester, DateTime date) async {
  await press(tester, find.text('이번 달'));
  final today = DateTime.now();
  final delta = (date.year - today.year) * 12 + date.month - today.month;
  for (var i = 0; i < delta.abs(); i++) {
    await press(tester, find.byTooltip(delta < 0 ? '이전 달' : '다음 달'));
  }
  await press(tester, find.byKey(ValueKey('calendar-${studyDate(date)}')));
}

void main() {
  for (final size in [const Size(390, 844), const Size(320, 568)]) {
    testWidgets(
      'history sections, calendar results and empty states at $size',
      (tester) async {
        await tester.binding.setSurfaceSize(size);
        addTearDown(() => tester.binding.setSurfaceSize(null));
        final repo = InMemoryStudyRepository(withDemoRecords: true);
        addTearDown(repo.dispose);
        await tester.pumpWidget(
          MaterialApp(home: HistoryPage(repository: repo)),
        );
        expect(find.text('채점 기록'), findsOneWidget);
        expect(find.text('캘린더'), findsOneWidget);
        expect(find.text('통계'), findsOneWidget);
        final primary = find.widgetWithText(FilledButton, '평가 결과 확인');
        expect(primary, findsNothing);
        await press(
          tester,
          find.byKey(const ValueKey('history-card-demo-session-0')),
        );
        expect(tester.widget<FilledButton>(primary).onPressed, isNotNull);
        expect(
          find.descendant(
            of: find.byKey(const ValueKey('history-card-demo-session-0')),
            matching: primary,
          ),
          findsOneWidget,
        );
        await press(
          tester,
          find.byKey(const ValueKey('history-card-demo-session-1')),
        );
        expect(primary, findsOneWidget);
        expect(
          find.descendant(
            of: find.byKey(const ValueKey('history-card-demo-session-0')),
            matching: primary,
          ),
          findsNothing,
        );
        expect(
          find.descendant(
            of: find.byKey(const ValueKey('history-card-demo-session-1')),
            matching: primary,
          ),
          findsOneWidget,
        );
        await press(
          tester,
          find.byKey(const ValueKey('history-tab-statistics')),
        );
        expect(find.text('평가 등급 분포'), findsOneWidget);
        expect(find.text('3개'), findsOneWidget);
        expect(find.text('2개'), findsOneWidget);
        expect(find.text('1개'), findsOneWidget);
        await press(tester, find.byKey(const ValueKey('history-tab-calendar')));
        final full = repo.sessions.firstWhere((s) => s.id == 'demo-session-0');
        await selectCalendarDate(tester, full.startedAt);
        expect(find.text('하루 학습 기록'), findsOneWidget);
        await press(tester, find.text('회상 결과 확인'));
        expect(find.text('75%'), findsOneWidget);
        await press(tester, find.text('복습 일정 확인'));
        expect(find.text('복습 일정 · 예시'), findsOneWidget);
        await press(tester, find.text('닫기'));
        await press(tester, find.text('학습 기록 확인'));
        await press(tester, find.text('복습 결과 확인'));
        expect(find.text('3문제 중 2문제 정답 · 예시'), findsOneWidget);
        await press(tester, find.text('복습 마치기'));
        await tester.tap(find.byTooltip('뒤로'));
        await tester.pumpAndSettle();
        final empty = repo.sessions.firstWhere(
          (s) => s.id == 'demo-study-only',
        );
        await selectCalendarDate(tester, empty.startedAt);
        expect(find.text('산출물 미제출'), findsOneWidget);
        expect(
          tester
              .widget<FilledButton>(
                find.widgetWithText(FilledButton, '회상 결과 확인'),
              )
              .onPressed,
          isNull,
        );
        expect(
          tester
              .widget<FilledButton>(
                find.widgetWithText(FilledButton, '복습 결과 확인'),
              )
              .onPressed,
          isNull,
        );
        expect(
          tester
              .widget<FilledButton>(
                find.widgetWithText(FilledButton, '산출물 · 평가 · 피드백 확인'),
              )
              .onPressed,
          isNull,
        );
        await tester.tap(find.byTooltip('뒤로'));
        await tester.pumpAndSettle();
        final future = DateTime(
          DateTime.now().year,
          DateTime.now().month + 1,
          1,
        );
        await selectCalendarDate(tester, future);
        expect(find.text('학습 기록 없음'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  }
  testWidgets('empty statistics and filter do not manufacture data', (
    tester,
  ) async {
    final repo = InMemoryStudyRepository();
    addTearDown(repo.dispose);
    await tester.pumpWidget(MaterialApp(home: HistoryPage(repository: repo)));
    expect(find.text('아직 기록이 없어요'), findsOneWidget);
    await press(tester, find.byKey(const ValueKey('history-tab-statistics')));
    expect(find.text('아직 통계가 없어요'), findsOneWidget);
    expect(find.text('3개'), findsNothing);
  });
}
