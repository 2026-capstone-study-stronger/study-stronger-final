import 'package:flutter/material.dart';

import '../../models/detailed_feedback.dart';
import '../../theme/app_components.dart';
import '../../theme/app_theme.dart';
import '../submissions/learning_widgets.dart';
import 'feedback_source.dart';
import '../../widgets/math_text.dart';

/// Displays fields provided by the current grading API. The richer AI feedback
/// view remains separate until that contract is stored and served by backend.
class EvaluationFeedbackView extends StatelessWidget {
  const EvaluationFeedbackView({
    super.key,
    required this.bundle,
    required this.summary,
    required this.sourceKey,
    required this.page,
    required this.selectedBlock,
    required this.onPage,
    required this.onBlock,
  });
  final FeedbackBundle bundle;
  final Widget summary;
  final GlobalKey sourceKey;
  final int page;
  final String? selectedBlock;
  final ValueChanged<int> onPage;
  final ValueChanged<String> onBlock;

  bool _hasBlock(String id) => bundle.blocks.any((b) => b.id == id);

  @override
  Widget build(BuildContext context) {
    final feedback = bundle.feedback;
    final details = bundle.evaluationDetails!;
    final sourcePages = {
      ...bundle.blocks.map((b) => b.page),
      ...bundle.pages.map((p) => p.number),
    }.toList()..sort();
    final hasImage = bundle.pages.any((p) => p.number == page);
    final label = bundle.itemLabel?.trim().isNotEmpty == true
        ? bundle.itemLabel!.trim()
        : '${feedback.itemIndex + 1}';
    return SingleChildScrollView(
      key: const ValueKey('evaluation-feedback-scroll'),
      padding: const EdgeInsets.fromLTRB(20, 20, 20, 32),
      child: learningStack([
        if (bundle.feedbackNotice != null)
          AppCard(child: Text(bundle.feedbackNotice!)),
        if (bundle.isExample)
          const AppCard(
            child: Text('서버 응답 형식으로 연결한 화면 예시입니다. 실제 제출물의 AI 분석 결과가 아니에요.'),
          ),
        Text(
          '$label번 문항의 피드백',
          style: Theme.of(context).textTheme.headlineSmall,
        ),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            if (feedback.grade != null) AppBadge('등급 ${feedback.grade}'),
            if (feedback.needsReview)
              const AppBadge(
                '확인이 필요한 첨삭',
                tone: AppTone.warning,
                icon: Icons.info_outline,
              ),
          ],
        ),
        summary,
        const SizedBox(height: 8),
        Text(
          '내 풀이와 평가 근거',
          key: sourceKey,
          style: Theme.of(context).textTheme.titleLarge,
        ),
        if (bundle.sourceNotice != null)
          Text(
            bundle.sourceNotice!,
            style: const TextStyle(color: AppColors.muted),
          ),
        AppCard(
          child: learningStack([
            if (sourcePages.length > 1)
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final source in sourcePages)
                    ChoiceChip(
                      label: Text('$source쪽'),
                      selected: page == source,
                      onSelected: (_) => onPage(source),
                    ),
                ],
              ),
            if (hasImage)
              FeedbackSource(
                bundle: bundle,
                page: page,
                selected: selectedBlock,
                onMark: onBlock,
              ),
            if (bundle.blocks.isEmpty)
              const Text('연결된 풀이 위치 정보가 없어요. 아래 평가 근거를 확인해주세요.'),
            if (!hasImage && bundle.blocks.isNotEmpty)
              const Text('사진 대신 읽은 풀이를 보여드려요.'),
            if (!hasImage)
              for (final block in bundle.blocks.where((b) => b.page == page))
                Container(
                  key: ValueKey('source-text-${block.id}'),
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: selectedBlock == block.id
                        ? AppColors.selected
                        : AppColors.background,
                    borderRadius: BorderRadius.circular(8),
                  ),
                  child: learningStack([
                    Text(
                      '${block.page}쪽에서 읽은 내용',
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                    MathText(block.text),
                  ]),
                ),
          ]),
        ),
        const SizedBox(height: 8),
        Text('항목별 평가 근거', style: Theme.of(context).textTheme.titleLarge),
        for (final criterion in details.criteria)
          learningPanel(criterion.label, [
            if (criterion.level.isNotEmpty) AppBadge(criterion.level),
            if (criterion.rationale.isNotEmpty) MathText(criterion.rationale),
            if (criterion.evidenceBlockIds.any(_hasBlock))
              Wrap(
                spacing: 8,
                children: [
                  for (final id in criterion.evidenceBlockIds.where(_hasBlock))
                    TextButton.icon(
                      key: ValueKey('criterion-source-${criterion.label}-$id'),
                      onPressed: () => onBlock(id),
                      icon: const Icon(Icons.my_location, size: 18),
                      label: const Text('근거가 된 풀이 보기'),
                    ),
                ],
              ),
          ]),
        const SizedBox(height: 8),
        Text(
          '어떤 부분을 확인하면 좋을까요?',
          style: Theme.of(context).textTheme.titleLarge,
        ),
        if (feedback.diagnoses.isEmpty)
          const AppCard(child: Text('현재 평가에 포함된 오류 진단이 없어요.')),
        for (final diagnosis in feedback.diagnoses)
          learningPanel(diagnosis.label, [
            if (diagnosis.quote.isNotEmpty) MathText(diagnosis.quote),
            MathText(diagnosis.explanation),
            if (_hasBlock(diagnosis.blockId))
              TextButton.icon(
                onPressed: () => onBlock(diagnosis.blockId),
                icon: const Icon(Icons.my_location, size: 18),
                label: const Text('풀이 위치 보기'),
              ),
          ]),
        if (details.concepts.isNotEmpty || details.conceptNotes.isNotEmpty) ...[
          const SizedBox(height: 8),
          Text('다시 확인할 개념', style: Theme.of(context).textTheme.titleLarge),
          for (final concept in details.concepts)
            learningPanel(concept.name, [
              MathText(concept.reason),
            ], mathTitle: true),
          if (details.conceptNotes.isNotEmpty)
            AppCard(
              child: learningStack([
                for (final note in details.conceptNotes) MathText(note),
              ]),
            ),
        ],
        if (details.nextQuestionDescriptions.isNotEmpty)
          learningPanel('다음에 풀어볼 문제 유형', [
            for (final text in details.nextQuestionDescriptions) MathText(text),
          ]),
        const Text(
          '현재 결과에는 단계별 힌트·모범 풀이·유사 문항이 포함되어 있지 않아요.',
          style: TextStyle(fontSize: 12, color: AppColors.muted),
        ),
        if (Navigator.canPop(context))
          OutlinedButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('평가 결과로 돌아가기'),
          ),
      ]),
    );
  }
}
