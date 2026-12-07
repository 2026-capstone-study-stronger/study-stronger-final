import 'package:flutter/material.dart';

import '../../data/history_data.dart';
import '../../data/api_study_repository.dart';
import '../../data/study_repository.dart';
import '../../data/question_repository.dart';
import '../../models/submission.dart';
import '../../theme/app_theme.dart';
import '../../theme/b3_components.dart';
import '../../theme/b3_layout.dart';
import '../../widgets/math_text.dart';
import '../study/study_controller.dart';
import '../review/review_pages.dart';
import '../practice/submission_practice_panel.dart';
import 'record_pages.dart';
import 'evaluation_progress.dart';
import 'transcription_confirmation.dart';
import 'cancel_evaluation_button.dart';

String _providedText(String? text, String fallback) =>
    text != null && text.trim().isNotEmpty ? text : fallback;

class B3EvaluationPage extends StatelessWidget {
  const B3EvaluationPage({
    super.key,
    required this.repository,
    required this.id,
  });
  final StudyRepository repository;
  final String id;
  void _confirm(BuildContext context) => Navigator.push(
    context,
    MaterialPageRoute<void>(
      builder: (_) =>
          TranscriptionConfirmationPage(repository: repository, id: id),
    ),
  );
  void _items(BuildContext context) => Navigator.push(
    context,
    MaterialPageRoute<void>(
      builder: (_) => B3QuestionResultsPage(repository: repository, id: id),
    ),
  );
  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: repository.submissions,
    builder: (context, _) {
      final record = repository.submissions.get(id),
          status = repository.submissions.get(id).status;
      markVisibleEvaluationViewed(context, record);
      final finished = status == SubmissionStatus.completed;
      final study = repository;
      final service =
          study is ApiStudyRepository && study.supportsServiceFeatures
          ? study
          : null;
      final partial =
          record.evaluation?.questions.any(
            (q) => q.status == QuestionEvaluationStatus.failed,
          ) ??
          false;
      final preview = historyPreview(record.session.id);
      final primary = switch (status) {
        SubmissionStatus.completed => '문항별 결과 보기',
        SubmissionStatus.needsConfirm => '읽은 내용 확인',
        SubmissionStatus.saved => '평가받기',
        SubmissionStatus.waitingIntegration => '상태 다시 확인',
        _ => '기록 목록 보기',
      };
      return B3Page(
        title: finished ? '결과 확인' : '채점 상태',
        footer: [
          B3Button(
            radius: 18,
            label: primary,
            onPressed: () {
              if (finished) {
                _items(context);
              } else if (status == SubmissionStatus.needsConfirm) {
                _confirm(context);
              } else if (status == SubmissionStatus.saved) {
                repository.submissions.evaluate(id);
              } else if (status == SubmissionStatus.waitingIntegration) {
                repository.submissions.refreshEvaluation(id);
              } else {
                openHistory(context, repository);
              }
            },
          ),
          if (finished ||
              status == SubmissionStatus.needsConfirm ||
              status == SubmissionStatus.saved ||
              status == SubmissionStatus.waitingIntegration)
            b3Link('기록에서 다시 보기', () => openHistory(context, repository)),
        ],
        child: b3Stack([
          const B3Steps(3),
          if (finished && service == null && repository is QuestionBankProvider)
            linkedReviewButton(context, repository as QuestionBankProvider, id),
          Text(
            finished
                ? (partial ? '문항별 결과를 살펴봐요' : '한 걸음 더 성장했어!')
                : switch (status) {
                    SubmissionStatus.analyzing => '채점하고 있어요',
                    SubmissionStatus.needsConfirm => '읽은 내용을 확인해줘!',
                    SubmissionStatus.saved => '풀이를 잘 받았어요',
                    SubmissionStatus.cancelled => '평가를 취소했어요',
                    SubmissionStatus.waitingIntegration => '채점 연결을 기다리고 있어요',
                    _ => '풀이를 다시 살펴봐요',
                  },
            textAlign: TextAlign.center,
            style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w700),
          ),
          Center(
            child: Gonggang(size: 126, pose: finished ? 'result' : 'study'),
          ),
          if (finished) ...[
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              spacing: 12,
              children: [
                Expanded(
                  child: B3Card(
                    color: AppColors.selected,
                    padding: const EdgeInsets.all(12),
                    child: b3Stack([
                      Text(
                        record.session.timeMeasured
                            ? formatStudyTime(record.session.studyDuration)
                            : '측정 안 함',
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          fontSize: 24,
                          color: AppColors.accent,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      const Text(
                        '집중한 시간',
                        textAlign: TextAlign.center,
                        style: TextStyle(fontSize: 12, color: AppColors.muted),
                      ),
                    ], spacing: 2),
                  ),
                ),
                Expanded(
                  child: B3Card(
                    color: AppColors.warm,
                    padding: const EdgeInsets.all(12),
                    child: b3Stack([
                      Text(
                        record.isExample && preview.exp != null
                            ? '+${preview.exp} EXP'
                            : '미연결',
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          fontSize: 24,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      Text(
                        record.isExample && preview.exp != null
                            ? '학습 경험치 · 예시'
                            : '경험치 지급 정보',
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          fontSize: 12,
                          color: AppColors.muted,
                        ),
                      ),
                    ], spacing: 2),
                  ),
                ),
              ],
            ),
            B3Card(
              child: b3Stack([
                MathText(
                  _providedText(record.evaluation?.strength, '문항별 결과를 확인해주세요.'),
                  selectable: true,
                  style: const TextStyle(
                    color: AppColors.accent,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const Divider(height: 1, color: AppColors.border),
                MathText(
                  _providedText(
                    record.evaluation?.improvement,
                    _providedText(
                      record.evaluation?.nextAction,
                      '상세 첨삭이 제공되면 확인할 수 있어요.',
                    ),
                  ),
                  selectable: true,
                ),
              ], spacing: 8),
            ),
            if (service != null)
              SubmissionPracticePanel(study: service, submissionId: id),
            const Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                B3Icon('lightbulb', size: 20),
                SizedBox(width: 8),
                Expanded(
                  child: Text(
                    '내 풀이에서 고칠 부분을 같이 볼까?',
                    style: TextStyle(color: AppColors.muted),
                  ),
                ),
              ],
            ),
            if (partial) b3Caption('일부 문항은 처리되지 않았어요. 결과가 있는 문항만 첨삭을 열 수 있어요.'),
            if (record.scenario == DemoScenario.blurryPhoto)
              AttachmentIssuePanel(
                repository: repository,
                record: record,
                blurry: true,
              ),
          ] else if (status == SubmissionStatus.analyzing) ...[
            EvaluationProgress(
              record: record,
              onQuestion: (index) => Navigator.push(
                context,
                MaterialPageRoute<void>(
                  builder: (_) => FeedbackPage(
                    repository: repository,
                    id: id,
                    itemIndex: index,
                  ),
                ),
              ),
              previewDelay:
                  repository.demoEvaluationDelay ?? const Duration(seconds: 35),
            ),
          ] else if (status == SubmissionStatus.needsConfirm) ...[
            B3Card(
              color: AppColors.warm,
              child: b3Stack([
                b3Section('확인할 내용이 있어요'),
                const Text('사진과 인식한 내용을 확인하면 채점이 이어져요.'),
              ], spacing: 8),
            ),
          ] else if (status == SubmissionStatus.waitingIntegration) ...[
            B3Card(
              child: const Text(
                '제출은 저장됐지만 평가 서비스가 아직 준비되지 않았어요. 오답이나 최저 등급으로 처리하지 않아요.',
              ),
            ),
            if (!repository.isDemo)
              b3Link('평가 다시 요청하기 ›', () => repository.submissions.evaluate(id)),
          ] else if (status == SubmissionStatus.recognitionFailed ||
              status == SubmissionStatus.failed) ...[
            B3Card(
              child: Text(
                status == SubmissionStatus.recognitionFailed
                    ? '글씨가 잘 보이지 않아 채점하지 못했어요. 밝은 곳에서 글씨와 문제 전체가 보이게 다시 찍어주세요. 제출 파일과 기록은 보관돼요.'
                    : '평가 중 문제가 생겼어요. 제출한 내용은 그대로 보관돼요.',
              ),
            ),
            if (repository.isDemo &&
                status == SubmissionStatus.recognitionFailed) ...[
              AttachmentIssuePanel(
                repository: repository,
                record: record,
                blurry: false,
              ),
              CancelUnrecognizedEvaluationButton(
                repository: repository,
                id: id,
              ),
            ],
            if (repository.isDemo && status == SubmissionStatus.failed)
              b3Link(
                '정상 예시로 다시 시도 ›',
                () => repository.submissions.evaluate(id, retry: true),
              ),
          ] else if (status == SubmissionStatus.insufficient) ...[
            B3Card(
              color: AppColors.warm,
              child: const Text(
                '풀이 근거가 부족해 평가를 제공할 수 없어요. 중간 식과 풀이 과정을 더 남겨주세요. 오답으로 처리하지 않아요.',
              ),
            ),
          ] else if (status == SubmissionStatus.cancelled) ...[
            B3Card(
              child: const Text('제출한 파일과 학습 기록은 남아 있어요. 새 학습을 시작할 수 있어요.'),
            ),
          ],
          if (!record.isExample && record.remoteMessage != null)
            b3Caption(record.remoteMessage!),
          if (!record.isExample && repository.submissions.errorMessage != null)
            B3Card(
              color: AppColors.warm,
              child: b3Stack([
                Text(repository.submissions.errorMessage!),
                b3Link(
                  '서버 상태 다시 확인',
                  () => repository.submissions.refreshEvaluation(id),
                ),
              ]),
            ),
          b3Link(
            '제출한 풀이 확인 ›',
            () => Navigator.push(
              context,
              MaterialPageRoute<void>(
                builder: (_) => SubmissionContentPage(record: record),
              ),
            ),
          ),
          if (status != SubmissionStatus.analyzing &&
              !finished &&
              record.evaluation != null)
            EvaluationItemProgress(
              record: record,
              onQuestion: (index) => Navigator.push(
                context,
                MaterialPageRoute<void>(
                  builder: (_) => FeedbackPage(
                    repository: repository,
                    id: id,
                    itemIndex: index,
                  ),
                ),
              ),
            ),
          ExcludedItemsNotice(record: record),
          if (record.isExample) b3Caption('예시 평가 결과 · 실제 AI 분석·경험치 지급이 아니에요.'),
        ]),
      );
    },
  );
}

