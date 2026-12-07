import 'dart:async';
import 'package:flutter/material.dart';
import 'recall_bank_api.dart';

/// Pass the existing authenticated API client and evaluated learning session.
/// newRequestId must return a fresh UUID v4; use the app's existing UUID helper.
class RecallBankPage extends StatefulWidget {
  const RecallBankPage({
    super.key,
    required this.api,
    required this.sessionId,
    required this.newRequestId,
    this.initialAttemptId,
    this.onAuthenticationExpired,
  });
  final RecallBankApi api;
  final String sessionId;
  final String Function() newRequestId;
  final String? initialAttemptId;
  final VoidCallback? onAuthenticationExpired;
  @override
  State<RecallBankPage> createState() => _RecallBankPageState();
}

class _RecallBankPageState extends State<RecallBankPage> {
  static const names = {
    'OX': 'O/X', 'CHOICE': '객관식', 'SHORT': '단답형', 'ESSAY': '서술형',
  };
  final selected = <String>{'OX', 'SHORT', 'ESSAY'};
  final controllers = <int, TextEditingController>{};
  Map<String, dynamic>? attempt;
  Map<int, String>? frozenAnswers;
  String? createRequestId;
  String? error;
  bool busy = false;
  bool polling = false;
  int? conceptCount;
  Timer? timer;

  @override
  void initState() {
    super.initState();
    if (widget.initialAttemptId != null) {
      _run(() async => _accept(await widget.api.attempt(widget.initialAttemptId!)));
    } else {
      _loadScope();
    }
  }

  void _failure(Object exception) {
    if (!mounted) return;
    final message = exception is RecallBankException
        ? exception.message
        : '연결을 확인하고 다시 시도해 주세요. 제출한 답안은 보존됩니다.';
    if (exception is RecallBankException && exception.status == 401) {
      widget.onAuthenticationExpired?.call();
    }
    setState(() => error = message);
  }

