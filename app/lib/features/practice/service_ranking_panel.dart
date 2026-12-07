import 'package:flutter/material.dart';

import '../../data/api_question_repository.dart';
import '../../navigation/app_navigation.dart';
import '../../theme/app_components.dart';
import '../submissions/learning_widgets.dart';
import 'leaderboard_controller.dart';

class ServiceRankingPanel extends StatefulWidget {
  const ServiceRankingPanel({super.key, required this.repository});
  final ApiQuestionRepository repository;

  @override
  State<ServiceRankingPanel> createState() => _ServiceRankingPanelState();
}

class _ServiceRankingPanelState extends State<ServiceRankingPanel> {
  late final state = LeaderboardController(widget.repository);
  bool _active = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final active =
        (AppNavigation.maybeOf(context)?.selectedTab ?? AppTab.ranking) ==
        AppTab.ranking;
    if (active && !_active) state.refresh();
    _active = active;
  }

  @override
  void dispose() {
    state.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: state,
    builder: (context, _) => learningStack([
      if (state.courses.isNotEmpty)
        Wrap(
          spacing: 8,
          runSpacing: 4,
          children: [
            for (final course in state.courses)
              ChoiceChip(
                label: Text(course.courseName),
                selected: course.courseCode == state.courseCode,
                onSelected: (_) => state.select(course.courseCode),
              ),
          ],
        ),
      if (state.myRating != null)
        learningPanel('내 순위 · 내 Rating', [
          Text(
            '${state.myRank == null ? '순위 미산정' : '${state.myRank}위'} · ${state.myRating}점',
          ),
        ]),
      for (final row in state.rows)
        AppCard(
          selected: row.isMe,
          child: Row(
            children: [
              Text('${row.rank}위'),
              const SizedBox(width: 12),
              Expanded(child: Text(row.nickname)),
              if (row.isMe)
                const Padding(
                  padding: EdgeInsets.only(right: 8),
                  child: Text('나'),
                ),
              Text('${row.rating}점'),
            ],
          ),
        ),
      if (state.loading)
        const LinearProgressIndicator(semanticsLabel: '랭킹 조회 중')
      else if (state.error != null) ...[
        Text(state.error!),
        TextButton(onPressed: state.retry, child: const Text('다시 시도')),
      ] else if (state.courses.isEmpty)
        const Text('랭킹을 제공하는 과목이 없어요.')
      else if (state.rows.isEmpty)
        const Text('아직 이 과목에 Rating이 반영된 회원이 없어요.')
      else if (state.hasMore)
        OutlinedButton(onPressed: state.more, child: const Text('더 보기')),
    ]),
  );
}
