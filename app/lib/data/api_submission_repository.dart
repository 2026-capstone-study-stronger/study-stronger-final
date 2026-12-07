import 'dart:async';
import 'dart:typed_data';

import '../api/study_api.dart';
import '../api/api_failure.dart';
import '../models/submission.dart';
import '../models/evaluation_progress.dart';
import 'submission_repository.dart';

class ApiSubmissionRepository extends SubmissionRepository {
  ApiSubmissionRepository(this.api);
  final StudyApi api;
  final Map<String, StudySubmission> _records = {};
  final Map<String, TranscriptionDraft> _drafts = {};
  final Set<String> _reading = {};
  final Map<String, List<ExcludedEvaluationItem>> _excluded = {};
  Timer? _poll;
  bool _disposed = false;
  String? lastError;
  @override
  bool get isDemo => false;
  @override
  String? get errorMessage => lastError;
  @override
  List<StudySubmission> get records =>
      List.unmodifiable(_records.values.toList().reversed);
  void publish(StudySubmission r) {
    if (_disposed) return;
    _records[r.id] = r;
    notifyListeners();
  }

  @override
  StudySubmission get(String id) => _records[id]!;
  @override
  StudySubmission? forSession(String id) =>
      records.where((r) => r.session.id == id).firstOrNull;
  @override
  StudySubmission? forRequest(String id) =>
      records.where((r) => r.clientRequestId == id).firstOrNull;
  @override
  TranscriptionDraft? transcription(String id) => _drafts[id];
  @override
  void updateTranscription(String id, TranscriptionDraft draft) {
    if (get(id).status == SubmissionStatus.needsConfirm) {
      _drafts[id] = draft;
      notifyListeners();
    }
  }

  void monitor() {
    _poll ??= Timer.periodic(const Duration(seconds: 3), (_) {
      for (final r in records) {
        if (r.status == SubmissionStatus.analyzing) {
          unawaited(refreshEvaluation(r.id));
        }
      }
    });
  }

  @override
  Future<void> evaluate(String id, {bool retry = false}) async {
    if (retry || get(id).status == SubmissionStatus.analyzing) return;
    try {
      await api.evaluate(id);
      publish(
        get(id).withStatus(
          SubmissionStatus.analyzing,
          evaluationStartedAt: DateTime.now(),
          evaluationStage: EvaluationStage.transcribing,
        ),
      );
      monitor();
      await refreshEvaluation(id);
    } catch (e) {
      if (e is ApiFailure && e.kind == ApiFailureKind.integrationWaiting) {
        publish(get(id).withStatus(SubmissionStatus.waitingIntegration));
      } else if (e is ApiFailure && e.kind != ApiFailureKind.outcomeUnknown) {
        lastError = e.message;
        notifyListeners();
      } else {
        // A lost write response may still have queued a durable job. Read only.
        publish(
          get(id).withStatus(
            SubmissionStatus.analyzing,
            remoteMessage: '채점 접수 여부를 확인 중이에요.',
          ),
        );
        monitor();
        await refreshEvaluation(id);
      }
    }
  }

