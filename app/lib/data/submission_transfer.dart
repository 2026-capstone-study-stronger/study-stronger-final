import '../models/submission.dart';
import '../models/submission_draft.dart';

/// One instance per submission form; it does not own the app repository.
/// A remote implementation maps local/server ids and DTOs here, then publishes
/// acknowledged records to its SubmissionRepository before returning them.
abstract interface class SubmissionTransfer {
  /// Validate adapter-specific constraints before uploading any files. Repeated
  /// calls for the same draft/request id must be safe (including upload retries).
  Future<void> prepare(SubmissionDraft draft);

  /// Reuse clientUploadId on retries. A remote adapter must honor the server's
  /// upload idempotency/readback contract even after a response is lost.
  Future<String> upload(StudyAttachment file, String clientUploadId);
  Future<StudySubmission> create(
    SubmissionDraft draft,
    List<UploadedAttachment> uploaded,
  );

  /// Read-only reconciliation after an uncertain write; never creates a record.
  Future<StudySubmission?> findByRequest(String clientRequestId);
}
