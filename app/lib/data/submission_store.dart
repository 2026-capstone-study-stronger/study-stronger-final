import 'dart:async';

import 'package:flutter/foundation.dart';

import 'submission_repository.dart';

import '../models/study.dart';
import '../models/submission.dart';
import 'attachment_service.dart';
import 'evaluation_fixtures.dart';
import '../api/api_failure.dart';

/// All outcomes are fixtures selected by the user, never inferred from content.
class DummyEvaluationService {
  const DummyEvaluationService({this.delay = const Duration(seconds: 35)});
  final Duration delay;
  Future<SubmissionStatus> evaluate(DemoScenario scenario) async {
    final wait =
        (scenario == DemoScenario.transcriptionCheck ||
                scenario == DemoScenario.multipleChecks) &&
            delay > const Duration(seconds: 2)
        ? const Duration(seconds: 2)
        : delay;
    await Future<void>.delayed(wait);
    return switch (scenario) {
      DemoScenario.normal => SubmissionStatus.completed,
      DemoScenario.transcriptionCheck ||
      DemoScenario.multipleChecks => SubmissionStatus.needsConfirm,
      DemoScenario.blurryPhoto => SubmissionStatus.completed,
      DemoScenario.insufficient => SubmissionStatus.insufficient,
      DemoScenario.recognitionFailure => SubmissionStatus.recognitionFailed,
      DemoScenario.evaluationFailure => SubmissionStatus.failed,
      DemoScenario.integrationWaiting => SubmissionStatus.waitingIntegration,
    };
  }

  static const result = generalEvaluation;
}

/// In-memory mock implementation. Real adapters implement SubmissionRepository.
class SubmissionStore extends SubmissionRepository {
  SubmissionStore({
    this.service = const DummyEvaluationService(),
    this.saveDelay = const Duration(milliseconds: 600),
  });
  final DummyEvaluationService service;
  final Duration saveDelay;
  final List<StudySubmission> _records = [];
  final Set<String> _savingSessions = {};
  final Map<String, TranscriptionDraft> _transcriptions = {};
  bool _disposed = false;
  int _sequence = 0;
  @override
  List<StudySubmission> get records => List.unmodifiable(_records.reversed);
  @override
  TranscriptionDraft? transcription(String id) => _transcriptions[id];

  @override
  void updateTranscription(String id, TranscriptionDraft draft) {
    if (get(id).status != SubmissionStatus.needsConfirm) return;
    _transcriptions[id] = draft;
    notifyListeners();
  }

  @override
  Future<void> confirmTranscription(String id) async {
    final record = get(id);
    final draft = _transcriptions[id];
    if (record.status != SubmissionStatus.needsConfirm ||
        draft == null ||
        !draft.isComplete) {
      return;
    }
    _transcriptions[id] = draft.confirm();
    final pending = record.withStatus(
      SubmissionStatus.analyzing,
      evaluationStartedAt: DateTime.now(),
      evaluationStage: EvaluationStage.evaluating,
    );
    _replace(pending);
    unawaited(_evaluateConfirmed(pending));
  }

  Future<void> _evaluateConfirmed(StudySubmission pending) async {
    final id = pending.id;
    try {
      final outcome = await service.evaluate(DemoScenario.normal);
      if (!_disposed && get(id).status == SubmissionStatus.analyzing) {
        _replace(
          pending.withStatus(
            outcome,
            evaluation: DummyEvaluationService.result,
          ),
        );
      }
    } catch (_) {
      if (!_disposed) _replace(pending.withStatus(SubmissionStatus.failed));
    }
  }

  @override
  StudySubmission get(String id) =>
      _records.firstWhere((record) => record.id == id);
  @override
  StudySubmission? forSession(String id) {
    for (final record in _records.reversed) {
      if (record.session.id == id) return record;
    }
    return null;
  }

  @override
  StudySubmission? forRequest(String requestId) {
    for (final record in _records) {
      if (record.clientRequestId == requestId) return record;
    }
    return null;
  }

  /// Only an unreadable, latest submission may be cancelled in this demo.
  @override
  Future<bool> cancelUnrecognizedEvaluation(String id) async {
    final record = get(id);
    if (record.status != SubmissionStatus.recognitionFailed ||
        forSession(record.session.id)?.id != id ||
        _savingSessions.contains(record.session.id)) {
      return false;
    }
    _replace(record.withStatus(SubmissionStatus.cancelled));
    return true;
  }

  /// Creates a separate memory-only submission; the original stays available.
  @override
  Future<StudySubmission> replaceAttachment({
    required String submissionId,
    required String attachmentId,
    required StudyAttachment replacement,
  }) async {
    final old = get(submissionId);
    final canReplace =
        old.status == SubmissionStatus.recognitionFailed ||
        (old.status == SubmissionStatus.completed &&
            old.scenario == DemoScenario.blurryPhoto);
    if (!canReplace || forSession(old.session.id)?.id != old.id) {
      throw StateError('이 제출은 더 이상 교체할 수 없어요.');
    }
    if (_savingSessions.contains(old.session.id)) {
      throw StateError('이미 저장 중입니다.');
    }
    final index = old.attachments.indexWhere((file) => file.id == attachmentId);
    if (index < 0) throw StateError('첨부 파일을 찾을 수 없어요.');
    final updated = List<StudyAttachment>.of(old.attachments);
    updated[index] = replacement;
    if (updated.map((file) => file.id).toSet().length != updated.length) {
      throw const FormatException('같은 파일을 중복 선택할 수 없어요.');
    }
    AttachmentService.validateFiles(updated);
    _savingSessions.add(old.session.id);
    try {
      await AttachmentService.validatePageLimit(updated);
      await Future<void>.delayed(saveDelay);
      if (_disposed) throw StateError('저장소가 닫혔습니다.');
      if (forSession(old.session.id)?.id != old.id ||
          get(old.id).status != old.status) {
        throw StateError('제출 상태가 바뀌었어요. 다시 확인해주세요.');
      }
      final next = StudySubmission(
        id: 'submission-${DateTime.now().microsecondsSinceEpoch}-${++_sequence}',
        session: old.session,
        title: old.title,
        content: old.content,
        type: old.type,
        attachments: updated,
        scenario: DemoScenario.normal,
        createdAt: DateTime.now(),
        previousSubmissionId: old.id,
      );
      _records.add(next);
      notifyListeners();
      return next;
    } finally {
      _savingSessions.remove(old.session.id);
    }
  }

