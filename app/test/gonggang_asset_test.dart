import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/theme/app_theme.dart';
import 'package:study_stronger/theme/b3_components.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  test('all shipped mascot poses contain actual PNG bytes', () async {
    for (final pose in [
      'welcome',
      'submit',
      'study',
      'result',
      'review',
      'review-result',
      'history',
    ]) {
      final bytes = await rootBundle.load('assets/branding/gonggang-$pose.png');
      expect(bytes.lengthInBytes, greaterThan(100));
      expect(bytes.buffer.asUint8List(bytes.offsetInBytes, 8), [
        137,
        80,
        78,
        71,
        13,
        10,
        26,
        10,
      ]);
    }
  });
  testWidgets('failed mascot stays inside its slot without a debug overflow', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(320, 568));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light,
        home: Scaffold(
          body: Row(
            children: const [
              Gonggang(size: 72, pose: 'missing-test-only'),
              Expanded(child: Text('풀이를 보여줘! 사진이나 PDF면 돼.')),
            ],
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byIcon(Icons.menu_book_rounded), findsOneWidget);
    expect(tester.getSize(find.byType(Gonggang)), const Size(72, 72));
    expect(tester.takeException(), isNull);
  });
}
