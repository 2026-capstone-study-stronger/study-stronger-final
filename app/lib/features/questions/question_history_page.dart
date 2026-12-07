import 'package:flutter/material.dart';

import '../../widgets/math_text.dart';

import '../../data/api_question_repository.dart';
import '../../data/question_repository.dart';
import '../../models/server_practice.dart';
import '../../theme/b3_layout.dart';
import '../practice/server_practice_pages.dart';

class QuestionHistoryPage extends StatefulWidget {
  const QuestionHistoryPage({
    super.key,
    required this.repository,
    this.onRatedCompleted,
  });
  final ApiQuestionRepository repository;
  final VoidCallback? onRatedCompleted;
  @override
  State<QuestionHistoryPage> createState() => _HistoryState();
}

class _HistoryState extends State<QuestionHistoryPage> {
  final List<Map<String, dynamic>> _runs = [];
  bool _busy = false, _more = true;
  String _status = 'COMPLETED';
  String? _error;
  int _generation = 0;
  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load({bool reset = false}) async {
    if (_busy && !reset) return;
    final generation = ++_generation;
    setState(() {
      _busy = true;
      _error = null;
      if (reset) _runs.clear();
    });
    try {
      final page = await widget.repository.rawRuns(
        offset: _runs.length,
        status: _status,
      );
      if (!mounted || generation != _generation) return;
      setState(() {
        _runs.addAll([
          for (final r in page['items'] as List)
            Map<String, dynamic>.from(r as Map),
        ]);
        _more = page['hasMore'] == true;
      });
    } catch (_) {
      if (mounted && generation == _generation) {
        setState(() => _error = '풀이 기록을 불러오지 못했어요.');
      }
    } finally {
      if (mounted && generation == _generation) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => B3Page(
    title: '문제 풀이 기록',
    child: b3Stack([
      const Text('문제은행과 복습에서 푼 문제를 같은 기록에서 확인해요.'),
      Wrap(
        spacing: 8,
        children: [
          for (final entry in const {
            'COMPLETED': '푼 문제',
            'IN_PROGRESS': '풀이 중',
          }.entries)
            ChoiceChip(
              label: Text(entry.value),
              selected: _status == entry.key,
              onSelected: _busy
                  ? null
                  : (_) {
                      _status = entry.key;
                      _load(reset: true);
                    },
            ),
        ],
      ),
      for (final run in _runs)
        B3Card(
          onTap: () async {
            final parsed = ServerQuestionRun.fromJson(run);
            await Navigator.push<void>(
              context,
              MaterialPageRoute(
                builder: (_) => ServerPracticePage(
                  repository: widget.repository,
                  questionId: parsed.items.first.question.id,
                  run: parsed,
                  onRatedCompleted: widget.onRatedCompleted,
                ),
              ),
            );
            if (mounted) _load(reset: true);
          },
          child: b3Stack([
            MathText(
              BankQuestion(
                Map<String, dynamic>.from((run['items'] as List).first as Map),
              ).title,
              style: b3SectionStyle,
            ),
            Text(
              run['status'] == 'COMPLETED'
                  ? '${run['correctCount']} / ${run['questionCount']}문항 정답'
                  : '저장된 풀이 이어하기',
            ),
            Text(
              '${DateTime.parse(run['submittedAt'] as String? ?? run['startedAt'] as String).toLocal().toString().split('.').first} · ${run['ratingMode'] == 'RATED'
                  ? '독립 평가'
                  : run['reviewId'] != null || run['review'] != null
                  ? '복습'
                  : run['sourceSubmissionId'] != null
                  ? '평가 연결'
                  : '문제은행'}',
            ),
            const Text('문제·답안·해설 다시 보기 ›'),
          ]),
        ),
      if (_busy) const Center(child: CircularProgressIndicator()),
      if (!_busy && _error == null && _runs.isEmpty)
        const Text('아직 이곳에 표시할 풀이 기록이 없어요.'),
      if (_error != null) Text(_error!),
      if (!_busy && (_more || _error != null))
        TextButton(
          onPressed: _load,
          child: Text(_error == null ? '더 불러오기' : '다시 불러오기'),
        ),
    ]),
  );
}
