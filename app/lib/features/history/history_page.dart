import 'package:flutter/material.dart';

import '../../widgets/math_text.dart';

import '../../theme/app_theme.dart';
import '../../theme/app_components.dart';
import '../submissions/submission_state_badge.dart';

import '../../data/history_data.dart';
import '../../data/study_repository.dart';
import '../../models/history.dart';
import '../../models/submission.dart';
import '../../navigation/app_navigation.dart';
import '../study/study_controller.dart';
import '../submissions/learning_widgets.dart';
import '../submissions/record_pages.dart';
import '../submissions/submission_form.dart';
import 'history_controller.dart';
import 'history_details.dart';
import '../../data/preview_load.dart';
import '../submissions/load_preview_widgets.dart';
import '../../theme/b3_layout.dart';
import '../../theme/b3_components.dart';
import '../../data/review_repository.dart';
import '../review/review_pages.dart';
import '../../data/api_study_repository.dart';
import '../questions/question_history_page.dart';

const historyNotice = Text(
  '더미 데이터 · 등급·보상·회상·복습은 고정 예시입니다.',
  style: TextStyle(fontSize: 12, color: AppColors.muted),
);

class HistoryPage extends StatefulWidget {
  const HistoryPage({super.key, required this.repository});
  final StudyRepository repository;
  @override
  State<HistoryPage> createState() => _HistoryPageState();
}

