import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../../widgets/math_text.dart';

import '../../core/request_id.dart';
import '../../api/api_failure.dart';
import '../../data/question_repository.dart';
import '../../data/api_question_repository.dart';
import '../../models/subject_rating.dart';

class QuestionBankPage extends StatefulWidget {
  const QuestionBankPage({
    super.key,
    required this.repository,
    this.submissionId,
    this.reviewId,
    this.conceptCode,
  });
  final QuestionRepository repository;
  final String? submissionId;
  final String? reviewId;
  final String? conceptCode;
  @override
  State<QuestionBankPage> createState() => _QuestionBankPageState();
}

class _QuestionBankPageState extends State<QuestionBankPage> {
  final _questions = <BankQuestion>[];
  bool _loading = false, _more = false;
  String? _error;
  String? _reviewId;
  Map<String, dynamic>? _coverage;
  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load({bool reset = false}) async {
    if (_loading) return;
    setState(() {
      _loading = true;
      _error = null;
      if (reset) _questions.clear();
    });
    try {
      final page = widget.submissionId != null
          ? await widget.repository.forSubmission(widget.submissionId!)
          : widget.reviewId != null
          ? await widget.repository.forReview(widget.reviewId!)
          : widget.conceptCode != null &&
                widget.repository is ApiQuestionRepository
          ? QuestionPage.fromJson(
              await (widget.repository as ApiQuestionRepository).client.request(
                'GET',
                '/questions/recommendations',
                query: {'conceptCode': widget.conceptCode!},
              ),
            )
          : await widget.repository.list(offset: _questions.length);
      if (!mounted) return;
      setState(() {
        _questions.addAll(page.items);
        _more = page.hasMore;
        _reviewId = page.reviewId;
        if (page.coverage != null) _coverage = page.coverage;
      });
    } catch (_) {
      if (mounted) {
        setState(() => _error = '문제를 불러오지 못했어요. 서버 연결과 로그인 상태를 확인해주세요.');
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(
        widget.submissionId != null || widget.reviewId != null
            ? '복습 문제'
            : '문제은행',
      ),
    ),
    body: RefreshIndicator(
      onRefresh: () => _load(reset: true),
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.all(16),
        children: [
          if (_coverage != null)
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text("전체 ${_coverage!['total']}문항"),
                    Text(
                      "정답률 ${_coverage!['withCorrectRate']}문항 · ${_coverage!['withCorrectRatePercent']}%",
                    ),
                    if (_coverage!['classified'] is num)
                      Text(
                        "분류 승인 ${_coverage!['classified']}문항 · ${_coverage!['classifiedPercent'] ?? ((_coverage!['classified'] as num) * 100 / ((_coverage!['total'] as num) == 0 ? 1 : _coverage!['total'] as num)).toStringAsFixed(2)}%",
                      ),
                    Text(
                      "사용 가능 ${_coverage!['published']}문항 · ${_coverage!['publishedPercent']}%",
                    ),
                  ],
                ),
              ),
            ),
          if (_questions.isEmpty && !_loading && _error == null)
            const Padding(
              padding: EdgeInsets.all(24),
              child: Text('현재 연결된 문제가 없어요. 분류와 승인 상태를 확인한 문항부터 제공됩니다.'),
            ),
          for (final q in _questions)
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    MathText(
                      q.title,
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    Text(questionRatingLabel(q.questionRating)),
                    if (q.correctRate != null)
                      Text(
                        '정답률 ${(q.correctRate! * 100).toStringAsFixed(1)}% · ${q.rateSource ?? ''}',
                      ),
                    FilledButton(
                      onPressed: () => Navigator.push(
                        context,
                        MaterialPageRoute<void>(
                          builder: (_) => QuestionSolvePage(
                            repository: widget.repository,
                            question: q,
                            reviewId: _reviewId ?? widget.reviewId,
                            sourceSubmissionId: widget.submissionId,
                          ),
                        ),
                      ),
                      child: const Text('풀기'),
                    ),
                  ],
                ),
              ),
            ),
          if (_error != null) ...[
            Text(_error!),
            TextButton(onPressed: _load, child: const Text('다시 불러오기')),
          ],
          if (_loading) const Center(child: CircularProgressIndicator()),
          if (_more && !_loading)
            OutlinedButton(onPressed: _load, child: const Text('더 보기')),
        ],
      ),
    ),
  );
}

class QuestionSolvePage extends StatefulWidget {
  const QuestionSolvePage({
    super.key,
    required this.repository,
    required this.question,
    this.reviewId,
    this.sourceSubmissionId,
  });
  final QuestionRepository repository;
  final BankQuestion question;
  final String? reviewId;
  final String? sourceSubmissionId;
  @override
  State<QuestionSolvePage> createState() => _QuestionSolvePageState();
}

class _QuestionSolvePageState extends State<QuestionSolvePage> {
  final _requestId = newRequestId();
  final _answer = TextEditingController();
  Map<String, dynamic>? _run;
  String? _choice, _error, _pendingAnswer;
  bool _busy = false;
  @override
  void initState() {
    super.initState();
    _start();
  }

  @override
  void dispose() {
    _answer.dispose();
    super.dispose();
  }

