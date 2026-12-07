import 'package:flutter/material.dart';

import '../../data/api_study_repository.dart';
import '../../data/feedback_repository.dart';
import '../../models/detailed_feedback.dart';
import '../../theme/app_theme.dart';
import '../submissions/learning_widgets.dart';
import 'feedback_controller.dart';
import 'feedback_source.dart';
import 'feedback_visuals.dart';
import '../../widgets/math_text.dart';
import 'evaluation_feedback_view.dart';
import '../../theme/b3_layout.dart';
import '../../theme/b3_components.dart';
import '../practice/submission_practice_panel.dart';
import '../review/review_pages.dart';

class DetailedFeedbackPage extends StatefulWidget {
  const DetailedFeedbackPage({
    super.key,
    required this.repository,
    required this.query,
  });
  final FeedbackRepository repository;
  final FeedbackQuery query;
  @override
  State<DetailedFeedbackPage> createState() => _DetailedFeedbackPageState();
}

class _DetailedFeedbackPageState extends State<DetailedFeedbackPage> {
  late final controller = FeedbackController(widget.repository, widget.query)
    ..load();
  final sourceKey = GlobalKey(),
      hintsKey = GlobalKey(),
      modelKey = GlobalKey(),
      conceptKey = GlobalKey();
  bool showModel = false;
  bool showSource = false, showHints = true;
  final Map<String, GlobalKey> diagnosisKeys = {};
  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  void go(GlobalKey key) {
    final c = key.currentContext;
    if (c != null) {
      Scrollable.ensureVisible(
        c,
        duration: const Duration(milliseconds: 250),
        alignment: .02,
      );
    }
  }

  void locate(String id) {
    controller.selectBlock(id);
    go(sourceKey);
  }

