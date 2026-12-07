import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/app.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/data/submission_store.dart';
import 'package:study_stronger/features/submissions/record_pages.dart';
import 'package:study_stronger/features/notifications/notification_widgets.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/navigation/app_shell.dart';

import 'evaluation_notifications_test.dart' as fixtures;

const capturePopup = bool.fromEnvironment('CAPTURE_POPUP');
Future<void> capturePreview(WidgetTester tester) async {
  await tester.runAsync(() async {
    final boundary = tester.renderObject<RenderRepaintBoundary>(
      find.byKey(const ValueKey('popup-preview-root')),
    );
    final image = await boundary.toImage(pixelRatio: 1);
    final data = await image.toByteData(format: ui.ImageByteFormat.png);
    await File('docs/screenshots/evaluation-top-popup-preview.png')
        .writeAsBytes(data!.buffer.asUint8List());
    image.dispose();
  });
}

void main() {
  for (final size in [
    const Size(320, 568),
    const Size(390, 844),
    const Size(947, 920),
  ]) {
    testWidgets('top popup stays inside app and opens its result $size', (
      tester,
    ) async {
      await tester.binding.setSurfaceSize(size);
      addTearDown(() => tester.binding.setSurfaceSize(null));
      ThemeData? previewTheme;
      final originalShadows = debugDisableShadows;
      if (capturePopup) {
        final oldShadows = debugDisableShadows;
        debugDisableShadows = false;
        addTearDown(() => debugDisableShadows = oldShadows);
        await tester.runAsync(() async {
          for (final font in {
            'Roboto': 'C:/Windows/Fonts/malgun.ttf',
            'MaterialIcons': 'C:/src/flutter/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf',
          }.entries) {
            final loader = FontLoader(font.key)
              ..addFont(
                File(font.value)
                    .readAsBytes()
                    .then((bytes) => ByteData.sublistView(bytes)),
              );
            await loader.load();
          }
        });
        await tester.pumpWidget(
          MyApp(
            createRepository: () =>
                InMemoryStudyRepository(withDemoRecords: true),
          ),
        );
        await tester.pumpAndSettle();
        previewTheme = tester
            .widget<MaterialApp>(find.byType(MaterialApp))
            .theme;
      }
      final repo = InMemoryStudyRepository(
        submissionStore: SubmissionStore(
          saveDelay: Duration.zero,
          service: const DummyEvaluationService(delay: Duration(seconds: 1)),
        ),
      );
      addTearDown(repo.dispose);
      late StudySubmission record;
      await tester.runAsync(() async {
        record = await fixtures.makeRecord(repo, 'popup');
      });
      await tester.pumpWidget(
        RepaintBoundary(
          key: const ValueKey('popup-preview-root'),
          child: MaterialApp(
            debugShowCheckedModeBanner: false,
            theme: previewTheme,
            home: AppShell(repository: repo),
          ),
        ),
      );
      await tester.pumpAndSettle();
      final barriersBefore = find.byType(ModalBarrier).evaluate().length;
      final task = repo.submissions.evaluate(record.id);
      await tester.pump();
      await tester.pump(const Duration(seconds: 1));
      await tester.pump();
      await task;
      final popup = find.byKey(const ValueKey('evaluation-top-popup'));
      expect(popup, findsOneWidget);
      expect(find.byType(SnackBar), findsNothing);
      expect(find.byType(ModalBarrier).evaluate().length, barriersBefore);
      final rect = tester.getRect(popup);
      final appWidth = size.width < 390 ? size.width : 390.0;
      expect(rect.left, greaterThanOrEqualTo((size.width - appWidth) / 2));
      expect(rect.right, lessThanOrEqualTo((size.width + appWidth) / 2));
      expect(rect.top, lessThan(20));
      expect(rect.bottom, lessThan(size.height));
      if (capturePopup && size.width == 390) {
        await capturePreview(tester);
      }
      debugDisableShadows = originalShadows;
      await tester.tap(find.text('기록에서 확인할 수 있어요.'));
      await tester.pumpAndSettle();
      expect(find.byType(EvaluationPage), findsOneWidget);
      expect(find.text(record.title), findsOneWidget);
      expect(find.text('알림 0개'), findsOneWidget);
      expect(popup, findsNothing);
      expect(tester.takeException(), isNull);
    });
    testWidgets('popup expires without reading; inbox stays inside app $size', (
      tester,
    ) async {
      await tester.binding.setSurfaceSize(size);
      addTearDown(() => tester.binding.setSurfaceSize(null));
      if (capturePopup) {
        await tester.runAsync(() async {
          final loader = FontLoader('Roboto')
            ..addFont(
              File('C:/Windows/Fonts/malgun.ttf')
                  .readAsBytes()
                  .then((bytes) => ByteData.sublistView(bytes)),
            );
          await loader.load();
        });
      }
      final repo = InMemoryStudyRepository(
        submissionStore: SubmissionStore(
          saveDelay: Duration.zero,
          service: const DummyEvaluationService(delay: Duration(seconds: 1)),
        ),
      );
      addTearDown(repo.dispose);
      late StudySubmission record;
      await tester.runAsync(() async {
        record = await fixtures.makeRecord(repo, 'unread');
      });
      await tester.pumpWidget(
        RepaintBoundary(
          key: const ValueKey('popup-preview-root'),
          child: MaterialApp(home: AppShell(repository: repo)),
        ),
      );
      await tester.pumpAndSettle();
      final barriersBefore = find.byType(ModalBarrier).evaluate().length;
      final task = repo.submissions.evaluate(record.id);
      await tester.pump();
      await tester.pump(const Duration(seconds: 1));
      await tester.pump();
      await task;
      expect(find.byType(ModalBarrier).evaluate().length, barriersBefore);
      await tester.pump(const Duration(seconds: 7));
      await tester.pump();
      expect(find.byKey(const ValueKey('evaluation-top-popup')), findsNothing);
      expect(find.text('알림 1개'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('evaluation-inbox-button')));
      await tester.pumpAndSettle();
      final sheet = tester.getRect(find.byType(EvaluationInboxSheet));
      final appWidth = size.width < 390 ? size.width : 390.0;
      expect(sheet.width, lessThanOrEqualTo(appWidth));
      expect(sheet.left, greaterThanOrEqualTo((size.width - appWidth) / 2));
      expect(sheet.right, lessThanOrEqualTo((size.width + appWidth) / 2));
      expect(tester.takeException(), isNull);
      await tester.tap(find.byTooltip('알림 닫기'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('app-tab-history')));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('기록 상세 보기'));
      await tester.tap(find.text('기록 상세 보기'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('평가 결과 확인'));
      await tester.tap(find.text('평가 결과 확인'));
      await tester.pumpAndSettle();
      expect(find.byType(EvaluationPage), findsOneWidget);
      expect(find.text(record.title), findsOneWidget);
    });
  }
}
