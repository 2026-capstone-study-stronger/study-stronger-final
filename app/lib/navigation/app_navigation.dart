import 'package:flutter/material.dart';

import '../theme/app_theme.dart';
import '../theme/b3_components.dart';

enum AppTab { home, study, history, ranking, problems }

extension AppTabPresentation on AppTab {
  String get label => switch (this) {
    AppTab.home => '홈',
    AppTab.study => '학습',
    AppTab.history => '기록',
    AppTab.ranking => '랭킹',
    AppTab.problems => '문제',
  };

  IconData get icon => switch (this) {
    AppTab.home => Icons.home_outlined,
    AppTab.study => Icons.menu_book_outlined,
    AppTab.history => Icons.fact_check_outlined,
    AppTab.ranking => Icons.leaderboard_outlined,
    AppTab.problems => Icons.quiz_outlined,
  };
}

/// Shared actions let existing pages select a tab without creating duplicate
/// history routes. Each tab keeps its own Navigator and page state.
class AppNavigation extends InheritedWidget {
  const AppNavigation({
    super.key,
    required this.selectedTab,
    required this.selectTab,
    required this.showHistory,
    required this.onEvaluationViewed,
    required this.isCurrentPage,
    this.onRecallEditing,
    required super.child,
  });
  final AppTab selectedTab;
  final ValueChanged<AppTab> selectTab;
  final VoidCallback showHistory;
  final ValueChanged<String> onEvaluationViewed;
  final bool Function(BuildContext) isCurrentPage;
  final ValueChanged<bool>? onRecallEditing;

  static AppNavigation? maybeOf(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<AppNavigation>();

  @override
  bool updateShouldNotify(AppNavigation oldWidget) =>
      oldWidget.selectedTab != selectedTab;
}

class AppBottomNavigation extends StatelessWidget {
  const AppBottomNavigation({
    super.key,
    required this.selectedTab,
    required this.onSelected,
    this.compact = false,
  });
  final AppTab selectedTab;
  final ValueChanged<AppTab> onSelected;
  final bool compact;

  bool _active(AppTab tab) =>
      tab == selectedTab ||
      (compact && tab == AppTab.home && selectedTab == AppTab.study);

  @override
  Widget build(BuildContext context) => Material(
    color: compact ? AppColors.background : Colors.white,
    child: Container(
      height: compact
          ? 76 + (MediaQuery.textScalerOf(context).scale(11) - 11) * 1.5
          : 54 + MediaQuery.textScalerOf(context).scale(12) * 1.5,
      decoration: compact
          ? null
          : const BoxDecoration(
              border: Border(top: BorderSide(color: AppColors.border)),
            ),
      padding: compact
          ? const EdgeInsets.fromLTRB(12, 12, 12, 16)
          : const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
      child: Row(
        children: [
          for (final tab in AppTab.values.where(
            (tab) => !compact || tab != AppTab.study,
          ))
            Expanded(
              child: Semantics(
                selected: _active(tab),
                button: true,
                label: tab.label,
                child: ExcludeSemantics(
                  child: InkWell(
                    key: ValueKey('app-tab-${tab.name}'),
                    onTap: () => onSelected(tab),
                    borderRadius: BorderRadius.circular(10),
                    child: Container(
                      margin: const EdgeInsets.symmetric(horizontal: 2),
                      decoration: BoxDecoration(
                        color: _active(tab)
                            ? AppColors.selected
                            : Colors.transparent,
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: Column(
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          if (compact)
                            B3Icon(switch (tab) {
                              AppTab.home || AppTab.study => 'house',
                              AppTab.history => 'clipboard-check',
                              AppTab.ranking =>
                                'chart-no-axes-column-increasing',
                              AppTab.problems => 'file-text',
                            }, size: 21)
                          else
                            Icon(
                              tab.icon,
                              size: 24,
                              color: _active(tab)
                                  ? AppColors.accent
                                  : AppColors.muted,
                            ),
                          const SizedBox(height: 4),
                          Text(
                            tab.label,
                            style: TextStyle(
                              fontSize: compact ? 11 : 12,
                              height: compact ? 1.5 : null,
                              fontWeight: compact
                                  ? FontWeight.w500
                                  : _active(tab)
                                  ? FontWeight.bold
                                  : FontWeight.normal,
                              color: _active(tab)
                                  ? AppColors.accent
                                  : AppColors.muted,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    ),
  );
}
