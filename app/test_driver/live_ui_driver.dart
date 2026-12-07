import 'dart:convert';
import 'dart:io';

import 'package:integration_test/integration_test_driver_extended.dart';

Future<void> main() async {
  final report =
      Platform.environment['LIVE_UI_REPORT'] ?? 'artifacts/live-ui.json';
  final imagePrefix = Platform.environment['LIVE_UI_IMAGE_PREFIX'] ?? 'live-ui';
  await Directory('artifacts').create(recursive: true);
  await integrationDriver(
    onScreenshot: (name, bytes, [args]) async {
      if (!RegExp(r'^[a-zA-Z0-9_-]+$').hasMatch(name)) return false;
      await File('artifacts/$imagePrefix-$name.png').writeAsBytes(bytes);
      return true;
    },
    responseDataCallback: (data) async {
      final verification = data?['verification'];
      if (verification is! Map) {
        throw StateError('No real UI verification report');
      }
      await File(
        report,
      ).writeAsString(const JsonEncoder.withIndent('  ').convert(verification));
    },
  );
}
