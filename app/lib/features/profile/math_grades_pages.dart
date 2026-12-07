import 'package:flutter/material.dart';
import 'package:flutter_svg/flutter_svg.dart';

import '../../data/math_grades_repository.dart';
import '../../models/math_grades.dart';
import '../../navigation/app_overlays.dart';
import '../../theme/app_theme.dart';
import '../../theme/b3_components.dart';
import '../../theme/b3_layout.dart';
import 'math_grades_controller.dart';

Widget _hero(String title, String subtitle) => Row(
  children: [
    const Gonggang(size: 64, pose: 'review'),
    const SizedBox(width: 12),
    Expanded(
      child: b3Stack([b3Section(title), b3Caption(subtitle)], spacing: 4),
    ),
  ],
);
Widget _card(String title, String description, {Color color = Colors.white}) =>
    B3Card(
      radius: 16,
      borderWidth: 1,
      color: color,
      child: b3Stack([
        b3Section(title),
        Text(
          description,
          style: const TextStyle(fontSize: 14, color: AppColors.muted),
        ),
      ], spacing: 8),
    );
Widget _preview(MathGradesRepository repository) => repository.isExample
    ? _card(
        '화면 예시 · 메모리 보관',
        '입력한 성적은 서버에 전송되지 않으며 이 실행에서만 유지돼요.',
        color: AppColors.warm,
      )
    : const SizedBox.shrink();

/// Embedded in the existing account page; no new tab or duplicate auth flow.
class MathGradesAccountSection extends StatefulWidget {
  const MathGradesAccountSection({super.key, required this.repository});
  final MathGradesRepository repository;
  @override
  State<MathGradesAccountSection> createState() => _MathGradesAccountState();
}

class _MathGradesAccountState extends State<MathGradesAccountSection> {
  late final c = MathGradesController(widget.repository)..load();
  @override
  void dispose() {
    c.dispose();
    super.dispose();
  }

  Future<void> _open() async {
    if (!c.ready || c.busy) return;
    if (c.original!.hasEditableGrades) {
      await Navigator.push<void>(
        context,
        MaterialPageRoute(
          builder: (_) => MathGradesOverviewPage(repository: widget.repository),
        ),
      );
    } else {
      final result = await Navigator.push<MathGradesEditResult>(
        context,
        mathGradesEditorRoute(widget.repository),
      );
      if (result?.grades != null && mounted) {
        await Navigator.push<void>(
          context,
          MaterialPageRoute(
            builder: (_) => MathGradesOverviewPage(
              repository: widget.repository,
              saved: result!.grades,
            ),
          ),
        );
      }
    }
    if (mounted) c.load();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: c,
    builder: (context, _) => b3Stack([
      _card(
        '수학 성적 · 선택',
        c.busy
            ? '성적을 불러오고 있어요.'
            : c.error ??
                  (c.original?.hasEditableGrades == true
                      ? [
                          for (final t in MathExamType.editable)
                            '${t.label}: ${c.original![t] == null ? '미입력' : '${c.original![t]!.grade}등급 / ${c.original![t]!.scale}등급제'}',
                        ].join('\n')
                      : '아직 입력한 성적이 없어요. 나중에 입력해도 괜찮아요.'),
        color: c.error == null ? Colors.white : AppColors.warm,
      ),
      if (c.busy) const LinearProgressIndicator(),
      B3Button(
        radius: 18,
        label: c.original?.hasEditableGrades == true
            ? '성적 보기·수정하기'
            : '수학 성적 입력하기',
        secondary: true,
        onPressed: c.ready && !c.busy ? _open : null,
      ),
      if (c.error != null)
        TextButton(
          onPressed: c.busy ? null : c.load,
          child: const Text('성적 연결 다시 확인'),
        ),
    ]),
  );
}

class MathGradesEditResult {
  const MathGradesEditResult({this.grades, this.skipped = false});
  final MathGrades? grades;
  final bool skipped;
}

Route<MathGradesEditResult> mathGradesEditorRoute(
  MathGradesRepository repository, {
  bool signup = false,
}) => MaterialPageRoute(
  settings: const RouteSettings(name: 'math-grades-editor'),
  builder: (_) => MathGradesEditorPage(repository: repository, signup: signup),
);

class MathGradesEditorPage extends StatefulWidget {
  const MathGradesEditorPage({
    super.key,
    required this.repository,
    this.signup = false,
  });
  final MathGradesRepository repository;
  final bool signup;
  @override
  State<MathGradesEditorPage> createState() => _MathGradesEditorState();
}

