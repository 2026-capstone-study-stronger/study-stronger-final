import 'package:flutter/material.dart';

import '../../data/history_data.dart';
import '../../data/home_overview.dart';
import '../../data/study_repository.dart';
import '../../navigation/app_navigation.dart';
import '../../theme/app_components.dart';
import '../study/study_controller.dart';
import '../submissions/learning_widgets.dart';
import '../submissions/submission_state_badge.dart';

class HomePage extends StatelessWidget {
  const HomePage({super.key, required this.repository});

  final StudyRepository repository;

  @override
  Widget build(BuildContext context) {
    final navigation = AppNavigation.maybeOf(context)!;
    final text = Theme.of(context).textTheme;
    return Scaffold(
      body: Column(
        children: [
          AppPageHeader(
            title: '공부해야 강해짐',
            trailing: repository.isDemo ? const AppBadge('예시 모드') : null,
          ),
          Expanded(
            child: ListenableBuilder(
              listenable: Listenable.merge([
                repository,
                repository.submissions,
              ]),
              builder: (context, _) {
                final now = DateTime.now();
                final overview = homeOverview(repository.sessions, now);
                final latest = overview.latest;
                final submission = latest == null
                    ? null
                    : repository.submissions.forSession(latest.id);
                return SingleChildScrollView(
                  padding: const EdgeInsets.all(20),
                  child: learningStack([
                    Text('${now.month}월 ${now.day}일', style: text.bodySmall),
                    Text('오늘의 학습', style: text.headlineSmall),
                    learningPanel('공부한 시간', [
                      Text(
                        formatStudyTime(overview.studyTime),
                        style: text.headlineSmall,
                      ),
                      Text('오늘 시작한 학습 ${overview.sessionCount}회 완료'),
                      FilledButton.icon(
                        onPressed: () => navigation.selectTab(AppTab.study),
                        icon: const Icon(Icons.play_arrow_rounded),
                        label: const Text('학습 시작'),
                      ),
                    ]),
                    learningPanel('최근 학습', [
                      if (latest == null)
                        const Text('학습을 마치면 여기에 최근 기록이 표시돼요.')
                      else ...[
                        Text(historyTopic(latest), style: text.titleMedium),
                        Text(
                          '${studyDate(latest.startedAt)} · ${formatStudyTime(latest.studyDuration)}',
                        ),
                        if (submission == null)
                          const AppBadge('산출물 미제출')
                        else
                          SubmissionStateBadge(submission),
                        OutlinedButton(
                          onPressed: navigation.showHistory,
                          child: const Text('전체 학습 기록 보기'),
                        ),
                      ],
                    ]),
                    learningPanel('오늘의 복습', [
                      const AppBadge('준비 중'),
                      const Text('복습 기능이 연결되면 예정된 복습을 여기에서 볼 수 있어요.'),
                    ]),
                  ]),
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}
