import 'package:flutter/material.dart';

import '../../data/api_study_repository.dart';
import '../../data/recall_repository.dart';
import '../../data/study_repository.dart';
import '../../models/server_practice.dart';
import '../../navigation/app_overlays.dart';
import '../../theme/app_theme.dart';
import '../../theme/b3_components.dart';
import '../../theme/b3_layout.dart';
import '../../widgets/math_text.dart';
import 'recall_controller.dart';
import 'recall_bank_pages.dart';

class RecallHubPage extends StatelessWidget {
  const RecallHubPage({super.key, required this.repository, this.sessionId});
  final StudyRepository repository;
  final String? sessionId;
  @override
  Widget build(BuildContext context) {
    final study = repository;
    return study is ApiStudyRepository && study.supportsServiceFeatures
        ? RecallBankStartPage(study: study, sessionId: sessionId)
        : LegacyRecallHubPage(repository: study, sessionId: sessionId);
  }
}

/// Retains /recalls records and the explicit memory-only legacy preview.
class LegacyRecallHubPage extends StatefulWidget {
  const LegacyRecallHubPage({
    super.key,
    required this.repository,
    this.sessionId,
    this.allowCreate = true,
  });
  final StudyRepository repository;
  final String? sessionId;
  final bool allowCreate;
  @override
  State<LegacyRecallHubPage> createState() => _RecallHubState();
}

class _RecallHubState extends State<LegacyRecallHubPage> {
  late final RecallRepository gateway;
  String? selected, error;
  List<ServerRecall> records = [];
  bool busy = false;
  @override
  void initState() {
    super.initState();
    final repo = widget.repository;
    gateway = repo is ApiStudyRepository
        ? ApiRecallRepository(repo.learning, repo.questionBank)
        : ExampleRecallRepository();
    selected = widget.sessionId ?? repo.sessions.firstOrNull?.id;
    load();
  }

  Future<void> load() async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      final next = await gateway.history();
      if (mounted) setState(() => records = next);
    } catch (_) {
      if (mounted) setState(() => error = '이전 회상을 불러오지 못했어요. 다시 확인해주세요.');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> open({String? recallId}) async {
    await Navigator.push<void>(
      context,
      MaterialPageRoute(
        builder: (_) => RecallPage(
          repository: gateway,
          sessionId: selected ?? '',
          recallId: recallId,
        ),
      ),
    );
    if (mounted) load();
  }

  @override
  Widget build(BuildContext context) => B3Page(
    title: '기억 꺼내기',
    footer: [
      if (widget.allowCreate)
        B3Button(
          label: '기억 꺼내기 시작',
          onPressed: selected == null ? null : () => open(),
        ),
      b3Caption(
        gateway.isExample
            ? '화면 예시 · 답변은 메모리에서만 유지돼요.'
            : '공부한 범위에서 질문을 받아요. 자료를 보지 않고 설명해보세요.',
      ),
    ],
    child: b3Stack([
      const Center(child: Gonggang(size: 100, pose: 'review')),
      b3Heading('내 말로 설명하면\n더 오래 기억해요'),
      const B3Card(
        color: AppColors.selected,
        child: Text('정의와 조건, 풀이 순서를 떠올려봐요. 완벽한 문장이 아니어도 괜찮아요.'),
      ),
      if (widget.repository.sessions.isEmpty)
        const B3Card(
          child: Text('먼저 공부한 자료를 제출해주세요. 연결된 학습 범위가 있어야 질문을 받을 수 있어요.'),
        )
      else
        DropdownButtonFormField<String>(
          initialValue: selected,
          isExpanded: true,
          decoration: const InputDecoration(labelText: '떠올려볼 학습'),
          items: [
            for (final s in widget.repository.sessions)
              DropdownMenuItem(
                value: s.id,
                child: Text(
                  '${s.subject.name} · ${s.units.map((u) => u.name).join(', ')}',
                  overflow: TextOverflow.ellipsis,
                ),
              ),
          ],
          onChanged: (id) => setState(() => selected = id),
        ),
      b3Section('최근 회상'),
      if (busy) const LinearProgressIndicator(),
      if (error != null)
        B3Card(
          child: b3Stack([
            Text(error!),
            TextButton(onPressed: load, child: const Text('다시 불러오기')),
          ]),
        ),
      if (!busy && error == null && records.isEmpty)
        b3Caption('아직 저장된 회상이 없어요.'),
      for (final r in records)
        B3Card(
          onTap: () => open(recallId: r.id),
          child: b3Stack([
            b3Section(
              '질문 ${r.questions.length}개 · ${r.status == 'READY'
                  ? '작성하기'
                  : r.status == 'EVALUATED' && r.evaluationStatus == 'COMPLETED'
                  ? '결과 보기'
                  : '저장한 답변 보기'}',
            ),
            MathText(r.questions.firstOrNull?.question ?? '질문 확인하기'),
          ], spacing: 6),
        ),
    ]),
  );
}

