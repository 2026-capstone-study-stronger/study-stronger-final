import 'package:flutter/material.dart';

import 'features/auth/b3_app.dart';

/// Separate entry: service Bearer only, never a shared-development login.
void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const B3App(allowLegacyConnection: false));
}
