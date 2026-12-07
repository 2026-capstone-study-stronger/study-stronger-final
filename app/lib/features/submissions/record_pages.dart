import 'package:flutter/material.dart';

import '../../widgets/math_text.dart';

import '../../theme/app_theme.dart';
import '../../theme/app_components.dart';
import 'submission_state_badge.dart';

import '../../data/attachment_service.dart';
import '../../data/study_repository.dart';
import '../../data/question_repository.dart';
import '../questions/question_bank_page.dart';
import '../../data/history_data.dart';
import '../../models/history.dart';
import '../../models/submission.dart';
import '../../navigation/app_navigation.dart';
import '../history/history_page.dart';
import '../history/history_details.dart';
export '../history/history_page.dart' show HistoryPage;
import '../study/study_controller.dart';
import 'learning_widgets.dart';
import 'evaluation_progress.dart';
import 'transcription_confirmation.dart';
import 'replace_attachment_page.dart';
import 'cancel_evaluation_button.dart';
import '../../navigation/app_overlays.dart';
import '../../data/feedback_repository.dart';
import '../feedback/detailed_feedback_page.dart';
import '../../theme/b3_layout.dart';
import 'b3_evaluation_page.dart';

void openHistory(BuildContext context, StudyRepository repository) {
  final navigation = AppNavigation.maybeOf(context);
  if (navigation != null) {
    navigation.showHistory();
  } else {
    Navigator.push(
      context,
      MaterialPageRoute<void>(
        builder: (_) => HistoryPage(repository: repository),
      ),
    );
  }
}

/// One next action per submission state, shared by detail and history cards.
class EvaluationActionButton extends StatelessWidget {
  const EvaluationActionButton({
    super.key,
    required this.repository,
    required this.id,
  });
  final StudyRepository repository;
  final String id;
  @override
  Widget build(BuildContext context) {
    final record = repository.submissions.get(id);
    return FilledButton(
      onPressed: () {
        if (record.status == SubmissionStatus.cancelled) {
          Navigator.push(
            context,
            MaterialPageRoute<void>(
              builder: (_) => SubmissionContentPage(record: record),
            ),
          );
          return;
        }
        if (record.status == SubmissionStatus.saved) {
          repository.submissions.evaluate(id);
        }
        Navigator.push(
          context,
          MaterialPageRoute<void>(
            builder: (_) =>
                record.status == SubmissionStatus.needsConfirm &&
                    !B3Scope.active(context)
                ? TranscriptionConfirmationPage(repository: repository, id: id)
                : EvaluationPage(repository: repository, id: id),
          ),
        );
      },
      child: Text(switch (record.status) {
        SubmissionStatus.saved => '평가받기',
        SubmissionStatus.analyzing => '채점 상태 보기',
        SubmissionStatus.needsConfirm => '읽은 내용 확인',
        SubmissionStatus.cancelled => '제출한 산출물 보기',
        _ => '평가 결과 확인',
      }),
    );
  }
}

void markVisibleEvaluationViewed(BuildContext context, StudySubmission record) {
  if (record.status != SubmissionStatus.completed &&
      record.status != SubmissionStatus.insufficient) {
    return;
  }
  final navigation = AppNavigation.maybeOf(context);
  if (navigation == null) return;
  WidgetsBinding.instance.addPostFrameCallback((_) {
    if (context.mounted && navigation.isCurrentPage(context)) {
      navigation.onEvaluationViewed(record.session.id);
    }
  });
}

