import 'package:flutter/material.dart';

import '../../data/study_repository.dart';
import '../../models/submission.dart';
import '../../navigation/app_navigation.dart';
import '../../navigation/app_overlays.dart';

/// Available only when the current example submission could not be read.
class CancelUnrecognizedEvaluationButton extends StatefulWidget {
  const CancelUnrecognizedEvaluationButton({
    super.key,
    required this.repository,
    required this.id,
    this.disabled = false,
  });
  final StudyRepository repository;
  final String id;
  final bool disabled;

  @override
  State<CancelUnrecognizedEvaluationButton> createState() =>
      _CancelUnrecognizedEvaluationButtonState();
}

class _CancelUnrecognizedEvaluationButtonState
    extends State<CancelUnrecognizedEvaluationButton> {
  bool _confirming = false;

  Future<void> _cancel() async {
    if (_confirming || widget.disabled) return;
    setState(() => _confirming = true);
    final confirm = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AppAlertDialog(
        title: const Text('평가를 취소할까요?'),
        content: const Text(
          '이 산출물의 예시 평가를 취소합니다. 제출한 파일과 학습 기록은 남으며, 새 학습을 시작할 수 있어요.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('계속 확인'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: const Text('평가 취소하기'),
          ),
        ],
      ),
    );
    if (!mounted) return;
    if (confirm != true) {
      setState(() => _confirming = false);
      return;
    }
    final navigation = AppNavigation.maybeOf(context);
    final record = widget.repository.submissions.get(widget.id);
    bool cancelled;
    try {
      cancelled = await widget.repository.submissions
          .cancelUnrecognizedEvaluation(widget.id);
    } catch (_) {
      if (mounted) showAppMessage(context, '평가 취소를 확인하지 못했어요. 다시 확인해주세요.');
      return;
    } finally {
      if (mounted) setState(() => _confirming = false);
    }
    if (!cancelled) {
      if (mounted) {
        showAppMessage(context, '제출 상태가 바뀌어 취소할 수 없어요. 기록을 다시 확인해주세요.');
      }
      return;
    }
    if (!mounted) return;
    if (navigation != null) {
      navigation.onEvaluationViewed(record.session.id);
      navigation.selectTab(AppTab.study);
    } else if (Navigator.canPop(context)) {
      Navigator.pop(context);
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.repository.submissions,
    builder: (context, _) {
      final record = widget.repository.submissions.get(widget.id);
      if (record.status != SubmissionStatus.recognitionFailed ||
          widget.repository.submissions.forSession(record.session.id)?.id !=
              record.id) {
        return const SizedBox.shrink();
      }
      return OutlinedButton(
        key: const ValueKey('cancel-unrecognized-evaluation'),
        onPressed: widget.disabled || _confirming ? null : _cancel,
        child: const Text('평가 취소'),
      );
    },
  );
}
