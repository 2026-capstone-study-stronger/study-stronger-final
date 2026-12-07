import 'package:flutter/material.dart';

import '../../theme/app_theme.dart';
import '../../theme/app_components.dart';

import 'package:flutter/services.dart';

import '../../data/study_repository.dart';
import '../../models/submission.dart';
import 'study_controller.dart';
import '../submissions/submission_form.dart';
import '../submissions/record_pages.dart';
import '../../data/preview_load.dart';
import '../submissions/load_preview_widgets.dart';
import '../../navigation/app_overlays.dart';
import '../../navigation/app_navigation.dart';
import 'b3_study_selection_page.dart';
import 'b3_study_session_page.dart';

class StudyFlow extends StatefulWidget {
  const StudyFlow({
    super.key,
    required this.repository,
    this.controller,
    this.directSubmission = false,
    this.sharedPdf,
    this.b3 = false,
  });
  final StudyRepository repository;
  final StudyController? controller;
  final bool directSubmission;
  final StudyAttachment? sharedPdf;
  final bool b3;

  @override
  State<StudyFlow> createState() => _StudyFlowState();
}

class _StudyFlowState extends State<StudyFlow> with WidgetsBindingObserver {
  late final StudyController controller;
  bool _confirming = false;

  @override
  void initState() {
    super.initState();
    controller =
        widget.controller ?? StudyController(repository: widget.repository);
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Browser callbacks may be throttled in the background. The monotonic clock
    // is the source of truth; a ticker only requests a new display frame.
    if (state == AppLifecycleState.resumed && mounted) setState(() {});
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    if (widget.controller == null) controller.dispose();
    super.dispose();
  }

  Future<void> _confirmFinish() async {
    if (_confirming || controller.saving) return;
    _confirming = true;
    final finish = await showDialog<bool>(
      context: context,
      builder: (context) => AppAlertDialog(
        title: const Text('학습을 종료할까요?'),
        content: const Text('종료한 시점까지의 학습 시간을 남깁니다. 일시정지한 시간은 학습 시간에서 제외해요.'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('계속 학습하기'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('종료하기'),
          ),
        ],
      ),
    );
    _confirming = false;
    if (finish == true && mounted) await controller.finish();
  }

