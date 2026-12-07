import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/keyboard_focus_harness.dart';

void main() {
  for (final size in [
    const Size(412, 915),
    const Size(384, 832),
    const Size(360, 640),
  ]) {
    for (final scale in [1.0, 1.5]) {
      testWidgets(
        'keyboard resize keeps focus and Korean composition $size/$scale',
        (tester) async {
          tester.view.devicePixelRatio = 1;
          tester.view.physicalSize = size;
          addTearDown(tester.view.reset);
          await tester.pumpWidget(KeyboardFocusHarness(textScale: scale));
          await tester.pumpAndSettle();
          final field = find.byKey(keyboardFieldKey);
          await tester.showKeyboard(field);
          final editor = tester.state<EditableTextState>(
            find.byType(EditableText),
          );
          final focus = editor.widget.focusNode;
          const value = TextEditingValue(
            text: '수열의 극한 ㄱ',
            selection: TextSelection.collapsed(offset: 8),
            composing: TextRange(start: 7, end: 8),
          );
          tester.testTextInput.updateEditingValue(value);
          await tester.pump();

          // Cross the shared page's 370px threshold in both directions, including
          // the animation frames and a second keyboard opening.
          for (final visibleHeight in [460, 400, 330, 240, 300, 450, 330, 0]) {
            final inset = visibleHeight == 0
                ? 0.0
                : size.height - visibleHeight;
            tester.view.viewInsets = FakeViewPadding(bottom: inset);
            await tester.pumpAndSettle();
            expect(tester.takeException(), isNull);
            final current = tester.state<EditableTextState>(
              find.byType(EditableText),
            );
            expect(
              current,
              same(editor),
              reason: 'The focused field was recreated',
            );
            expect(current.widget.focusNode, same(focus));
            expect(focus.hasPrimaryFocus, isTrue);
            expect(tester.testTextInput.isVisible, isTrue);
            expect(current.widget.controller.value, value);
          }
        },
      );
    }
  }
}
