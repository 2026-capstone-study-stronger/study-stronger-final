import 'package:study_stronger/data/study_repository.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/app.dart';
import 'package:study_stronger/features/study/study_flow.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/navigation/app_navigation.dart';

Future<void> tapTab(WidgetTester tester, AppTab tab) async {
  await tester.tap(find.byKey(ValueKey('app-tab-${tab.name}')));
  await tester.pumpAndSettle();
}

Future<void> tapText(WidgetTester tester, String text) async {
  await tester.ensureVisible(find.text(text));
  await tester.pumpAndSettle();
  await tester.tap(find.text(text));
  await tester.pumpAndSettle();
}

AppTab selected(WidgetTester tester) => tester
    .widget<AppBottomNavigation>(find.byType(AppBottomNavigation))
    .selectedTab;

void main() {
  testWidgets('home shows the latest session and refreshes today’s totals', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(320, 568));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final repository = InMemoryStudyRepository();
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day, 10);
    StudySession session(String id, DateTime started, int minutes) =>
        StudySession(
          id: id,
          subject: repository.subjects.first,
          units: [repository.subjects.first.units.first],
          startedAt: started,
          endedAt: started.add(const Duration(minutes: 30)),
          studyDuration: Duration(minutes: minutes),
          totalDuration: const Duration(minutes: 30),
        );

    await tester.pumpWidget(MyApp(createRepository: () => repository));
    await tester.pumpAndSettle();
    await tapTab(tester, AppTab.home);
    expect(find.text('오늘 시작한 학습 0회 완료'), findsOneWidget);
    expect(find.text('학습을 마치면 여기에 최근 기록이 표시돼요.'), findsOneWidget);
    await tapText(tester, '학습 시작');
    expect(selected(tester), AppTab.study);
    await repository.saveSession(session('today-latest', today, 20));
    await repository.saveSession(
      session('yesterday', DateTime(now.year, now.month, now.day - 1, 10), 30),
    );
    await repository.saveSession(
      session('today-earlier', today.subtract(const Duration(hours: 1)), 5),
    );
    await tapTab(tester, AppTab.home);
    expect(find.text('00:25:00'), findsOneWidget);
    expect(find.text('오늘 시작한 학습 2회 완료'), findsOneWidget);
    expect(find.text('공통수학1 · 다항식'), findsOneWidget);
    expect(find.textContaining('00:20:00'), findsOneWidget);
    await tapText(tester, '전체 학습 기록 보기');
    expect(selected(tester), AppTab.history);
    expect(find.text('학습 기록'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('problem result updates the course ranking once', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 568));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(
      MyApp(createRepository: InMemoryStudyRepository.new),
    );
    await tester.pumpAndSettle();

    await tapTab(tester, AppTab.problems);
    await tapText(tester, '나머지정리 풀기');
    await tapText(tester, '답 제출하기');
    expect(find.text('정수로 답을 입력해주세요.'), findsOneWidget);
    await tester.enterText(find.byType(TextFormField), '11');
    await tapText(tester, '답 제출하기');
    expect(find.text('Rating 1000 → 1008 (+8)'), findsOneWidget);
    await tapText(tester, '과목별 랭킹 보기');
    expect(selected(tester), AppTab.ranking);
    expect(find.text('1008점'), findsNWidgets(2));
    expect(find.text('2위'), findsOneWidget);

    await tapTab(tester, AppTab.problems);
    await tapText(tester, '문제 목록으로');
    await tapText(tester, '나머지정리 다시 풀기');
    await tester.enterText(find.byType(TextFormField), '11');
    await tapText(tester, '답 제출하기');
    expect(find.text('Rating 1008 → 1008 (0)'), findsOneWidget);
    await tapText(tester, '문제 목록으로');
    await tapText(tester, '이차함수의 최솟값 풀기');
    await tapText(tester, '힌트 보기 · Rating 미반영');
    await tester.enterText(find.byType(TextFormField), '−4');
    await tapText(tester, '답 제출하기');
    expect(find.text('정답이에요'), findsOneWidget);
    expect(find.text('Rating 1008 → 1008 (0)'), findsOneWidget);
    await tapText(tester, '과목별 랭킹 보기');
    await tapText(tester, '미적분Ⅰ');
    expect(find.text('1000점'), findsNWidgets(2));
    await tapTab(tester, AppTab.problems);
    await tapText(tester, '문제 목록으로');
    await tapText(tester, '접선의 기울기 풀기');
    await tester.enterText(find.byType(TextFormField), '10');
    await tapText(tester, '답 제출하기');
    expect(find.text('Rating 1000 → 1012 (+12)'), findsOneWidget);
    await tapText(tester, '문제 목록으로');
    await tapText(tester, '정적분 계산 풀기');
    await tester.enterText(find.byType(TextFormField), '5');
    await tapText(tester, '답 제출하기');
    expect(find.text('오답이에요'), findsOneWidget);
    expect(find.text('Rating 1012 → 1011 (-1)'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  for (final size in [const Size(390, 844), const Size(320, 568)]) {
    testWidgets('five tabs and preserved study/detail state $size', (
      tester,
    ) async {
      await tester.binding.setSurfaceSize(size);
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(
        MyApp(
          createRepository: () =>
              InMemoryStudyRepository(withDemoRecords: true),
        ),
      );
      await tester.pumpAndSettle();
      expect(selected(tester), AppTab.study);
      await tapText(tester, '미적분Ⅰ');
      await tapText(tester, '미분');
      await tapText(tester, '적분');
      await tapTab(tester, AppTab.home);
      expect(find.text('오늘의 학습'), findsOneWidget);
      await tapTab(tester, AppTab.ranking);
      expect(find.text('과목별 랭킹'), findsOneWidget);
      await tapTab(tester, AppTab.problems);
      expect(find.text('문제은행'), findsOneWidget);
      expect(find.text('학습 단원 선택'), findsNothing);
      await tapTab(tester, AppTab.study);
      expect(find.text('선택한 단원 2개'), findsOneWidget);
      await tapTab(tester, AppTab.history);
      expect(find.text('학습 기록'), findsOneWidget);
      await tester.ensureVisible(find.text('기록 상세 보기').first);
      await tester.tap(find.text('기록 상세 보기').first);
      await tester.pumpAndSettle();
      expect(selected(tester), AppTab.history);
      await tapText(tester, '평가 결과 확인');
      expect(find.text('예시 평가가 완료됐어요'), findsOneWidget);
      await tapTab(tester, AppTab.ranking);
      await tapTab(tester, AppTab.history);
      expect(find.text('예시 평가가 완료됐어요'), findsOneWidget);
      await tapTab(tester, AppTab.history);
      expect(find.text('학습 기록'), findsOneWidget);
      expect(find.text('예시 평가가 완료됐어요'), findsNothing);
      await tester.tap(find.byIcon(Icons.arrow_back));
      await tester.pumpAndSettle();
      expect(selected(tester), AppTab.study);
      expect(find.text('선택한 단원 2개'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }
  testWidgets('timer and form hide bar, leaving form restores original tab', (
    tester,
  ) async {
    await tester.pumpWidget(
      MyApp(
        createRepository: () => InMemoryStudyRepository(withDemoRecords: true),
      ),
    );
    await tester.pumpAndSettle();
    final controller = tester
        .widget<StudyFlow>(find.byType(StudyFlow))
        .controller!;
    controller.selectSubject(controller.subjects.first);
    controller.toggleUnit(controller.subject!.units.first);
    controller.prepare();
    controller.start();
    await tester.pumpAndSettle();
    expect(find.byType(AppBottomNavigation), findsNothing);
    await controller.finish();
    await tester.pumpAndSettle();
    expect(selected(tester), AppTab.study);
    await tapText(tester, '산출물 제출하기');
    expect(find.byType(AppBottomNavigation), findsNothing);
    await tester.enterText(find.byType(TextFormField).first, '제목');
    FocusManager.instance.primaryFocus?.unfocus();
    await tester.pumpAndSettle();
    await tester.tap(find.byType(IconButton));
    await tester.pumpAndSettle();
    await tapText(tester, '작성 취소');
    expect(selected(tester), AppTab.study);
    await tapTab(tester, AppTab.history);
    expect(selected(tester), AppTab.history);
    expect(find.text('학습 기록'), findsOneWidget);
    expect(find.text('제목'), findsNothing);
  });
}