class B3QuestionResultsPage extends StatelessWidget {
  const B3QuestionResultsPage({
    super.key,
    required this.repository,
    required this.id,
  });
  final StudyRepository repository;
  final String id;
  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: repository.submissions,
    builder: (context, _) {
      final record = repository.submissions.get(id),
          questions =
              repository.submissions.get(id).evaluation?.questions ??
              <QuestionEvaluation>[];
      return B3Page(
        title: '문항별 결과',
        footer: [
          B3Button(
            radius: 18,
            secondary: true,
            label: '기록 목록 보기',
            onPressed: () => openHistory(context, repository),
          ),
        ],
        child: b3Stack([
          b3Heading('어떤 문항을 살펴볼까요?'),
          b3Caption(
            '${record.session.units.map((u) => u.name).join(' · ')} · 전체 ${questions.length}문항',
          ),
          if (questions.isEmpty)
            B3Card(
              onTap: () => Navigator.push(
                context,
                MaterialPageRoute<void>(
                  builder: (_) => FeedbackPage(repository: repository, id: id),
                ),
              ),
              child: b3Stack([
                b3Section('산출물 전체 첨삭'),
                const Text('문항 구분이 없는 결과예요. 전체 피드백을 확인해요.'),
                const Text(
                  '첨삭 보기 ›',
                  style: TextStyle(color: AppColors.accent),
                ),
              ]),
            ),
          for (final q in questions)
            B3Card(
              color: q.status == QuestionEvaluationStatus.failed
                  ? Colors.white
                  : q.needsReview
                  ? AppColors.warm
                  : AppColors.selected,
              onTap: q.status == QuestionEvaluationStatus.failed
                  ? null
                  : () => Navigator.push(
                      context,
                      MaterialPageRoute<void>(
                        builder: (_) => FeedbackPage(
                          repository: repository,
                          id: id,
                          itemIndex: q.itemIndex,
                        ),
                      ),
                    ),
              child: b3Stack([
                Row(
                  children: [
                    Expanded(child: b3Section('문항 ${q.displayLabel}')),
                    if (q.status != QuestionEvaluationStatus.failed)
                      const Text(
                        '첨삭 보기 ›',
                        style: TextStyle(
                          color: AppColors.accent,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                  ],
                ),
                if (q.grade != null) Text('평가 등급 ${q.grade}'),
                Text(
                  q.status == QuestionEvaluationStatus.failed
                      ? '처리 중 오류가 발생해 결과가 없어요. 오답으로 판정한 것은 아니에요.'
                      : q.needsReview
                      ? '추가 확인 필요'
                      : '피드백 준비 완료',
                  style: TextStyle(
                    fontSize: 12,
                    color: q.status == QuestionEvaluationStatus.failed
                        ? AppColors.muted
                        : AppColors.accent,
                  ),
                ),
              ], spacing: 6),
            ),
          b3Caption('보고 싶은 문항을 누르면 해당 풀이의 첨삭으로 이동해요.'),
          ExcludedItemsNotice(record: record),
          if (record.isExample) b3Caption('예시 문항별 결과입니다.'),
        ], spacing: 14),
      );
    },
  );
}

class B3SimpleFeedbackPage extends StatelessWidget {
  const B3SimpleFeedbackPage({
    super.key,
    required this.repository,
    required this.record,
    required this.evaluation,
    this.question,
  });
  final StudyRepository repository;
  final StudySubmission record;
  final ExampleEvaluation? evaluation;
  final QuestionEvaluation? question;
  void _go(BuildContext context, int direction) {
    final list =
        record.evaluation?.questions
            .where((q) => q.status == QuestionEvaluationStatus.completed)
            .toList() ??
        [];
    final current = list.indexWhere((q) => q.itemIndex == question?.itemIndex),
        next =
            list.indexWhere((q) => q.itemIndex == question?.itemIndex) +
            direction;
    if (current < 0 || next < 0 || next >= list.length) return;
    Navigator.pushReplacement(
      context,
      MaterialPageRoute<void>(
        builder: (_) => FeedbackPage(
          repository: repository,
          id: record.id,
          itemIndex: list[next].itemIndex,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final concepts =
        evaluation?.items.where((i) => i.conceptName != null).toList() ?? [];
    final questionList =
        record.evaluation?.questions
            .where((q) => q.status == QuestionEvaluationStatus.completed)
            .toList() ??
        [];
    final index = questionList.indexWhere(
      (q) => q.itemIndex == question?.itemIndex,
    );
    return B3Page(
      title: '문항별 첨삭',
      footer: [
        B3Button(
          radius: 18,
          label: '이 개념 복습하기',
          onPressed: () => openReview(
            context,
            repository,
            conceptCode: concepts.firstOrNull?.conceptCode,
          ),
        ),
        if (question != null)
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Expanded(
                child: TextButton(
                  onPressed: index > 0 ? () => _go(context, -1) : null,
                  child: const Text('‹ 이전 문항'),
                ),
              ),
              Expanded(
                child: TextButton(
                  onPressed: index >= 0 && index + 1 < questionList.length
                      ? () => _go(context, 1)
                      : null,
                  child: const Text('다음 문항 ›'),
                ),
              ),
            ],
          ),
      ],
      child: b3Stack([
        b3Heading(
          '${question == null ? '산출물' : '문항 ${question!.displayLabel}'} · ${record.session.units.map((u) => u.name).join(' · ')}',
        ),
        if (question?.needsReview ?? false)
          B3Card(color: AppColors.warm, child: const Text('추가 확인이 필요한 결과예요.')),
        B3Card(
          selected: true,
          child: b3Stack([
            b3Section('잘한 점'),
            MathText(evaluation?.strength ?? '아직 제공된 피드백이 없어요.'),
          ], spacing: 6),
        ),
        B3Card(
          child: b3Stack([
            b3Section('보완할 점'),
            MathText(
              evaluation?.improvement ??
                  evaluation?.nextAction ??
                  '제공된 보완 내용이 없어요.',
            ),
          ], spacing: 6),
        ),
        Wrap(
          spacing: 8,
          children: [
            b3Link(
              '내 풀이 보기 ›',
              () => Navigator.push(
                context,
                MaterialPageRoute<void>(
                  builder: (_) => SubmissionContentPage(record: record),
                ),
              ),
            ),
          ],
        ),
        if (concepts.isNotEmpty)
          B3Card(
            child: b3Stack([
              b3Section('고치려면 볼 내용'),
              for (final item in concepts) ...[
                MathText(item.conceptName!),
                MathText(item.suggestion),
              ],
            ], spacing: 6),
          ),
        for (final item in evaluation?.items ?? <FeedbackItem>[])
          ExpansionTile(
            title: MathText(item.title),
            children: [
              Padding(
                padding: const EdgeInsets.all(16),
                child: b3Stack([
                  if (item.location != null) MathText('위치: ${item.location}'),
                  MathText(item.observation),
                  MathText(item.suggestion),
                ]),
              ),
            ],
          ),
        b3Caption('모범 풀이 · 그래프 · 유사 문항은 제공된 자료가 있을 때 표시해요.'),
        if (record.isExample) ...[
          b3Caption('예시 피드백 · 실제 AI 분석 결과가 아니에요.'),
          b3Link(
            '팀 상세 첨삭 예시 보기 ›',
            () => Navigator.of(
              context,
              rootNavigator: true,
            ).pushNamed('/feedback-preview'),
          ),
        ],
      ], spacing: 14),
    );
  }
}
