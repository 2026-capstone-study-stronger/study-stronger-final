import 'submission.dart';

/// In-app, memory-only notice. No operating system or push notification.
class EvaluationNotice {
  EvaluationNotice({
    required this.id,
    required this.submissionId,
    required this.recordTitle,
    required this.status,
    required this.createdAt,
    this.isExample = true,
  });
  final int id;
  final String submissionId, recordTitle;
  final SubmissionStatus status;
  final DateTime createdAt;
  final bool isExample;
  bool isRead = false;

  String get message => isExample ? _message : _message.replaceAll(' · 예시', '');
  String get _message => switch (status) {
    SubmissionStatus.needsConfirm => '읽은 내용 확인이 필요해요 · 예시',
    SubmissionStatus.completed => '채점이 완료됐어요 · 예시',
    SubmissionStatus.insufficient => '풀이 근거를 보완해주세요 · 예시',
    SubmissionStatus.recognitionFailed => '파일 인식 상태를 확인해주세요 · 예시',
    SubmissionStatus.failed => '채점에 실패했어요 · 예시',
    SubmissionStatus.waitingIntegration => '평가 서비스 연결을 기다리고 있어요',
    _ => '채점 상태가 변경됐어요',
  };
}