class RecordPage extends StatelessWidget {
  const RecordPage({super.key, required this.repository, required this.id});
  final StudyRepository repository;
  final String id;
  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: repository.submissions,
    builder: (context, _) {
      final record = repository.submissions.get(id);
      final preview = historyPreview(record.session.id);
      final completed = record.status == SubmissionStatus.completed;
      return LearningPage(
        title: '채점 기록 상세',
        child: learningStack([
          if (repository.isDemo) demoNotice,
          learningPanel('제출한 산출물', [
            MathText(record.title),
            if (!record.isExample && record.remoteMessage != null)
              Text(record.remoteMessage!),
            SubmissionStateBadge(record),
            Text(
              '${studyDate(record.session.startedAt)} · ${record.session.subject.name}',
            ),
            Text(record.session.units.map((u) => u.name).join(' · ')),
            Text(
              record.session.timeMeasured
                  ? '학습 시간 ${formatStudyTime(record.session.studyDuration)}'
                  : '시간 측정 안 함',
            ),
            Text(record.type == OutputType.concept ? '개념 정리' : '문제 풀이'),
          ]),
          EvaluationActionButton(repository: repository, id: id),
          if (record.previousSubmissionId != null)
            OutlinedButton(
              onPressed: () => Navigator.push(
                context,
                MaterialPageRoute<void>(
                  builder: (_) => RecordPage(
                    repository: repository,
                    id: record.previousSubmissionId!,
                  ),
                ),
              ),
              child: const Text('이전 제출 보기'),
            ),
          if (record.status != SubmissionStatus.cancelled)
            OutlinedButton(
              onPressed: () => Navigator.push(
                context,
                MaterialPageRoute<void>(
                  builder: (_) => SubmissionContentPage(record: record),
                ),
              ),
              child: const Text('제출한 산출물 확인'),
            ),
          if (completed && preview.grades.isNotEmpty)
            learningPanel('항목별 등급 · 예시', [
              Text(preview.gradeSummary),
              if (preview.exp != null)
                Text('획득 경험치 +${preview.exp} EXP · 고정 예시'),
            ]),
          if (completed && (record.evaluation?.questions.isNotEmpty ?? false))
            Text(
              '${record.evaluation!.questions.map((q) => '${q.displayLabel}번 ${q.gradeLabel}').join(' · ')}${record.isExample ? ' · 예시' : ''}',
            ),
          if (completed && preview.recall != null)
            OutlinedButton(
              onPressed: () => Navigator.push(
                context,
                MaterialPageRoute<void>(
                  builder: (_) => RecallResultPage(
                    entry: HistoryEntry(
                      session: record.session,
                      submission: record,
                      preview: preview,
                    ),
                  ),
                ),
              ),
              child: const Text('회상 결과 확인'),
            ),
          if (completed && preview.review != null)
            OutlinedButton(
              onPressed: () => Navigator.push(
                context,
                MaterialPageRoute<void>(
                  builder: (_) => ReviewResultPage(
                    entry: HistoryEntry(
                      session: record.session,
                      submission: record,
                      preview: preview,
                    ),
                  ),
                ),
              ),
              child: const Text('복습 결과 확인'),
            ),
          OutlinedButton(
            onPressed: () => openHistory(context, repository),
            child: const Text('기록 목록 보기'),
          ),
        ]),
      );
    },
  );
}

