import 'dart:async';

import 'package:flutter/material.dart';

import '../../models/submission.dart';
import 'learning_widgets.dart';
import '../../theme/b3_layout.dart';

/// UI ticker only; the actual task lives in the repository outside this screen.
class EvaluationProgress extends StatefulWidget {
  const EvaluationProgress({
    super.key,
    required this.record,
    this.previewDelay = const Duration(seconds: 35),
    this.onQuestion,
  });
  final StudySubmission record;
  final Duration previewDelay;
  final ValueChanged<int>? onQuestion;
  @override
  State<EvaluationProgress> createState() => _EvaluationProgressState();
}

class _EvaluationProgressState extends State<EvaluationProgress> {
  Timer? _ticker;
  @override
  void initState() {
    super.initState();
    _ticker = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted) setState(() {});
    });
  }

  @override
  void dispose() {
    _ticker?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final start = widget.record.evaluationStartedAt;
    final elapsed = start == null
        ? 0
        : DateTime.now().difference(start).inSeconds.clamp(0, 86400);
    return learningPanel(widget.record.isExample ? '채점 중 · 예시' : '채점 중', [
      const LinearProgressIndicator(),
      Text(
        widget.record.evaluationStage == EvaluationStage.transcribing
            ? (widget.record.isExample ? '내용 읽는 중 · 예시' : '내용 읽는 중')
            : widget.record.isExample
            ? '풀이를 평가하는 중 · 예시'
            : '풀이를 평가하는 중',
      ),
      Text(
        widget.record.evaluationStage == EvaluationStage.transcribing
            ? '경과 시간 $elapsed초 · 확인이 필요한 곳을 살펴봐요.'
            : widget.record.isExample
            ? '경과 시간 $elapsed초 · 이 시연은 약 ${widget.previewDelay.inSeconds}초 후 결과를 표시해요.'
            : '경과 시간 $elapsed초 · 완료되면 알려드려요.',
      ),
      if (widget.record.scenario == DemoScenario.blurryPhoto)
        const Text('사진이 흐린 예시예요. 다시 찍으면 더 정확해요. 평가는 계속 진행돼요.'),
      const Text('다른 화면을 이용해도 채점이 이어져요. 처리가 끝나면 앱 안 배너와 알림함에서 알려드려요.'),
      if (widget.record.isExample)
        const Text(
          '앱을 닫거나 새로고침하면 예시 처리는 중단돼요.',
          style: TextStyle(fontSize: 12),
        ),
      EvaluationItemProgress(
        record: widget.record,
        onQuestion: widget.onQuestion,
      ),
    ]);
  }
}

/// Only server-reported item indexes and counts are used; missing results are
/// pending, not failed or assigned a provisional grade.
class EvaluationItemProgress extends StatelessWidget {
  const EvaluationItemProgress({
    super.key,
    required this.record,
    this.onQuestion,
  });
  final StudySubmission record;
  final ValueChanged<int>? onQuestion;
  @override
  Widget build(BuildContext context) {
    final questions = record.evaluation?.questions ?? <QuestionEvaluation>[];
    final byIndex = {
      for (final question in questions) question.itemIndex: question,
    };
    final total = record.evaluationCounts.total;
    final indexes = total == null
        ? (byIndex.keys.toList()..sort())
        : List<int>.generate(total, (i) => i);
    if (indexes.isEmpty) return const SizedBox.shrink();
    return b3Stack([
      b3Section(
        total == null
            ? '먼저 도착한 문항 결과'
            : '${record.evaluationCounts.completed} / $total문항 채점 완료',
      ),
      for (final index in indexes)
        Builder(
          builder: (context) {
            final question = byIndex[index];
            final complete =
                question?.status == QuestionEvaluationStatus.completed;
            final failed = question?.status == QuestionEvaluationStatus.failed;
            return B3Card(
              key: ValueKey('progress-item-$index'),
              onTap: complete && onQuestion != null
                  ? () => onQuestion!(index)
                  : null,
              child: b3Stack([
                b3Section('문항 ${question?.displayLabel ?? '${index + 1}'}'),
                Text(
                  complete
                      ? (question!.needsReview
                            ? '추가 확인 필요 · 결과 보기 ›'
                            : '채점 완료 · 결과 보기 ›')
                      : failed
                      ? '처리하지 못했어요 · 오답 판정이 아니에요'
                      : '채점 중',
                ),
                if (complete && question!.grade != null)
                  Text('평가 등급 ${question.grade}'),
              ], spacing: 6),
            );
          },
        ),
    ]);
  }
}

class ExcludedItemsNotice extends StatelessWidget {
  const ExcludedItemsNotice({super.key, required this.record});
  final StudySubmission record;
  @override
  Widget build(BuildContext context) => record.excludedItems.isEmpty
      ? const SizedBox.shrink()
      : B3Card(
          child: b3Stack([
            b3Section('채점하지 않은 문항'),
            for (final item in record.excludedItems) ...[
              Text(
                '${item.label?.isNotEmpty == true ? '문항 ${item.label} · ' : ''}${item.explanation}',
              ),
              if (item.note.trim().isNotEmpty) b3Caption(item.note),
              if (item.pages.isNotEmpty)
                b3Caption('${item.pages.join(' · ')}쪽'),
            ],
          ], spacing: 6),
        );
}
