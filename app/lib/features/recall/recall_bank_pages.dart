import 'package:flutter/material.dart';

import '../../data/api_study_repository.dart';
import '../../data/recall_bank_repository.dart';
import '../../models/recall_bank.dart';
import '../../navigation/app_navigation.dart';
import '../../navigation/app_overlays.dart';
import '../../theme/app_theme.dart';
import '../../theme/b3_components.dart';
import '../../theme/b3_layout.dart';
import '../../widgets/math_text.dart';
import 'recall_bank_controller.dart';
import 'recall_pages.dart' show LegacyRecallHubPage;

const _teacherNotice = '교사 최종 검수 전 테스트 문항입니다.';

Widget _hero(String title, String caption, {bool result = false}) => Row(
  children: [
    Gonggang(size: 64, pose: result ? 'result' : 'review'),
    const SizedBox(width: 12),
    Expanded(
      child: b3Stack([b3Section(title), b3Caption(caption)], spacing: 4),
    ),
  ],
);

Widget _notice([String text = _teacherNotice]) => B3Card(
  color: AppColors.warm,
  radius: 16,
  padding: const EdgeInsets.all(12),
  child: Text(text, style: const TextStyle(fontSize: 12, height: 1.5)),
);

Widget _content(String title, String body, {Color color = Colors.white}) =>
    B3Card(
      radius: 16,
      color: color,
      child: b3Stack([
        b3Section(title),
        MathText(
          body,
          style: const TextStyle(
            fontSize: 14,
            color: AppColors.muted,
            height: 1.5,
          ),
        ),
      ], spacing: 8),
    );

Widget _selection(String title, bool selected, VoidCallback? onTap) =>
    Semantics(
      selected: selected,
      button: true,
      child: B3Card(
        radius: 16,
        selected: selected,
        color: selected ? AppColors.selected : Colors.white,
        padding: const EdgeInsets.all(12),
        onTap: onTap,
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              selected ? '✓' : '○',
              style: const TextStyle(color: AppColors.accent),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: MathText(
                title,
                style: const TextStyle(
                  fontSize: 14,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
          ],
        ),
      ),
    );

class RecallBankStartPage extends StatefulWidget {
  const RecallBankStartPage({
    super.key,
    required this.study,
    this.sessionId,
    this.gateway,
  });
  final ApiStudyRepository study;
  final String? sessionId;
  final RecallBankRepository? gateway;
  @override
  State<RecallBankStartPage> createState() => _RecallBankStartState();
}