class RecallPage extends StatefulWidget {
  const RecallPage({
    super.key,
    required this.repository,
    required this.sessionId,
    this.recallId,
  });
  final RecallRepository repository;
  final String sessionId;
  final String? recallId;
  @override
  State<RecallPage> createState() => _RecallPageState();
}

class _RecallPageState extends State<RecallPage> {
  late final controller = RecallController(
    widget.repository,
    widget.sessionId,
    initialId: widget.recallId,
  )..start();
  bool leaving = false, confirming = false;
  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  Future<void> leave() async {
    if (controller.busy || confirming) return;
    if (!controller.hasDraft) {
      Navigator.pop(context);
      return;
    }
    confirming = true;
    final accepted = await showDialog<bool>(
      context: context,
      builder: (ctx) => AppAlertDialog(
        title: const Text('작성을 멈출까요?'),
        content: Text(
          controller.pendingWrite
              ? '저장 여부를 아직 확인하지 못했어요. 먼저 결과를 다시 확인하는 것을 권해요. 나가면 이 화면의 입력은 사라져요.'
              : '아직 제출하지 않은 답변은 이 화면을 나가면 사라져요.',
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
    if (mounted && accepted == true) {
      setState(() => leaving = true);
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) Navigator.pop(context);
      });
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: controller,
    builder: (context, _) {
      final c = controller, r = c.recall;
      return PopScope(
        canPop: leaving || (!c.hasDraft && !c.busy),
        onPopInvokedWithResult: (didPop, _) {
          if (!didPop) leave();
        },
        child: B3Page(
          title: c.saved ? '기억 꺼내기 결과' : '기억 꺼내기',
          onBack: leave,
          footer: r == null
              ? [
                  B3Button(
                    label: c.busy ? '질문 준비 중…' : '같은 요청으로 다시 확인',
                    onPressed: c.busy ? null : c.start,
                  ),
                ]
              : c.saved
              ? [
                  if (!c.completed)
                    B3Button(
                      label: c.busy ? '확인 중…' : '결과 새로고침',
                      onPressed: c.busy ? null : c.refresh,
                    ),
                  if (r.evaluationStatus == 'FAILED')
                    B3Button(
                      secondary: true,
                      label: '평가 다시 요청',
                      onPressed: c.busy ? null : c.retryEvaluation,
                    ),
                  if (c.completed)
                    B3Button(label: '목록으로 돌아가기', onPressed: leave),
                ]
              : [
                  Row(
                    children: [
                      Expanded(
                        child: B3Button(
                          secondary: true,
                          label: '이전',
                          onPressed: !c.busy && c.index > 0
                              ? () => c.move(-1)
                              : null,
                        ),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        flex: 2,
                        child: B3Button(
                          label: c.busy
                              ? '저장 중…'
                              : c.index + 1 < r.questions.length
                              ? '다음 질문'
                              : c.pendingWrite
                              ? '같은 답변으로 재확인'
                              : '답변 제출하기',
                          onPressed: c.busy
                              ? null
                              : c.index + 1 < r.questions.length
                              ? () => c.move(1)
                              : c.canSubmit
                              ? c.submit
                              : null,
                        ),
                      ),
                    ],
                  ),
                  if (c.pendingWrite)
                    TextButton(
                      onPressed: c.busy ? null : c.refresh,
                      child: const Text('저장 여부 먼저 확인'),
                    ),
                  b3Caption('질문을 이동해도 답변은 유지돼요. 모든 질문에 답하면 제출할 수 있어요.'),
                ],
          child: b3Stack([
            if (widget.repository.isExample)
              const B3Card(
                color: AppColors.warm,
                child: Text('화면 예시 · 실제 AI 평가가 아니며, 답변은 메모리에서만 유지돼요.'),
              ),
            if (c.busy) const LinearProgressIndicator(),
            if (c.error != null)
              B3Card(color: AppColors.warm, child: Text(c.error!)),
            if (r == null) ...[
              const Center(child: Gonggang(size: 100, pose: 'review')),
              b3Heading(c.busy ? '공부한 내용을 떠올릴\n질문을 준비해요' : '아직 질문을 준비하지 못했어요'),
              b3Caption('학습 범위와 질문 자료가 준비된 경우에만 시작할 수 있어요.'),
            ] else if (c.saved)
              ..._result(c, r)
            else
              ..._question(c, r),
          ]),
        ),
      );
    },
  );

  List<Widget> _question(RecallController c, ServerRecall r) {
    final q = r.questions[c.index];
    return [
      Row(
        children: [
          Expanded(
            child: b3Section(switch (q.questionType) {
              'CONCEPT_EXPLANATION' => '개념 설명',
              'SOLUTION_STRATEGY' => '풀이 순서 설명',
              _ => '기억 꺼내기 질문',
            }),
          ),
          Text('${c.index + 1} / ${r.questions.length}'),
        ],
      ),
      ClipRRect(
        borderRadius: BorderRadius.circular(8),
        child: LinearProgressIndicator(
          value: (c.index + 1) / r.questions.length,
          minHeight: 8,
          color: AppColors.action,
          backgroundColor: AppColors.border,
        ),
      ),
      const Row(
        children: [
          Gonggang(size: 64, pose: 'review'),
          SizedBox(width: 12),
          Expanded(child: Text('자료를 잠깐 덮고,\n기억나는 만큼 설명해볼까?')),
        ],
      ),
      B3Card(color: AppColors.selected, child: MathText(q.question)),
      b3Section('내 답변'),
      B3Card(
        child: TextFormField(
          key: ValueKey('recall-answer-${q.number}'),
          initialValue: c.answers[q.number] ?? '',
          enabled: c.editing,
          minLines: 5,
          maxLines: 10,
          maxLength: 20000,
          decoration: const InputDecoration(
            hintText: '기억나는 내용을 내 말로 적어주세요.',
            border: InputBorder.none,
          ),
          onChanged: (value) => c.answer(q.number, value),
        ),
      ),
      b3Caption('복잡한 수식은 말로 풀어 설명해도 괜찮아요. 풀이의 이유와 순서를 적어보세요.'),
      if (c.pendingWrite)
        const B3Card(
          color: AppColors.warm,
          child: Text(
            '저장 결과가 확실하지 않아 답변을 그대로 유지했어요. 저장 여부를 조회하거나 같은 답변으로 다시 확인해주세요.',
          ),
        ),
    ];
  }

  List<Widget> _result(RecallController c, ServerRecall r) => [
    Center(child: Gonggang(size: 100, pose: c.completed ? 'result' : 'review')),
    b3Heading(c.completed ? '내가 떠올린 내용을\n같이 살펴봐요' : '답변을 잘 남겼어요'),
    B3Card(
      color: AppColors.selected,
      child: b3Stack([
        b3Section('저장한 답변 ${r.questions.length}개'),
        Text(switch (r.evaluationStatus) {
          'NOT_CONFIGURED' => '답변은 저장됐어요. 현재는 평가 연결을 기다리고 있어요.',
          'QUEUED' || 'RUNNING' => '답변을 살펴보고 있어요. 잠시 뒤 결과를 확인해주세요.',
          'FAILED' => '평가 중 문제가 생겼어요. 저장한 답변은 유지돼요.',
          'COMPLETED' => c.completed ? '평가가 완료됐어요.' : '결과 저장 상태를 다시 확인해주세요.',
          _ => '답변은 저장됐어요. 평가 상태는 다시 확인할 수 있어요.',
        }),
      ]),
    ),
    for (final q in r.questions)
      B3Card(
        child: b3Stack([
          b3Section('질문 ${q.number}'),
          MathText(q.question),
          const Divider(),
          b3Caption('내가 쓴 답변'),
          MathText(q.answer ?? c.answers[q.number] ?? ''),
          if (c.completed) ...[
            b3Section(switch (q.verdict) {
              'CORRECT' => '잘 떠올렸어요',
              'PARTIAL' => '조금 더 보완해봐요',
              'INCORRECT' => '다시 확인해봐요',
              'BLANK' => '답변 내용 확인',
              _ => q.isCorrect == true ? '잘 떠올렸어요' : '피드백 확인',
            }),
            if (q.feedback != null) MathText(q.feedback!),
          ],
        ]),
      ),
  ];
}
