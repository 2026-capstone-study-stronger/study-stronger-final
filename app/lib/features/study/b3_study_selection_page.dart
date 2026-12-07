import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../data/preview_load.dart';
import '../../data/study_repository.dart';
import '../../models/study.dart';
import '../../theme/app_theme.dart';
import '../../theme/b3_components.dart';
import '../submissions/load_preview_widgets.dart';
import 'study_controller.dart';

/// B3 01 / 01-A. Course and unit identities always come from the repository.
class B3StudySelectionPage extends StatelessWidget {
  const B3StudySelectionPage({
    super.key,
    required this.repository,
    required this.controller,
    required this.onBack,
    this.onContinue,
  });
  final StudyRepository repository;
  final StudyController controller;
  final VoidCallback onBack;
  final VoidCallback? onContinue;

  @override
  Widget build(BuildContext context) => Scaffold(
    body: Column(
      children: [
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
          child: Row(
            children: [
              IconButton(
                tooltip: '홈으로 돌아가기',
                onPressed: onBack,
                icon: const B3Icon('arrow-left'),
              ),
              const Expanded(
                child: Text(
                  '과목·단원 선택',
                  style: TextStyle(
                    fontSize: 18,
                    height: 1.5,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
            ],
          ),
        ),
        Expanded(
          child: SingleChildScrollView(
            padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 12,
              children: [
                const Text(
                  '무엇을 공부할까요?',
                  style: TextStyle(
                    fontSize: 24,
                    height: 1.5,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                if (repository.subjectLoad.phase != PreviewLoadPhase.ready)
                  LoadPreviewPanel(load: repository.subjectLoad)
                else ...[
                  const Text(
                    '과목',
                    style: TextStyle(
                      fontSize: 12,
                      height: 1.5,
                      color: AppColors.muted,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                  _SubjectDropdown(
                    subjects: controller.subjects,
                    selected: controller.subject,
                    onSelected: controller.selectSubject,
                  ),
                  const Text(
                    '단원 선택',
                    style: TextStyle(
                      fontSize: 18,
                      height: 1.5,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  if (controller.subject == null)
                    const Padding(
                      padding: EdgeInsets.symmetric(vertical: 16),
                      child: Text(
                        '과목을 선택하면 단원을 볼 수 있어요.',
                        style: TextStyle(color: AppColors.muted),
                      ),
                    )
                  else if (controller.subject!.units.isEmpty)
                    const Text('선택할 수 있는 단원이 없어요. 다른 과목을 선택해주세요.')
                  else
                    Material(
                      color: Colors.white,
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(22),
                        side: const BorderSide(
                          color: AppColors.border,
                          width: 2,
                        ),
                      ),
                      clipBehavior: Clip.antiAlias,
                      child: Column(
                        children: [
                          for (
                            var i = 0;
                            i < controller.subject!.units.length;
                            i++
                          ) ...[
                            if (i > 0)
                              const Divider(
                                height: 1,
                                thickness: 1,
                                color: AppColors.border,
                              ),
                            _UnitRow(
                              unit: controller.subject!.units[i],
                              selected: controller.selectedUnits.contains(
                                controller.subject!.units[i],
                              ),
                              onTap: () => controller.toggleUnit(
                                controller.subject!.units[i],
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                  Text(
                    repository.isDemo
                        ? '과목을 바꾸면 단원을 다시 선택해요.'
                        : '과목을 바꾸면 단원을 다시 선택해요. 단원은 하나 선택할 수 있어요.',
                    style: const TextStyle(
                      fontSize: 12,
                      height: 1.5,
                      color: AppColors.muted,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ],
              ],
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(24, 8, 24, 42),
          child: B3Button(
            key: const Key('study-selection-continue'),
            radius: 18,
            label: '이 단원으로 계속하기',
            onPressed:
                controller.selectedUnits.isEmpty ||
                    repository.subjectLoad.phase != PreviewLoadPhase.ready
                ? null
                : onContinue ?? controller.prepare,
          ),
        ),
      ],
    ),
  );
}

class _UnitRow extends StatelessWidget {
  const _UnitRow({
    required this.unit,
    required this.selected,
    required this.onTap,
  });
  final StudyUnit unit;
  final bool selected;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) => Semantics(
    checked: selected,
    button: true,
    label: unit.name,
    child: ExcludeSemantics(
      child: Material(
        color: selected ? AppColors.selected : Colors.transparent,
        child: InkWell(
          key: ValueKey('study-unit-${unit.id}'),
          onTap: onTap,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 64),
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Row(
                children: [
                  Expanded(
                    child: Text(
                      unit.name,
                      style: TextStyle(
                        fontSize: 14,
                        height: 1.5,
                        fontWeight: FontWeight.w700,
                        color: selected ? AppColors.accent : AppColors.text,
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  SizedBox(
                    width: 24,
                    child: Text(
                      selected ? '●' : '○',
                      textAlign: TextAlign.center,
                      style: TextStyle(
                        fontSize: 18,
                        height: 1.5,
                        color: selected ? AppColors.accent : AppColors.muted,
                      ),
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

/// Anchored, scrollable menu: never a bottom sheet and never wider than the field.
class _SubjectDropdown extends StatefulWidget {
  const _SubjectDropdown({
    required this.subjects,
    required this.selected,
    required this.onSelected,
  });
  final List<StudySubject> subjects;
  final StudySubject? selected;
  final ValueChanged<StudySubject> onSelected;
  @override
  State<_SubjectDropdown> createState() => _SubjectDropdownState();
}

class _SubjectDropdownState extends State<_SubjectDropdown> {
  final _portal = OverlayPortalController();
  final _link = LayerLink();
  final _fieldKey = GlobalKey();
  double _menuHeight = 300;
  bool _open = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final enabled = TickerMode.valuesOf(context).enabled;
    if (_open && !enabled) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _close();
      });
    }
  }

  void _close() {
    if (!_open) return;
    _portal.hide();
    setState(() => _open = false);
  }

  void _toggle() {
    if (_open) {
      _close();
      return;
    }
    final box = _fieldKey.currentContext!.findRenderObject()! as RenderBox;
    final bottom = box.localToGlobal(Offset(0, box.size.height)).dy;
    _menuHeight = math.max(
      48,
      math.min(380, MediaQuery.sizeOf(context).height - bottom - 192),
    );
    setState(() => _open = true);
    _portal.show();
  }

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) => OverlayPortal(
      controller: _portal,
      overlayChildBuilder: (context) => Stack(
        children: [
          Positioned.fill(
            child: GestureDetector(
              behavior: HitTestBehavior.opaque,
              onTap: _close,
              child: const ColoredBox(color: Colors.transparent),
            ),
          ),
          CompositedTransformFollower(
            link: _link,
            targetAnchor: Alignment.bottomLeft,
            followerAnchor: Alignment.topLeft,
            offset: const Offset(0, 6),
            showWhenUnlinked: false,
            child: SizedBox(
              width: constraints.maxWidth,
              child: CallbackShortcuts(
                bindings: {
                  const SingleActivator(LogicalKeyboardKey.escape): _close,
                },
                child: Material(
                  key: const Key('study-subject-menu'),
                  color: Colors.white,
                  elevation: 6,
                  shadowColor: const Color(0x2E1F3324),
                  surfaceTintColor: Colors.transparent,
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(14),
                    side: const BorderSide(color: AppColors.border),
                  ),
                  clipBehavior: Clip.antiAlias,
                  child: ConstrainedBox(
                    constraints: BoxConstraints(maxHeight: _menuHeight),
                    child: ListView.separated(
                      key: const Key('study-subject-menu-scroll'),
                      padding: const EdgeInsets.all(8),
                      shrinkWrap: true,
                      itemCount: widget.subjects.length,
                      separatorBuilder: (_, _) => const SizedBox(height: 4),
                      itemBuilder: (context, i) {
                        final subject = widget.subjects[i];
                        final selected = widget.selected?.id == subject.id;
                        return TextButton(
                          key: ValueKey('study-subject-${subject.id}'),
                          autofocus:
                              selected || (widget.selected == null && i == 0),
                          style: TextButton.styleFrom(
                            alignment: Alignment.centerLeft,
                            foregroundColor: AppColors.text,
                            backgroundColor: selected
                                ? AppColors.selected
                                : null,
                            minimumSize: const Size(double.infinity, 48),
                            padding: const EdgeInsets.all(12),
                            shape: RoundedRectangleBorder(
                              borderRadius: BorderRadius.circular(10),
                            ),
                          ),
                          onPressed: () {
                            _close();
                            widget.onSelected(subject);
                          },
                          child: Row(
                            children: [
                              Expanded(
                                child: Text(
                                  subject.name,
                                  style: const TextStyle(
                                    fontSize: 14,
                                    height: 1.5,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              ),
                              if (selected)
                                const SizedBox(
                                  width: 20,
                                  child: Text(
                                    '✓',
                                    style: TextStyle(color: AppColors.accent),
                                  ),
                                ),
                            ],
                          ),
                        );
                      },
                    ),
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
      child: CompositedTransformTarget(
        key: _fieldKey,
        link: _link,
        child: Semantics(
          button: true,
          expanded: _open,
          child: Material(
            color: Colors.white,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(22),
              side: const BorderSide(color: AppColors.border, width: 2),
            ),
            clipBehavior: Clip.antiAlias,
            child: InkWell(
              key: const Key('study-subject-selector'),
              onTap: widget.subjects.isEmpty ? null : _toggle,
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        widget.selected?.name ?? '과목을 선택해주세요',
                        style: const TextStyle(
                          fontSize: 18,
                          height: 1.5,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    const SizedBox(
                      width: 24,
                      child: Text(
                        '⌄',
                        style: TextStyle(
                          fontSize: 18,
                          height: 1.5,
                          color: AppColors.accent,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    ),
  );
}
