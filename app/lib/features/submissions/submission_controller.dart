import 'dart:convert';

import 'package:flutter/foundation.dart';

import '../../api/api_failure.dart';
import '../../core/request_id.dart';
import '../../data/study_repository.dart';
import '../../data/attachment_service.dart';
import '../../data/submission_transfer.dart';
import '../../data/submission_preview.dart';
import '../../models/study.dart';
import '../../models/submission.dart';
import '../../models/submission_draft.dart';

export '../../data/submission_preview.dart' show TransferPreview;

enum UploadPhase { waiting, sending, completed, failed }

class UploadState {
  UploadState(this.file, this.clientUploadId);
  final StudyAttachment file;
  final String clientUploadId;
  UploadPhase phase = UploadPhase.waiting;
  String? uploadedId;
}

/// Coordinates form state only. Uploads, persistence, response readback and
/// preview failures belong to the injected transfer implementation.
class SubmissionController extends ChangeNotifier {
  SubmissionController(
    StudyRepository repository, {
    SubmissionTransfer? transfer,
  }) : _transfer = transfer ?? repository.createSubmissionTransfer();

  final SubmissionTransfer _transfer;
  final Map<String, UploadState> uploads = {};
  bool busy = false, outcomeUnknown = false, _disposed = false;
  ApiFailure? error;
  String? clientRequestId, _body;

  SubmissionPreviewControls? get previewControls =>
      _transfer is SubmissionPreviewControls
      ? _transfer as SubmissionPreviewControls
      : null;

  void selectPreview(TransferPreview value) {
    if (busy || outcomeUnknown) return;
    previewControls?.selectPreview(value);
    error = null;
    _emit();
  }

  void selectScenario(DemoScenario value) {
    if (busy || outcomeUnknown) return;
    previewControls?.selectScenario(value);
    _body = null;
    error = null;
    _emit();
  }

  void syncFiles(List<StudyAttachment> files) {
    if (busy || outcomeUnknown) return;
    uploads.removeWhere((id, _) => !files.any((f) => f.id == id));
    for (final file in files) {
      final old = uploads[file.id];
      if (old == null ||
          old.file.name != file.name ||
          !listEquals(old.file.bytes, file.bytes)) {
        uploads[file.id] = UploadState(file, newRequestId());
      }
    }
    _emit();
  }

  Future<StudySubmission?> submit({
    required StudySession session,
    required String title,
    required OutputType type,
    required List<StudyAttachment> files,
  }) async {
    if (busy || outcomeUnknown) return null;
    AttachmentService.validateFiles(files);
    if (files.map((file) => file.id).toSet().length != files.length) {
      throw const FormatException('같은 파일을 중복 선택할 수 없어요.');
    }
    syncFiles(files);
    final body = jsonEncode([
      session.id,
      title.trim(),
      type.name,
      files.map((f) => uploads[f.id]!.clientUploadId).toList(),
    ]);
    if (_body != body) {
      _body = body;
      clientRequestId = newRequestId();
    }
    final draft = SubmissionDraft(
      session: session,
      title: title.trim(),
      type: type,
      files: files,
      clientRequestId: clientRequestId!,
    );
    busy = true;
    error = null;
    _emit();
    var creating = false;
    try {
      await AttachmentService.validatePageLimit(draft.files);
      await _transfer.prepare(draft);
      if (_disposed) return null;
      for (final file in draft.files) {
        final upload = uploads[file.id]!;
        if (upload.phase == UploadPhase.completed) continue;
        upload.phase = UploadPhase.sending;
        _emit();
        try {
          upload.uploadedId = await _transfer.upload(
            file,
            upload.clientUploadId,
          );
          upload.phase = UploadPhase.completed;
        } catch (_) {
          upload.phase = UploadPhase.failed;
          rethrow;
        }
        if (_disposed) return null;
        _emit();
      }
      creating = true;
      final record = await _transfer.create(draft, [
        for (final file in draft.files)
          UploadedAttachment(
            localId: file.id,
            uploadedId: uploads[file.id]!.uploadedId!,
          ),
      ]);
      return _disposed ? null : record;
    } on FormatException catch (e) {
      error = ApiFailure(ApiFailureKind.rejected, e.message);
      return null;
    } on ApiFailure catch (e) {
      if (creating && e.kind == ApiFailureKind.outcomeUnknown) {
        outcomeUnknown = true;
      }
      error = e;
      return null;
    } catch (_) {
      // A generic failure after starting a write may hide a committed record.
      outcomeUnknown = creating;
      error = ApiFailure(
        creating ? ApiFailureKind.outcomeUnknown : ApiFailureKind.network,
        creating
            ? '제출 응답을 확인하지 못했어요. 다시 보내기 전에 처리 결과를 확인해주세요.'
            : '파일 전송을 확인하지 못했어요. 입력은 유지됩니다.',
      );
      return null;
    } finally {
      busy = false;
      _emit();
    }
  }

  Future<StudySubmission?> reconcile() async {
    if (busy || !outcomeUnknown || clientRequestId == null) return null;
    busy = true;
    error = null;
    _emit();
    try {
      final record = await _transfer.findByRequest(clientRequestId!);
      if (_disposed) return null;
      if (record == null) {
        error = const ApiFailure(
          ApiFailureKind.outcomeUnknown,
          '아직 제출 여부를 확인하지 못했어요. 잠시 후 다시 확인해주세요.',
        );
      } else {
        outcomeUnknown = false;
      }
      return record;
    } on ApiFailure catch (e) {
      error = e;
      return null;
    } catch (_) {
      error = const ApiFailure(
        ApiFailureKind.network,
        '처리 결과를 불러오지 못했어요. 다시 확인해주세요.',
      );
      return null;
    } finally {
      busy = false;
      _emit();
    }
  }

  void _emit() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