class EvaluationPage extends StatelessWidget {
  const EvaluationPage({super.key, required this.repository, required this.id});
  final StudyRepository repository;
  final String id;
  @override
  Widget build(BuildContext context) => B3Scope.active(context)
      ? B3EvaluationPage(repository: repository, id: id)
      : ListenableBuilder(
          listenable: repository.submissions,
          builder: (context, _) {
            final record = repository.submissions.get(id);
            final status = record.status;
            markVisibleEvaluationViewed(context, record);
            final preview = historyPreview(record.session.id);
            return LearningPage(
              title: repository.isDemo ? '예시 평가 결과' : '평가 결과',
              child: learningStack([
                if (repository.isDemo) demoNotice,
                if (repository is QuestionBankProvider &&
                    record.evaluation != null)
                  linkedReviewButton(
                    context,
                    repository as QuestionBankProvider,
                    id,
                  ),
                MathText(
                  record.title,
                  style: Theme.of(context).textTheme.headlineSmall,
                ),
                Text(
                  '${record.session.subject.name} · ${record.session.units.map((u) => u.name).join(' · ')}',
                ),
                if (!record.isExample && record.remoteMessage != null)
                  Text(record.remoteMessage!),
                if (status == SubmissionStatus.analyzing) ...[
                  EvaluationProgress(
                    record: record,
                    previewDelay:
                        repository.demoEvaluationDelay ??
                        const Duration(seconds: 35),
                  ),
                ] else if (status == SubmissionStatus.needsConfirm) ...[
                  learningPanel('읽은 내용을 확인해주세요', [
                    Text(
                      repository.isDemo
                          ? '확인할 내용이 있어 예시 채점을 잠시 멈췄어요.'
                          : '읽은 내용을 확인하면 채점이 이어져요.',
                    ),
                    FilledButton(
                      onPressed: () => Navigator.push(
                        context,
                        MaterialPageRoute<void>(
                          builder: (_) => TranscriptionConfirmationPage(
                            repository: repository,
                            id: id,
                          ),
                        ),
                      ),
                      child: const Text('읽은 내용 확인'),
                    ),
                  ]),
                ] else if (status == SubmissionStatus.completed) ...[
                  if (record.scenario == DemoScenario.blurryPhoto)
                    AttachmentIssuePanel(
                      repository: repository,
                      record: record,
                      blurry: true,
                    ),
                  Text(
                    record.evaluation!.questions.any(
                          (q) => q.status == QuestionEvaluationStatus.failed,
                        )
                        ? '일부 문항의 평가를 확인하지 못했어요'
                        : repository.isDemo
                        ? '예시 평가가 완료됐어요'
                        : '평가가 완료됐어요',
                  ),
                  if (record.evaluation!.questions.isNotEmpty) ...[
                    Text(repository.isDemo ? '문항별 결과 · 예시' : '문항별 결과'),
                    for (final question in record.evaluation!.questions)
                      QuestionEvaluationCard(
                        key: ValueKey(question.itemIndex),
                        repository: repository,
                        id: id,
                        question: question,
                      ),
                  ] else ...[
                    learningPanel('잘한 점', [
                      MathText(record.evaluation!.strength),
                    ]),
                    if (record.evaluation!.improvement?.trim().isNotEmpty ??
                        false)
                      learningPanel('보완할 점', [
                        MathText(record.evaluation!.improvement!),
                      ]),
                    learningPanel('다음에 할 일', [
                      MathText(record.evaluation!.nextAction),
                    ]),
                    if (preview.grades.isNotEmpty)
                      learningPanel('항목별 등급 · 예시', [
                        Text(preview.gradeSummary),
                        Text('획득 경험치 +${preview.exp} EXP · 고정 예시'),
                      ]),
                    const Text('등급·EXP·Rating은 정책 미정으로 계산하거나 지급하지 않습니다.'),
                    FilledButton(
                      onPressed: () => Navigator.push(
                        context,
                        MaterialPageRoute<void>(
                          builder: (_) =>
                              FeedbackPage(repository: repository, id: id),
                        ),
                      ),
                      child: const Text('산출물 피드백 보기'),
                    ),
                  ],
                ] else if (status == SubmissionStatus.waitingIntegration) ...[
                  learningPanel('평가 서비스 연결 대기', [
                    const Text(
                      '제출은 저장됐지만 평가 서비스가 아직 연결되지 않았어요. 평가 실패나 오답이 아닙니다.',
                    ),
                    if (repository.isDemo)
                      const Text('이 예시는 상태를 다시 확인해도 연결 대기를 유지해요.'),
                  ]),
                  OutlinedButton(
                    onPressed: () async {
                      await repository.submissions.refreshEvaluation(id);
                    },
                    child: const Text('상태 다시 확인'),
                  ),
                ] else if (status == SubmissionStatus.insufficient) ...[
                  learningPanel(
                    record.isExample ? '풀이 근거가 부족한 예시' : '풀이 근거 확인',
                    [
                      const Text(
                        '풀이 근거가 없어 평가를 제공할 수 없는 상태입니다. 오답·최저 등급으로 처리하지 않아요.',
                      ),
                      const Text(
                        '핵심 개념이나 식을 도출한 중간 과정을 더 작성해보세요. 실제 정답 판정은 하지 않습니다.',
                      ),
                    ],
                  ),
                ] else if (status == SubmissionStatus.cancelled) ...[
                  learningPanel('평가 취소 · 예시', [
                    const Text('이 산출물의 평가를 취소했어요. 제출한 파일과 학습 기록은 남아 있어요.'),
                  ]),
                ] else if (status == SubmissionStatus.recognitionFailed ||
                    status == SubmissionStatus.failed) ...[
                  learningPanel(record.statusLabel, [
                    Text(
                      status == SubmissionStatus.recognitionFailed
                          ? (record.isExample
                                ? '사진을 읽지 못한 예시예요. 선명한 사진을 다시 준비해주세요.'
                                : '사진을 읽지 못했어요. 제출한 파일과 학습 기록은 보관됩니다.')
                          : record.isExample
                          ? '평가 중 문제가 생긴 예시예요. 제출한 내용은 그대로 남아 있어요.'
                          : '평가 중 문제가 생겼어요. 제출한 파일과 학습 기록은 보관됩니다.',
                    ),
                  ]),
                  if (repository.isDemo &&
                      status == SubmissionStatus.recognitionFailed)
                    AttachmentIssuePanel(
                      repository: repository,
                      record: record,
                      blurry: false,
                    ),
                  if (repository.isDemo &&
                      status == SubmissionStatus.recognitionFailed)
                    CancelUnrecognizedEvaluationButton(
                      repository: repository,
                      id: id,
                    ),
                  if (repository.isDemo &&
                      status == SubmissionStatus.failed) ...[
                    FilledButton(
                      onPressed: () =>
                          repository.submissions.evaluate(id, retry: true),
                      child: const Text('정상 예시로 다시 시도'),
                    ),
                    const Text('재시도는 화면 확인용이며 실제 서버의 재평가 정책이 아닙니다.'),
                  ],
                ] else
                  learningPanel('평가 전', [
                    Text(
                      repository.isDemo
                          ? '기록 상세에서 예시 평가를 시작해주세요.'
                          : '기록 상세에서 평가받기를 눌러주세요.',
                    ),
                  ]),
                OutlinedButton(
                  onPressed: () => Navigator.push(
                    context,
                    MaterialPageRoute<void>(
                      builder: (_) => SubmissionContentPage(record: record),
                    ),
                  ),
                  child: const Text('제출한 산출물 확인'),
                ),
                OutlinedButton(
                  onPressed: () => openHistory(context, repository),
                  child: const Text('기록 목록 보기'),
                ),
              ]),
            );
          },
        );
}

