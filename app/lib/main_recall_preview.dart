import 'package:flutter/material.dart';

import 'data/recall_repository.dart';
import 'features/recall/recall_pages.dart';
import 'theme/app_theme.dart';

/// Explicit memory-only preview for the B3 recall UI. No AI or server calls.
void main() => runApp(
  MaterialApp(
    theme: AppTheme.light,
    home: RecallPage(
      repository: ExampleRecallRepository(),
      sessionId: 'recall-preview',
    ),
  ),
);
