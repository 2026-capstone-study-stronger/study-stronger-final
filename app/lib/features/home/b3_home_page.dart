import 'package:flutter/material.dart';

import '../../data/study_repository.dart';
import '../../data/api_study_repository.dart';
import '../../models/app_profile.dart';
import '../../theme/app_theme.dart';
import '../../theme/b3_components.dart';
import '../study/study_controller.dart';
import '../submissions/submission_state_badge.dart';
import '../review/review_pages.dart';
import '../../data/review_repository.dart';

class B3HomePage extends StatelessWidget {
  const B3HomePage({
    super.key,
    required this.repository,
    required this.study,
    required this.profile,
    required this.onStudy,
    required this.onUpload,
    required this.onAccount,
    required this.onInbox,
    required this.onHistory,
    required this.unreadCount,
    this.onBetaSurvey,
  });
  final StudyRepository repository;
  final StudyController study;
  final AppProfile profile;
  final VoidCallback onStudy, onUpload, onAccount, onInbox, onHistory;
  final int unreadCount;
  final VoidCallback? onBetaSurvey;

  @override
  Widget build(BuildContext context) => Scaffold(
    body: ListenableBuilder(
      listenable: Listenable.merge([study, repository, repository.submissions]),
      builder: (context, _) {
        final records = repository.submissions.records.toList()
          ..sort((a, b) => b.createdAt.compareTo(a.createdAt));
        final latest = records.isEmpty ? null : records.first;
        final reviewCount = ReviewRepository(repository).concepts.length;
        return SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(12, 12, 12, 0),
                child: B3Panel(
                  color: AppColors.sage,
                  padding: const EdgeInsets.fromLTRB(16, 8, 16, 10),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    spacing: 6,
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: InkWell(
                              key: const Key('home-account'),
                              onTap: onAccount,
                              borderRadius: BorderRadius.circular(8),
                              child: Padding(
                                padding: EdgeInsets.zero,
                                child: Text(
                                  '${profile.nickname} 님  ›',
                                  maxLines: onBetaSurvey == null ? null : 1,
                                  overflow: onBetaSurvey == null
                                      ? null
                                      : TextOverflow.ellipsis,
                                  style: const TextStyle(
                                    fontSize: 18,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              ),
                            ),
                          ),
                          if (onBetaSurvey != null)
                            TextButton.icon(
                              key: const Key('home-beta-survey'),
                              onPressed: onBetaSurvey,
                              style: TextButton.styleFrom(
                                foregroundColor: AppColors.accent,
                                backgroundColor: AppColors.selected,
                                minimumSize: const Size(0, 44),
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 10,
                                ),
                              ),
                              icon: const Icon(Icons.open_in_new, size: 16),
                              label: const Text('설문조사'),
                            ),
                          IconButton(
                            style: IconButton.styleFrom(
                              minimumSize: const Size(36, 36),
                              tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                            ),
                            padding: EdgeInsets.zero,
                            constraints: const BoxConstraints(
                              minHeight: 36,
                              minWidth: 36,
                            ),
                            tooltip: '알림 $unreadCount개',
                            onPressed: onInbox,
                            icon: Badge(
                              isLabelVisible: unreadCount > 0,
                              label: Text('$unreadCount'),
                              child: const B3Icon('bell'),
                            ),
                          ),
                        ],
                      ),
                      Wrap(
                        alignment: WrapAlignment.spaceBetween,
                        spacing: 12,
                        runSpacing: 4,
                        children: [
                          Text(
                            profile.preview ? 'Lv. 3 · XP 예시' : '레벨·XP 연결 준비 중',
                            style: const TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          if (profile.preview)
                            const Text(
                              '180 / 300 XP',
                              style: TextStyle(fontSize: 12),
                            ),
                        ],
                      ),
                      ClipRRect(
                        borderRadius: BorderRadius.circular(8),
                        child: LinearProgressIndicator(
                          value: profile.preview ? .6 : 0,
                          minHeight: 10,
                          backgroundColor: Colors.white,
                          color: AppColors.action,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.all(24),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  spacing: 16,
                  children: [
                    if (repository is ApiStudyRepository &&
                        (repository as ApiStudyRepository)
                            .supportsServiceFeatures &&
                        !(repository as ApiStudyRepository)
                            .aiEvaluationAvailable)
                      const B3Panel(
                        child: Text(
                          '0.10 테스트 서버 · 학습 저장과 조회는 가능해요. AI 채점은 아직 연결 전이에요.',
                        ),
                      ),
                    Row(
                      children: [
                        const Gonggang(),
                        const SizedBox(width: 16),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            spacing: 6,
                            children: [
                              Text(
                                '오늘도 한 걸음!',
                                style: Theme.of(context)
                                    .textTheme
                                    .headlineSmall,
                              ),
                              const Text(
                                '공부한 만큼\n나의 실력을 쌓아봐요.',
                                style: TextStyle(fontSize: 14),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                    if (onBetaSurvey != null) const _BetaTutorial(),
                    B3Button(
                      label: study.step == StudyStep.timer ? '공부 이어가기' : '공부하기',
                      subtitle: '과목을 고르고 타이머로 집중해요',
                      icon: 'play',
                      onPressed: onStudy,
                    ),
                    B3Button(
                      label: '풀이 올리기',
                      subtitle: '이미 공부했다면 사진·PDF로 바로',
                      icon: 'camera',
                      secondary: true,
                      soft: true,
                      onPressed: onUpload,
                    ),
                    B3Panel(
                      color: AppColors.warm,
                      onTap: () => _review(context),
                      child: Row(
                        children: [
                          const B3Icon('rotate-ccw', size: 32),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              spacing: 6,
                              children: [
                                const Text(
                                  '복습하기',
                                  style: TextStyle(
                                    fontSize: 18,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                                Text(
                                  repository.isDemo
                                      ? '배운 내용을 다시 살펴볼까요? · 예시'
                                      : reviewCount > 0
                                      ? '평가에서 찾은 보완 개념 $reviewCount개를 확인해요.'
                                      : '문제로 확인하거나 내 말로 떠올려봐요.',
                                ),
                                Text(
                                  repository.isDemo ? '복습 미리보기 ›' : '복습 시작하기 ›',
                                  style: const TextStyle(
                                    color: AppColors.accent,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                    if (study.step == StudyStep.complete &&
                        study.result != null &&
                        repository.submissions.forSession(study.result!.id) ==
                            null)
                      B3Panel(
                        onTap: onStudy,
                        child: const Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          spacing: 8,
                          children: [
                            Text(
                              '아직 올리지 않은 풀이가 있어요',
                              style: TextStyle(fontWeight: FontWeight.bold),
                            ),
                            Text('이어서 풀이 올리기 ›'),
                          ],
                        ),
                      ),
                    if (latest != null)
                      B3Panel(
                        onTap: onHistory,
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          spacing: 8,
                          children: [
                            const Text(
                              '최근 기록',
                              style: TextStyle(fontWeight: FontWeight.w700),
                            ),
                            Text(
                              latest.title,
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                            ),
                            SubmissionStateBadge(latest),
                            const Text(
                              '기록에서 확인하기 ›',
                              style: TextStyle(color: AppColors.accent),
                            ),
                          ],
                        ),
                      ),
                    Text(
                      profile.modeLabel,
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ],
                ),
              ),
            ],
          ),
        );
      },
    ),
  );

  void _review(BuildContext context) => openReview(context, repository);
}

class _BetaTutorial extends StatelessWidget {
  const _BetaTutorial();

  static const _steps = [
    (
      '풀이 첨부하기',
      '홈에서 ‘풀이 올리기’를 눌러요. 과목과 단원을 고른 뒤 ‘사진·PDF 첨부하기’를 누르세요.',
    ),
    (
      '풀이 제출하기',
      '제목을 적고 문제 번호와 풀이가 잘 보이는 사진이나 PDF를 첨부해요. 이름과 학교 정보가 없는 자료를 넣은 뒤 ‘제출하고 평가받기’를 눌러요.',
    ),
    (
      'AI 첨삭 확인하기',
      '하단 ‘기록’에서 제출한 풀이를 열어요. ‘읽은 내용 확인’이 표시되면 원본과 비교하고 ‘확인하고 채점 시작하기’를 눌러요. 평가가 끝나면 문항별 첨삭과 힌트를 확인해요.',
    ),
    (
      '사용 경험 알려주기',
      '사용을 마쳤다면 홈 상단 ‘설문조사’에서 편했던 점이나 막힌 부분을 알려 주세요.',
    ),
  ];

  @override
  Widget build(BuildContext context) => B3Panel(
    padding: EdgeInsets.zero,
    child: ExpansionTile(
      key: const PageStorageKey('home-beta-tutorial'),
      tilePadding: const EdgeInsets.symmetric(horizontal: 14),
      childrenPadding: const EdgeInsets.fromLTRB(14, 0, 14, 14),
      expandedCrossAxisAlignment: CrossAxisAlignment.start,
      shape: const Border(),
      leading: const Icon(Icons.help_outline, color: AppColors.accent),
      title: const Text(
        '튜토리얼',
        style: TextStyle(fontWeight: FontWeight.w700),
      ),
      subtitle: const Text('풀이 제출부터 AI 첨삭까지'),
      children: [
        for (final (title, description) in _steps)
          Padding(
            padding: const EdgeInsets.only(top: 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              spacing: 3,
              children: [
                Text(title, style: const TextStyle(fontWeight: FontWeight.w700)),
                Text(description),
              ],
            ),
          ),
      ],
    ),
  );
}
