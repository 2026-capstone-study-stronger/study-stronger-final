import 'package:flutter/material.dart';
import 'package:flutter_svg/flutter_svg.dart';

import 'app_theme.dart';

class Gonggang extends StatelessWidget {
  const Gonggang({super.key, this.size = 88, this.pose = 'welcome'});
  final double size;
  final String pose;
  @override
  Widget build(BuildContext context) => Image.asset(
    'assets/branding/gonggang-$pose.png',
    width: size,
    height: size,
    fit: BoxFit.contain,
    semanticLabel: '공강이',
    errorBuilder: (context, error, stackTrace) => SizedBox.square(
      dimension: size,
      child: Semantics(
        label: '공강이 이미지를 불러오지 못했어요',
        child: Center(
          child: Icon(
            Icons.menu_book_rounded,
            size: size * .55,
            color: AppColors.accent,
          ),
        ),
      ),
    ),
  );
}

class B3Icon extends StatelessWidget {
  const B3Icon(this.name, {super.key, this.size = 24});
  final String name;
  final double size;
  @override
  Widget build(BuildContext context) => SvgPicture.asset(
    'assets/icons/$name.svg',
    width: size,
    height: size,
    excludeFromSemantics: true,
  );
}

class B3Button extends StatelessWidget {
  const B3Button({
    super.key,
    required this.label,
    required this.onPressed,
    this.subtitle,
    this.icon,
    this.secondary = false,
    this.soft = false,
    this.radius = 20,
  });
  final String label;
  final String? subtitle, icon;
  final VoidCallback? onPressed;
  final bool secondary, soft;
  final double radius;
  @override
  Widget build(BuildContext context) => Container(
    margin: const EdgeInsets.only(bottom: 4),
    decoration: BoxDecoration(
      borderRadius: BorderRadius.circular(radius),
      boxShadow: onPressed == null
          ? []
          : [
              BoxShadow(
                color: secondary ? AppColors.border : AppColors.actionEdge,
                offset: const Offset(0, 4),
              ),
            ],
    ),
    child: Material(
      color: onPressed == null
          ? AppColors.border
          : secondary
          ? (soft ? AppColors.selected : Colors.white)
          : AppColors.action,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(radius),
        side: secondary
            ? BorderSide(
                color: soft ? AppColors.action : AppColors.border,
                width: 2,
              )
            : BorderSide.none,
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onPressed,
        child: ConstrainedBox(
          constraints: BoxConstraints(minHeight: subtitle == null ? 56 : 88),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 12),
            child: Row(
              mainAxisAlignment: icon == null
                  ? MainAxisAlignment.center
                  : MainAxisAlignment.start,
              children: [
                if (icon != null) ...[
                  B3Icon(icon!, size: 36),
                  const SizedBox(width: 16),
                ],
                Flexible(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: icon == null
                        ? CrossAxisAlignment.center
                        : CrossAxisAlignment.start,
                    children: [
                      Text(
                        label,
                        textAlign: icon == null
                            ? TextAlign.center
                            : TextAlign.start,
                        style: TextStyle(
                          fontSize: subtitle == null ? 16 : 20,
                          height: 1.5,
                          fontWeight: FontWeight.w700,
                          color: secondary
                              ? AppColors.text
                              : AppColors.actionText,
                        ),
                      ),
                      if (subtitle != null)
                        Text(
                          subtitle!,
                          style: const TextStyle(
                            fontSize: 13,
                            height: 1.5,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    ),
  );
}

class B3Panel extends StatelessWidget {
  const B3Panel({
    super.key,
    required this.child,
    this.color = Colors.white,
    this.onTap,
    this.padding = const EdgeInsets.all(16),
  });
  final Widget child;
  final Color color;
  final VoidCallback? onTap;
  final EdgeInsets padding;
  @override
  Widget build(BuildContext context) => Material(
    color: color,
    shape: RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(20),
      side: const BorderSide(color: AppColors.border, width: 1.5),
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