class _RecallBankStartState extends State<RecallBankStartPage> {
  late final gateway =
      widget.gateway ?? ApiRecallBankRepository(widget.study.api.client);
  late final sessions = {
    for (final s in widget.study.sessions)
      widget.study.serverSessionId(s.id):
          '${s.subject.name} · ${s.units.map((u) => u.name).join(', ')}',
  };
  late final c = RecallBankSetupController(
    gateway,
    widget.sessionId == null
        ? sessions.keys.firstOrNull
        : widget.study.serverSessionId(widget.sessionId!),
  )..load();
  bool opening = false;
  bool leaving = false, confirming = false;
  ValueChanged<bool>? _guard;
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _guard = AppNavigation.maybeOf(context)?.onRecallEditing;
  }

  @override
  void dispose() {
    final guard = _guard;
    WidgetsBinding.instance.addPostFrameCallback((_) => guard?.call(false));
    c.dispose();
    super.dispose();
  }

  Future<void> _leave() async {
    if (c.busy || confirming) return;
    if (c.uncertain) {
      confirming = true;
      final accepted = await showDialog<bool>(
        context: context,
        builder: (ctx) => AppAlertDialog(
          title: const Text('회상 준비 결과를 확인하지 못했어요'),
          content: const Text(
            '준비한 회상이 이미 저장됐을 수 있어요. 같은 요청으로 확인하는 것을 권해요. 나가면 지난 회상에서 작성 중인 기록을 확인해주세요.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx, false),
              child: const Text('계속 확인'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('나가기'),
            ),
          ],
        ),
      );
      confirming = false;
      if (!mounted || accepted != true) return;
    }
    if (!mounted) return;
    setState(() => leaving = true);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) Navigator.pop(context);
    });
  }

  Future<void> _history() async {
    if (c.sessionId == null || opening) return;
    await Navigator.push<void>(
      context,
      MaterialPageRoute(
        builder: (_) => RecallBankHistoryPage(
          gateway: gateway,
          sessionId: c.sessionId!,
          sessions: sessions,
          onLegacy: () => Navigator.push<void>(
            context,
            MaterialPageRoute(
              builder: (_) => LegacyRecallHubPage(
                repository: widget.study,
                allowCreate: false,
              ),
            ),
          ),
        ),
      ),
    );
  }

  Future<void> _start() async {
    if (opening) return;
    opening = true;
    _guard?.call(true);
    final attempt = await c.create();
    if (!mounted) return;
    if (attempt == null) {
      opening = false;
      _guard?.call(c.uncertain);
      return;
    }
    final exit = await Navigator.push<RecallBankExit>(
      context,
      MaterialPageRoute(
        builder: (_) =>
            RecallBankAttemptPage(gateway: gateway, initial: attempt),
      ),
    );
    opening = false;
    if (!mounted) return;
    _guard?.call(false);
    if (exit == RecallBankExit.hub) {
      Navigator.pop(context);
      return;
    }
    if (exit == RecallBankExit.history) await _history();
    if (mounted) c.load();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: c,
    builder: (context, _) {
      final noContext =
          !c.busy &&
          (c.concepts?.isEmpty == true ||
              c.errorCode == 'LEARNING_CONTEXT_NOT_READY');
      return PopScope(
        canPop: leaving || (!c.busy && !c.uncertain),
        onPopInvokedWithResult: (didPop, _) {
          if (!didPop) _leave();
        },
        child: B3Page(
          title: '기억 꺼내기',
          onBack: _leave,
          footer: [
            B3Button(
              label: c.busy
                  ? '확인 중…'
                  : c.uncertain
                  ? '같은 요청으로 다시 확인'
                  : '기억 꺼내기 시작',
              onPressed: c.canStart ? _start : null,
            ),
            B3Button(
              label: '지난 회상 보기',
              secondary: true,
              onPressed: c.busy || c.uncertain || c.sessionId == null
                  ? null
                  : _history,
            ),
          ],
          child: b3Stack([
            _hero(
              noContext ? '회상할 개념을\n준비하고 있어요' : '오늘 배운 내용을\n얼마나 기억할까요?',
              noContext ? '확인된 학습 내용이 필요해요.' : '자료를 보지 않고 떠올려봐요.',
            ),
            if (sessions.isEmpty)
              _content(
                '아직 회상에 사용할 학습이 없어요',
                '공부한 자료를 제출하고 평가를 마친 뒤 다시 와주세요.',
                color: AppColors.warm,
              )
            else
              B3Card(
                radius: 16,
                child: b3Stack([
                  b3Section('떠올려볼 학습'),
                  DropdownButtonFormField<String>(
                    key: ValueKey(c.sessionId),
                    initialValue: sessions.containsKey(c.sessionId)
                        ? c.sessionId
                        : null,
                    isExpanded: true,
                    items: [
                      for (final s in sessions.entries)
                        DropdownMenuItem(
                          value: s.key,
                          child: Text(
                            s.value,
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(fontSize: 14),
                          ),
                        ),
                    ],
                    onChanged: c.canChange
                        ? (id) {
                            if (id != null) c.load(id);
                          }
                        : null,
                    decoration: const InputDecoration(
                      border: InputBorder.none,
                      contentPadding: EdgeInsets.zero,
                    ),
                  ),
                  b3Caption(
                    c.busy
                        ? '학습 개념을 확인하고 있어요.'
                        : '확인된 학습 개념 ${c.concepts?.length ?? 0}개',
                  ),
                ], spacing: 8),
              ),
            if (c.busy) const LinearProgressIndicator(),
            if (noContext) ...[
              _content(
                '아직 회상에 사용할 개념이 없어요',
                '평가를 마친 풀이가 있는 학습을 선택해주세요. 분석 중이라면 잠시 뒤 다시 확인할 수 있어요.',
                color: AppColors.warm,
              ),
              _content('어떤 학습을 선택하나요?', '내가 제출한 풀이에서 학습 개념이 확인된 기록으로 시작해요.'),
            ],
            b3Section('어떤 방법으로 확인할까요?'),
            for (var row = 0; row < 2; row++)
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  for (var col = 0; col < 2; col++) ...[
                    if (col > 0) const SizedBox(width: 12),
                    Expanded(
                      child: Builder(
                        builder: (_) {
                          final type = RecallBankType.values[row * 2 + col];
                          return _selection(
                            type.label,
                            c.selected.contains(type),
                            c.canChange &&
                                    (c.config?.types.contains(type) ?? false)
                                ? () => c.toggle(type)
                                : null,
                          );
                        },
                      ),
                    ),
                  ],
                ],
              ),
            b3Caption('선택한 유형에서 1문항씩 · 총 ${c.selected.length}문항'),
            _notice(),
            if (c.errorCode == 'RECALL_SOURCE_UNAVAILABLE') ...[
              _content(
                '이 학습에서 제공할 문항이 부족해요',
                '다른 유형을 선택해서 다시 시작해주세요. 제공되는 유형은 학습 범위에 따라 달라요.',
                color: AppColors.warm,
              ),
              b3Caption('아직 답안을 작성하지 않았으니 유형을 바꿔도 괜찮아요.'),
            ] else if (c.error != null)
              _notice(c.error!),
            if (c.uncertain)
              b3Caption('전송 결과를 먼저 확인해요. 같은 학습과 유형으로 요청을 유지하고 있어요.'),
            if (!c.busy &&
                !c.uncertain &&
                c.errorCode != 'RECALL_SOURCE_UNAVAILABLE')
              TextButton(
                onPressed: () => c.load(),
                child: const Text('학습 개념 다시 확인'),
              ),
          ], spacing: 12),
        ),
      );
    },
  );
}

