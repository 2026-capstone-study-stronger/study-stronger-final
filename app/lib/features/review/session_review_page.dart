import 'package:flutter/material.dart';

import '../../data/api_study_repository.dart';
import '../../models/learning_context.dart';
import '../../theme/b3_components.dart';
import '../../theme/b3_layout.dart';
import '../practice/server_practice_pages.dart';
import 'immediate_review_panel.dart';
import 'session_review_controller.dart';

class SessionReviewPage extends StatefulWidget {
  const SessionReviewPage({super.key, required this.repository});
  final ApiStudyRepository repository;
  @override
  State<SessionReviewPage> createState() => _SessionReviewState();
}

class _SessionReviewState extends State<SessionReviewPage> {
  late final controller = SessionReviewController(widget.repository.learning);
  @override
  void initState() {
    super.initState();
    if (widget.repository.sessions.isNotEmpty) {
      controller.select(
        widget.repository.serverSessionId(widget.repository.sessions.first.id),
        ReviewDifficulty.all,
      );
    }
  }

  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  Future<void> _start() async {
    final run = await controller.start();
    if (!mounted || run == null) return;
    await Navigator.push<void>(
      context,
      MaterialPageRoute(
        builder: (_) => ServerPracticePage(
          repository: widget.repository.questionBank,
          questionId: run.items.first.question.id,
          run: run,
        ),
      ),
    );
    if (mounted) {
      await controller.reloadAfterRun();
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: controller,
    builder: (context, _) => B3Page(
      title: '문제로 복습하기',
      footer: widget.repository.sessions.isEmpty
          ? []
          : [
              B3Button(
                label: controller.busy
                    ? '확인 중…'
                    : controller.pendingWrite
                    ? '같은 요청으로 다시 확인'
                    : '복습 문제 시작하기',
                onPressed: controller.canStart ? _start : null,
              ),
              b3Caption('세션 복습은 연습이며 과목별 Rating에 반영하지 않아요.'),
            ],
      child: b3Stack([
        ImmediateReviewPanel(
          key: ObjectKey(widget.repository),
          repository: widget.repository.questionBank,
        ),
        b3Heading('어떤 학습을 복습할까요?'),
        if (widget.repository.sessions.isEmpty)
          const B3Card(
            child: Text('저장된 학습이 없어요. 공부한 자료를 제출하면 학습 범위를 확인할 수 있어요.'),
          )
        else ...[
          DropdownButtonFormField<String>(
            initialValue: controller.sessionId,
            isExpanded: true,
            decoration: const InputDecoration(labelText: '복습할 학습'),
            items: [
              for (final session in widget.repository.sessions)
                DropdownMenuItem(
                  value: widget.repository.serverSessionId(session.id),
                  child: Text(
                    '${session.startedAt.toString().split(' ').first} · ${session.subject.name} · ${session.units.map((u) => u.name).join(', ')}',
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
            ],
            onChanged: controller.busy || controller.pendingWrite
                ? null
                : (id) {
                    if (id != null) {
                      controller.select(id, controller.difficulty);
                    }
                  },
          ),
          DropdownButtonFormField<ReviewDifficulty>(
            initialValue: controller.difficulty,
            decoration: const InputDecoration(labelText: '문제 난이도'),
            items: [
              for (final level in ReviewDifficulty.values)
                DropdownMenuItem(
                  value: level,
                  child: Text(switch (level) {
                    ReviewDifficulty.all => '전체',
                    ReviewDifficulty.easy => '쉬움',
                    ReviewDifficulty.medium => '보통',
                    ReviewDifficulty.hard => '어려움',
                    ReviewDifficulty.unknown => '미정',
                  }),
                ),
            ],
            onChanged: controller.busy || controller.pendingWrite
                ? null
                : (level) {
                    if (level != null) {
                      controller.select(controller.sessionId!, level);
                    }
                  },
          ),
        ],
        if (controller.busy) const LinearProgressIndicator(),
        if (controller.error != null)
          B3Card(
            child: b3Stack([
              Text(controller.error!),
              if (!controller.pendingWrite)
                TextButton(
                  onPressed: controller.busy
                      ? null
                      : () => controller.select(
                          controller.sessionId!,
                          controller.difficulty,
                        ),
                  child: const Text('다시 불러오기'),
                ),
            ]),
          ),
        if (controller.context != null)
          B3Card(
            child: b3Stack([
              b3Section(
                controller.context!.status == 'NOT_CLASSIFIED'
                    ? '학습 범위 분류 대기 중'
                    : '학습 범위 조회 완료',
              ),
              Text('연결된 개념 ${controller.context!.conceptCount}개'),
              Text('제공 가능한 복습 문항 ${controller.candidates!.availableCount}개'),
              if (controller.candidates!.availableCount == 0)
                const Text('아직 제공할 문항이 없어요. 학습 범위 분류와 문항 검수가 완료되면 시작할 수 있어요.'),
              if (controller.candidates!.availableCount > 0)
                Text(
                  '이번에는 ${controller.candidates!.availableCount.clamp(1, 5)}문항을 풀어요. 답안을 제출하면 정답과 해설을 확인할 수 있어요.',
                ),
            ]),
          ),
        if (controller.pendingWrite && controller.error != null)
          b3Caption(
            '회차 생성 결과가 불확실해 선택을 유지해요. 같은 요청으로 확인하거나 문제 탭의 이전 풀이에서 확인해주세요.',
          ),
        if (!widget.repository.aiEvaluationAvailable)
          const B3Card(
            child: Text(
              '이 테스트 서버는 AI 평가 연결 전이에요. 회상 질문 생성·평가 검증은 AI 연결 후 진행해요.',
            ),
          ),
      ]),
    ),
  );
}