  Future<void> _back() async {
    switch (controller.step) {
      case StudyStep.timer:
        await _confirmFinish();
      case StudyStep.units:
      case StudyStep.ready:
        controller.back();
      case StudyStep.complete:
        controller.newStudy();
      case StudyStep.subjects:
        break;
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: Listenable.merge([
        controller,
        widget.repository.subjectLoad,
        widget.repository.submissions,
      ]),
      builder: (context, _) =>
          widget.b3 &&
              (controller.step == StudyStep.subjects ||
                  controller.step == StudyStep.units)
          ? B3StudySelectionPage(
              repository: widget.repository,
              controller: controller,
              onContinue: () async {
                controller.prepare();
                if (widget.directSubmission) await _submitWithoutTimer();
              },
              onBack: () {
                final navigation = AppNavigation.maybeOf(context);
                if (navigation != null) {
                  navigation.selectTab(AppTab.home);
                } else {
                  Navigator.maybePop(context);
                }
              },
            )
          : widget.b3
          ? PopScope(
              canPop: false,
              onPopInvokedWithResult: (didPop, _) {
                if (!didPop) _back();
              },
              child: B3StudySessionPage(
                repository: widget.repository,
                controller: controller,
                directSubmission: widget.directSubmission,
                onBack: _back,
                onUpload: _submitWithoutTimer,
                onFinishAndUpload: () async {
                  await _confirmFinish();
                  if (mounted && controller.step == StudyStep.complete) {
                    _openSubmission();
                  }
                },
                onOpenSubmission: _openSubmission,
              ),
            )
          : PopScope(
              canPop: controller.step == StudyStep.subjects,
              onPopInvokedWithResult: (didPop, result) {
                if (!didPop) _back();
              },
              child: Scaffold(
                body: SafeArea(
                  child: Center(
                    child: Container(
                      constraints: const BoxConstraints(maxWidth: 390),
                      decoration: const BoxDecoration(
                        border: Border.symmetric(
                          vertical: BorderSide(color: AppColors.border),
                        ),
                      ),
                      child: Column(
                        children: [
                          _header(),
                          Expanded(
                            child: SingleChildScrollView(
                              key: ValueKey(controller.step),
                              padding: const EdgeInsets.fromLTRB(
                                20,
                                20,
                                20,
                                28,
                              ),
                              child: _content(),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            ),
    );
  }

  Widget _header() => AppPageHeader(
    title: '공부해야 강해짐',
    trailing: AppBadge(
      widget.repository.isDemo ? '학습 미리보기' : '학습',
      tone: AppTone.progress,
    ),
  );

  Widget _content() => switch (controller.step) {
    StudyStep.subjects => _stack([
      if (widget.repository.isDemo)
        LoadPreviewControls(load: widget.repository.subjectLoad),
      if (widget.repository.subjectLoad.phase == PreviewLoadPhase.ready)
        _subjects()
      else
        LoadPreviewPanel(load: widget.repository.subjectLoad),
    ]),
    StudyStep.units => _units(),
    StudyStep.ready => _ready(),
    StudyStep.timer => _timer(),
    StudyStep.complete => _complete(),
  };

  Widget _stack(List<Widget> children) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 12,
    children: children,
  );

  Widget _title(String title, String subtitle) => _stack([
    Text(title, style: Theme.of(context).textTheme.headlineSmall),
    Text(
      subtitle,
      style: const TextStyle(fontSize: 14, color: AppColors.muted),
    ),
  ]);

  Widget _backButton({String label = '뒤로'}) => Align(
    alignment: Alignment.centerLeft,
    child: TextButton.icon(
      onPressed: controller.saving ? null : _back,
      style: TextButton.styleFrom(
        padding: EdgeInsets.zero,
        foregroundColor: AppColors.text,
      ),
      icon: const Icon(Icons.arrow_back, size: 18),
      label: Text(label),
    ),
  );

  Widget _subjects() => _stack([
    OutlinedButton(
      onPressed: () => openHistory(context, widget.repository),
      child: const Text('학습 기록 보기'),
    ),
    _title('학습 과목 선택', '고등학교 수학 과목을 선택해주세요.'),
    Text('고등학교', style: Theme.of(context).textTheme.titleMedium),
    for (final subject in controller.subjects)
      OutlinedButton(
        onPressed: () => controller.selectSubject(subject),
        child: Text(subject.name),
      ),
    const SizedBox(height: 6),
    Text(
      widget.repository.isDemo
          ? '과목·단원은 화면 확인용 예시입니다.'
          : '현재 서버는 단원 하나를 저장합니다.',
      style: TextStyle(fontSize: 12),
    ),
  ]);

  Widget _units() => _stack([
    _backButton(),
    _title('학습 단원 선택', '${controller.subject!.name} · 여러 단원을 선택할 수 있어요.'),
    SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: Row(
        spacing: 6,
        children: [
          for (final subject in controller.subjects)
            ChoiceChip(
              label: Text(subject.name),
              selected: subject.id == controller.subject!.id,
              selectedColor: AppColors.selected,
              onSelected: (_) => controller.selectSubject(subject),
            ),
        ],
      ),
    ),
    OutlinedButton(
      onPressed: controller.back,
      child: const Text('전체 과목 보기  ›'),
    ),
    Text('학습할 단원 · 복수 선택', style: Theme.of(context).textTheme.titleMedium),
    for (final unit in controller.subject!.units)
      _panel(
        selected: controller.selectedUnits.any(
          (selected) => selected.id == unit.id,
        ),
        padding: EdgeInsets.zero,
        child: CheckboxListTile(
          value: controller.selectedUnits.any(
            (selected) => selected.id == unit.id,
          ),
          onChanged: (_) => controller.toggleUnit(unit),
          controlAffinity: ListTileControlAffinity.leading,
          contentPadding: const EdgeInsets.symmetric(
            horizontal: 12,
            vertical: 8,
          ),
          title: Text(
            unit.name,
            style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
          ),
          subtitle: Text(
            controller.selectedUnits.any((selected) => selected.id == unit.id)
                ? '선택됨'
                : '눌러서 추가 선택',
            style: const TextStyle(fontSize: 12),
          ),
        ),
      ),
    Text('선택한 단원 ${controller.selectedUnits.length}개'),
    FilledButton(
      onPressed: controller.selectedUnits.isEmpty ? null : controller.prepare,
      child: Text(
        controller.selectedUnits.isEmpty
            ? '단원을 1개 이상 선택해주세요'
            : '${controller.selectedUnits.length}개 단원 선택 완료',
      ),
    ),
  ]);

  Widget _ready() => _stack([
    _backButton(),
    if (controller.error != null) Text(controller.error!),
    _title(
      widget.directSubmission ? '풀이 올리기' : '학습 시작',
      widget.directSubmission
          ? '시간을 측정하지 않고 공부한 사진·PDF를 제출해요.'
          : '타이머로 공부한 시간을 기록해요.',
    ),
    _selectionPanel(),
    if (widget.directSubmission) ...[
      FilledButton(
        onPressed: controller.saving ? null : _submitWithoutTimer,
        child: Text(controller.saving ? '제출 준비 중…' : '사진·PDF 첨부하기'),
      ),
      const Text('기록에는 ‘시간 측정 안 함’으로 표시해요.'),
    ] else ...[
      _panel(
        child: _stack([
          Text('목표 시간 · 선택', style: Theme.of(context).textTheme.titleMedium),
          const Text('설정하지 않아도 학습을 시작할 수 있어요.'),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              for (final minutes in <int?>[null, 15, 25, 50])
                ChoiceChip(
                  label: Text(minutes == null ? '설정 안 함' : '$minutes분'),
                  selected:
                      !controller.customGoal &&
                      controller.goalMinutes == minutes,
                  onSelected: controller.saving
                      ? null
                      : (_) => controller.setGoal(minutes),
                ),
              ChoiceChip(
                label: const Text('직접 설정'),
                selected: controller.customGoal,
                onSelected: controller.saving
                    ? null
                    : (_) {
                        if (!controller.customGoal) {
                          controller.selectCustomGoal();
                        }
                      },
              ),
            ],
          ),
          if (controller.customGoal)
            TextFormField(
              key: const ValueKey('custom-goal-minutes'),
              initialValue: controller.customGoalText,
              keyboardType: TextInputType.number,
              inputFormatters: [
                FilteringTextInputFormatter.digitsOnly,
                LengthLimitingTextInputFormatter(4),
              ],
              enabled: !controller.saving,
              decoration: InputDecoration(
                labelText: '목표 시간',
                suffixText: '분',
                hintText: '1~1440분',
                errorText: controller.validGoal ? null : '1~1440분 사이로 입력해주세요.',
              ),
              onChanged: controller.setCustomGoal,
            ),
          const Text(
            '목표 시간에 도달해도 직접 종료할 때까지 계속 측정해요.',
            style: TextStyle(fontSize: 12),
          ),
        ]),
      ),
      FilledButton(
        onPressed: controller.saving || !controller.validGoal
            ? null
            : controller.start,
        child: const Text('타이머로 학습 시작'),
      ),
    ],
  ]);

  Future<void> _submitWithoutTimer() async {
    final saved = await controller.prepareSubmissionWithoutTimer();
    if (!saved || !mounted) return;
    await Navigator.push(
      context,
      MaterialPageRoute<void>(
        settings: const RouteSettings(name: 'submission-editor'),
        builder: (_) => SubmissionForm(
          repository: widget.repository,
          session: controller.result!,
          sharedPdf: widget.sharedPdf,
        ),
      ),
    );
  }

  void _openSubmission() {
    final session = controller.result!;
    final record = widget.repository.submissions.forSession(session.id);
    Navigator.push(
      context,
      MaterialPageRoute<void>(
        settings: RouteSettings(
          name: record == null ? 'submission-editor' : 'record-detail',
        ),
        builder: (_) => record == null
            ? SubmissionForm(
                repository: widget.repository,
                session: session,
                sharedPdf: widget.sharedPdf,
              )
            : RecordPage(repository: widget.repository, id: record.id),
      ),
    );
  }

  Widget _selectionPanel() => _panel(
    child: _stack([
      Text('선택한 학습 단원', style: Theme.of(context).textTheme.titleMedium),
      Text(controller.subject!.name),
      for (final unit in controller.selectedUnits) Text(unit.name),
    ]),
  );

  Widget _timer() {
    final elapsed = controller.studyDuration;
    final goal = controller.goalMinutes;
    final reached = goal != null && elapsed >= Duration(minutes: goal);
    return _stack([
      _backButton(label: '학습 마치기'),
      Center(
        child: Text(
          controller.subject!.name,
          style: Theme.of(context).textTheme.titleMedium,
        ),
      ),
      Center(
        child: Text(
          controller.selectedUnits.map((unit) => unit.name).join(' · '),
          textAlign: TextAlign.center,
        ),
      ),
      _panel(
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 174),
          child: Center(
            child: _stack([
              Text(
                controller.isRunning ? '지금, 차근차근 공부하는 중' : '잠시 쉬어가도 괜찮아요',
                textAlign: TextAlign.center,
                style: Theme.of(context).textTheme.titleMedium,
              ),
              Text(
                controller.isRunning ? '학습 중' : '일시정지 중',
                textAlign: TextAlign.center,
              ),
              if (goal != null) ...[
                LinearProgressIndicator(
                  value:
                      (elapsed.inMilliseconds /
                              Duration(minutes: goal).inMilliseconds)
                          .clamp(0.0, 1.0),
                ),
                Text(
                  reached ? '목표 시간을 달성했어요! 더 공부해도 좋아요.' : '목표 $goal분',
                  textAlign: TextAlign.center,
                ),
              ],
            ]),
          ),
        ),
      ),
      FittedBox(
        fit: BoxFit.scaleDown,
        child: Text(
          formatStudyTime(elapsed),
          key: const Key('study-time'),
          style: const TextStyle(
            fontSize: 42,
            fontWeight: FontWeight.bold,
            color: AppColors.text,
            fontFeatures: [FontFeature.tabularFigures()],
          ),
        ),
      ),
      const Text('학습 시간 · 일시정지 시간 제외', textAlign: TextAlign.center),
      const SizedBox(height: 6),
      OutlinedButton(
        onPressed: controller.saving ? null : controller.pauseOrResume,
        child: Text(controller.isRunning ? '일시정지' : '학습 재개'),
      ),
      FilledButton(
        onPressed: controller.saving ? null : _confirmFinish,
        child: Text(controller.saving ? '학습 내용 저장 중…' : '학습 종료'),
      ),
      if (controller.error != null)
        Text(
          controller.error!,
          style: TextStyle(color: Theme.of(context).colorScheme.error),
        ),
      const Text(
        '다른 탭을 보는 동안에도 시간이 흐릅니다. 쉴 때는 일시정지를 눌러주세요.',
        style: TextStyle(fontSize: 12),
      ),
    ]);
  }

  Widget _complete() {
    final result = controller.result!;
    final submitted =
        widget.repository.submissions.forSession(result.id) != null;
    return _stack([
      _title(
        result.timeMeasured ? '공부 타이머 종료' : '풀이 제출 준비',
        '${result.subject.name} · ${result.units.map((unit) => unit.name).join(' · ')}',
      ),
      const SizedBox(height: 4),
      _panel(
        child: _stack([
          _summaryRow(
            '학습 시간',
            result.timeMeasured
                ? formatStudyTime(result.studyDuration)
                : '시간 측정 안 함',
          ),
          if (result.timeMeasured)
            _summaryRow('일시정지 시간', formatStudyTime(result.pausedDuration)),
          if (result.timeMeasured)
            _summaryRow('전체 경과 시간', formatStudyTime(result.totalDuration)),
          _summaryRow(
            '목표 시간',
            result.goalMinutes == null ? '설정 안 함' : '${result.goalMinutes}분',
          ),
        ]),
      ),
      _panel(
        child: _stack([
          Text(
            '오늘 공부한 내용을 남겼어요',
            style: Theme.of(context).textTheme.titleMedium,
          ),
          Text(
            widget.repository.isDemo
                ? '이 화면의 학습 내용은 앱을 열어 둔 동안만 유지됩니다. 새로고침하거나 앱을 다시 시작하면 사라져요.'
                : '서버에 학습을 저장했어요. 제출한 풀이는 기록에서 다시 확인할 수 있어요.',
          ),
        ]),
      ),
      const SizedBox(height: 4),
      Text(
        widget.repository.isDemo
            ? '공부한 내용과 사진·PDF를 남기고 예시 평가를 확인해보세요.'
            : '공부한 사진·PDF를 제출하고 평가를 받아보세요.',
      ),
      FilledButton(
        onPressed: () {
          final record = widget.repository.submissions.forSession(result.id);
          Navigator.push(
            context,
            MaterialPageRoute<void>(
              settings: RouteSettings(
                name: record == null ? 'submission-editor' : 'record-detail',
              ),
              builder: (_) => record == null
                  ? SubmissionForm(
                      repository: widget.repository,
                      session: result,
                      sharedPdf: widget.sharedPdf,
                    )
                  : RecordPage(repository: widget.repository, id: record.id),
            ),
          );
        },
        child: Text(submitted ? '제출한 산출물 보기' : '산출물 제출하기'),
      ),
      OutlinedButton(
        onPressed: controller.newStudy,
        child: const Text('새 학습 시작'),
      ),
    ]);
  }

  Widget _summaryRow(String label, String value) => Row(
    children: [
      Expanded(child: Text(label)),
      const SizedBox(width: 8),
      Flexible(
        child: Text(
          value,
          textAlign: TextAlign.end,
          style: const TextStyle(
            fontWeight: FontWeight.w600,
            color: AppColors.text,
          ),
        ),
      ),
    ],
  );

  Widget _panel({
    required Widget child,
    EdgeInsets padding = const EdgeInsets.all(20),
    bool selected = false,
  }) => AppCard(padding: padding, selected: selected, child: child);
}