class AttachmentIssuePanel extends StatelessWidget {
  const AttachmentIssuePanel({
    super.key,
    required this.repository,
    required this.record,
    required this.blurry,
  });
  final StudyRepository repository;
  final StudySubmission record;
  final bool blurry;

  @override
  Widget build(BuildContext context) {
    final files = record.attachments;
    final latest =
        repository.submissions.forSession(record.session.id)?.id == record.id;
    return learningPanel(blurry ? '사진 확인 안내 · 예시' : '확인할 파일 · 예시', [
      Text(
        blurry
            ? '사진이 흐린 예시예요. 다시 찍으면 더 정확해요. 평가는 계속 진행됐어요.'
            : '사진을 읽지 못한 예시예요. 새 파일로 교체할 수 있어요.',
      ),
      if (files.isEmpty)
        const Text('첨부 파일이 없어 교체할 수 없어요.')
      else ...[
        Text('확인 대상 예시: ${files.first.name}'),
        const Text('표시된 파일은 예시이며 실제로 분석한 결과가 아니에요.'),
        if (!files.first.isPdf)
          Image.memory(
            files.first.previewBytes,
            height: 100,
            fit: BoxFit.contain,
            errorBuilder: (_, _, _) => const Text('이미지를 표시할 수 없어요.'),
          )
        else
          const Text('PDF는 문제 쪽을 아직 알 수 없어 파일 단위로 확인합니다.'),
        if (latest)
          OutlinedButton(
            onPressed: () async {
              final updated = await Navigator.push<StudySubmission>(
                context,
                MaterialPageRoute<StudySubmission>(
                  builder: (_) => ReplaceAttachmentPage(
                    repository: repository,
                    record: record,
                  ),
                ),
              );
              if (updated != null && context.mounted) {
                Navigator.pushReplacement(
                  context,
                  MaterialPageRoute<void>(
                    builder: (_) =>
                        EvaluationPage(repository: repository, id: updated.id),
                  ),
                );
              }
            },
            child: const Text('사진 확인 및 교체'),
          )
        else
          const Text('이전 제출입니다. 최신 제출에서 교체할 수 있어요.'),
      ],
    ]);
  }
}