  Future<StudySubmission> submit({
    required StudySession session,
    required String title,
    required String content,
    required OutputType type,
    required List<StudyAttachment> attachments,
    required DemoScenario scenario,
    String? clientRequestId,
  }) async {
    if (_savingSessions.contains(session.id)) throw StateError('이미 제출 중입니다.');
    final previous = clientRequestId == null
        ? null
        : forRequest(clientRequestId);
    if (previous != null) {
      final same =
          previous.session.id == session.id &&
          previous.title == title.trim() &&
          previous.type == type &&
          previous.content == content.trim() &&
          previous.scenario == scenario &&
          previous.attachments.length == attachments.length &&
          List.generate(
            attachments.length,
            (i) =>
                previous.attachments[i].id == attachments[i].id &&
                previous.attachments[i].name == attachments[i].name &&
                listEquals(previous.attachments[i].bytes, attachments[i].bytes),
          ).every((e) => e);
      if (!same) {
        throw const ApiFailure(
          ApiFailureKind.rejected,
          '같은 요청에 다른 내용을 보낼 수 없어요.',
          code: 'IDEMPOTENCY_CONFLICT',
        );
      }
      return previous;
    }
    final existing = forSession(session.id);
    if (existing != null) return existing;
    if (title.trim().isEmpty) throw ArgumentError('제목을 입력해주세요.');
    if (content.trim().isNotEmpty) {
      throw ArgumentError('학습 산출물은 사진·PDF로 제출해주세요.');
    }
    AttachmentService.validateFiles(attachments);
    _savingSessions.add(session.id);
    try {
      await AttachmentService.validatePageLimit(attachments);
      await Future<void>.delayed(saveDelay);
      if (_disposed) throw StateError('저장소가 닫혔습니다.');
      final record = StudySubmission(
        id: 'submission-${DateTime.now().microsecondsSinceEpoch}-${++_sequence}',
        session: session,
        title: title.trim(),
        content: content.trim(),
        type: type,
        attachments: attachments,
        scenario: scenario,
        createdAt: DateTime.now(),
        clientRequestId: clientRequestId,
      );
      _records.add(record);
      notifyListeners();
      return record;
    } finally {
      _savingSessions.remove(session.id);
    }
  }

  @override
  Future<void> evaluate(String id, {bool retry = false}) async {
    final record = get(id);
    if (record.status != SubmissionStatus.saved &&
        !(retry && record.status == SubmissionStatus.failed)) {
      return;
    }
    final pending = record.withStatus(
      SubmissionStatus.analyzing,
      evaluationStartedAt: DateTime.now(),
      evaluationStage:
          !retry &&
              (record.scenario == DemoScenario.transcriptionCheck ||
                  record.scenario == DemoScenario.multipleChecks)
          ? EvaluationStage.transcribing
          : EvaluationStage.evaluating,
    );
    _replace(pending);
    try {
      final outcome = await service.evaluate(
        retry ? DemoScenario.normal : record.scenario,
      );
      if (!_disposed) {
        if (outcome == SubmissionStatus.needsConfirm) {
          _transcriptions[id] = record.scenario == DemoScenario.multipleChecks
              ? TranscriptionDraft.multipleExample()
              : TranscriptionDraft.example();
        }
        _replace(
          pending.withStatus(
            outcome,
            evaluation: outcome == SubmissionStatus.completed
                ? DummyEvaluationService.result
                : null,
          ),
        );
      }
    } catch (_) {
      if (!_disposed) _replace(pending.withStatus(SubmissionStatus.failed));
    }
  }

  /// Status read only: waiting must not create a new evaluation job.
  @override
  Future<void> refreshEvaluation(String id) async {
    get(id);
    await Future<void>.delayed(const Duration(milliseconds: 350));
    if (!_disposed) notifyListeners();
  }

  void _replace(StudySubmission record) {
    final index = _records.indexWhere((item) => item.id == record.id);
    _records[index] = record;
    notifyListeners();
  }

  void seed(List<StudySession> sessions) {
    if (_records.isNotEmpty) return;
    for (var i = 0; i < sessions.length; i++) {
      _records.add(
        StudySubmission(
          id: 'demo-submission-$i',
          session: sessions[i],
          title: ['미분계수의 의미 · 예시', '등비수열 풀이 · 예시', '풀이 보완이 필요한 기록 · 예시'][i],
          content: '미리 넣어 둔 예시 내용입니다. 실제 제출물이나 AI 평가가 아닙니다.\n개념의 정의와 적용 조건을 정리하고, 풀이 단계를 설명합니다.',
          type: i == 0 ? OutputType.concept : OutputType.solution,
          attachments: [],
          createdAt: sessions[i].endedAt,
          scenario: DemoScenario.normal,
          seeded: true,
          status: i == 2
              ? SubmissionStatus.insufficient
              : SubmissionStatus.completed,
          evaluation: i == 2
              ? null
              : (i == 0 ? conceptEvaluation : solutionEvaluation),
        ),
      );
    }
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
