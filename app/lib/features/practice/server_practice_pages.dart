import 'package:flutter/material.dart';

import '../../api/api_failure.dart';
import '../../data/api_question_repository.dart';
import '../../data/study_repository.dart';
import '../../models/server_practice.dart';
import '../../models/subject_rating.dart';
import '../../theme/b3_components.dart';
import '../../theme/b3_layout.dart';
import '../../widgets/math_text.dart';
import 'server_practice_controller.dart';
import '../questions/question_asset_view.dart';

Future<void> openSubmissionPractice(
  BuildContext context,
  ApiQuestionRepository repository, {
  required String questionId,
  required String submissionId,
}) => Navigator.push<void>(
  context,
  MaterialPageRoute(
    builder: (_) => ServerPracticePage(
      repository: repository,
      questionId: questionId,
      sourceSubmissionId: submissionId,
    ),
  ),
);

class ServerQuestionBankPage extends StatefulWidget {
  const ServerQuestionBankPage({
    super.key,
    required this.repository,
    required this.study,
    this.sourceSubmissionId,
    this.sourceItemIndex,
    this.reviewId,
  });
  final ApiQuestionRepository repository;
  final StudyRepository study;
  final String? sourceSubmissionId, reviewId;
  final int? sourceItemIndex;
  @override
  State<ServerQuestionBankPage> createState() => _BankState();
}

class _BankState extends State<ServerQuestionBankPage> {
  final _questions = <ServerQuestion>[];
  final _runs = <ServerQuestionRun>[];
  String? _unitId, _error;
  bool _busy = false, _more = true, _history = false;
  int _request = 0;
  Map<String, dynamic>? _coverage;
  String? _linkedReviewId;
  bool get linked =>
      widget.sourceSubmissionId != null || widget.reviewId != null;
  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load({bool reset = false}) async {
    if (_busy && !reset) return;
    final request = ++_request;
    setState(() {
      if (reset) {
        _questions.clear();
        _runs.clear();
        _more = true;
      }
      _busy = true;
      _error = null;
    });
    try {
      if (_history) {
        final page = await widget.repository.runs(offset: _runs.length);
        if (!mounted || request != _request) return;
        setState(() {
          _runs.addAll(page.items);
          _more = page.hasMore;
        });
      } else if (linked) {
        final page = widget.sourceSubmissionId != null
            ? await widget.repository.forSubmission(
                widget.sourceSubmissionId!,
                itemIndex: widget.sourceItemIndex,
              )
            : await widget.repository.forReview(widget.reviewId!);
        if (!mounted || request != _request) return;
        setState(() {
          _questions.addAll(
            page.items.map((q) => ServerQuestion.fromJson(q.json)),
          );
          _more = false;
          _linkedReviewId = page.reviewId;
        });
      } else {
        if (_coverage == null) {
          try {
            final coverage = await widget.repository.coverage();
            if (!mounted || request != _request) return;
            _coverage = coverage;
          } catch (_) {
            /* Optional statistics never block question access. */
          }
        }
        final page = await widget.repository.questions(
          unitId: _unitId,
          offset: _questions.length,
        );
        if (!mounted || request != _request) return;
        setState(() {
          _questions.addAll(page.items);
          _more = page.hasMore;
        });
      }
    } catch (error) {
      if (mounted && request == _request) {
        setState(
          () => _error = error is ApiFailure
              ? error.message
              : '목록을 불러오지 못했어요. 다시 시도해주세요.',
        );
      }
    } finally {
      if (mounted && request == _request) setState(() => _busy = false);
    }
  }

  void _open(String questionId, {ServerQuestionRun? run}) =>
      Navigator.push<void>(
        context,
        MaterialPageRoute(
          builder: (_) => ServerPracticePage(
            repository: widget.repository,
            questionId: questionId,
            run: run,
            sourceSubmissionId: widget.sourceSubmissionId,
            reviewId: widget.sourceSubmissionId == null
                ? _linkedReviewId ?? widget.reviewId
                : null,
          ),
        ),
      );

