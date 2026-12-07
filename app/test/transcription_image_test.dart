import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/features/submissions/transcription_image.dart';

void main() {
  testWidgets('normalized bbox crops the actual decoded page image', (
    tester,
  ) async {
    final bytes = File('test/fixtures/sample-study.png')
        .readAsBytesSync()
        .asUnmodifiableView();
    await tester.runAsync(() async {
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: TranscriptionImage(
              bytes: bytes,
              bbox: const [.25, 0, .75, 1],
            ),
          ),
        ),
      );
      await Future<void>.delayed(const Duration(milliseconds: 100));
    });
    await tester.pumpAndSettle();
    final paint = tester.widget<CustomPaint>(
      find.descendant(
        of: find.byType(TranscriptionImage),
        matching: find.byType(CustomPaint),
      ),
    );
    final dynamic painter = paint.painter;
    expect(
      painter.source,
      Rect.fromLTRB(
        painter.image.width * .25,
        0,
        painter.image.width * .75,
        painter.image.height.toDouble(),
      ),
    );
    expect(tester.takeException(), isNull);
  });
  testWidgets(
    'broken page image shows fallback instead of blocking confirmation',
    (tester) async {
      await tester.runAsync(() async {
        await tester.pumpWidget(
          MaterialApp(home: TranscriptionImage(bytes: Uint8List.fromList([1]))),
        );
        await Future<void>.delayed(const Duration(milliseconds: 100));
      });
      await tester.pumpAndSettle();
      expect(find.textContaining('쪽 이미지를 표시할 수 없어요'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );
}
