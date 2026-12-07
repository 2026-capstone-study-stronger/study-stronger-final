import 'study.dart';
import 'submission.dart';

/// User input independent of mock scenarios and server JSON field names.
class SubmissionDraft {
  SubmissionDraft({
    required this.session,
    required this.title,
    required this.type,
    required List<StudyAttachment> files,
    required this.clientRequestId,
  }) : files = List.unmodifiable(files);

  final StudySession session;
  final String title;
  final OutputType type;
  final List<StudyAttachment> files;
  final String clientRequestId;
}

/// Keeps a local file id distinct from the id returned by an upload service.
class UploadedAttachment {
  const UploadedAttachment({required this.localId, required this.uploadedId});
  final String localId;
  final String uploadedId;
}
