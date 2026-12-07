import 'package:flutter/material.dart';

import '../../data/api_question_repository.dart';
import '../../models/server_practice.dart';
import '../../theme/b3_layout.dart';
import 'review_schedule_controller.dart';
import '../questions/question_bank_page.dart';

class ServerReviewPanel extends StatefulWidget {
  const ServerReviewPanel({
    super.key,
    required this.repository,
    this.conceptCode,
    this.onOpen,
  });
  final ApiQuestionRepository repository;
  final String? conceptCode;
  final Future<void> Function(ServerReviewTask task)? onOpen;
  @override
  State<ServerReviewPanel> createState() => _ServerReviewState();
}

class _ServerReviewState extends State<ServerReviewPanel> {
  late final controller = ReviewScheduleController(widget.repository);
  @override
  void initState() {
    super.initState();
    controller.load();
  }

  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  Future<void> _open(ServerReviewTask task) async {
    if (widget.onOpen case final open?) {
      await open(task);
    } else {
      await Navigator.push<void>(
        context,
        MaterialPageRoute(
          builder: (_) => QuestionBankPage(
            repository: widget.repository,
            reviewId: task.id,
          ),
        ),
      );
    }
    if (mounted) await controller.load(reset: true);
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: controller,
    builder: (context, _) {
      final tasks = controller.tasks
          .where(
            (t) =>
                widget.conceptCode == null ||
                t.conceptCode == widget.conceptCode,
          )
          .toList();
      return b3Stack([
        Row(
          children: [
            Expanded(child: b3Section('예정된 복습')),
            IconButton(
              tooltip: '복습 일정 새로고침',
              onPressed: controller.busy
                  ? null
                  : () => controller.load(reset: true),
              icon: const Icon(Icons.refresh_rounded),
            ),
          ],
        ),
        for (final task in tasks)
          B3Card(
            onTap: controller.busy
                ? null
                : () => _open(task),
            child: b3Stack([
              b3Section(task.conceptName),
              b3Caption(
                '예정일 ${task.dueAt.toLocal().toString().split(' ').first} · ${task.stageIndex}단계',
              ),
              const Text('복습 문제 보기 ›'),
            ], spacing: 6),
          ),
        if (controller.busy) const LinearProgressIndicator(),
        if (!controller.busy && controller.error == null && tasks.isEmpty)
          const B3Card(child: Text('표시할 복습 일정이 없어요.')),
        if (controller.error != null) B3Card(child: Text(controller.error!)),
        if (!controller.busy &&
            (controller.hasMore || controller.error != null))
          TextButton(
            onPressed: () => controller.load(),
            child: Text(controller.error == null ? '일정 더 불러오기' : '다시 불러오기'),
          ),
      ], spacing: 10);
    },
  );
}
