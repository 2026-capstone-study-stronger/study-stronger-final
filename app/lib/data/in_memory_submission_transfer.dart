import '../api/api_failure.dart';
import '../models/submission.dart';
import '../models/submission_draft.dart';
import 'submission_preview.dart';
import 'submission_store.dart';
import 'submission_transfer.dart';

/// Local simulation only. No HTTP, upload, AI, or durable storage is performed.
class InMemorySubmissionTransfer
    implements SubmissionTransfer, SubmissionPreviewControls {
  InMemorySubmissionTransfer(
    this.store, {
    this.delay = const Duration(milliseconds: 450),
  });
  final SubmissionStore store;
  final Duration delay;
  @override
  TransferPreview get preview => _preview;
  TransferPreview _preview = TransferPreview.normal;
  @override
  DemoScenario get scenario => _scenario;
  DemoScenario _scenario = DemoScenario.normal;
  bool _failureUsed = false, _unknownUsed = false;
  final Map<String, String> _uploads = {};
  String? _failureFileId;

  @override
  Future<void> prepare(SubmissionDraft draft) async {
    _failureFileId = draft.files[draft.files.length > 1 ? 1 : 0].id;
  }

  @override
  void selectPreview(TransferPreview value) {
    _preview = value;
    _failureUsed = false;
    _unknownUsed = false;
  }

  @override
  void selectScenario(DemoScenario value) => _scenario = value;

  @override
  Future<String> upload(StudyAttachment file, String clientUploadId) async {
    await Future<void>.delayed(delay);
    if (preview == TransferPreview.fileFailure &&
        !_failureUsed &&
        file.id == _failureFileId) {
      _failureUsed = true;
      throw const ApiFailure(
        ApiFailureKind.network,
        '파일 전송 예시가 실패했어요. 성공한 파일은 유지됩니다.',
      );
    }
    final id = 'demo-upload-$clientUploadId';
    _uploads[file.id] = id;
    return id;
  }

  @override
  Future<StudySubmission> create(
    SubmissionDraft draft,
    List<UploadedAttachment> uploaded,
  ) async {
    if (uploaded.length != draft.files.length ||
        List.generate(
          draft.files.length,
          (i) =>
              uploaded[i].localId == draft.files[i].id &&
              _uploads[uploaded[i].localId] == uploaded[i].uploadedId,
        ).any((matches) => !matches)) {
      throw const ApiFailure(ApiFailureKind.rejected, '파일 전송 결과를 확인해주세요.');
    }
    final record = await store.submit(
      session: draft.session,
      title: draft.title,
      content: '',
      type: draft.type,
      attachments: draft.files,
      scenario: scenario,
      clientRequestId: draft.clientRequestId,
    );
    if (preview == TransferPreview.unknownOutcome && !_unknownUsed) {
      _unknownUsed = true;
      throw const ApiFailure(
        ApiFailureKind.outcomeUnknown,
        '제출 응답을 확인하지 못했어요. 다시 보내기 전에 처리 결과를 확인해주세요.',
      );
    }
    return record;
  }

  @override
  Future<StudySubmission?> findByRequest(String clientRequestId) async {
    await Future<void>.delayed(delay);
    return store.forRequest(clientRequestId);
  }
}
