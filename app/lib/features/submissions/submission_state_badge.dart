import 'package:flutter/material.dart';

import '../../models/submission.dart';
import '../../theme/app_components.dart';

class SubmissionStateBadge extends StatelessWidget {
  const SubmissionStateBadge(this.record, {super.key});
  final StudySubmission record;
  @override
  Widget build(BuildContext context) => AppBadge(
    record.statusLabel,
    tone: switch (record.status) {
      SubmissionStatus.completed => AppTone.success,
      SubmissionStatus.analyzing => AppTone.progress,
      SubmissionStatus.failed ||
      SubmissionStatus.recognitionFailed => AppTone.error,
      SubmissionStatus.saved ||
      SubmissionStatus.needsConfirm ||
      SubmissionStatus.insufficient ||
      SubmissionStatus.waitingIntegration => AppTone.warning,
      SubmissionStatus.cancelled => AppTone.neutral,
    },
    icon: switch (record.status) {
      SubmissionStatus.completed => Icons.check_circle_outline,
      SubmissionStatus.analyzing => Icons.hourglass_top_rounded,
      SubmissionStatus.failed ||
      SubmissionStatus.recognitionFailed => Icons.error_outline,
      SubmissionStatus.cancelled => Icons.pause_circle_outline,
      _ => Icons.info_outline,
    },
  );
}
