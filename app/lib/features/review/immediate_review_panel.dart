import 'package:flutter/material.dart';

import '../../api/api_failure.dart';
import '../../data/api_question_repository.dart';
import '../../models/server_practice.dart';
import '../../theme/b3_layout.dart';
import '../../widgets/math_text.dart';
import '../practice/server_practice_pages.dart';

class ImmediateReviewPanel extends StatefulWidget {
  const ImmediateReviewPanel({super.key, required this.repository});
  final ApiQuestionRepository repository;

  @override
  State<ImmediateReviewPanel> createState() => _ImmediateReviewState();
}

class _ImmediateReviewState extends State<ImmediateReviewPanel> {
  final _items = <ImmediateReviewQuestion>[];
  bool _busy = false, _more = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load({bool reset = false}) async {
    if (_busy) return;
    setState(() {
      if (reset) _items.clear();
      _busy = true;
      _error = null;
    });
    try {
      final page = await widget.repository.immediateQuestions(offset: _items.length);
      if (!mounted) return;
      setState(() {
        _items.addAll(page.items);
        _more = page.hasMore;
      });
    } on ApiFailure catch (error) {
      if (mounted) setState(() => _error = error.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _solve(ImmediateReviewQuestion item) async {
    await openSubmissionPractice(
      context,
      widget.repository,
      questionId: item.question.id,
      submissionId: item.sourceSubmissionId,
    );
    if (mounted) await _load(reset: true);
  }

  @override
  Widget build(BuildContext context) => B3Card(
    child: b3Stack([
      b3Section('평가 유사 문항 · 즉시 복습'),
      b3Caption('지금 풀어도 1·3·7일 복습 일정은 그대로예요.'),
      for (final item in _items)
        OutlinedButton(
          onPressed: _busy ? null : () => _solve(item),
          child: MathText('${item.question.title} · 바로 풀기'),
        ),
      if (_busy) const LinearProgressIndicator(),
      if (!_busy && _items.isEmpty && _error == null)
        const Text('아직 풀지 않은 유사 문항이 없어요.'),
      if (_error != null) Text(_error!),
      if (!_busy && (_more || _error != null))
        TextButton(
          onPressed: _load,
          child: Text(_error == null ? '유사 문항 더 보기' : '유사 문항 다시 불러오기'),
        ),
    ], spacing: 8),
  );
}