class QuestionEvaluationCard extends StatelessWidget {
  const QuestionEvaluationCard({
    super.key,
    required this.repository,
    required this.id,
    required this.question,
  });
  final StudyRepository repository;
  final String id;
  final QuestionEvaluation question;

  @override
  Widget build(BuildContext context) {
    final feedback = question.feedback;
    return learningPanel(
      '${question.displayLabel}번 문항${repository.isDemo ? ' · 예시' : ''}',
      [
        if (question.status == QuestionEvaluationStatus.failed) ...[
          const Text('이 문항은 평가 결과를 확인하지 못했어요.'),
        ] else ...[
          if (question.needsReview)
            const AppBadge(
              '확인이 필요한 결과',
              tone: AppTone.warning,
              icon: Icons.info_outline,
            ),
          if (question.grade != null) AppBadge('등급 ${question.grade}'),
          for (final level in question.levels.entries)
            Text('${level.key} · ${level.value}'),
          if (feedback != null) ...[
            MathText('잘한 점: ${feedback.strength}'),
            if (feedback.improvement?.trim().isNotEmpty ?? false)
              MathText('보완할 점: ${feedback.improvement}'),
            MathText('다음에 할 일: ${feedback.nextAction}'),
            OutlinedButton(
              onPressed: () => Navigator.push(
                context,
                MaterialPageRoute<void>(
                  builder: (_) => FeedbackPage(
                    repository: repository,
                    id: id,
                    itemIndex: question.itemIndex,
                  ),
                ),
              ),
              child: Text('${question.displayLabel}번 문항 피드백 보기'),
            ),
          ],
        ],
      ],
    );
  }
}

class FeedbackPage extends StatefulWidget {
  const FeedbackPage({
    super.key,
    required this.repository,
    required this.id,
    this.initialFeedbackIndex,
    this.itemIndex,
  });
  final StudyRepository repository;
  final String id;
  final int? initialFeedbackIndex;
  final int? itemIndex;
  @override
  State<FeedbackPage> createState() => _FeedbackPageState();
}

