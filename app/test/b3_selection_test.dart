import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/app.dart';
import 'package:study_stronger/data/preview_load.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/features/study/study_controller.dart';
import 'package:study_stronger/features/study/study_flow.dart';
import 'package:study_stronger/models/app_profile.dart';
import 'package:study_stronger/navigation/app_navigation.dart';
import 'package:study_stronger/theme/app_theme.dart';

class SingleUnitRepository extends InMemoryStudyRepository {
  @override
  bool get isDemo => false;
}

Future<void> showSelection(
  WidgetTester tester,
  StudyRepository repo,
  StudyController controller, {
  double scale = 1,
}) async {
  await tester.pumpWidget(
    MaterialApp(
      theme: AppTheme.light,
      builder: (context, child) => MediaQuery(
        data: MediaQuery.of(context)
            .copyWith(textScaler: TextScaler.linear(scale)),
        child: child!,
      ),
      home: Center(
        child: SizedBox(
          width: 390,
          child: Scaffold(
            body: Column(
              children: [
                Expanded(
                  child: StudyFlow(
                    repository: repo,
                    controller: controller,
                    b3: true,
                  ),
                ),
                AppBottomNavigation(
                  selectedTab: AppTab.study,
                  compact: true,
                  onSelected: (_) {},
                ),
              ],
            ),
          ),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

Future<void> openSubjects(WidgetTester tester) async {
  await tester.ensureVisible(find.byKey(const Key('study-subject-selector')));
  await tester.tap(find.byKey(const Key('study-subject-selector')));
  await tester.pumpAndSettle();
}

void main() {
  for (final size in [
    const Size(390, 844),
    const Size(320, 568),
    const Size(1200, 900),
  ]) {
    for (final scale in [1.0, 2.0]) {
      testWidgets(
        'B3 inline menu stays below field and inside app $size scale $scale',
        (tester) async {
          await tester.binding.setSurfaceSize(size);
          addTearDown(() => tester.binding.setSurfaceSize(null));
          final repo = InMemoryStudyRepository();
          final controller = StudyController(repository: repo);
          addTearDown(() {
            controller.dispose();
            repo.dispose();
          });
          controller.selectSubject(repo.subjects[3]);
          controller.toggleUnit(controller.subject!.units[1]);
          await showSelection(tester, repo, controller, scale: scale);
          expect(find.byType(CheckboxListTile), findsNothing);
          expect(find.text('과목·단원 선택'), findsOneWidget);
          expect(find.text('전체 과목 보기  ›'), findsNothing);
          await openSubjects(tester);
          final field = tester.getRect(
            find.byKey(const Key('study-subject-selector')),
          );
          final menu = tester.getRect(
            find.byKey(const Key('study-subject-menu')),
          );
          expect(menu.top, closeTo(field.bottom + 6, .1));
          expect(menu.left, closeTo(field.left, .1));
          expect(menu.width, closeTo(field.width, .1));
          expect(menu.bottom, lessThanOrEqualTo(size.height));
          expect(menu.left, greaterThanOrEqualTo(0));
          expect(menu.right, lessThanOrEqualTo(size.width));
          expect(find.byType(BottomSheet), findsNothing);
          await tester.sendKeyEvent(LogicalKeyboardKey.escape);
          await tester.pumpAndSettle();
          expect(find.byKey(const Key('study-subject-menu')), findsNothing);
          await openSubjects(tester);
          final first = find.byKey(
            ValueKey('study-subject-${repo.subjects.first.id}'),
          );
          await tester.ensureVisible(first);
          await tester.tap(first);
          await tester.pumpAndSettle();
          expect(controller.subject, repo.subjects.first);
          expect(controller.selectedUnits, isEmpty);
          expect(find.byKey(const Key('study-subject-menu')), findsNothing);
          final next = find.widgetWithText(InkWell, '이 단원으로 계속하기');
          expect(tester.widget<InkWell>(next).onTap, isNull);
          final unit = find.byKey(
            ValueKey('study-unit-${repo.subjects.first.units.first.id}'),
          );
          await tester.ensureVisible(unit);
          await tester.tap(unit);
          await tester.pumpAndSettle();
          expect(
            controller.selectedUnits.single,
            repo.subjects.first.units.first,
          );
          await tester.tap(next);
          await tester.pumpAndSettle();
          expect(controller.step, StudyStep.ready);
          expect(find.text('공부 시작하기'), findsOneWidget);
          expect(tester.takeException(), isNull);
        },
      );
    }
  }

  testWidgets('demo multiple units and real single unit policy are preserved', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(390, 844));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    for (final repo in [InMemoryStudyRepository(), SingleUnitRepository()]) {
      final controller = StudyController(repository: repo);
      controller.selectSubject(repo.subjects.first);
      await showSelection(tester, repo, controller);
      for (final unit in repo.subjects.first.units.take(2)) {
        await tester.tap(find.byKey(ValueKey('study-unit-${unit.id}')));
        await tester.pumpAndSettle();
      }
      expect(controller.selectedUnits.length, repo.isDemo ? 2 : 1);
      await tester.pumpWidget(const SizedBox());
      controller.dispose();
      repo.dispose();
    }
    expect(tester.takeException(), isNull);
  });

  testWidgets('load failure closes menu, disables continue and can recover', (
    tester,
  ) async {
    final repo = InMemoryStudyRepository();
    final controller = StudyController(repository: repo);
    addTearDown(() {
      controller.dispose();
      repo.dispose();
    });
    controller.selectSubject(repo.subjects.first);
    controller.toggleUnit(controller.subject!.units.first);
    await showSelection(tester, repo, controller);
    await openSubjects(tester);
    final loading = repo.subjectLoad.load(PreviewLoadScenario.failure);
    await tester.pump(const Duration(seconds: 1));
    await loading;
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('study-subject-menu')), findsNothing);
    expect(find.text('목록을 불러오지 못했어요.'), findsOneWidget);
    expect(
      tester.widget<InkWell>(find.widgetWithText(InkWell, '이 단원으로 계속하기')).onTap,
      isNull,
    );
    await tester.tap(find.text('다시 불러오기'));
    await tester.pump(const Duration(seconds: 1));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('study-subject-selector')), findsOneWidget);
    expect(controller.selectedUnits, isNotEmpty);
    expect(tester.takeException(), isNull);
  });

  testWidgets('switching tabs dismisses anchored menu and back returns home', (
    tester,
  ) async {
    final repo = InMemoryStudyRepository();
    await tester.pumpWidget(
      MyApp(
        createRepository: () => repo,
        profile: const AppProfile(nickname: '공강이친구', preview: true),
        onLogout: () {},
      ),
    );
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('공부하기'));
    await tester.tap(find.text('공부하기'));
    await tester.pumpAndSettle();
    expect(find.text('앱 안 알림 · 메모리 보관'), findsNothing);
    await openSubjects(tester);
    await tester.tap(find.byKey(const Key('app-tab-history')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('study-subject-menu')), findsNothing);
    await tester.tap(find.byKey(const Key('app-tab-home')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('공부하기'));
    await tester.tap(find.text('공부하기'));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('홈으로 돌아가기'));
    await tester.pumpAndSettle();
    expect(find.text('공강이친구 님  ›'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
