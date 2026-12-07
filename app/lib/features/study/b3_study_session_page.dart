import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../data/study_repository.dart';
import '../../theme/app_theme.dart';
import '../../theme/b3_components.dart';
import '../../theme/b3_layout.dart';
import 'study_controller.dart';

class B3StudySessionPage extends StatelessWidget {
  const B3StudySessionPage({
    super.key,
    required this.repository,
    required this.controller,
    required this.onBack,
    required this.onFinishAndUpload,
    required this.onUpload,
    required this.onOpenSubmission,
    this.directSubmission = false,
  });
  final StudyRepository repository;
  final StudyController controller;
  final VoidCallback onBack, onFinishAndUpload, onUpload, onOpenSubmission;
  final bool directSubmission;

  Widget get selection => B3Card(
    selected: true,
    child: b3Stack([
      Text(
        controller.subject!.name,
        style: const TextStyle(
          fontSize: 18,
          fontWeight: FontWeight.w700,
          color: AppColors.accent,
        ),
      ),
      Text(
        controller.selectedUnits.map((u) => u.name).join(' · '),
        style: const TextStyle(color: AppColors.muted),
      ),
    ], spacing: 6),
  );

  @override
  Widget build(BuildContext context) {
    if (controller.step == StudyStep.timer) return _timer(context);
    if (controller.step == StudyStep.complete) return _complete(context);
    return B3Page(
      title: directSubmission ? '풀이 올리기' : '타이머 준비',
      onBack: onBack,
      footer: [
        B3Button(
          label: controller.saving
              ? '학습 준비 중…'
              : directSubmission
              ? '사진·PDF 첨부하기'
              : '공부 시작하기',
          radius: 18,
          onPressed:
              controller.saving || (!directSubmission && !controller.validGoal)
              ? null
              : directSubmission
              ? onUpload
              : controller.start,
        ),
        if (!directSubmission)
          b3Link('시간 측정 없이 풀이 올리기 ›', controller.saving ? null : onUpload),
      ],
      child: b3Stack([
        b3Heading(directSubmission ? '공부한 풀이를 올려봐요' : '얼마나 집중해볼까요?'),
        selection,
        if (controller.error != null)
          Text(
            controller.error!,
            style: const TextStyle(color: AppColors.error),
          ),
        if (directSubmission) ...[
          const B3Speech('사진이나 PDF를 준비해줘!\n시간을 재지 않아도 괜찮아.'),
          if (controller.saving) const LinearProgressIndicator(),
        ] else ...[
          b3Section('목표 시간'),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final minutes in <int?>[null, 15, 25, 50])
                ChoiceChip(
                  label: Text(minutes == null ? '설정 안 함' : '$minutes분'),
                  backgroundColor: AppColors.selected,
                  selectedColor: AppColors.selected,
                  selected:
                      !controller.customGoal &&
                      controller.goalMinutes == minutes,
                  onSelected: controller.saving
                      ? null
                      : (_) => controller.setGoal(minutes),
                  shape: const StadiumBorder(),
                  side: BorderSide.none,
                  visualDensity: VisualDensity.compact,
                  labelStyle: const TextStyle(
                    fontSize: 12,
                    color: AppColors.accent,
                  ),
                ),
            ],
          ),
          B3Card(
            onTap: controller.saving ? null : controller.selectCustomGoal,
            child: b3Stack([
              b3Section('직접 설정하기 ›'),
              b3Caption('1~1440분 사이에서 정해요.'),
            ], spacing: 6),
          ),
          if (controller.customGoal)
            TextFormField(
              key: const Key('custom-goal-minutes'),
              initialValue: controller.customGoalText,
              enabled: !controller.saving,
              keyboardType: TextInputType.number,
              inputFormatters: [
                FilteringTextInputFormatter.digitsOnly,
                LengthLimitingTextInputFormatter(4),
              ],
              decoration: InputDecoration(
                labelText: '목표 시간',
                suffixText: '분',
                hintText: '1~1440',
                errorText: controller.validGoal ? null : '1~1440분 사이로 입력해주세요.',
              ),
              onChanged: controller.setCustomGoal,
            ),
          b3Caption('목표를 넘겨도 직접 마칠 때까지 기록해요.'),
        ],
      ], spacing: 14),
    );
  }

  Widget _timer(BuildContext context) {
    final duration = controller.studyDuration;
    final minutes = controller.goalMinutes;
    final progress = minutes == null
        ? null
        : (duration.inMilliseconds / (minutes * 60000)).clamp(0.0, 1.0);
    final time = duration.inHours > 0
        ? formatStudyTime(duration)
        : '${duration.inMinutes.toString().padLeft(2, '0')}:${(duration.inSeconds % 60).toString().padLeft(2, '0')}';
    return B3Page(
      title: '공부하기',
      onBack: onBack,
      footer: [
        B3Button(
          label: controller.saving ? '학습 저장 중…' : '공부 마치고 풀이 올리기',
          radius: 18,
          onPressed: controller.saving ? null : onFinishAndUpload,
        ),
        Center(
          child: TextButton.icon(
            onPressed: controller.saving ? null : controller.pauseOrResume,
            icon: Icon(
              controller.isRunning ? Icons.pause : Icons.play_arrow,
              size: 18,
            ),
            label: Text(controller.isRunning ? '일시정지' : '다시 시작'),
          ),
        ),
      ],
      child: b3Stack([
        const B3Steps(1),
        Text(
          controller.isRunning ? '지금은 나에게 집중' : '잠깐 쉬어가도 괜찮아',
          textAlign: TextAlign.center,
          style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w700),
        ),
        Text(
          '${controller.subject!.name} · ${controller.selectedUnits.map((u) => u.name).join(' · ')}',
          textAlign: TextAlign.center,
          style: const TextStyle(color: AppColors.muted),
        ),
        const Center(child: Gonggang(size: 118, pose: 'study')),
        FittedBox(
          fit: BoxFit.scaleDown,
          child: Text(
            time,
            key: const Key('study-time'),
            style: const TextStyle(
              fontSize: 58,
              fontWeight: FontWeight.w700,
              height: 1.15,
              fontFeatures: [FontFeature.tabularFigures()],
            ),
          ),
        ),
        const Text(
          '차근차근, 잘하고 있어!',
          textAlign: TextAlign.center,
          style: TextStyle(
            color: AppColors.accent,
            fontWeight: FontWeight.w700,
          ),
        ),
        if (progress != null) ...[
          Row(
            children: [
              Expanded(child: b3Caption('목표 $minutes분')),
              Text(
                '${(progress * 100).round()}%',
                style: const TextStyle(fontWeight: FontWeight.w700),
              ),
            ],
          ),
          ClipRRect(
            borderRadius: BorderRadius.circular(12),
            child: LinearProgressIndicator(
              value: progress,
              minHeight: 12,
              color: AppColors.action,
              backgroundColor: AppColors.border,
            ),
          ),
        ] else
          b3Caption('목표 시간 없이 공부 중이에요.'),
        B3Card(
          color: const Color(0xFFF8FAF5),
          child: b3Stack([
            const Text('쉬고 싶을 땐 잠깐 멈춰도 괜찮아.'),
            b3Caption('목표를 넘겨도 학습 시간은 계속 기록돼요.'),
          ], spacing: 4),
        ),
        if (controller.error != null)
          Text(
            controller.error!,
            style: const TextStyle(color: AppColors.error),
          ),
      ]),
    );
  }

  Widget _complete(BuildContext context) {
    final session = controller.result!;
    final submitted = repository.submissions.forSession(session.id) != null;
    return B3Page(
      title: '공부 마무리',
      onBack: onBack,
      footer: [
        B3Button(
          label: submitted ? '제출한 풀이 확인하기' : '풀이 올리기',
          onPressed: onOpenSubmission,
          radius: 18,
        ),
        b3Link('새 학습 시작하기 ›', controller.newStudy),
      ],
      child: b3Stack([
        const B3Steps(1),
        b3Heading('오늘도 수고했어요!'),
        const Center(child: Gonggang(size: 126, pose: 'history')),
        selection,
        B3Card(
          child: b3Stack([
            b3Section(
              session.timeMeasured
                  ? formatStudyTime(session.studyDuration)
                  : '시간 측정 안 함',
            ),
            b3Caption(
              session.timeMeasured
                  ? '집중한 시간 · 일시정지 ${formatStudyTime(session.pausedDuration)}'
                  : '시간을 측정하지 않은 학습이에요.',
            ),
          ], spacing: 6),
        ),
        b3Caption(
          repository.isDemo
              ? '예시 모드 · 기록은 메모리에 보관해요.'
              : '학습을 저장했어요. 제출한 풀이는 기록에서 다시 볼 수 있어요.',
        ),
      ]),
    );
  }
}