class _HistoryPageState extends State<HistoryPage> {
  late final controller = HistoryController(widget.repository);
  String? _b3Course;
  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  void _detail(HistoryEntry entry) => Navigator.push(
    context,
    MaterialPageRoute<void>(
      settings: RouteSettings(
        name: entry.submission == null ? 'submission-editor' : 'record-detail',
      ),
      builder: (_) => entry.submission == null
          ? SubmissionForm(
              repository: widget.repository,
              session: entry.session,
            )
          : RecordPage(repository: widget.repository, id: entry.submission!.id),
    ),
  );

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([controller, widget.repository.historyLoad]),
    builder: (context, _) {
      if (B3Scope.active(context)) return _b3History();
      final calendar = controller.section == HistorySection.calendar;
      final stats = controller.section == HistorySection.statistics;
      return LearningPage(
        title: '공부해야 강해짐',
        onBack: AppNavigation.maybeOf(context) == null
            ? null
            : () => AppNavigation.maybeOf(context)!.selectTab(AppTab.study),
        child: widget.repository.historyLoad.phase != PreviewLoadPhase.ready
            ? learningStack([
                if (widget.repository.isDemo)
                  LoadPreviewControls(load: widget.repository.historyLoad),
                LoadPreviewPanel(load: widget.repository.historyLoad),
              ])
            : Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: 12,
                children: [
                  if (widget.repository is ApiStudyRepository)
                    TextButton(
                      onPressed: () => Navigator.push<void>(
                        context,
                        MaterialPageRoute(
                          builder: (_) => QuestionHistoryPage(
                            repository:
                                (widget.repository as ApiStudyRepository)
                                    .questionBank,
                          ),
                        ),
                      ),
                      child: const Text('문제 풀이 기록'),
                    ),
                  if (widget.repository.isDemo)
                    LoadPreviewControls(load: widget.repository.historyLoad),
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          stats ? '학습 통계' : '학습 기록',
                          style: Theme.of(context).textTheme.headlineSmall,
                        ),
                      ),
                      if (calendar)
                        Text(
                          '${controller.month.year}년 ${controller.month.month}월',
                          style: const TextStyle(
                            fontSize: 13,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                    ],
                  ),
                  if (!calendar)
                    Text(
                      stats ? '최근 학습 현황과 등급 분포 예시' : '학습과 산출물의 진행 상태를 확인하세요.',
                      style: const TextStyle(
                        fontSize: 12,
                        color: AppColors.muted,
                      ),
                    ),
                  Row(
                    spacing: 6,
                    children: [
                      for (final section in HistorySection.values)
                        Expanded(
                          child: _chip(
                            switch (section) {
                              HistorySection.grading => '채점 기록',
                              HistorySection.calendar => '캘린더',
                              HistorySection.statistics => '통계',
                            },
                            controller.section == section,
                            () => controller.selectSection(section),
                            key: ValueKey('history-tab-${section.name}'),
                          ),
                        ),
                    ],
                  ),
                  if (controller.section == HistorySection.grading)
                    ..._grading(),
                  if (calendar) ..._calendar(),
                  if (stats) ..._statistics(),
                  const SizedBox(height: 2),
                  if (widget.repository.isDemo) historyNotice,
                ],
              ),
      );
    },
  );

  Widget _b3History() {
    final entries = historyEntries(widget.repository)
        .where(
          (entry) => _b3Course == null || entry.session.subject.id == _b3Course,
        )
        .toList();
    final selectedId =
        controller.selectedSessionId ?? entries.firstOrNull?.session.id;
    final ready = widget.repository.historyLoad.phase == PreviewLoadPhase.ready;
    final review = ReviewRepository(widget.repository);
    return B3Page(
      title: '나의 기록',
      largeTitle: true,
      trailing: IconButton(
        tooltip: '캘린더 보기',
        onPressed: () => controller.selectSection(HistorySection.calendar),
        icon: const B3Icon('calendar-days'),
      ),
      footer: [
        B3Card(
          color: const Color(0xFFF8FAF5),
          radius: 18,
          padding: const EdgeInsets.all(14),
          onTap: () => openReview(context, widget.repository),
          child: Row(
            children: [
              const B3Icon('rotate-ccw'),
              const SizedBox(width: 10),
              Expanded(
                child: b3Stack([
                  Text(
                    '복습할 내용 ${review.concepts.length}개 ›',
                    style: const TextStyle(
                      color: AppColors.accent,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  b3Caption('보완할 개념부터 다시 확인해요.'),
                ], spacing: 2),
              ),
            ],
          ),
        ),
      ],
      child: b3Stack([
        if (widget.repository is ApiStudyRepository)
          B3Card(
            onTap: () => Navigator.push<void>(
              context,
              MaterialPageRoute(
                builder: (_) => QuestionHistoryPage(
                  repository:
                      (widget.repository as ApiStudyRepository).questionBank,
                ),
              ),
            ),
            child: const ListTile(
              contentPadding: EdgeInsets.zero,
              leading: Icon(Icons.task_alt),
              title: Text('문제 풀이 기록'),
              subtitle: Text('문제은행·복습 답안과 해설 다시 보기'),
              trailing: Icon(Icons.chevron_right),
            ),
          ),
        const B3Speech('공부한 만큼 쌓였네!\n다시 보면 더 단단해져.', pose: 'history', size: 76),
        Row(
          spacing: 6,
          children: [
            for (final section in HistorySection.values)
              Expanded(
                child: TextButton(
                  key: ValueKey('history-tab-${section.name}'),
                  onPressed: () => controller.selectSection(section),
                  style: TextButton.styleFrom(
                    backgroundColor: controller.section == section
                        ? AppColors.selected
                        : Colors.transparent,
                    foregroundColor: controller.section == section
                        ? AppColors.accent
                        : AppColors.muted,
                    padding: const EdgeInsets.symmetric(
                      horizontal: 4,
                      vertical: 10,
                    ),
                    minimumSize: const Size(0, 38),
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(12),
                    ),
                  ),
                  child: Text(
                    switch (section) {
                      HistorySection.grading => '학습 기록',
                      HistorySection.calendar => '캘린더',
                      HistorySection.statistics => '통계',
                    },
                    style: const TextStyle(
                      fontSize: 14,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              ),
          ],
        ),
        if (!ready)
          LoadPreviewPanel(load: widget.repository.historyLoad)
        else if (controller.section == HistorySection.calendar)
          ..._calendar()
        else if (controller.section == HistorySection.statistics)
          ..._statistics()
        else ...[
          Row(
            children: [
              Expanded(child: b3Section('최근 학습')),
              Flexible(
                child: DropdownButton<String?>(
                  value: _b3Course,
                  isExpanded: true,
                  underline: const SizedBox(),
                  style: const TextStyle(
                    fontSize: 12,
                    color: AppColors.accent,
                    fontFamily: 'Noto Sans KR',
                  ),
                  items: [
                    const DropdownMenuItem<String?>(
                      value: null,
                      child: Text('전체 과목'),
                    ),
                    for (final course in widget.repository.subjects)
                      DropdownMenuItem(
                        value: course.id,
                        child: Text(course.name),
                      ),
                  ],
                  onChanged: (value) => setState(() {
                    _b3Course = value;
                    controller.selectedSessionId = null;
                  }),
                ),
              ),
            ],
          ),
          if (entries.isEmpty)
            B3Card(
              child: b3Stack([
                b3Section('아직 학습 기록이 없어요'),
                const Text('공부하거나 풀이를 올리면 이곳에 기록이 쌓여요.'),
              ], spacing: 8),
            ),
          for (final entry in entries)
            _b3Record(entry, entry.session.id == selectedId),
        ],
        if (widget.repository.isDemo)
          b3Caption('예시 기록 · 등급·경험치는 고정 예시이며 새로고침하면 초기화돼요.'),
      ]),
    );
  }

  void _openEvaluation(StudySubmission record) {
    if (record.status == SubmissionStatus.saved) {
      widget.repository.submissions.evaluate(record.id);
    }
    Navigator.push(
      context,
      MaterialPageRoute<void>(
        builder: (_) =>
            EvaluationPage(repository: widget.repository, id: record.id),
      ),
    );
  }

  Widget _b3Record(HistoryEntry entry, bool selected) {
    final record = entry.submission, session = entry.session;
    final action = record == null
        ? '풀이 올리기'
        : switch (record.status) {
            SubmissionStatus.saved => '평가받기',
            SubmissionStatus.analyzing => '채점 상태 보기',
            SubmissionStatus.needsConfirm => '읽은 내용 확인',
            SubmissionStatus.cancelled => '제출한 풀이 보기',
            _ => '평가 결과 보기',
          };
    final duration = session.timeMeasured
        ? '${session.studyDuration.inMinutes}분 공부'
        : '시간 측정 안 함';
    final exampleExp = record?.isExample == true && entry.preview.exp != null
        ? ' · +${entry.preview.exp} EXP 예시'
        : '';
    return B3Card(
      key: ValueKey('history-card-${session.id}'),
      selected: selected,
      onTap: () => controller.selectEntry(session.id),
      child: b3Stack([
        Text(
          '${record?.statusLabel ?? '산출물 미제출'} · ${session.startedAt.month}/${session.startedAt.day}',
          style: TextStyle(
            fontSize: 12,
            color: selected ? AppColors.accent : AppColors.muted,
          ),
        ),
        MathText(
          record?.title ?? '${session.subject.name} 학습',
          style: b3SectionStyle,
        ),
        b3Caption('${session.subject.name} · $duration$exampleExp'),
        if (selected) ...[
          B3Button(
            radius: 18,
            label: action,
            onPressed: () =>
                record == null ? _detail(entry) : _openEvaluation(record),
          ),
          if (record != null) b3Link('기록 자세히 보기 ›', () => _detail(entry)),
        ] else if (record?.status == SubmissionStatus.saved)
          b3Link('평가받기 ›', () => _openEvaluation(record!)),
      ], spacing: 10),
    );
  }

  Widget _chip(String text, bool selected, VoidCallback onTap, {Key? key}) =>
      AppFilterTab(key: key, label: text, selected: selected, onTap: onTap);

  List<Widget> _grading() {
    final entries = controller.entries;
    return [
      SizedBox(
        height: 32 + MediaQuery.textScalerOf(context).scale(14) * 1.5,
        child: ListView.separated(
          scrollDirection: Axis.horizontal,
          itemCount: widget.repository.isDemo
              ? HistorySubjectFilter.values.length
              : 1,
          separatorBuilder: (_, _) => const SizedBox(width: 6),
          itemBuilder: (context, index) {
            final filter = HistorySubjectFilter.values[index];
            return SizedBox(
              width: 88 * MediaQuery.textScalerOf(context).scale(14) / 14,
              child: _chip(
                filter.label,
                controller.subjectFilter == filter,
                () => controller.filter(filter),
              ),
            );
          },
        ),
      ),
      if (entries.isEmpty)
        learningPanel('아직 기록이 없어요', [
          const Text('선택한 과목으로 학습을 마치면 여기에 표시됩니다.'),
        ]),
      for (final entry in entries) _recordCard(entry),
    ];
  }

  Widget _recordCard(HistoryEntry entry) {
    final record = entry.submission;
    final selected = controller.selectedSessionId == entry.session.id;
    final summary = entry.preview.gradeSummary;
    return Material(
      color: selected ? AppColors.selected : Colors.white,
      clipBehavior: Clip.antiAlias,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: BorderSide(
          color: selected ? AppColors.accent : AppColors.border,
          width: selected ? 1.5 : 1,
        ),
      ),
      child: InkWell(
        key: ValueKey('history-card-${entry.session.id}'),
        onTap: () => controller.selectEntry(entry.session.id),
        child: Padding(
          padding: const EdgeInsets.all(20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 8,
            children: [
              MathText.inline(
                record?.title ?? '${entry.session.subject.name} 학습',
                style: const TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.w600,
                  color: AppColors.text,
                ),
              ),
              Text(
                '${entry.session.subject.name} › ${entry.session.units.map((u) => u.name).join(' · ')} · ${entry.session.startedAt.month}/${entry.session.startedAt.day}',
                style: const TextStyle(fontSize: 12),
              ),
              if (record != null)
                SubmissionStateBadge(record)
              else
                const AppBadge('산출물 미제출'),
              if (summary.isNotEmpty)
                Text(summary, style: const TextStyle(fontSize: 12)),
              if (record?.status == SubmissionStatus.completed &&
                  (record?.evaluation?.questions.isNotEmpty ?? false))
                Text(
                  '${record!.evaluation!.questions.map((q) => '${q.displayLabel}번 ${q.gradeLabel}').join(' · ')}${record.isExample ? ' · 예시' : ''}',
                  style: const TextStyle(fontSize: 12),
                ),
              if (entry.preview.exp != null)
                Text(
                  '획득 경험치 +${entry.preview.exp} EXP · 예시',
                  style: const TextStyle(fontSize: 12),
                ),
              if (record == null)
                Text(
                  entry.session.timeMeasured
                      ? '학습 시간 ${formatStudyTime(entry.session.studyDuration)}'
                      : '시간 측정 안 함',
                ),
              Align(
                alignment: Alignment.centerLeft,
                child: TextButton(
                  style: TextButton.styleFrom(
                    minimumSize: Size.zero,
                    padding: const EdgeInsets.symmetric(
                      vertical: 5,
                      horizontal: 0,
                    ),
                    tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                  ),
                  onPressed: () => _detail(entry),
                  child: Text(
                    record == null ? '이 학습의 산출물 제출' : '기록 상세 보기',
                    style: const TextStyle(fontSize: 12),
                  ),
                ),
              ),
              if (selected && record != null)
                Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: EvaluationActionButton(
                    repository: widget.repository,
                    id: record.id,
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }

  List<Widget> _calendar() {
    final cells = calendarCells(controller.month);
    final entries = historyEntries(widget.repository);
    return [
      const Text('공부한 날짜를 눌러 하루 기록을 확인하세요.', style: TextStyle(fontSize: 12)),
      Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          IconButton(
            onPressed: () => controller.moveMonth(-1),
            tooltip: '이전 달',
            icon: const Icon(Icons.chevron_left),
          ),
          TextButton(
            onPressed: () {
              controller.month = DateTime(
                controller.today.year,
                controller.today.month,
              );
              controller.selectDate(controller.today);
            },
            child: const Text('이번 달'),
          ),
          IconButton(
            onPressed: () => controller.moveMonth(1),
            tooltip: '다음 달',
            icon: const Icon(Icons.chevron_right),
          ),
        ],
      ),
      Row(
        children: [
          for (final day in ['일', '월', '화', '수', '목', '금', '토'])
            Expanded(
              child: Text(
                day,
                textAlign: TextAlign.center,
                style: const TextStyle(fontSize: 12, color: AppColors.muted),
              ),
            ),
        ],
      ),
      LayoutBuilder(
        builder: (context, constraints) => Wrap(
          spacing: 6,
          runSpacing: 6,
          children: [
            for (final date in cells)
              SizedBox(
                width: (constraints.maxWidth - 36) / 7,
                height: 44,
                child: date == null
                    ? null
                    : Builder(
                        builder: (context) {
                          final hasRecords = entries.any(
                            (e) => sameCalendarDate(e.session.startedAt, date),
                          );
                          final selected = sameCalendarDate(
                            controller.selectedDate,
                            date,
                          );
                          return Semantics(
                            button: true,
                            selected: selected,
                            label:
                                '${studyDate(date)}${hasRecords ? ' 학습 기록 있음' : ' 기록 없음'}',
                            child: Material(
                              color: hasRecords
                                  ? AppColors.selected
                                  : Colors.white,
                              shape: RoundedRectangleBorder(
                                borderRadius: BorderRadius.circular(10),
                                side: BorderSide(
                                  color: selected
                                      ? AppColors.primary
                                      : Colors.transparent,
                                  width: 1.5,
                                ),
                              ),
                              child: InkWell(
                                key: ValueKey('calendar-${studyDate(date)}'),
                                borderRadius: BorderRadius.circular(10),
                                onTap: () {
                                  controller.selectDate(date);
                                  Navigator.push(
                                    context,
                                    MaterialPageRoute<void>(
                                      builder: (_) => DayHistoryPage(
                                        repository: widget.repository,
                                        date: date,
                                      ),
                                    ),
                                  );
                                },
                                child: Center(
                                  child: Text(
                                    '${date.day}',
                                    textAlign: TextAlign.center,
                                    style: const TextStyle(
                                      fontSize: 14,
                                      color: AppColors.text,
                                    ),
                                  ),
                                ),
                              ),
                            ),
                          );
                        },
                      ),
              ),
          ],
        ),
      ),
      Row(
        children: [
          Container(
            width: 12,
            height: 12,
            decoration: BoxDecoration(
              color: AppColors.selected,
              borderRadius: BorderRadius.circular(3),
            ),
          ),
          const SizedBox(width: 8),
          const Text('학습한 날', style: TextStyle(fontSize: 12)),
        ],
      ),
      const Text(
        '학습일 기준으로 표시해요. 예시 날짜와 직접 학습한 기록을 함께 확인할 수 있어요.',
        style: TextStyle(fontSize: 12),
      ),
    ];
  }

  List<Widget> _statistics() {
    final stats = controller.statistics;
    final maxGradeCount = stats.gradeCounts.values.fold<int>(
      1,
      (largest, count) => count > largest ? count : largest,
    );
    final entries = controller.statisticsEntries;
    final graded = entries.where((e) => e.preview.grades.isNotEmpty).toList();
    final evidence = controller.improvementConcepts;
    return [
      Row(
        spacing: 6,
        children: [
          Expanded(
            child: DropdownButtonFormField<bool>(
              initialValue: controller.recentOnly,
              isExpanded: true,
              decoration: const InputDecoration(isDense: true),
              items: const [
                DropdownMenuItem(
                  value: true,
                  child: Text('최근 4주', style: TextStyle(fontSize: 12)),
                ),
                DropdownMenuItem(
                  value: false,
                  child: Text('전체 기간', style: TextStyle(fontSize: 12)),
                ),
              ],
              onChanged: (v) => controller.setPeriod(v!),
            ),
          ),
          Expanded(
            child: DropdownButtonFormField<String>(
              initialValue: controller.outputType?.name ?? 'all',
              isExpanded: true,
              decoration: const InputDecoration(isDense: true),
              items: const [
                DropdownMenuItem(
                  value: 'all',
                  child: Text('전체 수학 유형', style: TextStyle(fontSize: 12)),
                ),
                DropdownMenuItem(
                  value: 'concept',
                  child: Text('개념 정리', style: TextStyle(fontSize: 12)),
                ),
                DropdownMenuItem(
                  value: 'solution',
                  child: Text('문제 풀이', style: TextStyle(fontSize: 12)),
                ),
              ],
              onChanged: (v) => controller.setType(
                v == 'all' ? null : OutputType.values.byName(v!),
              ),
            ),
          ),
        ],
      ),
      if (entries.isEmpty)
        learningPanel('아직 통계가 없어요', [const Text('선택한 기간·유형에 해당하는 학습 기록이 없어요.')])
      else ...[
        learningPanel(widget.repository.isDemo ? '학습 현황 · 예시' : '학습 현황', [
          Text(
            '채점 완료 ${stats.completed}건 · 회상 정착도 ${stats.recallPercent == null ? '기록 없음' : '${stats.recallPercent}%'}',
          ),
          Text(
            '학습 ${stats.sessionCount}건 · ${stats.studyTime.inMinutes}분 / 미제출 ${stats.unsubmitted}건',
          ),
          if (widget.repository.isDemo)
            const Text(
              '평가 등급은 초기 예시 기록의 표시값입니다.',
              style: TextStyle(fontSize: 12),
            ),
        ]),
        const Text(
          '보완이 필요한 개념',
          style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
        ),
        const Text(
          '한 번의 평가로 취약하다고 단정하지 않아요. 어떤 기록에서 발견됐는지 함께 확인하세요.',
          style: TextStyle(fontSize: 12),
        ),
        if (evidence.isEmpty)
          learningPanel('확인된 보완 개념이 없어요', [
            const Text('선택한 기간·유형에 개념과 근거가 함께 제공된 평가 기록이 없어요.'),
          ]),
        for (final item in evidence)
          learningPanel(item.feedback.conceptName!, [
            Text(
              '${studyDate(item.submission.session.startedAt)} · ${item.submission.session.subject.name}',
              style: const TextStyle(fontSize: 12),
            ),
            MathText(item.submission.title),
            MathText('확인 근거: ${item.feedback.observation}'),
            OutlinedButton(
              key: ValueKey(
                'concept-evidence-${item.submission.id}-${item.feedbackIndex}',
              ),
              onPressed: () => Navigator.push(
                context,
                MaterialPageRoute<void>(
                  builder: (_) => FeedbackPage(
                    repository: widget.repository,
                    id: item.submission.id,
                    initialFeedbackIndex: item.feedbackIndex,
                  ),
                ),
              ),
              child: const Text('근거가 나온 피드백 보기'),
            ),
          ]),
        learningPanel('평가 등급 분포', [
          if (stats.gradeItemCount == 0)
            const Text('등급이 제공된 기록이 없어요.')
          else ...[
            Text(
              widget.repository.isDemo ? '항목별 등급 기준 · 예시' : '문항별 등급 기준',
              style: TextStyle(fontSize: 12),
            ),
            SizedBox(
              height:
                  112 +
                  MediaQuery.textScalerOf(context).scale(12) * 1.5 +
                  MediaQuery.textScalerOf(context).scale(14) * 1.6,
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  for (var i = 0; i < 3; i++)
                    Expanded(
                      child: Column(
                        mainAxisAlignment: MainAxisAlignment.end,
                        children: [
                          Text(
                            '${stats.gradeCounts[['A', 'B', 'C'][i]]}개',
                            style: const TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.bold,
                            ),
                          ),
                          const SizedBox(height: 8),
                          Container(
                            width: 48,
                            height:
                                stats.gradeCounts[['A', 'B', 'C'][i]]! /
                                maxGradeCount *
                                78,
                            decoration: BoxDecoration(
                              color: AppColors.accent.withValues(
                                alpha: [1.0, .65, .3][i],
                              ),
                              borderRadius: BorderRadius.circular(7),
                            ),
                          ),
                          const SizedBox(height: 8),
                          Text(
                            ['A', 'B', 'C'][i],
                            style: const TextStyle(fontWeight: FontWeight.bold),
                          ),
                        ],
                      ),
                    ),
                ],
              ),
            ),
          ],
        ]),
        learningPanel('최근 평가 등급', [
          if (graded.isEmpty) const Text('등급이 제공된 기록이 없어요.'),
          for (final entry in graded.take(3))
            Text(
              '${entry.session.startedAt.month}/${entry.session.startedAt.day}  ${entry.preview.gradeSummary}',
              style: const TextStyle(fontSize: 12),
            ),
        ]),
      ],
      FilledButton(
        onPressed: () => controller.selectSection(HistorySection.grading),
        child: const Text('채점 기록 보기'),
      ),
    ];
  }
}
