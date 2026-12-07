import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/history_data.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/features/history/history_details.dart';
import 'package:study_stronger/features/study/study_controller.dart';
import 'package:study_stronger/features/study/study_flow.dart';
import 'package:study_stronger/features/submissions/submission_form.dart';
import 'package:study_stronger/navigation/app_overlays.dart';

import 'submission_flow_test.dart' as fixtures;

void insideApp(WidgetTester tester, Finder surface, Size size) {
  final rect = tester.getRect(surface);
  final width = size.width < appViewportWidth ? size.width : appViewportWidth;
  expect(rect.left, greaterThanOrEqualTo((size.width - width) / 2));
  expect(rect.right, lessThanOrEqualTo((size.width + width) / 2));
  expect(rect.top, greaterThanOrEqualTo(0));
  expect(rect.bottom, lessThanOrEqualTo(size.height));
}

Finder dialogSurface() => find
    .descendant(
      of: find.byType(AppAlertDialog),
      matching: find.byType(Material),
    )
    .first;
Widget app(Widget home, double scale) => MaterialApp(
  builder: (context, child) => MediaQuery(
    data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(scale)),
    child: child!,
  ),
  home: home,
);
Future<void> press(WidgetTester tester, String label) async {
  await tester.ensureVisible(find.text(label));
  await tester.tap(find.text(label));
  await tester.pumpAndSettle();
}

void main() {
  for (final config in [
    (const Size(320, 568), 1.0),
    (const Size(390, 844), 1.0),
    (const Size(947, 920), 1.0),
    (const Size(320, 400), 1.6),
  ]) {
    final size = config.$1;
    final scale = config.$2;
    testWidgets(
      'finish dialog is contained and actions still work $size scale $scale',
      (tester) async {
        await tester.binding.setSurfaceSize(size);
        addTearDown(() => tester.binding.setSurfaceSize(null));
        final repo = InMemoryStudyRepository();
        final c = StudyController(repository: repo);
        addTearDown(repo.dispose);
        addTearDown(c.dispose);
        c.selectSubject(c.subjects.first);
        c.toggleUnit(c.subject!.units.first);
        c.prepare();
        c.start();
        await tester.pumpWidget(
          app(StudyFlow(repository: repo, controller: c), scale),
        );
        await tester.pumpAndSettle();
        await press(tester, '학습 종료');
        insideApp(tester, dialogSurface(), size);
        await press(tester, '계속 학습하기');
        expect(c.isRunning, isTrue);
        await press(tester, '학습 종료');
        await press(tester, '종료하기');
        expect(c.step, StudyStep.complete);
        expect(repo.sessions.length, 1);
        expect(tester.takeException(), isNull);
      },
    );
    testWidgets(
      'discard dialog is contained and cancel preserves text $size scale $scale',
      (tester) async {
        await tester.binding.setSurfaceSize(size);
        addTearDown(() => tester.binding.setSurfaceSize(null));
        final repo = InMemoryStudyRepository();
        addTearDown(repo.dispose);
        await tester.pumpWidget(
          app(
            Builder(
              builder: (context) => Scaffold(
                body: TextButton(
                  onPressed: () => Navigator.push(
                    context,
                    MaterialPageRoute<void>(
                      builder: (_) => SubmissionForm(
                        repository: repo,
                        session: fixtures.sessionFor(repo),
                      ),
                    ),
                  ),
                  child: const Text('open'),
                ),
              ),
            ),
            scale,
          ),
        );
        await press(tester, 'open');
        await tester.ensureVisible(find.byType(TextFormField));
        await tester.enterText(find.byType(TextFormField), '유지할 제목');
        FocusManager.instance.primaryFocus?.unfocus();
        await tester.pumpAndSettle();
        await tester.tap(find.byTooltip('뒤로'));
        await tester.pumpAndSettle();
        insideApp(tester, dialogSurface(), size);
        await press(tester, '계속 작성');
        expect(find.text('유지할 제목'), findsOneWidget);
        await tester.tap(find.byTooltip('뒤로'));
        await tester.pumpAndSettle();
        await press(tester, '작성 취소');
        expect(find.text('open'), findsOneWidget);
        expect(repo.submissions.records, isEmpty);
        expect(tester.takeException(), isNull);
      },
    );
    testWidgets(
      'schedule and error message stay contained $size scale $scale',
      (tester) async {
        await tester.binding.setSurfaceSize(size);
        addTearDown(() => tester.binding.setSurfaceSize(null));
        final repo = InMemoryStudyRepository(withDemoRecords: true);
        addTearDown(repo.dispose);
        final entry = historyEntries(repo)
            .firstWhere((e) => e.preview.recall != null);
        await tester.pumpWidget(app(RecallResultPage(entry: entry), scale));
        await tester.pumpAndSettle();
        await press(tester, '복습 일정 확인');
        insideApp(
          tester,
          find.byKey(const ValueKey('review-schedule-panel')),
          size,
        );
        await press(tester, '닫기');
        await tester.pumpWidget(
          app(
            Builder(
              builder: (context) => Scaffold(
                body: TextButton(
                  onPressed: () =>
                      showAppMessage(context, '파일 저장에 실패했어요. 다시 시도해주세요.'),
                  child: const Text('오류 표시'),
                ),
              ),
            ),
            scale,
          ),
        );
        await press(tester, '오류 표시');
        insideApp(
          tester,
          find
              .descendant(
                of: find.byType(SnackBar),
                matching: find.byType(Material),
              )
              .first,
          size,
        );
        expect(tester.takeException(), isNull);
      },
    );
  }
}
