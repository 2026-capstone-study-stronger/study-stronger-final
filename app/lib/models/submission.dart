import 'dart:typed_data';

import 'study.dart';
import 'evaluation_progress.dart';
export 'transcription.dart';

enum OutputType { concept, solution }

enum DemoScenario {
  normal,
  transcriptionCheck,
  multipleChecks,
  blurryPhoto,
  insufficient,
  recognitionFailure,
  evaluationFailure,
  integrationWaiting,
}

enum SubmissionStatus {
  saved,
  analyzing,
  needsConfirm,
  completed,
  insufficient,
  recognitionFailed,
  cancelled,
  failed,
  waitingIntegration,
}

enum EvaluationStage { transcribing, evaluating }

extension SubmissionStatusLabel on SubmissionStatus {
  String get label => switch (this) {
    SubmissionStatus.saved => '제출 완료 · 평가 전',
    SubmissionStatus.analyzing => '채점 중 · 예시',
    SubmissionStatus.needsConfirm => '읽은 내용 확인 필요 · 예시',
    SubmissionStatus.completed => '예시 평가 완료',
    SubmissionStatus.insufficient => '풀이 근거 부족',
    SubmissionStatus.recognitionFailed => '파일 인식 실패',
    SubmissionStatus.cancelled => '평가 취소 · 예시',
    SubmissionStatus.failed => '예시 평가 실패',
    SubmissionStatus.waitingIntegration => '평가 서비스 연결 대기',
  };
}

class StudyAttachment {
  StudyAttachment({
    required this.id,
    required this.name,
    required Uint8List bytes,
  }) : bytes = bytes.asUnmodifiableView();
  final String id;
  final String name;
  final Uint8List bytes;
  // Flutter's web image decoder needs a native typed array, not a read-only view.
  late final Uint8List previewBytes = Uint8List.fromList(bytes);
  bool get isPdf => name.toLowerCase().endsWith('.pdf');
}

class FeedbackItem {
  const FeedbackItem(
    this.title,
    this.observation,
    this.suggestion, {
    this.location,
    this.conceptCode,
    this.conceptName,
  });
  final String title;
  final String observation;
  final String suggestion;
  final String? location;
  final String? conceptCode;
  final String? conceptName;
}

class ExampleEvaluation {
  const ExampleEvaluation({
    required this.summary,
    required this.items,
    required this.strength,
    required this.nextAction,
    this.improvement,
    this.questions = const [],
  });
  final String summary;
  final List<FeedbackItem> items;
  final String strength;
  final String nextAction;
  final String? improvement;
  final List<QuestionEvaluation> questions;
}

enum QuestionEvaluationStatus { completed, failed }

/// itemIndex identifies a question; itemLabel is optional display text only.
/// Labels may repeat. Failed items intentionally have no grade or feedback.
class QuestionEvaluation {
  const QuestionEvaluation({
    this.needsReview = false,
    required this.itemIndex,
    this.itemLabel,
    required this.status,
    this.grade,
    this.levels = const {},
    this.feedback,
  }) : assert(itemIndex >= 0);
  final bool needsReview;
  final int itemIndex;
  final String? itemLabel;
  String get displayLabel => itemLabel?.trim().isNotEmpty == true
      ? itemLabel!.trim()
      : '${itemIndex + 1}';
  final QuestionEvaluationStatus status;
  final String? grade;
  final Map<String, String> levels;
  final ExampleEvaluation? feedback;
  String get gradeLabel =>
      status == QuestionEvaluationStatus.completed && grade != null
      ? grade!
      : '결과 없음';
}

class StudySubmission {
  StudySubmission({
    required this.id,
    required this.session,
    required this.title,
    required this.content,
    required this.type,
    required List<StudyAttachment> attachments,
    required this.createdAt,
    this.scenario = DemoScenario.normal,
    this.status = SubmissionStatus.saved,
    this.evaluation,
    this.seeded = false,
    this.clientRequestId,
    this.evaluationStartedAt,
    this.evaluationStage,
    this.previousSubmissionId,
    this.isExample = true,
    this.remoteMessage,
    this.evaluationCounts = const EvaluationCounts(),
    this.excludedItems = const [],
  }) : attachments = List.unmodifiable(attachments);
  final String id;
  final StudySession session;
  final String title;
  final String content;
  final OutputType type;
  final List<StudyAttachment> attachments;
  final DateTime createdAt;
  final DemoScenario scenario;
  final SubmissionStatus status;
  final ExampleEvaluation? evaluation;
  final bool seeded;
  final String? clientRequestId;
  final DateTime? evaluationStartedAt;
  final EvaluationStage? evaluationStage;
  final String? previousSubmissionId;
  final bool isExample;
  final String? remoteMessage;
  final EvaluationCounts evaluationCounts;
  final List<ExcludedEvaluationItem> excludedItems;
  String get statusLabel => isExample
      ? status.label
      : status.label.replaceAll(' · 예시', '').replaceAll('예시 ', '');

  StudySubmission withStatus(
    SubmissionStatus status, {
    ExampleEvaluation? evaluation,
    DateTime? evaluationStartedAt,
    EvaluationStage? evaluationStage,
    String? remoteMessage,
    EvaluationCounts? evaluationCounts,
    List<ExcludedEvaluationItem>? excludedItems,
  }) => StudySubmission(
    id: id,
    session: session,
    title: title,
    content: content,
    type: type,
    attachments: attachments,
    createdAt: createdAt,
    scenario: scenario,
    status: status,
    evaluation: evaluation,
    seeded: seeded,
    clientRequestId: clientRequestId,
    evaluationStartedAt: evaluationStartedAt ?? this.evaluationStartedAt,
    evaluationStage: status == SubmissionStatus.analyzing
        ? evaluationStage ?? this.evaluationStage
        : null,
    previousSubmissionId: previousSubmissionId,
    isExample: isExample,
    remoteMessage: remoteMessage,
    evaluationCounts: evaluationCounts ?? this.evaluationCounts,
    excludedItems: excludedItems ?? this.excludedItems,
  );
}
