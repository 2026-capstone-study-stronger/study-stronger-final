import 'package:flutter/material.dart';

import '../data/study_repository.dart';
import 'app_theme.dart';
import 'b3_components.dart';

class B3Scope extends InheritedWidget {
  const B3Scope({
    super.key,
    required this.enabled,
    required this.repository,
    required super.child,
  });
  final bool enabled;
  final StudyRepository repository;
  static B3Scope? maybeOf(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<B3Scope>();
  static bool active(BuildContext context) =>
      maybeOf(context)?.enabled ?? false;
  @override
  bool updateShouldNotify(B3Scope oldWidget) =>
      enabled != oldWidget.enabled || repository != oldWidget.repository;
}

class B3Header extends StatelessWidget {
  const B3Header({
    super.key,
    required this.title,
    this.onBack,
    this.trailing,
    this.large = false,
    this.titleFontSize,
  });
  final String title;
  final VoidCallback? onBack;
  final Widget? trailing;
  final bool large;
  final double? titleFontSize;
  @override
  Widget build(BuildContext context) => ConstrainedBox(
    constraints: const BoxConstraints(minHeight: 60),
    child: Padding(
      padding: EdgeInsets.symmetric(
        horizontal: onBack == null ? 24 : 12,
        vertical: 6,
      ),
      child: Row(
        children: [
          if (onBack != null)
            IconButton(
              tooltip: '뒤로',
              onPressed: onBack,
              icon: const B3Icon('arrow-left'),
            ),
          Expanded(
            child: Text(
              title,
              style: TextStyle(
                fontSize: titleFontSize ?? (large ? 24 : 18),
                height: 1.5,
                letterSpacing: 0,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
          if (trailing != null) ...[const SizedBox(width: 8), trailing!],
        ],
      ),
    ),
  );
}

/// Shared B3 page geometry. Long content scrolls while the next action stays visible.
class B3Page extends StatefulWidget {
  const B3Page({
    super.key,
    required this.title,
    required this.child,
    this.footer = const [],
    this.onBack,
    this.trailing,
    this.largeTitle = false,
    this.scroll = true,
    this.padding = const EdgeInsets.fromLTRB(24, 12, 24, 24),
    this.footerMinHeight = 110,
  });
  final String title;
  final Widget child;
  final List<Widget> footer;
  final VoidCallback? onBack;
  final Widget? trailing;
  final bool largeTitle, scroll;
  final EdgeInsets padding;
  final double footerMinHeight;
  @override
  State<B3Page> createState() => _B3PageState();
}

class _B3PageState extends State<B3Page> {
  // Keyboard insets can switch the compact layout on and off. Reparent the
  // content with its existing field state and focus instead of recreating it.
  final _contentKey = GlobalKey();

  @override
  Widget build(BuildContext context) {
    final content = KeyedSubtree(key: _contentKey, child: widget.child);
    final header = B3Header(
      title: widget.title,
      onBack:
          widget.onBack ??
          (Navigator.canPop(context) ? () => Navigator.pop(context) : null),
      trailing: widget.trailing,
      large: widget.largeTitle,
    );
    final bottom = widget.footer.isEmpty
        ? const SizedBox.shrink()
        : Container(
            constraints: BoxConstraints(minHeight: widget.footerMinHeight),
            padding: const EdgeInsets.fromLTRB(24, 8, 24, 12),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 8,
              children: widget.footer,
            ),
          );
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SizedBox(
            width: 390,
            child: DefaultTextStyle.merge(
              style: const TextStyle(letterSpacing: 0, height: 1.5),
              child: LayoutBuilder(
                builder: (context, constraints) {
                  if (constraints.maxHeight < 370 && widget.scroll) {
                    return SingleChildScrollView(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          header,
                          Padding(padding: widget.padding, child: content),
                          bottom,
                        ],
                      ),
                    );
                  }
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      header,
                      Expanded(
                        child: widget.scroll
                            ? SingleChildScrollView(
                                padding: widget.padding,
                                child: content,
                              )
                            : content,
                      ),
                      bottom,
                    ],
                  );
                },
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class B3Card extends StatelessWidget {
  const B3Card({
    super.key,
    required this.child,
    this.color = Colors.white,
    this.selected = false,
    this.onTap,
    this.padding = const EdgeInsets.all(16),
    this.radius = 22,
    this.borderWidth = 2,
    this.borderColor,
  });
  final Widget child;
  final Color color;
  final bool selected;
  final VoidCallback? onTap;
  final EdgeInsets padding;
  final double radius;
  final double borderWidth;
  final Color? borderColor;
  @override
  Widget build(BuildContext context) => Material(
    color: selected ? AppColors.selected : color,
    shape: RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(radius),
      side: BorderSide(
        color: borderColor ?? (selected ? AppColors.action : AppColors.border),
        width: borderWidth,
      ),
    ),
    clipBehavior: Clip.antiAlias,
    child: onTap == null
        ? Padding(padding: padding, child: child)
        : InkWell(
            onTap: onTap,
            child: Padding(padding: padding, child: child),
          ),
  );
}

class B3Speech extends StatelessWidget {
  const B3Speech(this.text, {super.key, this.pose = 'submit', this.size = 72});
  final String text, pose;
  final double size;
  @override
  Widget build(BuildContext context) => Row(
    children: [
      Gonggang(size: size, pose: pose),
      const SizedBox(width: 12),
      Expanded(
        child: B3Card(
          radius: 18,
          padding: const EdgeInsets.all(12),
          child: Text(
            text,
            style: const TextStyle(
              fontSize: 14,
              fontWeight: FontWeight.w700,
              height: 1.5,
            ),
          ),
        ),
      ),
    ],
  );
}

class B3Steps extends StatelessWidget {
  const B3Steps(this.stage, {super.key});
  final int stage;
  @override
  Widget build(BuildContext context) => Row(
    spacing: 6,
    children: [
      for (var i = 1; i <= 3; i++)
        Expanded(
          child: Container(
            constraints: const BoxConstraints(minHeight: 28),
            padding: const EdgeInsets.symmetric(vertical: 4, horizontal: 4),
            decoration: BoxDecoration(
              color: stage == i ? AppColors.selected : Colors.transparent,
              borderRadius: BorderRadius.circular(12),
            ),
            child: Text(
              '${stage > i ? '✓' : i} ${['공부', '제출', '확인'][i - 1]}',
              textAlign: TextAlign.center,
              style: TextStyle(
                fontSize: 12,
                height: 1.5,
                color: stage == i ? AppColors.accent : AppColors.muted,
                fontWeight: FontWeight.w500,
              ),
            ),
          ),
        ),
    ],
  );
}

Widget b3Stack(List<Widget> children, {double spacing = 12}) => Column(
  crossAxisAlignment: CrossAxisAlignment.stretch,
  spacing: spacing,
  children: children,
);
const b3HeadingStyle = TextStyle(
  fontSize: 24,
  fontWeight: FontWeight.w700,
  height: 1.5,
  letterSpacing: 0,
);
const b3SectionStyle = TextStyle(
  fontSize: 18,
  fontWeight: FontWeight.w700,
  height: 1.5,
  letterSpacing: 0,
);
const b3CaptionStyle = TextStyle(
  fontSize: 12,
  color: AppColors.muted,
  height: 1.5,
);
Widget b3Heading(String text) => Text(text, style: b3HeadingStyle);
Widget b3Section(String text) => Text(text, style: b3SectionStyle);
Widget b3Caption(String text) => Text(text, style: b3CaptionStyle);
Widget b3Link(String text, VoidCallback? onTap, {Key? key}) => TextButton(
  key: key,
  onPressed: onTap,
  style: TextButton.styleFrom(
    alignment: Alignment.centerLeft,
    padding: EdgeInsets.zero,
    minimumSize: const Size(0, 36),
  ),
  child: Text(
    text,
    style: const TextStyle(
      fontSize: 14,
      fontWeight: FontWeight.w700,
      height: 1.5,
    ),
  ),
);
