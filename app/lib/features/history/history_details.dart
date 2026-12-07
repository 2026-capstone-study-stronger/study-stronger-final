import 'package:flutter/material.dart';

import '../../widgets/math_text.dart';

import '../../theme/app_theme.dart';

import '../../data/history_data.dart';
import '../../data/study_repository.dart';
import '../../models/history.dart';
import '../../models/submission.dart';
import '../study/study_controller.dart';
import '../submissions/learning_widgets.dart';
import '../submissions/record_pages.dart';
import '../../navigation/app_overlays.dart';

const _exampleNotice = Text(
  '예시 결과 조회 화면 · 실제 평가·보상 지급이 아닙니다.',
  style: TextStyle(fontSize: 12, color: AppColors.muted),
);

class DayHistoryPage extends StatelessWidget {
  const DayHistoryPage({
    super.key,
    required this.repository,
    required this.date,
  });
  final StudyRepository repository;
  final DateTime date;
  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([repository, repository.submissions]),
    builder: (context, _) {
      final entries = entriesOnDate(repository, date);
      const weekdays = ['월', '화', '수', '목', '금', '토', '일'];
      return LearningPage(
        title: '공부해야 강해짐',
        child: learningStack([
          Text('하루 학습 기록', style: Theme.of(context).textTheme.headlineSmall),
          Text(
            '${date.year}년 ${date.month}월 ${date.day}일 ${weekdays[date.weekday - 1]}요일',
          ),
          if (entries.isEmpty)
            learningPanel('학습 기록 없음', [const Text('이 날짜에는 학습한 기록이 없어요.')]),
          for (final entry in entries) ...[
            learningPanel('학습 주제', [
              Text(historyTopic(entry.session)),
              MathText(entry.submission?.title ?? '타이머 학습만 진행했어요.'),
              Text(
                entry.session.timeMeasured
                    ? '학습 시간 ${formatStudyTime(entry.session.studyDuration)}'
                    : '시간 측정 안 함',
              ),
            ]),
            learningPanel('산출물 제출 여부', [
              Text(entry.submission?.status.label ?? '산출물 미제출'),
              FilledButton(
                onPressed: entry.submission == null
                    ? null
                    : () => Navigator.push(
                        context,
                        MaterialPageRoute<void>(
                          builder: (_) => RecordPage(
                            repository: repository,
                            id: entry.submission!.id,
                          ),
                        ),
                      ),
                child: const Text('산출물 · 평가 · 피드백 확인'),
              ),
            ]),
            learningPanel('회상 · 복습 결과', [
              Text(entry.preview.recall == null ? '회상 결과 없음' : '능동 회상 완료 · 예시'),
              Text(
                entry.preview.review == null
                    ? '복습 결과 없음'
                    : '복습 문제 ${entry.preview.review!.total}문항 중 ${entry.preview.review!.correct}문항 정답 · 예시',
              ),
              Row(
                spacing: 8,
                children: [
                  Expanded(
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        padding: const EdgeInsets.symmetric(horizontal: 4),
                      ),
                      onPressed: entry.preview.recall == null
                          ? null
                          : () => Navigator.push(
                              context,
                              MaterialPageRoute<void>(
                                builder: (_) => RecallResultPage(entry: entry),
                              ),
                            ),
                      child: const Text(
                        '회상 결과 확인',
                        style: TextStyle(fontSize: 12),
                      ),
                    ),
                  ),
                  Expanded(
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        padding: const EdgeInsets.symmetric(horizontal: 4),
                      ),
                      onPressed: entry.preview.review == null
                          ? null
                          : () => Navigator.push(
                              context,
                              MaterialPageRoute<void>(
                                builder: (_) => ReviewResultPage(entry: entry),
                              ),
                            ),
                      child: const Text(
                        '복습 결과 확인',
                        style: TextStyle(fontSize: 12),
                      ),
                    ),
                  ),
                ],
              ),
            ]),
            learningPanel('획득 경험치 · 레이팅 변화', growthPreview(entry.preview)),
            if (entries.length > 1) const Divider(height: 20),
          ],
          _exampleNotice,
        ]),
      );
    },
  );
}

