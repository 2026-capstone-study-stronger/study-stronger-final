import 'package:flutter/material.dart';

abstract final class AppColors {
  static const primary = Color(0xFF347D18);
  static const accent = Color(0xFF347D18);
  static const selected = Color(0xFFEAF7D8);
  static const background = Color(0xFFFAF8F1);
  static const text = Color(0xFF263944);
  static const muted = Color(0xFF6A7B86);
  static const border = Color(0xFFE1E8DD);
  static const action = Color(0xFF78C93B);
  static const actionText = Color(0xFF214510);
  static const actionEdge = Color(0xFF4A9220);
  static const sage = Color(0xFFDFEBD9);
  static const warm = Color(0xFFFFF0B8);
  static const success = Color(0xFF16784B);
  static const warning = Color(0xFF9A5A00);
  static const error = Color(0xFFB42318);
}

abstract final class AppTheme {
  static ThemeData get light => ThemeData(
    useMaterial3: true,
    visualDensity: VisualDensity.standard,
    fontFamily: 'Noto Sans KR',
    colorScheme: ColorScheme.fromSeed(
      seedColor: AppColors.primary,
      primary: AppColors.primary,
      surface: Colors.white,
      error: AppColors.error,
    ),
    scaffoldBackgroundColor: AppColors.background,
    textTheme: const TextTheme(
      headlineSmall: TextStyle(
        fontSize: 24,
        fontWeight: FontWeight.w700,
        color: AppColors.text,
        height: 1.4,
      ),
      titleLarge: TextStyle(
        fontSize: 18,
        fontWeight: FontWeight.w600,
        color: AppColors.text,
        height: 1.5,
      ),
      titleMedium: TextStyle(
        fontSize: 16,
        fontWeight: FontWeight.w600,
        color: AppColors.text,
        height: 1.5,
      ),
      bodyLarge: TextStyle(fontSize: 16, color: AppColors.text, height: 1.6),
      bodyMedium: TextStyle(fontSize: 14, color: AppColors.text, height: 1.6),
      bodySmall: TextStyle(fontSize: 12, color: AppColors.muted, height: 1.5),
    ),
    dividerColor: AppColors.border,
    chipTheme: ChipThemeData(
      backgroundColor: Colors.white,
      selectedColor: AppColors.selected,
      checkmarkColor: AppColors.accent,
      labelStyle: const TextStyle(
        fontFamily: 'Noto Sans KR',
        fontSize: 14,
        color: AppColors.text,
      ),
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 8),
      side: const BorderSide(color: AppColors.border),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
    ),
    expansionTileTheme: ExpansionTileThemeData(
      backgroundColor: Colors.white,
      collapsedBackgroundColor: Colors.white,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: const BorderSide(color: AppColors.border),
      ),
      collapsedShape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: const BorderSide(color: AppColors.border),
      ),
      tilePadding: const EdgeInsets.symmetric(horizontal: 20, vertical: 8),
      childrenPadding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
      iconColor: AppColors.primary,
      textColor: AppColors.text,
    ),
    checkboxTheme: CheckboxThemeData(
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(4)),
      fillColor: WidgetStateProperty.resolveWith(
        (states) =>
            states.contains(WidgetState.selected) ? AppColors.accent : null,
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: AppColors.action,
        foregroundColor: AppColors.actionText,
        minimumSize: const Size(double.infinity, 52),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size(double.infinity, 48),
        foregroundColor: AppColors.primary,
        backgroundColor: Colors.white,
        side: const BorderSide(color: AppColors.border),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      ),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: Colors.white,
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 16),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: AppColors.border),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: AppColors.accent, width: 2),
      ),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: AppColors.border),
      ),
    ),
  );
}