  @override
  Future<void> refreshEvaluation(String id) async {
    if (!_reading.add(id) || _disposed) return;
    try {
      final s = await api.status(id);
      final state = s['status'];
      final stage = s['stage'];
      final counts = EvaluationCounts.fromJson(s);
      var status = get(id).status;
      ExampleEvaluation? result = get(id).evaluation;
      if (stage == 'WAITING_CONFIRM' || state == 'WAITING_CONFIRM') {
        if (!_drafts.containsKey(id)) _drafts[id] = await _loadDraft(id);
        status = SubmissionStatus.needsConfirm;
      } else if (state == 'COMPLETED' || state == 'NEEDS_REVIEW') {
        final data = await api.result(id);
        result = parseResult(data);
        status =
            result.questions.isNotEmpty &&
                result.questions.every((q) => q.grade == null)
            ? SubmissionStatus.insufficient
            : SubmissionStatus.completed;
      } else if (state == 'QUEUED' || state == 'PROCESSING') {
        status = SubmissionStatus.analyzing;
      } else if (state == 'FAILED') {
        status = SubmissionStatus.failed;
      } else if (state == 'REJECTED') {
        final code = (s['error'] as Map?)?['errorCode'];
        status = ['UNREADABLE', 'NO_HANDWRITING'].contains(code)
            ? SubmissionStatus.recognitionFailed
            : SubmissionStatus.insufficient;
      } else {
        throw const FormatException('알 수 없는 서버 처리 상태');
      }
      // Results can arrive out of order. A finished item is useful while the
      // overall submission is still PROCESSING, and also if another item fails.
      if (stage != 'TRANSCRIBING' &&
          counts.processed > 0 &&
          (counts.processed > get(id).evaluationCounts.processed ||
              result == null) &&
          state != 'COMPLETED' &&
          state != 'NEEDS_REVIEW') {
        try {
          final data = await api.result(id);
          if ((data['items'] as List?)?.isNotEmpty ?? false) {
            result = parseResult(data);
          }
        } catch (_) {
          // Keep already received items. Leave counts unchanged so the next
          // poll retries the read instead of hiding a completed result forever.
          rethrow;
        }
      }
      if (stage != 'TRANSCRIBING' && !_excluded.containsKey(id)) {
        try {
          final t = await api.transcription(id);
          _readExcluded(id, t);
        } catch (_) {
          // Optional annotations must not hide an otherwise valid evaluation.
        }
      }
      if (!_disposed) {
        lastError = null;
        publish(
          get(id).withStatus(
            status,
            evaluation: result,
            evaluationStage: stage == 'TRANSCRIBING'
                ? EvaluationStage.transcribing
                : EvaluationStage.evaluating,
            remoteMessage: (s['error'] as Map?)?['message'] as String?,
            evaluationCounts: counts,
            excludedItems: _excluded[id],
          ),
        );
      }
    } on ApiFailure catch (e) {
      if (e.code == 'EVALUATION_NOT_REQUESTED') return;
      if (!_disposed) {
        lastError = e.message;
        notifyListeners();
      }
    } catch (_) {
      if (!_disposed) {
        lastError = '서버 응답을 확인하지 못했어요. 상태를 다시 조회합니다.';
        notifyListeners();
      }
    } finally {
      _reading.remove(id);
    }
  }

  Future<TranscriptionDraft> _loadDraft(String id) async {
    final t = await api.transcription(id);
    _readExcluded(id, t);
    final images = <int, Uint8List>{};
    for (final c in (t['checkItems'] as List? ?? [])) {
      final page = c['page'] as int;
      if (!images.containsKey(page)) {
        try {
          images[page] = Uint8List.fromList(
            await api.client.download('/submissions/$id/pages/$page/image'),
          );
        } catch (_) {
          /* Text confirmation remains available. */
        }
      }
    }
    return TranscriptionDraft(
      version: t['version'] as int,
      checks: [
        for (final c in (t['checkItems'] as List? ?? []))
          ReadingCheck(
            blockId: c['blockId'] as String,
            lineIndex: c['lineIndex'] as int?,
            originalReading: c['aiReading'] as String,
            page: c['page'] as int,
            bbox: (c['bbox'] as List?)
                ?.map((e) => (e as num).toDouble())
                .toList(),
            imageBytes: images[c['page']],
          ),
      ],
      questions: [
        for (final q in (t['finalSelection'] as List? ?? []))
          if (q['decision'] == 'ASK')
            FinalAnswerCheck(
              itemIndex: q['itemIndex'] as int,
              itemLabel: q['itemLabel'] as String?,
              question: q['confirmQuestion'] is String
                  ? q['confirmQuestion'] as String
                  : '작성한 최종 풀이를 확인해주세요.',
              choices: const [],
            ),
      ],
    );
  }

  void _readExcluded(String id, Map<String, dynamic> data) {
    if (data['submissionId'] != null && data['submissionId'] != id) {
      throw const FormatException('다른 제출의 전사 자료입니다.');
    }
    _excluded[id] = List.unmodifiable([
      for (final row in data['excludedItems'] as List? ?? [])
        ExcludedEvaluationItem.fromJson(Map<String, dynamic>.from(row as Map)),
    ]);
  }

