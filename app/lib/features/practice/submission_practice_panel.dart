import 'package:flutter/material.dart';

import '../../api/api_failure.dart';
import '../../data/api_study_repository.dart';
import '../../data/question_repository.dart';
import '../../theme/b3_layout.dart';
import 'server_practice_pages.dart';

class SubmissionPracticePanel extends StatefulWidget {
  const SubmissionPracticePanel({
    super.key,
    required this.study,
    required this.submissionId,
    this.itemIndex,
  });

  final ApiStudyRepository study;
  final String submissionId;
  final int? itemIndex;

  @override
  State<SubmissionPracticePanel> createState() =>
      _SubmissionPracticePanelState();
}

class _SubmissionPracticePanelState extends State<SubmissionPracticePanel> {
  late Future<QuestionPage> _recommendations = _load();

  Future<QuestionPage> _load() => widget.study.questionBank.forSubmission(
    widget.submissionId,
    itemIndex: widget.itemIndex,
  );

  @override
  void didUpdateWidget(SubmissionPracticePanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.study != widget.study ||
        oldWidget.submissionId != widget.submissionId ||
        oldWidget.itemIndex != widget.itemIndex) {
      _recommendations = _load();
    }
  }

  void _openPractice(String questionId) => openSubmissionPractice(
    context,
    widget.study.questionBank,
    questionId: questionId,
    submissionId: widget.submissionId,
  );

  void _openReview() => Navigator.push<void>(
    context,
    MaterialPageRoute(
      builder: (_) => ServerQuestionBankPage(
        repository: widget.study.questionBank,
        study: widget.study,
        sourceSubmissionId: widget.submissionId,
        sourceItemIndex: widget.itemIndex,
      ),
    ),
  );

  @override
  Widget build(BuildContext context) => FutureBuilder<QuestionPage>(
    future: _recommendations,
    builder: (context, snapshot) {
      final items = snapshot.data?.items ?? [];
      final loading = snapshot.connectionState != ConnectionState.done;
      final error = snapshot.error;
      return B3Card(
        child: b3Stack([
          b3Section('유사 문항'),
          if (loading)
            const LinearProgressIndicator()
          else if (error != null) ...[
            Text(error is ApiFailure ? error.message : '유사 문항을 불러오지 못했어요.'),
            TextButton(
              onPressed: () => setState(() => _recommendations = _load()),
              child: const Text('다시 불러오기'),
            ),
          ] else if (items.isEmpty)
            const Text('같은 개념으로 지금 풀 수 있는 문제가 없어요.')
          else ...[
            for (final question in items.take(3))
              OutlinedButton(
                onPressed: () => _openPractice(question.id),
                child: Text('${question.title} · 바로 풀기'),
              ),
            TextButton(onPressed: _openReview, child: const Text('복습 문제로 보기')),
          ],
        ], spacing: 8),
      );
    },
  );
}
