import 'package:flutter/material.dart';

import '../../widgets/math_text.dart';

import '../../data/study_repository.dart';
import '../../data/review_repository.dart';
import '../../data/api_study_repository.dart';
import 'server_review_panel.dart';
import 'session_review_page.dart';
import '../../models/review.dart';
import '../../theme/app_theme.dart';
import '../../theme/b3_components.dart';
import '../../theme/b3_layout.dart';
import 'review_controller.dart';
import '../recall/recall_pages.dart';
import '../practice/server_practice_pages.dart';
import '../../navigation/app_overlays.dart';

void openReview(
  BuildContext context,
  StudyRepository repository, {
  String? conceptCode,
}) => Navigator.push(
  context,
  MaterialPageRoute<void>(
    builder: (_) =>
        ReviewListPage(repository: repository, conceptCode: conceptCode),
  ),
);

class ReviewListPage extends StatefulWidget {
  const ReviewListPage({super.key, required this.repository, this.conceptCode});
  final StudyRepository repository;
  final String? conceptCode;
  @override
  State<ReviewListPage> createState() => _ReviewListState();
}

class _ReviewListState extends State<ReviewListPage> {
  ApiStudyRepository? get service {
    final repo = widget.repository;
    return repo is ApiStudyRepository && repo.supportsServiceFeatures
        ? repo
        : null;
  }

  ReviewRepository get catalog => ReviewRepository(widget.repository);
  List<ReviewConcept> get concepts => widget.conceptCode == null
      ? catalog.concepts
      : catalog.concepts.where((c) => c.code == widget.conceptCode).toList();

  void _openExample(int index) => Navigator.push(
    context,
    MaterialPageRoute<void>(
      builder: (_) => ReviewLearningPage(concepts: concepts, index: index),
    ),
  );

  Future<void> _openQuestions({String? reviewId, String? submissionId}) async {
    final repo = service;
    if (repo == null) return;
    await Navigator.push<void>(
      context,
      MaterialPageRoute(
        builder: (_) => ServerQuestionBankPage(
          repository: repo.questionBank,
          study: repo,
          reviewId: reviewId,
          sourceSubmissionId: submissionId,
        ),
      ),
    );
    if (mounted) setState(() {});
  }