List<Widget> growthPreview(HistoryPreview preview) => [
  Text(
    preview.exp == null ? '획득 경험치 데이터 없음' : '획득 경험치 +${preview.exp} EXP · 예시',
  ),
  if (preview.ratingBefore != null)
    Text(
      '미적분Ⅰ 레이팅 ${preview.ratingBefore} → ${preview.ratingAfter} (+${preview.ratingAfter! - preview.ratingBefore!}) · 예시',
    )
  else
    const Text('레이팅 변화 데이터 없음'),
  if (preview.ratingBefore != null)
    const Text(
      '레이팅은 별도 문제은행 활동의 고정 예시이며 산출물 평가 보상이 아닙니다.',
      style: TextStyle(fontSize: 12),
    ),
];

class RecallResultPage extends StatelessWidget {
  const RecallResultPage({super.key, required this.entry});
  final HistoryEntry entry;
  @override
  Widget build(BuildContext context) {
    final recall = entry.preview.recall!;
    return LearningPage(
      title: '공부해야 강해짐',
      child: learningStack([
        Text('처음 회상 결과', style: Theme.of(context).textTheme.headlineSmall),
        Text(historyTopic(entry.session)),
        learningPanel('기억 정착도 · 예시', [
          Text(
            '${recall.percent}%',
            style: const TextStyle(fontSize: 24, fontWeight: FontWeight.bold),
          ),
          Text('핵심 개념 ${recall.total}개 중 ${recall.remembered}개를 떠올렸어요.'),
        ]),
        learningPanel('잘 떠올린 개념', [MathText(recall.known.join(' / '))]),
        learningPanel('다시 확인할 개념', [
          MathText(recall.revisit),
          const Text('평균변화율이 순간변화율로 이어지는 이유를 다시 설명해보세요.'),
        ]),
        learningPanel('다음 복습', [
          const Text('아래 일정은 화면 확인용 예시입니다. 알림이나 실제 예약은 생성하지 않습니다.'),
        ]),
        FilledButton(
          onPressed: () => showModalBottomSheet<void>(
            context: context,
            constraints: appSheetConstraints,
            isScrollControlled: true,
            builder: (context) => SafeArea(
              key: const ValueKey('review-schedule-panel'),
              child: SingleChildScrollView(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    spacing: 12,
                    children: [
                      const Text(
                        '복습 일정 · 예시',
                        style: TextStyle(
                          fontSize: 20,
                          fontWeight: FontWeight.bold,
                        ),
                      ),
                      for (final day in [1, 3, 7])
                        Text(
                          '${studyDate(entry.session.startedAt.add(Duration(days: day)))} · 학습 $day일 후 예시',
                        ),
                      const Text('확정된 복습 정책이나 실제 일정이 아닙니다.'),
                      TextButton(
                        onPressed: () => Navigator.pop(context),
                        child: const Text('닫기'),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
          child: const Text('복습 일정 확인'),
        ),
        OutlinedButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('학습 기록 확인'),
        ),
        _exampleNotice,
      ]),
    );
  }
}

class ReviewResultPage extends StatelessWidget {
  const ReviewResultPage({super.key, required this.entry});
  final HistoryEntry entry;
  @override
  Widget build(BuildContext context) {
    final review = entry.preview.review!;
    return LearningPage(
      title: '공부해야 강해짐',
      child: learningStack([
        Text('복습 결과', style: Theme.of(context).textTheme.headlineSmall),
        Text(historyTopic(entry.session)),
        learningPanel('복습을 완료했어요', [
          Text('${review.total}문제 중 ${review.correct}문제 정답 · 예시'),
        ]),
        learningPanel('다시 확인할 내용', [MathText(review.note)]),
        learningPanel('복습 경험치 · 예시', [
          Text('+${review.exp} EXP'),
          const Text(
            '고정된 화면 예시이며 실제로 지급하지 않습니다.',
            style: TextStyle(fontSize: 12),
          ),
        ]),
        FilledButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('복습 마치기'),
        ),
        _exampleNotice,
      ]),
    );
  }
}