enum RecallBankExit { history, hub }

class RecallBankAttemptPage extends StatefulWidget {
  const RecallBankAttemptPage({
    super.key,
    required this.gateway,
    required this.initial,
  });
  final RecallBankRepository gateway;
  final RecallBankAttempt initial;
  @override
  State<RecallBankAttemptPage> createState() => _RecallBankAttemptState();
}

class _RecallBankAttemptState extends State<RecallBankAttemptPage>
    with WidgetsBindingObserver {
  late final c = RecallBankAttemptController(widget.gateway, widget.initial);
  bool leaving = false, confirming = false;
  ValueChanged<bool>? _guard;
  bool _foreground = true;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    c.addListener(_guardDraft);
  }

  void _guardDraft() {
    final guard = _guard, locked = c.protectsDraft;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) guard?.call(locked);
    });
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _guard = AppNavigation.maybeOf(context)?.onRecallEditing;
    c.setActive(
      _foreground &&
          TickerMode.valuesOf(context).enabled &&
          (ModalRoute.of(context)?.isCurrent ?? true),
    );
    _guardDraft();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _foreground = state == AppLifecycleState.resumed;
    if (mounted) {
      c.setActive(
        _foreground &&
            TickerMode.valuesOf(context).enabled &&
            (ModalRoute.of(context)?.isCurrent ?? true),
      );
    }
  }

  @override
  void dispose() {
    final guard = _guard;
    WidgetsBinding.instance.addPostFrameCallback((_) => guard?.call(false));
    WidgetsBinding.instance.removeObserver(this);
    c.removeListener(_guardDraft);
    c.dispose();
    super.dispose();
  }

  Future<void> _leave([RecallBankExit? exit]) async {
    if ((c.busy && !c.attempt.saved) || confirming) return;
    if (c.protectsDraft) {
      confirming = true;
      final accepted = await showDialog<bool>(
        context: context,
        builder: (ctx) => AppAlertDialog(
          title: const Text('아직 제출하지 않은 답안이 있어요'),
          content: Text(
            c.pending
                ? '저장 여부를 아직 확인하지 못했어요. 먼저 결과를 확인하는 것을 권해요. 나가면 이 화면의 입력은 사라질 수 있어요.'
                : '화면을 나가면 작성한 답안이 사라질 수 있어요. 계속 작성할까요?',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx, false),
              child: const Text('계속 작성'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('나가기'),
            ),
          ],
        ),
      );
      confirming = false;
      if (!mounted || accepted != true) return;
    }
    if (!mounted) return;
    setState(() => leaving = true);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) Navigator.pop(context, exit);
    });
  }

  Future<void> _submit() async {
    if (confirming || c.busy) return;
    if (c.pending) {
      await c.submit();
      return;
    }
    confirming = true;
    final accepted = await showDialog<bool>(
      context: context,
      builder: (ctx) => AppAlertDialog(
        title: const Text('이 답안으로 제출할까요?'),
        content: Text(
          '제출 후에는 답안을 수정할 수 없어요.${c.blankCount > 0 ? '\n빈 답안 ${c.blankCount}개도 함께 제출돼요.' : ''}',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('계속 작성'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('제출하기'),
          ),
        ],
      ),
    );
    confirming = false;
    if (mounted && accepted == true) {
      FocusScope.of(context).unfocus();
      await c.submit();
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: c,
    builder: (context, _) {
      final a = c.attempt, q = c.question, saved = a.saved;
      return PopScope(
        canPop: leaving || !c.protectsDraft,
        onPopInvokedWithResult: (didPop, _) {
          if (!didPop) _leave();
        },
        child: B3Page(
          title: '기억 꺼내기',
          onBack: _leave,
          footer: [
            if (!saved) ...[
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (c.index > 0) ...[
                    Expanded(
                      child: B3Button(
                        label: '이전',
                        secondary: true,
                        onPressed: c.busy ? null : () => c.move(-1),
                      ),
                    ),
                    const SizedBox(width: 12),
                  ],
                  Expanded(
                    flex: 2,
                    child: B3Button(
                      label: c.busy
                          ? '확인 중…'
                          : c.pending
                          ? '저장 확인 후 같은 답안 제출'
                          : c.index == a.questions.length - 1
                          ? '답안 제출'
                          : '다음 문항',
                      onPressed: c.busy
                          ? null
                          : c.pending || c.index == a.questions.length - 1
                          ? _submit
                          : () => c.move(1),
                    ),
                  ),
                ],
              ),
              b3Caption(
                c.pending
                    ? '답안은 수정하지 않고 원래 전송 내용으로 확인해요.'
                    : '이동해도 작성한 답은 유지돼요. 제출 후에는 수정할 수 없어요.',
              ),
              if (c.pending)
                TextButton(
                  onPressed: c.busy ? null : () => c.refresh(),
                  child: const Text('저장 결과만 다시 확인'),
                ),
            ] else if (a.status == 'GRADING') ...[
              B3Button(
                label: '복습으로 돌아가기',
                onPressed: () => _leave(RecallBankExit.hub),
              ),
              b3Caption('작성한 답안은 서버에 저장됐어요.'),
              TextButton(
                onPressed: c.busy ? null : () => c.refresh(),
                child: const Text('채점 상태 새로고침'),
              ),
            ] else ...[
              B3Button(
                label: a.status == 'NEEDS_REVIEW' ? '지난 회상에서 확인' : '지난 회상 보기',
                onPressed: () => _leave(RecallBankExit.history),
              ),
              b3Caption('다른 문항의 답안과 피드백도 확인할 수 있어요.'),
              if (a.status == 'NEEDS_REVIEW')
                TextButton(
                  onPressed: c.busy ? null : () => c.refresh(),
                  child: const Text('확인 상태 새로고침'),
                ),
            ],
          ],
          child: b3Stack([
            if (c.error != null) _notice(c.error!),
            if (!saved) ...[
              Row(
                children: [
                  Expanded(
                    child: b3Caption('${q.type.label} · ${q.conceptCode}'),
                  ),
                  b3Caption('${c.index + 1} / ${a.questions.length}'),
                ],
              ),
              ClipRRect(
                borderRadius: BorderRadius.circular(4),
                child: LinearProgressIndicator(
                  value: (c.index + 1) / a.questions.length,
                  minHeight: 8,
                  color: AppColors.action,
                  backgroundColor: AppColors.border,
                ),
              ),
              if (!q.teacherReviewed) _notice(),
              MathText(
                q.prompt,
                style: const TextStyle(
                  fontSize: 18,
                  fontWeight: FontWeight.w700,
                  height: 1.5,
                ),
              ),
              if (q.hasChoices) ...[
                if (q.type == RecallBankType.ox)
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      for (final choice in q.choices) ...[
                        if (choice != q.choices.first)
                          const SizedBox(width: 12),
                        Expanded(
                          child: _selection(
                            choice.text,
                            c.answers[q.number] == choice.id,
                            c.editing
                                ? () => c.answer(
                                    q.number,
                                    c.answers[q.number] == choice.id
                                        ? ''
                                        : choice.id,
                                  )
                                : null,
                          ),
                        ),
                      ],
                    ],
                  )
                else
                  for (final choice in q.choices)
                    _selection(
                      choice.text,
                      c.answers[q.number] == choice.id,
                      c.editing
                          ? () => c.answer(
                              q.number,
                              c.answers[q.number] == choice.id ? '' : choice.id,
                            )
                          : null,
                    ),
                MathText(
                  c.answers[q.number]?.isEmpty ?? true
                      ? '모르겠다면 빈 답안으로 제출할 수 있어요.'
                      : '선택한 답: ${q.displayAnswer(c.answers[q.number])}',
                  style: b3CaptionStyle,
                ),
              ] else ...[
                b3Section('내 답안'),
                B3Card(
                  radius: 16,
                  child: TextFormField(
                    key: ValueKey('recall-answer-${q.number}'),
                    initialValue: c.answers[q.number],
                    enabled: c.editing,
                    minLines: q.type == RecallBankType.essay ? 7 : 4,
                    maxLines: null,
                    maxLength: 4000,
                    onChanged: (value) => c.answer(q.number, value),
                    decoration: InputDecoration(
                      border: InputBorder.none,
                      hintText: q.type == RecallBankType.essay
                          ? '기억나는 내용을 내 말로 적어주세요.'
                          : '숫자 또는 수식을 입력하세요.',
                    ),
                  ),
                ),
                b3Caption(
                  q.type == RecallBankType.short
                      ? '분수는 1/2, 거듭제곱은 x^2처럼 적을 수 있어요.'
                      : '기억나는 만큼 내 말로 적어주세요. 모르는 문항은 빈 답안으로 제출할 수 있어요.',
                ),
              ],
            ] else if (a.status == 'GRADING') ...[
              _hero('답안을 저장했어요', '기억한 내용을 확인하고 있어요.'),
              _content(
                '채점 중',
                '개념과 성립 조건을 어떻게 설명했는지 살펴보고 있어요.',
                color: AppColors.selected,
              ),
              _content(
                '다른 화면을 이용해도 괜찮아요',
                '화면을 닫아도 제출한 답안과 기록은 남아요. 지난 회상에서 다시 확인할 수 있어요.',
              ),
              if (c.pollingExhausted)
                _notice('자동 확인을 잠시 멈췄어요. 채점 상태 새로고침으로 다시 확인해주세요.'),
            ] else ...[
              _hero(
                q.result?.needsReview == true || q.result == null
                    ? '답안은 잘 저장했어요'
                    : '기억한 내용을\n같이 살펴봐요',
                q.result?.needsReview == true || q.result == null
                    ? '정확한 판정을 위해 확인이 필요해요.'
                    : '${q.type.label} 문항의 피드백이에요.',
                result: q.result != null && !q.result!.needsReview,
              ),
              if (a.questions.length > 1)
                Row(
                  children: [
                    IconButton(
                      tooltip: '이전 문항 결과',
                      onPressed: c.index == 0 ? null : () => c.move(-1),
                      icon: const Icon(Icons.chevron_left),
                    ),
                    Expanded(
                      child: Center(
                        child: Text(
                          '문항 ${q.number} · ${c.index + 1} / ${a.questions.length}',
                        ),
                      ),
                    ),
                    IconButton(
                      tooltip: '다음 문항 결과',
                      onPressed: c.index == a.questions.length - 1
                          ? null
                          : () => c.move(1),
                      icon: const Icon(Icons.chevron_right),
                    ),
                  ],
                ),
              if (!q.teacherReviewed) _notice(),
              MathText(
                q.prompt,
                style: const TextStyle(
                  fontSize: 18,
                  fontWeight: FontWeight.w700,
                ),
              ),
              if (q.result == null ||
                  q.result!.needsReview ||
                  q.result!.score == null)
                _content(
                  '검토 대기 · 점수 미확정',
                  '점수는 아직 확정되지 않았어요. 확인되지 않은 점수를 0점으로 표시하지 않아요.',
                  color: AppColors.warm,
                )
              else
                _content(
                  '${q.result!.label} · ${q.result!.score} / ${q.result!.maxScore ?? '미제공'}점',
                  '서버에서 확인한 이 문항의 결과예요.',
                  color: AppColors.selected,
                ),
              _content('내 답안', q.displayAnswer(c.answers[q.number])),
              if (q.result?.feedback != null)
                ..._feedback(q, q.result!.feedback!)
              else
                b3Caption('피드백이 확인되면 여기에 표시돼요. 이 상태는 확정된 오답이 아니에요.'),
            ],
          ], spacing: 12),
        ),
      );
    },
  );
  List<Widget> _feedback(RecallBankQuestion q, RecallBankFeedback f) {
    String entries(List<RecallFeedbackEntry> values) => values
        .map(
          (e) => [
            if (e.quote?.isNotEmpty == true) '“${e.quote}”',
            if (e.criterion.isNotEmpty) e.criterion,
            if (e.explanation.isNotEmpty) e.explanation,
          ].join('\n'),
        )
        .join('\n\n');
    return [
      _content(
        '잘 이해한 부분',
        f.wellUnderstood.isEmpty
            ? '서버에서 제공한 내용이 없어요.'
            : entries(f.wellUnderstood),
      ),
      _content(
        '누락한 부분',
        f.missing.isEmpty ? '서버에서 제공한 내용이 없어요.' : entries(f.missing),
        color: AppColors.warm,
      ),
      _content(
        '잘못 이해한 부분',
        f.misunderstood.isEmpty
            ? '서버에서 제공한 내용이 없어요.'
            : entries(f.misunderstood),
      ),
      _content(
        '올바른 개념 설명',
        [
          if (f.modelAnswer.isNotEmpty) q.displayAnswer(f.modelAnswer),
          f.explanation,
        ].where((s) => s.isNotEmpty).join('\n'),
      ),
      _content(
        '다음 학습 질문',
        f.nextQuestion.isEmpty ? '서버에서 제공한 질문이 없어요.' : f.nextQuestion,
        color: AppColors.selected,
      ),
      if (f.notice != null && f.notice != _teacherNotice) _notice(f.notice!),
    ];
  }
}

