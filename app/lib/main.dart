import 'package:flutter/material.dart';

import 'features/auth/b3_app.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const B3App(allowLegacyConnection: false));
}