  @override
  Widget build(BuildContext context) => B3Scope.active(context)
      ? ListenableBuilder(
          listenable: controller,
          builder: (context, _) => _b3View(),
        )
      : Scaffold(
          body: SafeArea(
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 390),
                child: Column(
                  children: [
                    Container(
                      color: Colors.white,
                      padding: const EdgeInsets.fromLTRB(16, 12, 20, 12),
                      child: Row(
                        children: [
                          if (Navigator.canPop(context))
                            BackButton(onPressed: () => Navigator.pop(context))
                          else
                            const Padding(
                              padding: EdgeInsets.only(right: 12),
                              child: Icon(
                                Icons.auto_stories_outlined,
                                color: AppColors.primary,
                              ),
                            ),
                          Expanded(
                            child: Text(
                              '학습 피드백',
                              style: Theme.of(context).textTheme.titleLarge,
                            ),
                          ),
                          const Icon(
                            Icons.auto_awesome_outlined,
                            color: AppColors.accent,
                            size: 22,
                          ),
                        ],
                      ),
                    ),
                    Expanded(
                      child: ListenableBuilder(
                        listenable: controller,
                        builder: (context, _) => switch (controller.state) {
                          FeedbackLoadState.loading => const Center(
                            child: CircularProgressIndicator(),
                          ),
                          FeedbackLoadState.failed => _state(
                            '첨삭을 불러오지 못했어요',
                            '연결 상태를 확인하고 다시 시도해주세요.',
                            retry: true,
                          ),
                          FeedbackLoadState.empty => _state(
                            '아직 상세 첨삭이 없어요',
                            '평가 결과는 이전 화면에서 확인할 수 있어요.',
                            retry: true,
                          ),
                          FeedbackLoadState.ready => _content(
                            controller.bundle!,
                          ),
                        },
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        );

  Widget _b3View() {
    final study = B3Scope.maybeOf(context)!.repository;
    final practice =
        study is ApiStudyRepository && study.supportsServiceFeatures
        ? SubmissionPracticePanel(
            study: study,
            submissionId: widget.query.submissionId,
            itemIndex: widget.query.itemIndex,
          )
        : null;
    if (controller.state != FeedbackLoadState.ready) {
      return B3Page(
        title: '문항별 첨삭',
        child: controller.state == FeedbackLoadState.loading
            ? const SizedBox(
                height: 220,
                child: Center(child: CircularProgressIndicator()),
              )
            : b3Stack([
                _state(
                  controller.state == FeedbackLoadState.empty
                      ? '아직 상세 첨삭이 없어요'
                      : '첨삭을 불러오지 못했어요',
                  '잠시 뒤 다시 확인해주세요. 기존 평가 결과는 이전 화면에서 볼 수 있어요.',
                  retry: true,
                ),
                ?practice,
              ]),
      );
    }
    final bundle = controller.bundle!, f = controller.bundle!.feedback;
    final record = study.submissions.records
        .where((r) => r.id == widget.query.submissionId)
        .firstOrNull;
    final questionList =
        record?.evaluation?.questions
            .where((q) => q.status.name == 'completed')
            .toList() ??
        [];
    final current = questionList.indexWhere(
      (q) => q.itemIndex == widget.query.itemIndex,
    );
    final label = bundle.itemLabel ?? '${f.itemIndex + 1}';
    final concepts = bundle.evaluationDetails?.concepts ?? [];
    void move(int direction) {
      final next = current + direction;
      if (current < 0 || next < 0 || next >= questionList.length) return;
      Navigator.pushReplacement(
        context,
        MaterialPageRoute<void>(
          builder: (_) => DetailedFeedbackPage(
            repository: widget.repository,
            query: FeedbackQuery(
              submissionId: widget.query.submissionId,
              itemIndex: questionList[next].itemIndex,
            ),
          ),
        ),
      );
    }

    return B3Page(
      title: '문항별 첨삭',
      footer: [
        B3Button(
          radius: 18,
          label: study.isDemo ? '이 개념 복습하기' : '보완할 개념 모아보기',
          onPressed: () => openReview(
            context,
            study,
            conceptCode: f.concept?.code ?? concepts.firstOrNull?.code,
          ),
        ),
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Expanded(
              child: TextButton(
                onPressed: current > 0 ? () => move(-1) : null,
                child: const Text('‹ 이전 문항'),
              ),
            ),
            Expanded(
              child: TextButton(
                onPressed: current >= 0 && current + 1 < questionList.length
                    ? () => move(1)
                    : null,
                child: const Text('다음 문항 ›'),
              ),
            ),
          ],
        ),
      ],
      child: b3Stack([
        b3Heading(
          '문항 $label${record == null ? '' : ' · ${record.session.units.map((u) => u.name).join(' · ')}'}',
        ),
        if (bundle.feedbackNotice != null)
          B3Card(child: Text(bundle.feedbackNotice!)),
        if (f.needsReview)
          B3Card(color: AppColors.warm, child: const Text('추가 확인이 필요한 결과예요.')),
        B3Card(
          selected: true,
          child: b3Stack([
            b3Section('잘한 점'),
            MathText(f.summary.strength ?? f.summary.headline),
          ], spacing: 6),
        ),
        B3Card(
          child: b3Stack([
            b3Section('보완할 점'),
            MathText(
              f.diagnoses.firstOrNull?.explanation ?? f.summary.nextAction,
            ),
          ], spacing: 6),
        ),
        Wrap(
          spacing: 12,
          children: [
            b3Link(
              showSource ? '내 풀이 접기 ⌃' : '내 풀이 보기 ›',
              () => setState(() => showSource = !showSource),
            ),
            if (f.hints.isNotEmpty)
              b3Link(
                showHints ? '힌트 접기 ⌃' : '힌트 펼치기 ⌄',
                () => setState(() => showHints = !showHints),
              ),
          ],
        ),
        if (showSource)
          B3Card(
            key: sourceKey,
            child: b3Stack([
              if (bundle.sourceNotice != null) b3Caption(bundle.sourceNotice!),
              if (bundle.pages.length > 1)
                Wrap(
                  spacing: 8,
                  children: [
                    for (final page in bundle.pages)
                      ChoiceChip(
                        label: Text('${page.number}쪽'),
                        selected: controller.selectedPage == page.number,
                        onSelected: (_) => controller.selectPage(page.number),
                      ),
                  ],
                ),
              if (bundle.pages.any((p) => p.number == controller.selectedPage))
                FeedbackSource(
                  bundle: bundle,
                  page: controller.selectedPage,
                  selected: controller.selectedBlock,
                  onMark: (id) {
                    controller.selectBlock(id);
                    final key = diagnosisKeys.entries
                        .where((e) => e.key.startsWith('$id:'))
                        .firstOrNull
                        ?.value;
                    if (key != null) go(key);
                  },
                )
              else if (bundle.blocks.isNotEmpty) ...[
                b3Caption('사진 대신 인식한 풀이를 보여드려요.'),
                for (final block in bundle.blocks.where(
                  (b) => b.page == controller.selectedPage,
                ))
                  MathText(block.text),
              ] else
                const Text('연결된 풀이 사진이나 전사문이 없어요.'),
            ]),
          ),
        if (f.diagnoses.isNotEmpty) ...[
          b3Section('풀이에서 확인할 점'),
          for (final diagnosis in f.diagnoses)
            B3Card(
              key: diagnosisKeys.putIfAbsent(
                '${diagnosis.blockId}:${f.diagnoses.indexOf(diagnosis)}',
                GlobalKey.new,
              ),
              selected: controller.selectedBlock == diagnosis.blockId,
              color: diagnosis.isAdvisory
                  ? const Color(0xFFE8EFF5)
                  : Colors.white,
              child: b3Stack([
                MathText(diagnosis.label, style: b3SectionStyle),
                if (diagnosis.isAdvisory) b3Caption('등급에 반영되지 않은 보완 안내예요.'),
                _quote(diagnosis.quote),
                MathText(diagnosis.explanation),
                if (diagnosis.studentBelief?.trim().isNotEmpty ?? false)
                  MathText('이렇게 생각했을 수 있어요: ${diagnosis.studentBelief}'),
                b3Link('사진에서 이 부분 보기 ›', () {
                  setState(() => showSource = true);
                  controller.selectBlock(diagnosis.blockId);
                  WidgetsBinding.instance.addPostFrameCallback(
                    (_) => go(sourceKey),
                  );
                }),
              ], spacing: 8),
            ),
        ],
        if (showHints) ...[
          for (final hint in [
            ...f.hints,
          ]..sort((a, b) => a.level.compareTo(b.level)))
            _hint(hint),
        ],
        if (f.model != null)
          ExpansionTile(
            title: const Text('모범 풀이 · 피드백'),
            children: [
              if (!showModel)
                TextButton(
                  key: const Key('reveal-model-feedback'),
                  onPressed: () => setState(() => showModel = true),
                  child: const Text('생각해봤어요 · 모범 피드백 보기'),
                )
              else
                _model(f.model!),
            ],
          ),
        if (f.alternative != null)
          ExpansionTile(
            key: const Key('alternative-solution'),
            title: const Text('다른 풀이 보기'),
            children: [
              B3Card(
                child: b3Stack([
                  MathText(f.alternative!.method),
                  MathText(f.alternative!.whyDifferent),
                  for (final step in f.alternative!.steps) MathText(step),
                  MathText('정답 ${f.alternative!.answer}'),
                ]),
              ),
            ],
          ),
        if (f.concept != null || concepts.isNotEmpty)
          B3Card(
            child: b3Stack([
              b3Section('고치려면 볼 내용'),
              if (f.concept != null) ...[
                MathText(f.concept!.name),
                ExpansionTile(
                  title: const Text('개념 확인하기 ›'),
                  children: [_concept(f.concept!)],
                ),
              ],
              for (final concept in concepts) ...[
                MathText(
                  concept.name,
                  style: const TextStyle(fontWeight: FontWeight.w700),
                ),
                MathText(concept.reason),
              ],
            ], spacing: 6),
          ),
        if (bundle.evaluationDetails != null)
          ExpansionTile(
            title: const Text('항목별 평가 근거'),
            children: [
              for (final criterion in bundle.evaluationDetails!.criteria)
                Padding(
                  padding: const EdgeInsets.all(12),
                  child: B3Card(
                    child: b3Stack([
                      b3Section(criterion.label),
                      Text(criterion.level),
                      MathText(criterion.rationale),
                      if (criterion.evidenceBlockIds.isNotEmpty)
                        b3Link('근거가 된 풀이 보기 ›', () {
                          setState(() => showSource = true);
                          controller.selectBlock(
                            criterion.evidenceBlockIds.first,
                          );
                          WidgetsBinding.instance.addPostFrameCallback(
                            (_) => go(sourceKey),
                          );
                        }),
                    ]),
                  ),
                ),
              for (final note in bundle.evaluationDetails!.conceptNotes)
                Padding(
                  padding: const EdgeInsets.all(12),
                  child: MathText(note),
                ),
            ],
          ),
        if (f.visuals.isNotEmpty)
          ExpansionTile(
            title: const Text('그래프 · 증감표'),
            children: [
              for (final visual in f.visuals)
                Padding(
                  padding: const EdgeInsets.all(12),
                  child: FeedbackVisualView(visual),
                ),
            ],
          ),
        if (practice != null)
          practice
        else if (f.similarQuestions.isNotEmpty)
          ExpansionTile(
            title: const Text('유사 문항'),
            children: [for (final q in f.similarQuestions) _related(q)],
          )
        else
          const B3Card(
            child: Text('아직 연결된 추천 문제가 없어요. 위의 피드백과 개념을 먼저 확인해보세요.'),
          ),
        if (f.previous.isNotEmpty || f.next.isNotEmpty)
          ExpansionTile(
            title: const Text('이전 · 다음 개념'),
            children: [
              _nextSteps('먼저 확인할 개념', f.previous),
              _nextSteps('이어서 공부할 개념', f.next),
            ],
          ),
        if (bundle.isExample) b3Caption('첨삭 화면 예시 · 내 제출물을 분석한 결과가 아니에요.'),
      ], spacing: 14),
    );
  }

  Widget _state(String title, String message, {bool retry = false}) => Center(
    child: Padding(
      padding: const EdgeInsets.all(24),
      child: learningStack([
        const Icon(
          Icons.chat_bubble_outline_rounded,
          size: 40,
          color: AppColors.muted,
        ),
        Text(
          title,
          textAlign: TextAlign.center,
          style: Theme.of(context).textTheme.titleLarge,
        ),
        Text(message, textAlign: TextAlign.center),
        if (retry)
          FilledButton(
            onPressed: controller.load,
            child: const Text('다시 불러오기'),
          ),
      ]),
    ),
  );

  Widget _content(FeedbackBundle bundle) {
    final f = bundle.feedback;
    if (bundle.evaluationDetails != null && !bundle.usesDetailedContract) {
      return EvaluationFeedbackView(
        bundle: bundle,
        summary: _summary(f),
        sourceKey: sourceKey,
        page: controller.selectedPage,
        selectedBlock: controller.selectedBlock,
        onPage: controller.selectPage,
        onBlock: locate,
      );
    }
    return SingleChildScrollView(
      key: const ValueKey('detailed-feedback-scroll'),
      padding: const EdgeInsets.fromLTRB(20, 20, 20, 40),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (bundle.feedbackNotice != null)
            _notice(Icons.info_outline, '상세 첨삭 안내', bundle.feedbackNotice!),
          if (bundle.isExample) ...[
            _notice(
              Icons.science_outlined,
              '첨삭 화면 예시',
              '팀이 만든 풀이의 AI 출력 예시입니다. 내 제출물을 분석한 결과가 아니에요.',
            ),
            const SizedBox(height: 20),
          ],
          Row(
            children: [
              Expanded(
                child: Text(
                  '${bundle.itemLabel?.trim().isNotEmpty == true ? '${bundle.itemLabel}번 문항' : '문항 ${f.itemIndex + 1}'}의 피드백',
                  style: Theme.of(context).textTheme.headlineSmall,
                ),
              ),
              if (f.grade != null) _badge('등급 ${f.grade}', AppColors.primary),
            ],
          ),
          const SizedBox(height: 8),
          const Text(
            '풀이를 돌아보고, 다음 학습을 준비해요.',
            style: TextStyle(color: AppColors.muted),
          ),
          const SizedBox(height: 16),
          if (f.needsReview) ...[
            _notice(
              Icons.fact_check_outlined,
              '확인이 필요한 첨삭',
              '추가 확인이 필요한 내용이 포함돼 있어요.',
              color: AppColors.warning,
            ),
            const SizedBox(height: 16),
          ],
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: [
                _jump('풀이 표시', sourceKey),
                _jump('힌트', hintsKey),
                _jump('모범 피드백', modelKey),
                _jump('개념 학습', conceptKey),
              ],
            ),
          ),
          const SizedBox(height: 16),
          _summary(f),
          const SizedBox(height: 24),
          _sectionHeader('01', '풀이에서 확인하기', key: sourceKey),
          const SizedBox(height: 12),
          learningPanel('표시된 부분을 눌러보세요', [
            if (bundle.pages.length > 1)
              Wrap(
                spacing: 8,
                children: [
                  for (final page in bundle.pages)
                    ChoiceChip(
                      label: Text('${page.number}쪽'),
                      selected: controller.selectedPage == page.number,
                      onSelected: (_) => controller.selectPage(page.number),
                    ),
                ],
              ),
            FeedbackSource(
              bundle: bundle,
              page: controller.selectedPage,
              selected: controller.selectedBlock,
              onMark: controller.selectBlock,
            ),
          ]),
          const SizedBox(height: 24),
          _sectionHeader('02', '어떤 부분을 고치면 좋을까요?'),
          const SizedBox(height: 12),
          if (f.diagnoses.isEmpty)
            learningPanel('추가 진단 없음', [const Text('현재 결과에 포함된 진단이 없어요.')]),
          for (final d in f.diagnoses)
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: learningPanel(d.label, [
                if (d.misconception != null)
                  _badge(d.misconception!, AppColors.warning),
                _quote(d.quote),
                MathText(d.explanation),
                Align(
                  alignment: Alignment.centerLeft,
                  child: TextButton.icon(
                    onPressed: () => locate(d.blockId),
                    icon: const Icon(Icons.my_location, size: 18),
                    label: const Text('풀이 위치 보기'),
                  ),
                ),
              ]),
            ),
          const SizedBox(height: 12),
          _sectionHeader('03', '힌트로 다시 생각해보기', key: hintsKey),
          const SizedBox(height: 8),
          const Text(
            '필요한 만큼만 펼쳐보고, 먼저 스스로 풀어보세요.',
            style: TextStyle(color: AppColors.muted),
          ),
          const SizedBox(height: 12),
          if (f.hints.isEmpty)
            learningPanel('추가 힌트 없음', [const Text('현재 결과에 포함된 힌트가 없어요.')]),
          for (final h in [
            ...f.hints,
          ]..sort((a, b) => a.level.compareTo(b.level)))
            _hint(h),
          const SizedBox(height: 12),
          _sectionHeader('04', '모범 피드백', key: modelKey),
          const SizedBox(height: 8),
          if (f.model != null) ...[
            if (!showModel)
              OutlinedButton(
                key: const ValueKey('reveal-model-feedback'),
                onPressed: () => setState(() => showModel = true),
                child: const Text('생각해봤어요 · 모범 피드백 보기'),
              )
            else
              _model(f.model!),
          ] else
            const Text('아직 모범 피드백이 없어요.'),
          if (f.alternative != null)
            ExpansionTile(
              key: const Key('alternative-solution'),
              title: const Text('다른 풀이 보기'),
              children: [
                MathText(f.alternative!.method),
                MathText(f.alternative!.whyDifferent),
                for (final step in f.alternative!.steps) MathText(step),
                MathText('정답 ${f.alternative!.answer}'),
              ],
            ),
          const SizedBox(height: 24),
          _sectionHeader('05', '고치려면 다시 볼 내용', key: conceptKey),
          const SizedBox(height: 12),
          if (f.concept != null)
            _concept(f.concept!)
          else
            const Text('연결된 개념 자료가 아직 없어요.'),
          const SizedBox(height: 24),
          _sectionHeader('06', '그림으로 이해하기'),
          const SizedBox(height: 12),
          for (final visual in f.visuals)
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: learningPanel(
                visual.kind == 'sign_table' ? '함수의 증감표' : '함수 그래프',
                [FeedbackVisualView(visual)],
              ),
            ),
          if (f.visuals.isEmpty) const Text('이 첨삭에는 연결된 시각화가 없어요.'),
          const SizedBox(height: 12),
          _sectionHeader('07', '비슷한 문제로 확인하기'),
          const SizedBox(height: 12),
          if (f.similarQuestions.isEmpty) const Text('연결된 유사 문항이 아직 없어요.'),
          for (final q in f.similarQuestions) _related(q),
          const SizedBox(height: 12),
          _sectionHeader('08', '다음 학습으로 이어가기'),
          const SizedBox(height: 12),
          _nextSteps('먼저 확인할 개념', f.previous),
          const SizedBox(height: 12),
          _nextSteps('이어서 공부할 개념', f.next),
          const SizedBox(height: 24),
          FilledButton(
            onPressed: () => go(hintsKey),
            child: const Text('힌트로 돌아가 다시 풀어보기'),
          ),
        ],
      ),
    );
  }

  Widget _summary(DetailedFeedback f) => Container(
    padding: const EdgeInsets.all(20),
    decoration: BoxDecoration(
      color: AppColors.primary,
      borderRadius: BorderRadius.circular(16),
    ),
    child: DefaultTextStyle(
      style: Theme.of(context).textTheme.bodyMedium!
          .copyWith(color: Colors.white),
      child: learningStack([
        const Text(
          '이번 풀이의 핵심',
          style: TextStyle(fontSize: 12, color: Color(0xFFCFD9F5)),
        ),
        if (f.summary.headline.isNotEmpty)
          MathText(
            f.summary.headline,
            style: const TextStyle(
              fontSize: 18,
              fontWeight: FontWeight.w600,
              color: Colors.white,
            ),
          ),
        if (f.summary.strength?.isNotEmpty ?? false) ...[
          const Divider(color: Color(0xFF576788)),
          const Text('잘한 점', style: TextStyle(fontWeight: FontWeight.w600)),
          MathText(f.summary.strength!),
        ],
        if (f.summary.nextAction.isNotEmpty) ...[
          const Text('다음에 할 일', style: TextStyle(fontWeight: FontWeight.w600)),
          MathText(f.summary.nextAction),
        ],
        if (f.summary.levelEstimate?.hasRealRate ?? false)
          Text(
            '문항 참고 수준: ${f.summary.levelEstimate!.band ?? '미표기'} · 출처 ${f.summary.levelEstimate!.rateSource}',
          ),
      ]),
    ),
  );

  Widget _hint(FeedbackHint h) {
    final revealed = controller.hintRevealed(h.level);
    final b3 = B3Scope.active(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Container(
        clipBehavior: Clip.antiAlias,
        decoration: BoxDecoration(
          color: b3 && revealed ? AppColors.selected : Colors.white,
          borderRadius: BorderRadius.circular(b3 ? 22 : 16),
          border: Border.all(
            color: revealed
                ? (b3 ? AppColors.action : const Color(0xFFBCCAF5))
                : AppColors.border,
            width: b3 ? 2 : 1,
          ),
        ),
        child: ExpansionTile(
          key: PageStorageKey('detailed-hint-${h.level}'),
          initiallyExpanded: revealed,
          maintainState: false,
          onExpansionChanged: (open) {
            if (open) controller.revealHint(h.level);
          },
          title: Text(
            '${h.level}단계 힌트',
            style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
          ),
          subtitle: Text(
            h.level == 1 ? '먼저 살펴보기' : '필요할 때 펼쳐보기',
            style: const TextStyle(fontSize: 12),
          ),
          tilePadding: const EdgeInsets.symmetric(horizontal: 20, vertical: 4),
          childrenPadding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
          shape: const Border(),
          collapsedShape: const Border(),
          children: [
            if (revealed)
              Align(alignment: Alignment.centerLeft, child: MathText(h.text)),
          ],
        ),
      ),
    );
  }

  Widget _model(ModelFeedback m) => learningPanel('내 풀이와 비교해보세요', [
    _quote(m.quote),
    MathText(m.explanation),
    if (m.refutation != null)
      learningPanel('다른 예로 확인하기', [
        MathText(m.refutation!),
        if (m.refutationVerified) _badge('검산된 반례', AppColors.success),
      ]),
    if (m.principle != null)
      MathText(
        m.principle!,
        style: const TextStyle(fontWeight: FontWeight.w600),
      ),
    for (final line in m.fixed)
      learningPanel('이렇게 고쳐볼 수 있어요', [
        MathText(line.original, style: const TextStyle(color: AppColors.muted)),
        const Icon(Icons.south, size: 18, color: AppColors.accent),
        MathText(line.fixed),
        if (line.verified == true) _badge('식 검산됨', AppColors.success),
      ]),
    _notice(Icons.edit_note, '내 말로 설명해보기', m.selfExplain),
    if (m.habit != null) MathText('다음 풀이 습관 · ${m.habit}'),
  ]);

  Widget _concept(FeedbackConcept c) => learningPanel(c.name, [
    if (c.isDraft) _badge('학습 자료 초안', AppColors.warning),
    Text(
      '${c.standardCode} · 성취기준',
      style: Theme.of(context).textTheme.bodySmall,
    ),
    MathText(c.standard),
    MathText(c.explanation),
    _notice(Icons.lightbulb_outline, '자주 하는 착각', c.commonError),
    const Text('이 순서로 공부해보세요', style: TextStyle(fontWeight: FontWeight.w600)),
    for (var i = 0; i < c.steps.length; i++)
      MathText('${i + 1}. ${c.steps[i]}'),
    ExpansionTile(
      tilePadding: EdgeInsets.zero,
      childrenPadding: EdgeInsets.zero,
      title: const Text(
        '단계별 학습 목표',
        style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
      ),
      subtitle: const Text(
        '평가 등급 A/B/C와 다른 학습 순서예요.',
        style: TextStyle(fontSize: 12),
      ),
      children: [
        for (final e in c.goals.entries)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: learningPanel(e.key, [MathText(e.value)]),
          ),
      ],
    ),
    if (c.example != null)
      ExpansionTile(
        tilePadding: EdgeInsets.zero,
        title: const Text(
          '대표 예시 확인하기',
          style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
        ),
        children: [
          learningPanel('대표 예시', [
            MathText(c.example!.task),
            for (final step in c.example!.steps) MathText(step),
            MathText('답: ${c.example!.answer}'),
            MathText(c.example!.check),
          ]),
        ],
      ),
    MathText('남겨볼 학습 산출물 · ${c.artifact}'),
  ], mathTitle: true);

  Widget _related(RelatedQuestion q) => Padding(
    padding: const EdgeInsets.only(bottom: 12),
    child: learningPanel(q.title, [
      if (q.reason.isNotEmpty) MathText(q.reason),
      if (q.hasRealRate) ...[
        Text(
          '정답률 ${(q.rate! * 100).toStringAsFixed(1)}%${q.band == null ? '' : ' · ${q.band}'}',
        ),
        Text(
          '출처: ${q.rateSource}',
          style: Theme.of(context).textTheme.bodySmall,
        ),
      ] else
        Text(
          q.sourceKey.startsWith('TEAM-') ? '팀 예시 문항 · 실제 정답률 없음' : '정답률 미확인',
          style: Theme.of(context).textTheme.bodySmall,
        ),
      const Text(
        '문제 원문은 아직 제공되지 않았어요.',
        style: TextStyle(fontSize: 12, color: AppColors.muted),
      ),
    ], mathTitle: true),
  );

  Widget _nextSteps(String title, List<FeedbackNextStep> steps) =>
      learningPanel(title, [
        if (steps.isEmpty) const Text('연결된 개념이 아직 없어요.'),
        for (final step in steps) ...[
          MathText(
            step.name,
            style: const TextStyle(fontWeight: FontWeight.w600),
          ),
          if (step.question != null)
            _related(step.question!)
          else
            const Text(
              '아직 연결된 문제가 없어요.',
              style: TextStyle(fontSize: 12, color: AppColors.muted),
            ),
        ],
      ]);

  Widget _sectionHeader(String number, String title, {Key? key}) => Row(
    key: key,
    children: [
      Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        decoration: BoxDecoration(
          color: AppColors.selected,
          borderRadius: BorderRadius.circular(8),
        ),
        child: Text(
          number,
          style: const TextStyle(
            color: AppColors.accent,
            fontWeight: FontWeight.w600,
            fontSize: 12,
          ),
        ),
      ),
      const SizedBox(width: 10),
      Expanded(
        child: Text(title, style: Theme.of(context).textTheme.titleLarge),
      ),
    ],
  );
  Widget _badge(String label, Color color) => Align(
    alignment: Alignment.centerLeft,
    child: Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: color.withValues(alpha: .08),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Text(
        label,
        style: TextStyle(
          color: color,
          fontSize: 12,
          fontWeight: FontWeight.w600,
        ),
      ),
    ),
  );
  Widget _quote(String text) => Container(
    width: double.infinity,
    padding: const EdgeInsets.all(12),
    decoration: const BoxDecoration(
      color: AppColors.background,
      border: Border(left: BorderSide(color: AppColors.accent, width: 3)),
    ),
    child: MathText(text, selectable: true),
  );
  Widget _jump(String label, GlobalKey key) => Padding(
    padding: const EdgeInsets.only(right: 8),
    child: ActionChip(label: Text(label), onPressed: () => go(key)),
  );
  Widget _notice(
    IconData icon,
    String title,
    String message, {
    Color color = AppColors.accent,
  }) => Container(
    padding: const EdgeInsets.all(14),
    decoration: BoxDecoration(
      color: color.withValues(alpha: .07),
      borderRadius: BorderRadius.circular(12),
    ),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(icon, color: color, size: 20),
        const SizedBox(width: 10),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                title,
                style: TextStyle(fontWeight: FontWeight.w600, color: color),
              ),
              const SizedBox(height: 4),
              MathText(message),
            ],
          ),
        ),
      ],
    ),
  );
}
