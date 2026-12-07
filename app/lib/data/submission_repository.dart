import 'package:flutter/foundation.dart';

import '../models/submission.dart';

/// Observable submission state shared by screens and notifications.
/// Implementations own evaluation jobs/polling, so leaving a screen does not
/// stop processing. Reads here use the local snapshot; refresh performs I/O.
abstract class SubmissionRepository extends ChangeNotifier {
  bool get isDemo => true;
  String? get errorMessage => null;
  List<StudySubmission> get records;
  StudySubmission get(String id);
  StudySubmission? forSession(String sessionId);
  StudySubmission? forRequest(String clientRequestId);

  TranscriptionDraft? transcription(String id);

  /// Updates a local draft only. Confirmation is a separate remote operation.
  void updateTranscription(String id, TranscriptionDraft draft);
  Future<void> confirmTranscription(String id);
  Future<void> evaluate(String id, {bool retry = false});
  Future<void> refreshEvaluation(String id);

  Future<StudySubmission> replaceAttachment({
    required String submissionId,
    required String attachmentId,
    required StudyAttachment replacement,
  });

  /// Resolve true only after cancellation is acknowledged. A remote adapter
  /// must not report local success if its server cannot cancel the job.
  Future<bool> cancelUnrecognizedEvaluation(String id);
}