class _MathGradesEditorState extends State<MathGradesEditorPage> {
  late final c = MathGradesController(widget.repository)..load();
  MathExamType? picker;
  bool leaving = false, confirming = false;
  @override
  void dispose() {
    c.dispose();
    super.dispose();
  }

  void _close([MathGradesEditResult? result]) {
    setState(() => leaving = true);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) Navigator.pop(context, result);
    });
  }

  Future<void> _leave({bool skip = false}) async {
    if ((c.busy && c.pending) || confirming) return;
    if (c.dirty) {
      confirming = true;
      final accepted = await showDialog<bool>(
        context: context,
        builder: (ctx) => AppAlertDialog(
          title: const Text('저장하지 않고 나갈까요?'),
          content: Text(
            c.pending
                ? '저장 여부를 아직 확인하지 못했어요. 먼저 결과를 확인하는 것을 권해요. 나가면 이 화면의 입력은 사라져요.'
                : '아직 저장하지 않은 변경 사항이 있어요. 나가면 수정한 내용이 사라져요.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx, false),
              child: const Text('계속 수정'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('저장 않고 나가기'),
            ),
          ],
        ),
      );
      confirming = false;
      if (!mounted || accepted != true) return;
    }
    if (mounted) {
      _close(skip ? const MathGradesEditResult(skipped: true) : null);
    }
  }

  Future<void> _save() async {
    if (c.busy || confirming) return;
    FocusScope.of(context).unfocus();
    if (!c.pending && c.deletions.isNotEmpty) {
      confirming = true;
      final names = c.deletions.map((t) => t.label).join('·');
      final accepted = await showDialog<bool>(
        context: context,
        builder: (ctx) => AppAlertDialog(
          title: Text('$names 성적을 삭제할까요?'),
          content: Text('$names 성적만 삭제돼요. 선택하지 않은 종류의 성적은 유지돼요.'),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx, false),
              child: const Text('계속 수정'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('삭제하고 저장'),
            ),
          ],
        ),
      );
      confirming = false;
      if (!mounted || accepted != true) return;
    }
    final result = await c.save();
    if (mounted && result != null) _close(MathGradesEditResult(grades: result));
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: c,
    builder: (context, _) => PopScope(
      canPop: leaving || (!c.dirty && !(c.busy && c.pending)),
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) _leave();
      },
      child: B3Page(
        title: widget.signup ? '수학 성적 · 선택' : '수학 성적',
        onBack: _leave,
        footerMinHeight: 84,
        footer: [
          B3Button(
            radius: 18,
            label: c.busy
                ? c.pending
                      ? '저장 중…'
                      : '불러오는 중…'
                : c.pending
                ? '저장 확인 후 다시 시도'
                : widget.signup
                ? '입력하고 계속하기'
                : '저장하기',
            onPressed: c.ready && !c.busy && (c.dirty || c.pending)
                ? _save
                : null,
          ),
          if (widget.signup)
            B3Button(
              radius: 18,
              label: '나중에 입력하기',
              secondary: true,
              onPressed: c.busy ? null : () => _leave(skip: true),
            ),
          if (c.pending && !c.busy) b3Caption('원래 전송 내용의 저장 여부를 먼저 확인해요.'),
        ],
        child: b3Stack([
          if (widget.repository.isExample) _preview(widget.repository),
          if (widget.signup)
            _hero('성적은 나중에\n입력해도 괜찮아요', '입력할 성적만 켜주세요.')
          else if (!c.ready && c.busy)
            _hero('성적을 불러오고 있어요', '잠시만 기다려주세요.')
          else ...[
            b3Section('입력할 성적을 골라주세요'),
            b3Caption('원래 받은 등급 그대로 입력해요.\n시험일은 몰라도 괜찮아요.'),
          ],
          if (c.error != null)
            _card(
              c.unavailable ? '수학 성적 연결 준비 중' : '성적을 확인하지 못했어요',
              c.error!,
              color: AppColors.warm,
            ),
          if (!c.ready) ...[
            for (final t in MathExamType.editable)
              _card(
                '${t.label} 성적',
                c.busy ? '불러오는 중…' : '아직 저장된 성적을 확인하지 못했어요.',
              ),
            if (c.busy)
              const LinearProgressIndicator()
            else
              TextButton(onPressed: c.load, child: const Text('다시 불러오기')),
          ] else ...[
            if (c.deletions.isNotEmpty)
              _card(
                '저장하면 선택한 성적만 삭제돼요',
                '다른 종류의 성적은 유지돼요.',
                color: AppColors.warm,
              ),
            for (final t in MathExamType.editable) _gradeCard(t),
            b3Caption(
              widget.signup
                  ? '둘 중 하나만 입력해도 괜찮아요.\n등급은 자동으로 선택하지 않아요.'
                  : '내신과 모의고사는 따로 저장돼요.',
            ),
          ],
        ], spacing: 12),
      ),
    ),
  );

  Widget _gradeCard(MathExamType type) {
    final d = c.drafts[type]!;
    final errors = c.showErrors ? c.errors(type) : <String, String>{};
    return B3Card(
      radius: 16,
      borderWidth: 1,
      child: b3Stack([
        Row(
          children: [
            Expanded(child: b3Section('${type.label} 성적')),
            const SizedBox(width: 8),
            Text(
              d.enabled ? '입력함' : '미입력',
              style: const TextStyle(fontSize: 12, color: AppColors.accent),
            ),
            const SizedBox(width: 8),
            Semantics(
              label: '${type.label} 성적 입력',
              toggled: d.enabled,
              enabled: c.editable,
              child: ExcludeSemantics(
                child: InkWell(
                  key: ValueKey('math-enable-${type.code}'),
                  onTap: c.editable
                      ? () {
                          c.enable(type, !d.enabled);
                          setState(() => picker = null);
                        }
                      : null,
                  borderRadius: BorderRadius.circular(16),
                  child: SizedBox(
                    width: 44,
                    height: 48,
                    child: Center(
                      child: Opacity(
                        opacity: c.editable ? 1 : .5,
                        child: SvgPicture.asset(
                          'assets/icons/math-grade-switch-${d.enabled ? 'on' : 'off'}.svg',
                          width: 44,
                          height: 26,
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
        if (!d.enabled)
          b3Caption(
            c.original![type] != null
                ? '저장하면 ${type.label} 성적만 삭제돼요.'
                : type == MathExamType.school
                ? '내신 5·9등급제 중 선택할 수 있어요.'
                : '모의고사는 9등급제로 입력해요.',
          )
        else ...[
          if (type == MathExamType.school)
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (final scale in [5, 9]) ...[
                  if (scale == 9) const SizedBox(width: 8),
                  Expanded(
                    child: Semantics(
                      selected: d.scale == scale,
                      button: true,
                      child: B3Card(
                        radius: 16,
                        borderWidth: 1,
                        color: d.scale == scale
                            ? AppColors.selected
                            : Colors.white,
                        borderColor: d.scale == scale
                            ? AppColors.accent
                            : AppColors.border,
                        padding: const EdgeInsets.all(12),
                        onTap: c.editable
                            ? () {
                                c.scale(type, scale);
                                setState(() => picker = null);
                              }
                            : null,
                        child: Text(
                          '${d.scale == scale ? '✓' : '○'}  $scale등급제',
                          style: const TextStyle(
                            fontSize: 14,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ),
                  ),
                ],
              ],
            ),
          if (errors['scale'] != null) _error(errors['scale']!),
          B3Card(
            key: ValueKey('math-grade-${type.code}'),
            radius: 16,
            borderWidth: 1,
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
            onTap: c.editable && d.scale != null
                ? () => setState(() => picker = picker == type ? null : type)
                : null,
            child: Semantics(
              button: true,
              label: '${type.label} 수학 등급 선택',
              child: Row(
                children: [
                  Flexible(
                    child: b3Caption(
                      type == MathExamType.mock ? '등급 · 9등급제' : '수학 등급',
                    ),
                  ),
                  const SizedBox(width: 16),
                  Expanded(
                    flex: 2,
                    child: Text(
                      '${d.grade == null ? '등급 선택' : '${d.grade}등급'} ${picker == type ? '⌃' : '⌄'}',
                      style: const TextStyle(
                        fontSize: 14,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
          if (errors['grade'] != null) _error(errors['grade']!),
          if (picker == type && d.scale != null)
            B3Card(
              radius: 16,
              borderWidth: 1,
              color: AppColors.selected,
              padding: const EdgeInsets.all(8),
              child: Column(
                spacing: 8,
                children: [
                  for (var row = 0; row < (d.scale! / 3).ceil(); row++)
                    Row(
                      children: [
                        for (var col = 0; col < 3; col++) ...[
                          if (col > 0) const SizedBox(width: 8),
                          Expanded(
                            child: row * 3 + col + 1 > d.scale!
                                ? const SizedBox.shrink()
                                : _gradeChoice(type, row * 3 + col + 1),
                          ),
                        ],
                      ],
                    ),
                ],
              ),
            ),
          B3Card(
            radius: 16,
            borderWidth: 1,
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.center,
              children: [
                const Flexible(
                  child: Text(
                    '시험일 · 선택',
                    style: TextStyle(fontSize: 12, color: AppColors.muted),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  flex: 2,
                  child: TextFormField(
                    key: ValueKey('math-date-${type.code}-${c.revision}'),
                    initialValue: d.date,
                    enabled: c.editable,
                    keyboardType: TextInputType.datetime,
                    style: const TextStyle(
                      fontSize: 14,
                      fontWeight: FontWeight.w700,
                    ),
                    decoration: const InputDecoration(
                      hintText: 'YYYY-MM-DD',
                      border: InputBorder.none,
                      enabledBorder: InputBorder.none,
                      disabledBorder: InputBorder.none,
                      focusedBorder: InputBorder.none,
                      contentPadding: EdgeInsets.symmetric(vertical: 8),
                    ),
                    onChanged: (value) => c.date(type, value),
                  ),
                ),
              ],
            ),
          ),
          if (errors['date'] != null) _error(errors['date']!),
          b3Caption('시험일은 모르면 비워두세요.'),
        ],
      ], spacing: 8),
    );
  }

  Widget _error(String value) =>
      Text(value, style: const TextStyle(color: AppColors.error, fontSize: 12));
  Widget _gradeChoice(MathExamType type, int grade) => ConstrainedBox(
    constraints: const BoxConstraints(minHeight: 48),
    child: B3Card(
      radius: 16,
      borderWidth: 1,
      padding: const EdgeInsets.all(8),
      onTap: c.editable
          ? () {
              c.grade(type, grade);
              setState(() => picker = null);
            }
          : null,
      child: Text(
        '$grade등급',
        style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w700),
      ),
    ),
  );
}

class MathGradesOverviewPage extends StatefulWidget {
  const MathGradesOverviewPage({
    super.key,
    required this.repository,
    this.saved,
  });
  final MathGradesRepository repository;
  final MathGrades? saved;
  @override
  State<MathGradesOverviewPage> createState() => _MathGradesOverviewState();
}

class _MathGradesOverviewState extends State<MathGradesOverviewPage> {
  late MathGrades? grades = widget.saved;
  late bool saved = widget.saved != null;
  bool busy = false;
  String? error;
  @override
  void initState() {
    super.initState();
    if (grades == null) _load();
  }

  Future<void> _load() async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      final value = await widget.repository.load();
      if (mounted) setState(() => grades = value);
    } catch (e) {
      if (mounted) setState(() => error = mathGradesError(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _edit() async {
    final result = await Navigator.push<MathGradesEditResult>(
      context,
      mathGradesEditorRoute(widget.repository),
    );
    if (mounted && result?.grades != null) {
      setState(() {
        grades = result!.grades;
        saved = true;
      });
    }
  }

  @override
  Widget build(BuildContext context) => B3Page(
    title: '수학 성적',
    footerMinHeight: 84,
    footer: [
      B3Button(
        radius: 18,
        label: '내 계정으로 돌아가기',
        secondary: true,
        onPressed: () => Navigator.pop(context),
      ),
    ],
    child: b3Stack([
      if (widget.repository.isExample) _preview(widget.repository),
      _hero(saved ? '각각 저장했어요' : '수학 성적을 확인해요', '내신과 모의고사는 따로 보관해요.'),
      if (busy) const LinearProgressIndicator(),
      if (error != null) ...[
        _card('성적을 확인하지 못했어요', error!, color: AppColors.warm),
        TextButton(onPressed: _load, child: const Text('다시 불러오기')),
      ] else if (grades != null) ...[
        for (final t in MathExamType.editable)
          _card(
            '${t.label} · ${grades![t] == null ? '미입력' : '${grades![t]!.grade}등급 / ${grades![t]!.scale}등급제'}',
            grades![t]?.examDate == null
                ? '시험일 미입력'
                : '시험일 ${grades![t]!.examDate}',
          ),
        b3Caption('각 종류의 가장 최근 성적 1건을 보여줘요.'),
        B3Button(
          radius: 18,
          label: '성적 수정하기',
          secondary: true,
          onPressed: busy ? null : _edit,
        ),
        _card('나중에 바꿔도 괜찮아요', '성적을 바꾸거나 삭제할 수 있어요.', color: AppColors.selected),
      ],
    ], spacing: 12),
  );
}
