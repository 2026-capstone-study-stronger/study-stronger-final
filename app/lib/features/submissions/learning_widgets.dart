import 'package:flutter/material.dart';

import '../../theme/app_theme.dart';
import '../../theme/app_components.dart';
import '../../theme/b3_layout.dart';
import '../../widgets/math_text.dart';

Widget learningStack(List<Widget> children) => Column(
  crossAxisAlignment: CrossAxisAlignment.stretch,
  spacing: 12,
  children: children,
);
Widget learningPanel(
  String title,
  List<Widget> children, {
  bool mathTitle = false,
}) => Builder(
  builder: (context) => B3Scope.active(context)
      ? B3Card(
          child: b3Stack([
            if (mathTitle)
              MathText.inline(title, style: b3SectionStyle)
            else
              b3Section(title),
            ...children,
          ]),
        )
      : AppCard(
          child: learningStack([
            DefaultTextStyle.merge(
              style: const TextStyle(
                fontSize: 18,
                fontWeight: FontWeight.w600,
                color: AppColors.text,
              ),
              child: mathTitle ? MathText.inline(title) : Text(title),
            ),
            ...children,
          ]),
        ),
);
const demoNotice = _DemoNotice();

class _DemoNotice extends StatelessWidget {
  const _DemoNotice();
  @override
  Widget build(BuildContext context) => Text(
    B3Scope.active(context) ? '예시 모드 · 실제 AI 분석 아님 · 메모리 보관' : '더미 데이터 미리보기 · 실제 AI 분석이 아닙니다.\n입력한 내용과 파일은 서버에 전송하지 않으며 새로고침하면 사라집니다.',
    style: TextStyle(fontSize: 12, color: AppColors.muted, height: 1.6),
  );
}

String studyDate(DateTime date) =>
    '${date.year}-${date.month.toString().padLeft(2, '0')}-${date.day.toString().padLeft(2, '0')}';

class LearningPage extends StatelessWidget {
  const LearningPage({
    super.key,
    required this.title,
    required this.child,
    this.onBack,
  });
  final String title;
  final Widget child;
  final VoidCallback? onBack;
  @override
  Widget build(BuildContext context) => B3Scope.active(context)
      ? B3Page(title: title, onBack: onBack, child: child)
      : Scaffold(
          body: SafeArea(
            child: Center(
              child: Container(
                constraints: const BoxConstraints(maxWidth: 390),
                child: Column(
                  children: [
                    AppPageHeader(
                      title: title,
                      onBack: onBack ?? () => Navigator.pop(context),
                    ),
                    Expanded(
                      child: SingleChildScrollView(
                        padding: const EdgeInsets.all(20),
                        child: child,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        );
}
