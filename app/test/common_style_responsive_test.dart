import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/features/study/study_controller.dart';
import 'package:study_stronger/features/study/study_flow.dart';
import 'package:study_stronger/features/submissions/record_pages.dart';
import 'package:study_stronger/features/submissions/submission_form.dart';
import 'package:study_stronger/navigation/app_navigation.dart';
import 'package:study_stronger/theme/app_theme.dart';

void main() {
  for (final scale in [1.6, 2.0]) {
    testWidgets('common theme stays usable at 320px and text scale $scale', (
      tester,
    ) async {
      await tester.binding.setSurfaceSize(const Size(320, 568));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final repo = InMemoryStudyRepository(withDemoRecords: true);
      final study = StudyController(repository: repo);
      addTearDown(() {
        study.dispose();
        repo.dispose();
      });
      Future<void> show(Widget page) async {
        await tester.pumpWidget(
          MaterialApp(
            key: UniqueKey(),
            theme: AppTheme.light,
            builder: (context, child) => MediaQuery(
              data: MediaQuery.of(context)
                  .copyWith(textScaler: TextScaler.linear(scale)),
              child: child!,
            ),
            home: page,
          ),
        );
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
      }

      Future<void> press(Finder finder) async {
        await tester.ensureVisible(finder);
        await tester.tap(finder);
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
      }

      study.selectSubject(repo.subjects[3]);
      study.toggleUnit(repo.subjects[3].units.first);
      study.prepare();
      study.setGoal(25);
      await show(StudyFlow(repository: repo, controller: study));
      await press(find.text('타이머로 학습 시작'));
      expect(find.byKey(const Key('study-time')), findsOneWidget);
      await study.finish();
      await tester.pump();
      expect(tester.takeException(), isNull);
      await show(SubmissionForm(repository: repo, session: study.result!));
      await press(find.text('산출물 제출하기'));
      expect(find.text('제목을 입력해주세요.'), findsOneWidget);
      final record = repo.submissions.records.first;
      await show(RecordPage(repository: repo, id: record.id));
      await press(find.text('평가 결과 확인'));
      expect(find.text('예시 평가 결과'), findsOneWidget);
      await show(HistoryPage(repository: repo));
      await press(find.byKey(const ValueKey('history-tab-statistics')));
      await press(find.byKey(const ValueKey('history-tab-calendar')));
      await show(
        Scaffold(
          bottomNavigationBar: AppBottomNavigation(
            selectedTab: AppTab.study,
            onSelected: (_) {},
          ),
        ),
      );
      expect(find.byKey(const ValueKey('app-tab-history')), findsOneWidget);
    });
  }
}
