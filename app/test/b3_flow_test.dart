import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/app.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/features/auth/b3_app.dart';
import 'package:study_stronger/features/home/b3_home_page.dart';
import 'package:study_stronger/features/study/study_controller.dart';
import 'package:study_stronger/models/app_profile.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/navigation/app_shell.dart';
import 'package:study_stronger/theme/app_theme.dart';

class RetryUntimedRepository extends InMemoryStudyRepository {
  final attempts = <StudySession>[];
  @override
  Future<void> saveUntimedSession(StudySession session) async {
    attempts.add(session);
    if (attempts.length == 1) throw StateError('offline');
    await super.saveUntimedSession(session);
  }
}

Future<void> press(WidgetTester tester, String label) async {
  final finder = find.text(label);
  await tester.ensureVisible(finder);
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

void main() {
  test('untimed retry preserves identity and never enters a timer', () async {
    final repo = RetryUntimedRepository();
    final study = StudyController(repository: repo);
    addTearDown(() {
      study.dispose();
      repo.dispose();
    });
    study.selectSubject(repo.subjects.first);
    study.toggleUnit(study.subject!.units.first);
    study.prepare();
    expect(await study.prepareSubmissionWithoutTimer(), isFalse);
    expect(study.step, StudyStep.ready);
    expect(await study.prepareSubmissionWithoutTimer(), isTrue);
    expect(repo.attempts[0], same(repo.attempts[1]));
    expect(study.step, StudyStep.complete);
    expect(study.isRunning, isFalse);
    expect(repo.sessions.single.timeMeasured, isFalse);
    expect(await study.prepareSubmissionWithoutTimer(), isFalse);
    expect(repo.attempts.length, 2);
  });

  testWidgets(
    'signup preview requires a nickname and explicit required consent',
    (tester) async {
      await tester.pumpWidget(
        MaterialApp(theme: AppTheme.light, home: const SignupPreviewPage()),
      );
      final action = find.widgetWithText(InkWell, '예시 프로필로 시작하기');
      expect(tester.widget<InkWell>(action).onTap, isNull);
      await tester.enterText(
        find.byKey(const Key('signup-nickname')),
        '  공강친구  ',
      );
      await tester.pump();
      expect(tester.widget<InkWell>(action).onTap, isNull);
      await press(tester, '필수 동의 항목 · 예시');
      expect(tester.widget<InkWell>(action).onTap, isNotNull);
      await tester.enterText(find.byKey(const Key('signup-nickname')), '   ');
      await tester.pump();
      expect(tester.widget<InkWell>(action).onTap, isNull);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('B3 guest home opens untimed submission and keeps four tabs', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(390, 844));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final repo = InMemoryStudyRepository();
    await tester.pumpWidget(
      MyApp(
        createRepository: () => repo,
        profile: const AppProfile(nickname: '게스트', preview: true, guest: true),
        onLogout: () {},
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('게스트 님  ›'), findsOneWidget);
    expect(find.byKey(const Key('app-tab-study')), findsNothing);
    await press(tester, '풀이 올리기');
    await tester.tap(find.byKey(const Key('study-subject-selector')));
    await tester.pumpAndSettle();
    await press(tester, '공통수학1');
    await press(tester, repo.subjects.first.units.first.name);
    await press(tester, '이 단원으로 계속하기');
    expect(find.text('타이머로 학습 시작'), findsNothing);
    expect(find.byKey(const Key('submission-title')), findsOneWidget);
    expect(find.text('제출하고 평가받기'), findsOneWidget);
    expect(repo.sessions.single.timeMeasured, isFalse);
    expect(tester.takeException(), isNull);
  });

  testWidgets('guest preview upgrade keeps repository and existing records', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(390, 844));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(const B3App(preview: true));
    await tester.pumpAndSettle();
    await press(tester, '게스트로 체험하기');
    final before = tester.widget<AppShell>(find.byType(AppShell)).repository;
    final records = before.submissions.records.map((r) => r.id).toList();
    await tester.tap(find.byKey(const Key('home-account')));
    await tester.pumpAndSettle();
    await press(tester, '기록을 유지하고 가입하기 · 예시');
    await tester.enterText(find.byKey(const Key('signup-nickname')), '새 닉네임');
    await press(tester, '필수 동의 항목 · 예시');
    await press(tester, '예시 프로필로 시작하기');
    await press(tester, '나중에 입력하기');
    expect(find.text('새 닉네임 님  ›'), findsOneWidget);
    final after = tester.widget<AppShell>(find.byType(AppShell)).repository;
    expect(after, same(before));
    expect(after.submissions.records.map((r) => r.id).toList(), records);
    expect(tester.takeException(), isNull);
  });

  for (final scale in [1.0, 2.0]) {
    testWidgets('B3 welcome and home fit 320px at scale $scale', (
      tester,
    ) async {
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
          home: WelcomePage(preview: true, onEnter: (_) {}),
        ),
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          builder: (context, child) => MediaQuery(
            data: MediaQuery.of(context)
                .copyWith(textScaler: TextScaler.linear(scale)),
            child: child!,
          ),
          home: const SignupPreviewPage(),
        ),
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      final repo = InMemoryStudyRepository();
      final study = StudyController(repository: repo);
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          builder: (context, child) => MediaQuery(
            data: MediaQuery.of(context)
                .copyWith(textScaler: TextScaler.linear(scale)),
            child: child!,
          ),
          home: B3HomePage(
            repository: repo,
            study: study,
            profile: const AppProfile(
              nickname: '아주 긴 닉네임도 줄바꿈해서 보여요',
              preview: true,
            ),
            unreadCount: 2,
            onStudy: () {},
            onUpload: () {},
            onAccount: () {},
            onInbox: () {},
            onHistory: () {},
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const B3App(preview: true));
      study.dispose();
      repo.dispose();
      await tester.pumpAndSettle();
      await press(tester, '게스트로 체험하기');
      expect(find.text('게스트 님  ›'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await tester.tap(find.byKey(const Key('home-account')));
      await tester.pumpAndSettle();
      await press(tester, '로그아웃');
      await tester.tap(find.widgetWithText(TextButton, '로그아웃'));
      await tester.pumpAndSettle();
      expect(find.text('시작하기'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }
}
