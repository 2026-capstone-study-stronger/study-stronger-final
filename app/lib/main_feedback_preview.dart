import 'package:flutter/material.dart';

import 'app_dependencies.dart';
import 'data/feedback_repository.dart';
import 'features/feedback/detailed_feedback_page.dart';
import 'theme/app_theme.dart';

/// Explicit, standalone preview. No server, AI calls or student files are used.
void main() => runApp(
  MaterialApp(
    title: '공부해야 강해짐 · 첨삭 화면 예시',
    debugShowCheckedModeBanner: false,
    theme: AppTheme.light,
    home: DetailedFeedbackPage(
      repository: createExampleFeedbackRepository(),
      query: const FeedbackQuery(
        submissionId: 'feedback-example',
        itemIndex: 0,
      ),
    ),
  ),
);
