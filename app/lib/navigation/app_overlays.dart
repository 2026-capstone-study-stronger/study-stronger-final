import 'dart:math' as math;

import 'package:flutter/material.dart';

const appViewportWidth = 390.0;
const appSheetConstraints = BoxConstraints(maxWidth: appViewportWidth);

/// Keep dialog surfaces inside the centered app on wide and narrow screens.
class AppAlertDialog extends StatelessWidget {
  const AppAlertDialog({
    super.key,
    required this.title,
    required this.content,
    required this.actions,
  });
  final Widget title, content;
  final List<Widget> actions;
  @override
  Widget build(BuildContext context) => AlertDialog(
    constraints: const BoxConstraints(maxWidth: appViewportWidth - 48),
    insetPadding: const EdgeInsets.symmetric(horizontal: 24, vertical: 24),
    scrollable: true,
    title: title,
    content: content,
    actions: actions,
  );
}

void showAppMessage(BuildContext context, String message) {
  final width = math
      .min(appViewportWidth - 48, MediaQuery.sizeOf(context).width - 48)
      .clamp(1.0, appViewportWidth);
  ScaffoldMessenger.of(context).showSnackBar(
    SnackBar(
      behavior: SnackBarBehavior.floating,
      width: width,
      content: Text(message),
    ),
  );
}