  @override
  Widget build(BuildContext context) => B3Page(
    title: linked ? '복습 문제' : '문제은행',
    child: b3Stack([
      b3Heading(
        _history
            ? '이전 풀이를 이어가요'
            : linked
            ? '공부한 내용과 연결된 문제예요'
            : '한 문제씩, 실력을 쌓아봐요',
      ),
      if (_coverage != null)
        B3Card(
          color: const Color(0xFFEAF7D8),
          child: b3Stack([
            b3Section('제공 중인 문제'),
            if (_coverage!['total'] is num) Text('전체 ${_coverage!['total']}문항'),
            if (_coverage!['published'] is num)
              Text('사용 가능 ${_coverage!['published']}문항'),
            if (_coverage!['withCorrectRate'] is num)
              Text('정답률 확인 ${_coverage!['withCorrectRate']}문항'),
          ], spacing: 6),
        ),
      b3Caption('연습과 복습은 과목별 Rating에 반영하지 않아요.'),
      if (!linked)
        Wrap(
          spacing: 8,
          children: [
            ChoiceChip(
              label: const Text('문제'),
              selected: !_history,
              onSelected: _busy
                  ? null
                  : (_) {
                      _history = false;
                      _load(reset: true);
                    },
            ),
            ChoiceChip(
              label: const Text('이전 풀이'),
              selected: _history,
              onSelected: _busy
                  ? null
                  : (_) {
                      _history = true;
                      _load(reset: true);
                    },
            ),
          ],
        ),
      if (!_history && !linked)
        DropdownButtonFormField<String>(
          key: ValueKey(_unitId),
          initialValue: _unitId,
          isExpanded: true,
          decoration: const InputDecoration(labelText: '공부할 단원'),
          items: [
            const DropdownMenuItem(value: null, child: Text('전체 단원')),
            for (final subject in widget.study.subjects)
              for (final unit in subject.units)
                DropdownMenuItem(
                  value: unit.serverId ?? unit.id,
                  child: Text(
                    '${subject.name} · ${unit.name}',
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
          ],
          onChanged: _busy
              ? null
              : (id) {
                  _unitId = id;
                  _load(reset: true);
                },
        ),
      if (_error != null)
        B3Card(
          child: b3Stack([
            Text(_error!),
            B3Button(label: '다시 불러오기', onPressed: _busy ? null : _load),
          ]),
        ),
      if (!_busy &&
          _error == null &&
          (_history ? _runs.isEmpty : _questions.isEmpty))
        B3Card(
          child: Text(
            _history
                ? '저장된 풀이가 없어요.'
                : linked
                ? '지금 연결할 수 있는 복습 문제가 없어요. 보완 개념과 제공 문항이 준비되면 여기에 표시돼요.'
                : '이 단원에 제공 중인 문제가 없어요.',
          ),
        ),
      if (_history)
        for (final run in _runs)
          B3Card(
            onTap: () => _open(run.items.first.question.id, run: run),
            child: b3Stack([
              MathText(run.items.first.question.title, style: b3SectionStyle),
              MathText(
                run.items.first.question.prompt.isEmpty
                    ? '원본 이미지가 있는 문항'
                    : run.items.first.question.prompt,
              ),
              Text(
                run.completed
                    ? '결과 보기 · ${run.correctCount ?? '—'}/${run.items.length}'
                    : '풀이 이어하기 ›',
              ),
            ]),
          )
      else
        for (final question in _questions)
          B3Card(
            onTap: () => _open(question.id),
            child: b3Stack([
              MathText(question.title, style: b3SectionStyle),
              b3Caption(questionRatingLabel(question.questionRating)),
              if (question.prompt.isNotEmpty) MathText(question.prompt),
              if (question.promptImages.isNotEmpty)
                b3Caption('원본 이미지로 문제를 확인해요.'),
              if (question.correctRate != null)
                b3Caption(
                  '정답률 ${(question.correctRate! * 100).toStringAsFixed(1)}% · ${question.rateSource ?? '출처 미제공'}',
                ),
              Text(
                question.format == 'CHOICE' ? '객관식 · 풀기 ›' : '정수 단답형 · 풀기 ›',
              ),
            ]),
          ),
      if (_busy) const Center(child: CircularProgressIndicator()),
      if (_more && !_busy && _error == null)
        B3Button(label: '더 불러오기', secondary: true, onPressed: _load),
    ]),
  );
}

class ServerPracticePage extends StatefulWidget {
  ServerPracticePage({
    super.key,
    required this.repository,
    required String questionId,
    this.run,
    this.sourceSubmissionId,
    this.reviewId,
    this.onRatedCompleted,
  }) : questionIds = [questionId],
       rated = false;

  ServerPracticePage.rated({
    super.key,
    required this.repository,
    required List<String> questionIds,
    required this.onRatedCompleted,
  }) : questionIds = List.unmodifiable(questionIds),
       rated = true,
       run = null,
       sourceSubmissionId = null,
       reviewId = null;

  final ApiQuestionRepository repository;
  final List<String> questionIds;
  final bool rated;
  final VoidCallback? onRatedCompleted;
  final ServerQuestionRun? run;
  final String? sourceSubmissionId, reviewId;
  @override
  State<ServerPracticePage> createState() => _PracticeState();
}

class _PracticeState extends State<ServerPracticePage> {
  String _answerLabel(ServerRunItem item, String? value) =>
      item.question.choices
          .where((choice) => choice.id == value)
          .firstOrNull
          ?.text ??
      value ??
      '미제공';
  late final controller = ServerPracticeController(
    widget.repository,
    widget.questionIds,
    run: widget.run,
    rated: widget.rated,
    onRatedCompleted: widget.onRatedCompleted,
    sourceSubmissionId: widget.sourceSubmissionId,
    reviewId: widget.reviewId,
  );
  @override
  void initState() {
    super.initState();
    if (widget.run == null) {
      controller.start();
    } else {
      controller.reload();
    }
  }

  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: controller,
    builder: (context, _) => B3Page(
      title: controller.completed
          ? '문제 풀이 결과'
          : (controller.run?.rated ?? widget.rated)
          ? '독립 평가'
          : '문제 풀기',
      footer: [
        if (!controller.completed)
          B3Button(
            label: controller.busy
                ? '확인 중…'
                : controller.submitted
                ? '같은 답안으로 다시 확인'
                : '정답 확인하기',
            onPressed: controller.canSubmit ? controller.submit : null,
          ),
        if (controller.error != null || controller.completed)
          B3Button(
            label: controller.completed ? '목록으로 돌아가기' : '서버 처리 결과 확인',
            secondary: true,
            onPressed: controller.busy
                ? null
                : controller.completed
                ? () => Navigator.pop(context)
                : controller.reload,
          ),
      ],
      child: b3Stack([
        if (controller.busy) const LinearProgressIndicator(),
        if (controller.error != null) B3Card(child: Text(controller.error!)),
        if (controller.completed) ...[
          const Center(child: Gonggang(size: 110, pose: 'result')),
          b3Heading(
            '${controller.run!.correctCount ?? '—'} / ${controller.run!.items.length}문항',
          ),
          b3Caption('서버에서 채점한 결과예요.'),
        ],
        if (controller.run != null && !controller.run!.rated)
          b3Caption('연습 · Rating 미반영'),
        for (final item in controller.run?.items ?? <ServerRunItem>[]) ...[
          MathText(item.question.title, style: b3SectionStyle),
          b3Caption(questionRatingLabel(item.question.questionRating)),
          if (item.ratingResult case final result?) Text(result.label),
          if (item.question.promptImages.isEmpty)
            B3Card(child: MathText(item.question.prompt))
          else
            for (final path in item.question.promptImages)
              QuestionAssetView(load: widget.repository.image, path: path),
          if (item.question.correctRate != null)
            b3Caption(
              '정답률 ${(item.question.correctRate! * 100).toStringAsFixed(1)}% · ${item.question.rateSource ?? '출처 미제공'}',
            ),
          if (item.question.rateUrl != null)
            SelectableText('정답률 출처: ${item.question.rateUrl}'),
          if (!controller.completed && item.question.format == 'INTEGER')
            TextFormField(
              key: ValueKey(item.id),
              initialValue: controller.answers[item.id],
              decoration: const InputDecoration(labelText: '정수 답 입력'),
              enabled: !controller.busy && !controller.submitted,
              maxLength: 129,
              onChanged: (value) => controller.answer(item.id, value),
            ),
          if (item.question.format == 'CHOICE')
            for (final choice in item.question.choices)
              B3Card(
                onTap:
                    controller.busy ||
                        controller.submitted ||
                        controller.completed
                    ? null
                    : () => controller.answer(item.id, choice.id),
                child: Row(
                  children: [
                    Icon(
                      controller.answers[item.id] == choice.id
                          ? Icons.radio_button_checked
                          : Icons.radio_button_off,
                    ),
                    const SizedBox(width: 10),
                    Expanded(child: MathText(choice.text)),
                  ],
                ),
              ),
          if (controller.completed)
            B3Card(
              child: b3Stack([
                b3Section(
                  item.isCorrect == true
                      ? '정답이에요'
                      : item.isCorrect == false
                      ? '다시 확인해봐요'
                      : '결과 확인 필요',
                ),
                MathText('제출한 답: ${_answerLabel(item, item.answer)}'),
                MathText('정답: ${_answerLabel(item, item.correctAnswer)}'),
                if (item.explanationImages.isEmpty &&
                    (item.explanation?.isNotEmpty ?? false))
                  MathText(item.explanation!),
              ]),
            ),
          if (controller.completed)
            for (final path in item.explanationImages)
              QuestionAssetView(load: widget.repository.image, path: path),
        ],
        if (controller.submitted && !controller.completed)
          b3Caption('제출 결과 확인 중에는 답을 유지해요. 서버 처리 결과를 먼저 확인할 수 있어요.'),
      ]),
    ),
  );
}