  Future<void> _run(Future<void> Function() action) async {
    if (busy) return;
    setState(() { busy = true; error = null; });
    try {
      await action();
    } catch (exception) {
      _failure(exception);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _loadScope() => _run(() async {
    await widget.api.config();
    final scope = await widget.api.concepts(widget.sessionId);
    if (!mounted) return;
    setState(() => conceptCount = (scope['conceptCodes'] as List).length);
  });

  void _accept(Map<String, dynamic> value) {
    if (!mounted) return;
    timer?.cancel();
    for (final question in value['questions'] as List) {
      final no = question['questionNo'] as int;
      controllers.putIfAbsent(no, TextEditingController.new);
      controllers[no]!.text = question['answer'] as String? ?? '';
    }
    setState(() { attempt = value; error = null; });
    if (value['status'] == 'GRADING') {
      timer = Timer.periodic(const Duration(seconds: 2), (_) => _refresh());
    }
  }

  Future<void> _refresh() async {
    if (polling || attempt == null) return;
    polling = true;
    try {
      final value = await widget.api.attempt(attempt!['recallAttemptId'] as String);
      if (!mounted) return;
      // Do not reset controllers while the student is editing a READY attempt.
      setState(() { attempt = value; error = null; });
      if (value['status'] != 'GRADING') timer?.cancel();
    } catch (exception) {
      timer?.cancel();
      _failure(exception);
    } finally {
      polling = false;
    }
  }

  Future<void> _start() => _run(() async {
    createRequestId ??= widget.newRequestId();
    final value = await widget.api.createAttempt(widget.sessionId, createRequestId!,
        countsByType: {for (final type in selected) type: 1});
    _accept(value);
  });

  Future<void> _submit() => _run(() async {
    // Freeze before the network call; retry always sends the identical answer.
    frozenAnswers ??= {
      for (final q in attempt!['questions'] as List)
        q['questionNo'] as int: controllers[q['questionNo']]!.text,
    };
    final value = await widget.api.submit(
        attempt!['recallAttemptId'] as String, frozenAnswers!);
    _accept(value);
  });

  Future<void> _history() => _run(() async {
    final data = await widget.api.history(sessionId: widget.sessionId);
    if (!mounted) return;
    final chosen = await showModalBottomSheet<Map<String, dynamic>>(
      context: context,
      isScrollControlled: true,
      builder: (context) => SafeArea(
        child: SizedBox(height: 420, child: ListView(
          children: [
            const ListTile(title: Text('이 학습의 회상 기록')),
            if ((data['items'] as List).isEmpty)
              const ListTile(title: Text('아직 회상 기록이 없습니다.')),
            for (final item in data['items'] as List)
              ListTile(
                title: Text('${(item['questions'] as List).length}문항 · ${_status(item['status'])}'),
                subtitle: Text((item['createdAt'] as String).split('T').first),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => Navigator.pop(context, Map<String, dynamic>.from(item as Map)),
              ),
          ],
        )),
      ),
    );
    if (!mounted || chosen == null) return;
    frozenAnswers = null;
    _accept(chosen);
  });

  Future<void> _source(String questionId) => _run(() async {
    final data = await widget.api.provenance(questionId);
    if (!mounted) return;
    final source = Map<String, dynamic>.from(data['provenance'] as Map);
    await showDialog<void>(context: context, builder: (context) => AlertDialog(
      title: const Text('문항 출처'),
      content: SingleChildScrollView(child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(data['creator'] as String),
          const SizedBox(height: 12),
          Text(data['curriculumAuthority'] as String),
          const SizedBox(height: 8),
          Text(source['creditLine'] as String),
          const SizedBox(height: 12),
          const Text('NCIC·EBSMath·KICE는 교육 참고처이며, 이 문항을 직접 가져온 출처가 아닙니다.'),
          const SizedBox(height: 12),
          const Text('교사 최종 검수 전 테스트 문항입니다.'),
        ],
      )),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('닫기'))],
    ));
  });

  String _status(dynamic status) => switch (status) {
    'READY' => '풀이 전', 'GRADING' => '채점 중',
    'COMPLETED' => '채점 완료', _ => '검토 대기',
  };

  String _verdict(dynamic verdict) => switch (verdict) {
    'CORRECT' => '정답', 'PARTIAL' => '부분 이해', 'INCORRECT' => '다시 생각해 봐요',
    'BLANK' => '미응답', _ => '검토 대기 · 점수 미확정',
  };

  Widget _feedback(Map<String, dynamic> result, List<dynamic> choices) {
    final f = Map<String, dynamic>.from(result['feedback'] as Map);
    final correct = Map<String, dynamic>.from(f['correctConcept'] as Map);
    var modelAnswer = correct['modelAnswer'] as String;
    // Objective answers are choice IDs; display the corresponding choice text.
    for (final choice in choices) {
      if (choice['id'] == modelAnswer) {
        modelAnswer = choice['text'] as String;
        break;
      }
    }
    Widget section(String title, List<Widget> children) => Padding(
      padding: const EdgeInsets.only(top: 16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(title, style: const TextStyle(fontWeight: FontWeight.w700)),
        const SizedBox(height: 6),
        ...children,
      ]),
    );
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(_verdict(result['verdict']), style: Theme.of(context).textTheme.titleMedium),
      if (result['score'] != null)
        Text('${result['score']} / ${result['maxScore']}점'),
      if (result['needsReview'] == true)
        const Text('점수가 아직 확정되지 않았습니다. 확인된 뒤 안내합니다.'),
      section('잘 이해한 부분', [
        if ((f['wellUnderstood'] as List).isEmpty) const Text('확인된 내용을 기다리고 있어요.'),
        for (final item in f['wellUnderstood'] as List)
          Text('“${item['studentQuote']}”\n${item['explanation']}'),
      ]),
      section('누락한 부분', [
        if ((f['missing'] as List).isEmpty) const Text('추가로 확인된 누락이 없어요.'),
        for (final item in f['missing'] as List) Text(item['description'] as String),
      ]),
      section('잘못 이해한 부분', [
        if ((f['misunderstood'] as List).isEmpty) const Text('확인된 오개념이 없어요.'),
        for (final item in f['misunderstood'] as List)
          Text('“${item['studentQuote']}”\n${item['reason']}'),
      ]),
      section('올바른 개념 설명', [
        SelectableText(modelAnswer),
        const SizedBox(height: 6),
        Text(correct['explanation'] as String),
      ]),
      section('다음 학습 질문', [Text(f['nextLearningQuestion'] as String)]),
    ]);
  }

  Widget _question(Map<String, dynamic> q) {
    final no = q['questionNo'] as int;
    final editable = attempt!['status'] == 'READY' && frozenAnswers == null && !busy;
    final type = q['questionType'] as String;
    final result = q['result'];
    return Card(child: Padding(
      padding: const EdgeInsets.all(20),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('문항 $no · ${names[type]}', style: const TextStyle(fontWeight: FontWeight.w700)),
        const SizedBox(height: 12),
        Text(q['prompt'] as String, style: Theme.of(context).textTheme.titleMedium),
        if ((q['priorSessionCount'] as int) > 0)
          const Padding(padding: EdgeInsets.only(top: 8), child: Text('이 학습에서 다시 풀어보는 문항이에요.')),
        const SizedBox(height: 16),
        if (type == 'OX' || type == 'CHOICE')
          Wrap(spacing: 8, runSpacing: 8, children: [
            for (final choice in q['choices'] as List)
              ChoiceChip(
                label: Text(choice['text'] as String),
                selected: controllers[no]!.text == choice['id'],
                onSelected: editable ? (_) => setState(() => controllers[no]!.text = choice['id'] as String) : null,
              ),
          ])
        else
          TextField(
            controller: controllers[no],
            enabled: editable,
            minLines: type == 'ESSAY' ? 5 : 2,
            maxLines: type == 'ESSAY' ? 12 : 4,
            maxLength: 4000,
            decoration: InputDecoration(
              border: const OutlineInputBorder(),
              hintText: type == 'ESSAY' ? '개념의 뜻, 성립 조건과 이유를 자기 말로 설명해 보세요.' : '숫자 또는 수식을 입력하세요.',
            ),
          ),
        if (result != null) ...[
          const Divider(height: 32),
          _feedback(Map<String, dynamic>.from(result as Map), q['choices'] as List),
        ],
        Align(alignment: Alignment.centerRight, child: TextButton(
          onPressed: busy ? null : () => _source(q['questionId'] as String),
          child: const Text('출처 보기'),
        )),
      ]),
    ));
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('기억을 꺼내는 연습'), actions: [
      IconButton(onPressed: busy ? null : _history,
          tooltip: '이 학습의 회상 기록', icon: const Icon(Icons.history)),
    ]),
    body: Center(child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 720),
      child: ListView(padding: const EdgeInsets.all(20), children: [
        const Text('자료를 보지 않고, 배운 개념을 떠올려 보세요.'),
        const SizedBox(height: 8),
        const Text('교사 최종 검수 전 테스트 문항입니다.', style: TextStyle(color: Colors.brown)),
        if (error != null) ...[
          const SizedBox(height: 16),
          Text(error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        ],
        const SizedBox(height: 20),
        if (attempt == null) ...[
          Text(conceptCount == null ? '학습한 개념을 확인하고 있어요.' : '$conceptCount개 학습 개념에서 출제해요.'),
          const SizedBox(height: 16),
          Wrap(spacing: 8, children: [
            for (final entry in names.entries)
              FilterChip(label: Text(entry.value), selected: selected.contains(entry.key),
                onSelected: busy ? null : (value) => setState(() {
                  value ? selected.add(entry.key) : selected.remove(entry.key);
                  createRequestId = null;
                })),
          ]),
          const SizedBox(height: 20),
          FilledButton(
            onPressed: busy || selected.isEmpty || conceptCount == null || conceptCount == 0 ? null : _start,
            child: Text(busy ? '문항을 준비하고 있어요' : '${selected.length}문항 시작하기'),
          ),
          if (conceptCount == 0) const Text('산출물 평가에서 학습 개념이 확인되면 시작할 수 있어요.'),
          if (error != null) TextButton(onPressed: busy ? null : _loadScope, child: const Text('학습 개념 다시 확인')),
        ] else ...[
          Text(_status(attempt!['status']), style: Theme.of(context).textTheme.titleLarge),
          const SizedBox(height: 16),
          for (final q in attempt!['questions'] as List) _question(Map<String, dynamic>.from(q as Map)),
          if (attempt!['status'] == 'READY') ...[
            const Text('모르겠다면 빈 답안으로 제출할 수 있어요. 제출 후에는 답안을 수정할 수 없어요.'),
            const SizedBox(height: 12),
            FilledButton(onPressed: busy ? null : _submit,
              child: Text(busy ? '답안을 제출하고 있어요' : frozenAnswers != null ? '같은 답안으로 다시 제출' : '답안 제출')),
          ],
          if (attempt!['status'] == 'GRADING') const Padding(
            padding: EdgeInsets.all(16),
            child: Text('답안을 저장했어요. 서술형 답안을 확인하고 있습니다. 이 화면을 닫아도 기록은 남아요.'),
          ),
          if (attempt!['status'] != 'READY')
            TextButton(onPressed: _refresh, child: const Text('채점 상태 새로고침')),
          if (attempt!['status'] == 'COMPLETED' || attempt!['status'] == 'NEEDS_REVIEW')
            OutlinedButton(onPressed: busy ? null : () {
              timer?.cancel();
              setState(() { attempt = null; frozenAnswers = null; createRequestId = null; });
              _loadScope();
            }, child: const Text('다른 문제 풀기')),
        ],
      ]),
    )),
  );

  @override
  void dispose() {
    timer?.cancel();
    for (final controller in controllers.values) { controller.dispose(); }
    // The caller owns the authenticated API client and its refresh lifecycle.
    super.dispose();
  }
}