  @override
  Future<void> confirmTranscription(String id) async {
    final draft = _drafts[id]!;
    await api.confirmTranscription(id, draft);
    _drafts.remove(id);
    publish(
      get(id).withStatus(
        SubmissionStatus.analyzing,
        evaluationStartedAt: DateTime.now(),
        evaluationStage: EvaluationStage.evaluating,
      ),
    );
    monitor();
  }

  @override
  Future<bool> cancelUnrecognizedEvaluation(String id) async => false;
  @override
  Future<StudySubmission> replaceAttachment({
    required String submissionId,
    required String attachmentId,
    required StudyAttachment replacement,
  }) async =>
      throw const ApiFailure(ApiFailureKind.rejected, '서버의 재제출 방식 확인이 필요해요.');
  @override
  void dispose() {
    _disposed = true;
    _poll?.cancel();
    super.dispose();
  }
}

ExampleEvaluation parseResult(Map<String, dynamic> data) {
  final rows =
      data['items'] as List? ??
      (data['evaluation'] is Map
          ? [
              {
                'itemIndex': data['evaluation']['itemIndex'] ?? 0,
                'result': data,
              },
            ]
          : <Map<String, dynamic>>[]);
  if (rows.isEmpty) throw const FormatException('문항 결과가 없습니다.');
  final questions = [for (final row in rows) _question(row as Map)]
    ..sort((a, b) => a.itemIndex.compareTo(b.itemIndex));
  if (questions.any((q) => q.itemIndex < 0) ||
      questions.map((q) => q.itemIndex).toSet().length != questions.length) {
    throw const FormatException('문항 결과 식별자를 확인해주세요.');
  }
  String provided(String Function(ExampleEvaluation) pick) => questions
      .where((q) => q.feedback != null && pick(q.feedback!).trim().isNotEmpty)
      .map(
        (q) => questions.length == 1
            ? pick(q.feedback!)
            : '문항 ${q.displayLabel} · ${pick(q.feedback!)}',
      )
      .join('\n\n');
  return ExampleEvaluation(
    summary: provided((f) => f.summary),
    strength: provided((f) => f.strength),
    improvement: provided((f) => f.improvement ?? ''),
    nextAction: provided((f) => f.nextAction),
    items: [
      for (final row in rows)
        for (final concept
            in (row['result']?['evaluation']?['weakConcepts'] as List? ?? []))
          FeedbackItem(
            concept['name'] as String,
            concept['reason'] as String,
            (row['result']['evaluation']['nextDirection'] as String?) ?? '',
            conceptCode: concept['conceptId'] as String,
            conceptName: concept['name'] as String,
          ),
    ],
    questions: questions,
  );
}

QuestionEvaluation _question(Map row) {
  final raw = row['result'] as Map?;
  final e = raw?['evaluation'] as Map?;
  if (raw == null || raw['status'] != 'COMPLETED' || e == null) {
    return QuestionEvaluation(
      itemIndex: row['itemIndex'] as int,
      status: QuestionEvaluationStatus.failed,
    );
  }
  final summary = e['feedbackSummary'] as Map? ?? {};
  return QuestionEvaluation(
    itemIndex: row['itemIndex'] as int,
    itemLabel: e['itemLabel'] as String?,
    needsReview:
        e['resultStatus'] == 'NEEDS_REVIEW' ||
        e['isProvisional'] == true ||
        (row['detailedFeedback'] is Map &&
            row['detailedFeedback']['needsReview'] == true),
    status: QuestionEvaluationStatus.completed,
    grade: e['resultStatus'] == 'INVALID' ? null : e['grade'] as String?,
    levels: {
      for (final c in (e['criteria'] as List? ?? []))
        if (c['criterionId'] != 'FINAL_ANSWER')
          '${c['label']}': '${c['level']}',
    },
    feedback: ExampleEvaluation(
      summary: e['feedback'] as String? ?? '',
      strength: summary['strength'] as String? ?? '',
      improvement: summary['improvement'] as String?,
      nextAction: summary['nextAction'] as String? ?? '',
      items: [
        for (final c in (e['criteria'] as List? ?? []))
          FeedbackItem(
            '${c['label']} · ${c['level']}',
            c['rationale'] as String? ?? '',
            (e['feedbackDetail']?['concepts'] as List? ?? []).join(' · '),
            location: (c['evidenceBlockIds'] as List? ?? []).join(', '),
          ),
      ],
    ),
  );
}