class _FeedbackPageState extends State<FeedbackPage> {
  final _targetKey = GlobalKey();
  @override
  void initState() {
    super.initState();
    if (widget.initialFeedbackIndex != null) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        final target = _targetKey.currentContext;
        if (mounted && target != null) Scrollable.ensureVisible(target);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final record = widget.repository.submissions.get(widget.id);
    markVisibleEvaluationViewed(context, record);
    final feedbackRepository = widget.repository.feedback;
    if (feedbackRepository != null && widget.itemIndex != null) {
      return DetailedFeedbackPage(
        repository: feedbackRepository,
        query: FeedbackQuery(
          submissionId: widget.id,
          itemIndex: widget.itemIndex!,
        ),
      );
    }
    ExampleEvaluation? evaluation = record.evaluation;
    QuestionEvaluation? selectedQuestion;
    if (widget.itemIndex != null) {
      evaluation = null;
      for (final question
          in record.evaluation?.questions ?? <QuestionEvaluation>[]) {
        if (question.itemIndex == widget.itemIndex &&
            question.status == QuestionEvaluationStatus.completed) {
          selectedQuestion = question;
          evaluation = question.feedback;
          break;
        }
      }
    }
    final items = evaluation?.items ?? <FeedbackItem>[];
    if (B3Scope.active(context)) {
      return B3SimpleFeedbackPage(
        repository: widget.repository,
        record: record,
        evaluation: evaluation,
        question: selectedQuestion,
      );
    }
    return LearningPage(
      title: '산출물 피드백',
      child: learningStack([
        if (widget.repository.isDemo) demoNotice,
        if (widget.repository.isDemo)
          OutlinedButton(
            onPressed: () => Navigator.of(
              context,
              rootNavigator: true,
            ).pushNamed('/feedback-preview'),
            child: const Text('새 첨삭 화면 예시 보기'),
          ),
        MathText(record.title),
        if (selectedQuestion != null)
          Text(
            '${selectedQuestion.displayLabel}번 문항${widget.repository.isDemo ? ' · 예시' : ''}',
          ),
        const Text('필요한 항목을 눌러 위치·원인·보완 방법을 확인해보세요.'),
        for (var i = 0; i < items.length; i++)
          Container(
            key: i == widget.initialFeedbackIndex ? _targetKey : null,
            decoration: BoxDecoration(
              color: Colors.white,
              border: Border.all(color: AppColors.border),
              borderRadius: BorderRadius.circular(14),
            ),
            clipBehavior: Clip.antiAlias,
            child: ExpansionTile(
              key: PageStorageKey(
                'feedback-${widget.id}-${widget.itemIndex}-$i',
              ),
              initiallyExpanded: i == (widget.initialFeedbackIndex ?? 0),
              maintainState: true,
              shape: const Border(),
              collapsedShape: const Border(),
              tilePadding: const EdgeInsets.symmetric(
                horizontal: 14,
                vertical: 4,
              ),
              childrenPadding: const EdgeInsets.fromLTRB(14, 0, 14, 14),
              title: MathText.inline(
                '${i + 1}. ${items[i].title}',
                style: const TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.w600,
                ),
              ),
              children: [
                learningStack([
                  if (items[i].location != null)
                    MathText('위치: ${items[i].location}'),
                  MathText('원인: ${items[i].observation}'),
                  MathText('보완해보기: ${items[i].suggestion}'),
                ]),
              ],
            ),
          ),
        if (items.isEmpty) const Text('아직 확인할 피드백이 없어요.'),
        OutlinedButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('이전 화면으로 돌아가기'),
        ),
      ]),
    );
  }
}

class SubmissionContentPage extends StatelessWidget {
  const SubmissionContentPage({super.key, required this.record});
  final StudySubmission record;
  @override
  Widget build(BuildContext context) => LearningPage(
    title: '제출한 산출물',
    child: learningStack([
      if (record.isExample) demoNotice,
      learningPanel(record.title, [
        Text(record.type == OutputType.concept ? '개념 정리' : '문제 풀이'),
        if (record.content.isNotEmpty)
          MathText(record.content, selectable: true),
      ]),
      if (record.attachments.isEmpty)
        const Text('초기 시연 기록입니다. 원본 첨부 파일은 제공되지 않았어요.'),
      for (final file in record.attachments)
        learningPanel(file.name, [
          Text('${(file.bytes.length / 1024).toStringAsFixed(1)} KB'),
          if (!file.isPdf)
            Image.memory(
              file.previewBytes,
              fit: BoxFit.contain,
              errorBuilder: (_, _, _) =>
                  const Text('이미지 미리보기를 표시하지 못했어요. 파일을 저장해 확인해주세요.'),
            ),
          if (file.isPdf)
            const Text('PDF는 파일을 저장한 뒤 브라우저나 PDF 뷰어에서 확인할 수 있어요.'),
          OutlinedButton(
            onPressed: () async {
              try {
                await AttachmentService().save(file);
              } catch (_) {
                if (context.mounted) {
                  showAppMessage(context, '파일 저장에 실패했어요. 다시 시도해주세요.');
                }
              }
            },
            child: const Text('첨부 파일 저장'),
          ),
        ]),
    ]),
  );
}

Widget linkedReviewButton(
  BuildContext context,
  QuestionBankProvider provider,
  String submissionId,
) => OutlinedButton(
  onPressed: () => Navigator.push<void>(
    context,
    MaterialPageRoute(
      builder: (_) => QuestionBankPage(
        repository: provider.questionBank,
        submissionId: submissionId,
      ),
    ),
  ),
  child: const Text('연결된 복습 문제 풀기'),
);