class RecallBankHistoryPage extends StatefulWidget {
  const RecallBankHistoryPage({
    super.key,
    required this.gateway,
    required this.sessionId,
    required this.sessions,
    this.onLegacy,
  });
  final RecallBankRepository gateway;
  final String sessionId;
  final Map<String, String> sessions;
  final VoidCallback? onLegacy;
  @override
  State<RecallBankHistoryPage> createState() => _RecallBankHistoryState();
}

class _RecallBankHistoryState extends State<RecallBankHistoryPage> {
  late var c = RecallBankHistoryController(widget.gateway, widget.sessionId)
    ..load();
  bool opening = false;
  String? openError;
  @override
  void dispose() {
    c.dispose();
    super.dispose();
  }

  Future<void> _open(RecallBankAttempt record) async {
    if (opening) return;
    setState(() {
      opening = true;
      openError = null;
    });
    try {
      final latest = await widget.gateway.read(record.id);
      if (!mounted) return;
      if (latest.sessionId != c.sessionId) {
        throw const FormatException('학습 불일치');
      }
      await Navigator.push<RecallBankExit>(
        context,
        MaterialPageRoute(
          builder: (_) =>
              RecallBankAttemptPage(gateway: widget.gateway, initial: latest),
        ),
      );
      if (mounted) c.load();
    } catch (e) {
      if (mounted) setState(() => openError = recallBankError(e));
    } finally {
      if (mounted) setState(() => opening = false);
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: c,
    builder: (context, _) => B3Page(
      title: '지난 회상',
      footer: [
        B3Button(
          label: '다시 기억 꺼내기',
          onPressed: opening ? null : () => Navigator.pop(context),
        ),
      ],
      child: b3Stack([
        b3Heading('이전에 떠올린 내용을\n다시 확인해요'),
        B3Card(
          radius: 16,
          child: DropdownButtonFormField<String>(
            key: ValueKey(c.sessionId),
            initialValue: widget.sessions.containsKey(c.sessionId)
                ? c.sessionId
                : null,
            isExpanded: true,
            decoration: const InputDecoration(
              labelText: '현재 학습',
              border: InputBorder.none,
            ),
            items: [
              for (final s in widget.sessions.entries)
                DropdownMenuItem(
                  value: s.key,
                  child: Text(s.value, overflow: TextOverflow.ellipsis),
                ),
            ],
            onChanged: opening
                ? null
                : (id) {
                    if (id == null || id == c.sessionId) return;
                    final old = c;
                    setState(() {
                      c = RecallBankHistoryController(widget.gateway, id)
                        ..load();
                      openError = null;
                    });
                    old.dispose();
                  },
          ),
        ),
        if (c.busy || opening) const LinearProgressIndicator(),
        if (openError != null) _notice(openError!),
        if (c.error != null) ...[
          _notice(c.error!),
          TextButton(
            onPressed: c.busy ? null : c.retry,
            child: const Text('기록 다시 확인'),
          ),
        ],
        if (!c.busy && c.error == null && c.items.isEmpty)
          _content('아직 저장된 회상이 없어요', '기억 꺼내기를 시작하면 이 학습의 기록이 모여요.'),
        for (final a in c.items)
          B3Card(
            radius: 16,
            color: a.status == 'COMPLETED' ? AppColors.selected : Colors.white,
            onTap: opening ? null : () => _open(a),
            child: b3Stack([
              b3Section('${a.label} · ${a.questions.length}문항 ›'),
              b3Caption(
                '${a.createdAt.toLocal().toString().split('.').first}\n${a.saved ? '내 답안과 피드백 보기' : '이어서 작성하기'}',
              ),
            ], spacing: 8),
          ),
        if (c.hasMore)
          TextButton(
            onPressed: c.busy ? null : () => c.load(reset: false),
            child: const Text('이전 기록 더 보기'),
          ),
        if (widget.onLegacy != null)
          TextButton(
            onPressed: opening ? null : widget.onLegacy,
            child: const Text('이전 설명형 회상 기록 보기'),
          ),
      ], spacing: 12),
    ),
  );
}
