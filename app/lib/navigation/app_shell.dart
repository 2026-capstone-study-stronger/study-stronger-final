import 'package:flutter/material.dart';

import '../data/demo_practice_store.dart';
import '../data/study_repository.dart';
import '../data/math_grades_repository.dart';
import '../data/api_study_repository.dart';
import '../features/questions/question_library_page.dart';
import '../features/home/home_page.dart';
import '../features/home/b3_home_page.dart';
import '../features/auth/b3_app.dart';
import '../models/app_profile.dart';
import '../features/practice/practice_page.dart';
import '../features/study/study_controller.dart';
import '../features/study/study_flow.dart';
import '../features/submissions/record_pages.dart';
import '../features/notifications/evaluation_inbox.dart';
import '../features/notifications/notification_widgets.dart';
import '../features/notifications/evaluation_popup.dart';
import '../features/notifications/evaluation_popup_controller.dart';
import '../models/evaluation_notice.dart';
import '../models/practice.dart';
import 'app_navigation.dart';
import 'app_overlays.dart';

class AppShell extends StatefulWidget {
  const AppShell({
    super.key,
    required this.repository,
    this.profile,
    this.onLogout,
    this.onPreviewUpgrade,
    this.mathGradesRepository,
    this.onBetaSurvey,
  });
  final StudyRepository repository;
  final AppProfile? profile;
  final VoidCallback? onLogout;
  final ValueChanged<String>? onPreviewUpgrade;
  final MathGradesRepository? mathGradesRepository;
  final VoidCallback? onBetaSurvey;
  @override
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> {
  AppTab _selected = AppTab.study;
  final _directSubmission = ValueNotifier(false);
  late final _profile = ValueNotifier(widget.profile);
  late final StudyController _study;
  late final EvaluationInbox _inbox;
  late final _practice = widget.repository.isDemo ? DemoPracticeStore() : null;
  final _practiceCourse = ValueNotifier(PracticeCourse.commonMath);
  final _popup = EvaluationPopupController();
  int _lastAnnounced = 0;
  final Set<String> _reviewedSessions = {};
  final _navigators = List.generate(
    AppTab.values.length,
    (_) => GlobalKey<NavigatorState>(),
  );
  late final List<_TabObserver> _observers;
  final _editing = List.filled(AppTab.values.length, false);
  bool _recallEditing = false;
  void _setRecallEditing(bool value) {
    if (mounted && _recallEditing != value) {
      setState(() => _recallEditing = value);
    }
  }

  @override
  void initState() {
    super.initState();
    if (widget.profile != null) _selected = AppTab.home;
    _study = StudyController(repository: widget.repository);
    _inbox = EvaluationInbox(widget.repository.submissions);
    _inbox.addListener(_announce);
    _observers = List.generate(
      AppTab.values.length,
      (index) => _TabObserver((editing) {
        // Navigator notifications can arrive during a build/transition.
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted && _editing[index] != editing) {
            setState(() => _editing[index] = editing);
          }
        });
      }),
    );
  }

  @override
  void didUpdateWidget(AppShell oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.profile != widget.profile) _profile.value = widget.profile;
  }

  @override
  void dispose() {
    _inbox.removeListener(_announce);
    _inbox.dispose();
    _popup.dispose();
    _study.dispose();
    _practice?.dispose();
    _practiceCourse.dispose();
    _directSubmission.dispose();
    _profile.dispose();
    super.dispose();
  }

  bool get _navigationLocked =>
      _recallEditing ||
      _editing[_selected.index] ||
      (widget.profile == null &&
          _selected == AppTab.study &&
          _study.step == StudyStep.timer);

  void _announce() {
    final fresh = _inbox.notices.where((n) => n.id > _lastAnnounced).toList();
    if (fresh.isEmpty) return;
    _lastAnnounced = fresh.first.id;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      _popup.enqueue(fresh.reversed);
    });
  }

  void _openNotice(EvaluationNotice notice) {
    if (_navigationLocked) return;
    _inbox.markRead(notice.id);
    _popup.dismiss();
    _openResult(notice.submissionId);
  }

  void _openResult(String id) {
    _showHistory();
    _navigators[AppTab.history.index].currentState!.push(
      MaterialPageRoute<void>(
        builder: (_) => EvaluationPage(repository: widget.repository, id: id),
      ),
    );
  }

  Future<void> _openInbox() async {
    if (_navigationLocked) return;
    final id = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      constraints: appSheetConstraints,
      builder: (sheetContext) => EvaluationInboxSheet(
        inbox: _inbox,
        openResult: (id) => Navigator.pop(sheetContext, id),
      ),
    );
    if (!mounted || id == null || _navigationLocked) return;
    _openResult(id);
  }

  void _select(AppTab tab) {
    if (_recallEditing) return;
    if (tab == AppTab.study &&
        _study.step == StudyStep.complete &&
        _reviewedSessions.remove(_study.result?.id)) {
      _navigators[AppTab.study.index].currentState?.popUntil(
        (route) => route.isFirst,
      );
      _study.newStudy();
    }
    if (_selected == tab) {
      _navigators[tab.index].currentState?.popUntil((route) => route.isFirst);
    } else {
      setState(() => _selected = tab);
    }
  }

  void _showHistory() {
    _navigators[AppTab.history.index].currentState?.popUntil(
      (route) => route.isFirst,
    );
    setState(() => _selected = AppTab.history);
  }

  Widget _root(AppTab tab) => switch (tab) {
    AppTab.study => ValueListenableBuilder<bool>(
      valueListenable: _directSubmission,
      builder: (_, direct, _) => StudyFlow(
        repository: widget.repository,
        controller: _study,
        directSubmission: direct,
        b3: widget.profile != null,
      ),
    ),
    AppTab.history => HistoryPage(repository: widget.repository),
    AppTab.problems
        when widget.repository is ApiStudyRepository &&
            (widget.repository as ApiStudyRepository).supportsServiceFeatures =>
      QuestionLibraryPage(
        repository: (widget.repository as ApiStudyRepository).questionBank,
      ),
    AppTab.ranking || AppTab.problems => PracticePage(
      store: _practice,
      course: _practiceCourse,
      showRankings: tab == AppTab.ranking,
      rankingRepository:
          tab == AppTab.ranking &&
              widget.repository is ApiStudyRepository &&
              (widget.repository as ApiStudyRepository).supportsServiceFeatures
          ? (widget.repository as ApiStudyRepository).questionBank
          : null,
    ),
    AppTab.home =>
      widget.profile == null
          ? HomePage(repository: widget.repository)
          : ListenableBuilder(
              listenable: Listenable.merge([_inbox, _profile]),
              builder: (_, _) => B3HomePage(
                repository: widget.repository,
                study: _study,
                profile: _profile.value!,
                unreadCount: _inbox.unreadCount,
                onInbox: _openInbox,
                onBetaSurvey: widget.onBetaSurvey,
                onHistory: _showHistory,
                onStudy: () => _openStudy(false),
                onUpload: () => _openStudy(true),
                onAccount: () =>
                    _navigators[AppTab.home.index].currentState!.push(
                      MaterialPageRoute<void>(
                        builder: (_) => AccountPage(
                          profile: _profile.value!,
                          onLogout: widget.onLogout!,
                          onPreviewUpgrade: widget.onPreviewUpgrade,
                          mathGradesRepository: widget.mathGradesRepository,
                        ),
                      ),
                    ),
              ),
            ),
  };

  void _openStudy(bool direct) {
    // Preserve any running timer, unfinished submission and selected units.
    if (_study.step != StudyStep.timer && _study.step != StudyStep.complete) {
      _directSubmission.value = direct;
    }
    _select(AppTab.study);
    if (_study.step == StudyStep.subjects) _directSubmission.value = direct;
  }

  @override
  Widget build(BuildContext context) => AppNavigation(
    selectedTab: _selected,
    selectTab: _select,
    showHistory: _showHistory,
    onEvaluationViewed: _reviewedSessions.add,
    onRecallEditing: _setRecallEditing,
    isCurrentPage: (pageContext) =>
        Navigator.of(pageContext) ==
            _navigators[_selected.index].currentState &&
        (ModalRoute.of(pageContext)?.isCurrent ?? false),
    child: ListenableBuilder(
      listenable: _study,
      builder: (context, _) {
        final sharedBar = widget.profile == null;
        final hideBar =
            widget.profile == null &&
            (_editing[_selected.index] ||
                (_selected == AppTab.study && _study.step == StudyStep.timer));
        return PopScope(
          canPop: false,
          onPopInvokedWithResult: (didPop, _) async {
            if (didPop) return;
            final navigator = _navigators[_selected.index].currentState!;
            final handled = await navigator.maybePop();
            final fallback = widget.profile == null
                ? AppTab.study
                : AppTab.home;
            if (!handled && mounted && _selected != fallback) {
              _select(fallback);
            }
          },
          child: Scaffold(
            body: SafeArea(
              child: Center(
                child: SizedBox(
                  width: appViewportWidth,
                  child: Stack(
                    children: [
                      Column(
                        children: [
                          if (sharedBar) const SizedBox(height: 48),
                          Expanded(
                            child: IndexedStack(
                              index: _selected.index,
                              children: [
                                for (final tab in AppTab.values)
                                  TickerMode(
                                    enabled: _selected == tab,
                                    child: Navigator(
                                      key: _navigators[tab.index],
                                      observers: [_observers[tab.index]],
                                      onGenerateRoute: (_) =>
                                          MaterialPageRoute<void>(
                                            settings: RouteSettings(
                                              name: '${tab.name}-root',
                                            ),
                                            builder: (_) => _root(tab),
                                          ),
                                    ),
                                  ),
                              ],
                            ),
                          ),
                          if (!hideBar)
                            AppBottomNavigation(
                              selectedTab: _selected,
                              onSelected: (tab) {
                                if (_editing[_selected.index] ||
                                    _recallEditing) {
                                  showAppMessage(
                                    context,
                                    _recallEditing
                                        ? '회상 답안을 제출하거나 뒤로 버튼에서 작성을 마쳐주세요.'
                                        : '작성 중인 내용을 저장하거나 뒤로 버튼으로 작성을 마쳐주세요.',
                                  );
                                } else {
                                  _select(tab);
                                }
                              },
                              compact: widget.profile != null,
                            ),
                        ],
                      ),
                      // Keep shared controls after route overlays in semantics.
                      if (sharedBar)
                        Positioned(
                          top: 0,
                          left: 0,
                          right: 0,
                          child: EvaluationNotificationBar(
                            inbox: _inbox,
                            openInbox: hideBar ? null : _openInbox,
                          ),
                        ),
                      Positioned(
                        top: 8,
                        left: 12,
                        right: 12,
                        child: ListenableBuilder(
                          listenable: _popup,
                          builder: (context, _) {
                            final notice = _popup.current;
                            return notice == null
                                ? const SizedBox.shrink()
                                : EvaluationPopup(
                                    notice: notice,
                                    onOpen: hideBar
                                        ? null
                                        : () => _openNotice(notice),
                                    onDismiss: _popup.dismiss,
                                  );
                          },
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        );
      },
    ),
  );
}

class _TabObserver extends NavigatorObserver {
  _TabObserver(this.onChanged);
  final ValueChanged<bool> onChanged;
  final List<Route<dynamic>> _routes = [];
  void _changed() => onChanged(
    _routes.isNotEmpty &&
        [
          'submission-editor',
          'math-grades-editor',
        ].contains(_routes.last.settings.name),
  );
  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    _routes.add(route);
    _changed();
  }

  @override
  void didPop(Route<dynamic> route, Route<dynamic>? previousRoute) {
    _routes.remove(route);
    _changed();
  }

  @override
  void didRemove(Route<dynamic> route, Route<dynamic>? previousRoute) {
    _routes.remove(route);
    _changed();
  }

  @override
  void didReplace({Route<dynamic>? newRoute, Route<dynamic>? oldRoute}) {
    final index = _routes.indexOf(oldRoute!);
    if (index >= 0) {
      if (newRoute == null) {
        _routes.removeAt(index);
      } else {
        _routes[index] = newRoute;
      }
    }
    _changed();
  }
}