  Future<void> _start() async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final run = await widget.repository.start(
        widget.question.id,
        _requestId,
        reviewId: widget.reviewId,
        sourceSubmissionId: widget.sourceSubmissionId,
      );
      if (mounted) setState(() => _run = run);
    } catch (_) {
      if (mounted) setState(() => _error = '풀이 회차를 시작하지 못했어요. 다시 확인해주세요.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _submit() async {
    if (_busy || _run == null) return;
    final item = (_run!['items'] as List).single as Map;
    final value =
        _pendingAnswer ??
        (item['format'] == 'CHOICE' ? _choice ?? '' : _answer.text.trim());
    if (value.isEmpty) {
      setState(() => _error = '답안을 입력해주세요.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _pendingAnswer = value;
    });
    try {
      final run = await widget.repository.answer(
        _run!['runId'] as String,
        item['itemId'] as String,
        value,
      );
      if (mounted) setState(() => _run = run);
    } on ApiFailure catch (error) {
      if (mounted) {
        setState(() {
          if (error.kind == ApiFailureKind.rejected &&
              (error.statusCode == null || error.statusCode == 422)) {
            _pendingAnswer = null;
          }
          _error = error.kind == ApiFailureKind.rejected
              ? error.message
              : '제출 결과를 확인하지 못했어요. 같은 답안으로 다시 확인할 수 있어요.';
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() => _error = '제출 결과를 확인하지 못했어요. 같은 답안으로 다시 확인할 수 있어요.');
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final complete = _run?['status'] == 'COMPLETED';
    final item = _run == null ? null : (_run!['items'] as List).single as Map;
    // The run pins the version; its prompt remains authoritative after a bank update.
    final q = item == null
        ? widget.question
        : BankQuestion(Map<String, dynamic>.from(item));
    return Scaffold(
      appBar: AppBar(title: const Text('문제 풀이')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          MathText(q.title, style: Theme.of(context).textTheme.titleMedium),
          Text(questionRatingLabel(q.questionRating)),
          if (_run != null) const Text('연습 · Rating 미반영'),
          if (q.promptImages.isEmpty) MathText(q.prompt),
          for (final path in q.promptImages)
            QuestionAssetImage(repository: widget.repository, path: path),
          if (_run != null && !complete) ...[
            if (q.format == 'CHOICE')
              Wrap(
                spacing: 8,
                children: [
                  for (final c in q.choices)
                    ChoiceChip(
                      label: MathText(
                        q.promptImages.isEmpty &&
                                c['text'] is String &&
                                (c['text'] as String).isNotEmpty
                            ? '${c['id']}번 · ${c['text']}'
                            : '${c['id']}번',
                      ),
                      selected: _choice == '${c['id']}',
                      onSelected: _busy || _pendingAnswer != null
                          ? null
                          : (_) => setState(() => _choice = '${c['id']}'),
                    ),
                ],
              )
            else
              TextField(
                controller: _answer,
                enabled: !_busy && _pendingAnswer == null,
                decoration: const InputDecoration(labelText: '정수 답안'),
                keyboardType: const TextInputType.numberWithOptions(
                  signed: true,
                ),
              ),
            FilledButton(
              onPressed: _busy ? null : _submit,
              child: const Text('답안 제출'),
            ),
          ],
          if (complete && item != null) ...[
            Text(
              item['isCorrect'] == true ? '정답입니다' : '오답입니다',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            MathText('정답: ${item['correctAnswer']}'),
            if ((item['explanationImages'] as List? ?? []).isEmpty &&
                item['explanation'] != null)
              MathText(item['explanation'] as String),
            for (final image in item['explanationImages'] as List? ?? [])
              QuestionAssetImage(
                repository: widget.repository,
                path: (image as Map)['url'] as String,
              ),
          ],
          if (q.correctRate != null)
            Text(
              '정답률 ${(q.correctRate! * 100).toStringAsFixed(1)}% · ${q.rateSource ?? ''}',
            ),
          if (q.rateUrl != null) SelectableText('정답률 출처: ${q.rateUrl}'),
          if (_error != null) ...[
            Text(_error!),
            if (_run == null)
              TextButton(
                onPressed: _busy ? null : _start,
                child: const Text('다시 확인'),
              ),
          ],
          if (_busy) const Center(child: CircularProgressIndicator()),
        ],
      ),
    );
  }
}

class QuestionAssetImage extends StatefulWidget {
  const QuestionAssetImage({
    super.key,
    required this.repository,
    required this.path,
  });
  final QuestionRepository repository;
  final String path;
  @override
  State<QuestionAssetImage> createState() => QuestionAssetImageState();
}

class QuestionAssetImageState extends State<QuestionAssetImage> {
  late Future<Uint8List> _bytes;
  @override
  void initState() {
    super.initState();
    _bytes = widget.repository.image(widget.path);
  }

  @override
  void didUpdateWidget(covariant QuestionAssetImage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.path != widget.path) {
      _bytes = widget.repository.image(widget.path);
    }
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<Uint8List>(
    future: _bytes,
    builder: (context, snap) {
      if (snap.hasError) {
        return TextButton(
          onPressed: () =>
              setState(() => _bytes = widget.repository.image(widget.path)),
          child: const Text('이미지 다시 불러오기'),
        );
      }
      if (!snap.hasData) {
        return const Center(child: CircularProgressIndicator());
      }
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 12),
        child: Image.memory(
          snap.data!,
          fit: BoxFit.contain,
          errorBuilder: (_, _, _) => const Text('이미지를 표시하지 못했어요.'),
        ),
      );
    },
  );
}