  Widget _mode({
    required String title,
    required String description,
    required IconData icon,
    required VoidCallback onTap,
    bool primary = false,
  }) => B3Card(
    color: primary ? AppColors.selected : Colors.white,
    onTap: onTap,
    child: Row(
      children: [
        Icon(icon, size: 30, color: AppColors.accent),
        const SizedBox(width: 14),
        Expanded(
          child: b3Stack([b3Section(title), Text(description)], spacing: 6),
        ),
        const SizedBox(width: 8),
        const Icon(Icons.chevron_right_rounded, color: AppColors.accent),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.repository.submissions,
    builder: (context, _) => B3Page(
      title: '복습할 내용',
      footer: [
        if (catalog.isExample) ...[
          B3Button(
            label: '첫 번째 개념 복습하기',
            onPressed: concepts.any((c) => c.question != null)
                ? () => _openExample(
                    concepts.indexWhere((c) => c.question != null),
                  )
                : null,
          ),
          b3Caption('화면 예시 · 정답 확인과 답변은 메모리에서만 유지돼요.'),
        ],
      ],
      child: b3Stack([
        Row(
          children: [
            const Gonggang(size: 76, pose: 'review'),
            const SizedBox(width: 12),
            Expanded(child: b3Section('어떤 방법으로\n다시 기억해볼까요?')),
          ],
        ),
        if (service != null)
          _mode(
            title: '문제로 복습하기',
            description: '공부했던 학습을 고르고 연결된 문제를 풀어요.',
            icon: Icons.edit_note_rounded,
            primary: true,
            onTap: () => Navigator.push<void>(
              context,
              MaterialPageRoute(
                builder: (_) => SessionReviewPage(repository: service!),
              ),
            ),
          ),
        if (catalog.isExample || service != null)
          _mode(
            title: '기억 꺼내기',
            description: '자료 없이 떠올려보기 · 내 말로 설명하며 복습해요.',
            icon: Icons.chat_bubble_outline_rounded,
            onTap: () => Navigator.push<void>(
              context,
              MaterialPageRoute(
                builder: (_) => RecallHubPage(repository: widget.repository),
              ),
            ),
          ),
        if (service != null)
          ServerReviewPanel(
            repository: service!.questionBank,
            onOpen: (task) => _openQuestions(reviewId: task.id),
          ),
        b3Heading(widget.conceptCode == null ? '첨삭에서 찾은 보완 개념' : '첨삭에서 고른 개념'),
        if (concepts.isEmpty)
          B3Card(
            child: b3Stack([
              b3Section('아직 연결된 보완 개념이 없어요'),
              const Text('풀이를 제출하고 평가를 마치면 보완할 내용을 모아드려요.'),
            ], spacing: 8),
          ),
        for (var i = 0; i < concepts.length; i++)
          B3Card(
            onTap: concepts[i].question != null
                ? () => _openExample(i)
                : service != null && concepts[i].sourceSubmissionId != null
                ? () => _openQuestions(
                    submissionId: concepts[i].sourceSubmissionId,
                  )
                : null,
            child: b3Stack([
              MathText(concepts[i].title, style: b3SectionStyle),
              MathText(concepts[i].description),
              b3Caption('${concepts[i].subject} · ${concepts[i].unit}'),
              Text(
                concepts[i].question != null
                    ? '이 개념 복습하기 ›'
                    : service != null && concepts[i].sourceSubmissionId != null
                    ? '이 풀이의 추천 문제 보기 ›'
                    : '학습 내용 다시 살펴보기',
                style: const TextStyle(
                  color: AppColors.accent,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ], spacing: 8),
          ),
        if (!catalog.isExample)
          b3Caption('문제를 푼 결과와 복습 일정은 구분해요. 복습 완료·숙달도·XP 반영은 아직 연결하지 않았어요.'),
      ]),
    ),
  );
}

class ReviewLearningPage extends StatefulWidget {
  const ReviewLearningPage({
    super.key,
    required this.concepts,
    required this.index,
  });
  final List<ReviewConcept> concepts;
  final int index;
  @override
  State<ReviewLearningPage> createState() => _ReviewLearningState();
}

class _ReviewLearningState extends State<ReviewLearningPage> {
  late final controller = ReviewController(
    widget.concepts,
    index: widget.index,
  );
  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: controller,
    builder: (context, _) {
      final concept = controller.concept,
          question = controller.concept.question!;
      return B3Page(
        title: controller.result ? '복습 결과' : '복습하기',
        footer: [
          B3Button(
            radius: 18,
            label: !controller.result
                ? '정답 확인하기'
                : !controller.correct
                ? '다시 풀어보기'
                : controller.index + 1 < widget.concepts.length
                ? '다음 개념 복습하기'
                : '복습 목록으로 돌아가기',
            onPressed: !controller.result
                ? (controller.answer == null ? null : controller.check)
                : !controller.correct
                ? controller.retry
                : () {
                    if (!controller.next()) Navigator.pop(context);
                  },
          ),
          if (!controller.result)
            b3Caption('천천히 생각해도 괜찮아요. · 예시 문제')
          else if (!controller.correct ||
              widget.concepts
                  .skip(controller.index + 1)
                  .any((c) => c.question != null))
            b3Link('복습 목록으로 돌아가기', () => Navigator.pop(context)),
        ],
        child: b3Stack([
          if (!controller.result) ...[
            MathText(
              concept.title,
              style: const TextStyle(
                fontSize: 12,
                color: AppColors.accent,
                fontWeight: FontWeight.w700,
              ),
            ),
            b3Heading('배운 내용을 다시 확인해요'),
            B3Card(
              child: MathText(
                question.prompt,
                style: const TextStyle(fontSize: 16, height: 1.6),
              ),
            ),
            b3Caption('답 하나를 골라주세요.'),
            for (var i = 0; i < question.choices.length; i++)
              Material(
                color: controller.answer == i
                    ? AppColors.selected
                    : Colors.white,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(12),
                  side: BorderSide(
                    color: controller.answer == i
                        ? AppColors.accent
                        : AppColors.border,
                    width: controller.answer == i ? 2 : 1,
                  ),
                ),
                child: InkWell(
                  key: ValueKey('review-choice-$i'),
                  onTap: () => controller.select(i),
                  borderRadius: BorderRadius.circular(12),
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Row(
                      children: [
                        Text(
                          controller.answer == i ? '●' : '○',
                          style: const TextStyle(color: AppColors.accent),
                        ),
                        const SizedBox(width: 10),
                        Expanded(
                          child: MathText(
                            question.choices[i],
                            style: const TextStyle(fontWeight: FontWeight.w700),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            b3Link('힌트 펼치기 ⌄', controller.revealHint),
            if (controller.hint)
              B3Card(color: AppColors.warm, child: MathText(question.hint)),
          ] else ...[
            Row(
              children: [
                Gonggang(
                  size: 76,
                  pose: controller.correct ? 'review-result' : 'review',
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: b3Section(
                    controller.correct ? '정답이에요!\n잘 풀었어요.' : '다시 한 번\n살펴봐요.',
                  ),
                ),
              ],
            ),
            B3Card(
              color: controller.correct ? AppColors.selected : AppColors.warm,
              child: b3Stack([
                MathText(
                  '정답 · ${question.choices[question.correct]}',
                  style: b3HeadingStyle,
                ),
                MathText(
                  '내 답: ${question.choices[controller.answer!]}',
                  style: b3CaptionStyle,
                ),
              ], spacing: 8),
            ),
            B3Card(
              child: b3Stack([
                b3Section('왜 이 답일까요?'),
                if (question.formula != null)
                  Formula(question.formula!, style: b3SectionStyle),
                MathText(question.explanation),
                if (question.signTable.isNotEmpty)
                  Container(
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: const Color(0xFFF8FAF5),
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Row(
                      spacing: 8,
                      children: [
                        for (final cell in question.signTable)
                          Expanded(
                            child: Column(
                              children: [
                                Text(
                                  cell.$1,
                                  textAlign: TextAlign.center,
                                  style: const TextStyle(
                                    fontSize: 12,
                                    color: AppColors.muted,
                                  ),
                                ),
                                Text(
                                  cell.$2,
                                  style: const TextStyle(
                                    fontSize: 18,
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
              ], spacing: 10),
            ),
            b3Link(
              '개념 다시 보기 ›',
              () => showDialog<void>(
                context: context,
                builder: (dialogContext) => AppAlertDialog(
                  title: MathText(concept.title),
                  content: MathText(
                    '${concept.description}\n\n${question.hint}',
                  ),
                  actions: [
                    TextButton(
                      onPressed: () => Navigator.pop(dialogContext),
                      child: const Text('확인'),
                    ),
                  ],
                ),
              ),
            ),
            b3Caption('예시 정답 확인 · XP 지급이나 숙달 판정은 하지 않아요.'),
          ],
        ]),
      );
    },
  );
}
