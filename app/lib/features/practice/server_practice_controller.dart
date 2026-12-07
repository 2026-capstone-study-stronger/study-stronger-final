import 'package:flutter/foundation.dart';

import '../../api/api_client.dart' show newRequestId;
import '../../api/api_failure.dart';
import '../../data/api_question_repository.dart';
import '../../models/server_practice.dart';

/// A pending write keeps both its UUID and answers. Unknown outcomes can be
/// read back, or explicitly retried with the same payload, never auto resent.
class ServerPracticeController extends ChangeNotifier {
  ServerPracticeController(
    this.repository,
    List<String> questionIds, {
    this.run,
    this.rated = false,
    this.onRatedCompleted,
    this.sourceSubmissionId,
    this.reviewId,
  }) : questionIds = List.unmodifiable(questionIds);
  final ApiQuestionRepository repository;
  final List<String> questionIds;
  final bool rated;
  final VoidCallback? onRatedCompleted;
  final String? sourceSubmissionId, reviewId;
  final requestId = newRequestId();
  ServerQuestionRun? run;
  final _answers = <String, String>{};
  Map<String, String> get answers => Map.unmodifiable(_answers);
  Map<String, String>? _pendingAnswers;
  bool busy = false, _disposed = false;
  bool get submitted => _pendingAnswers != null;
  String? error;
  bool get completed => run?.completed ?? false;
  bool get canSubmit =>
      !busy &&
      !completed &&
      run != null &&
      run!.items.every((i) => (_answers[i.id] ?? '').trim().isNotEmpty);

  void answer(String itemId, String value) {
    if (busy || submitted || completed) return;
    _answers[itemId] = value;
    notifyListeners();
  }

  Future<void> _load(Future<ServerQuestionRun> Function() action) async {
    if (busy || _disposed) return;
    busy = true;
    error = null;
    notifyListeners();
    try {
      final next = await action();
      if (next.completed && next.rated && !completed) onRatedCompleted?.call();
      if (_disposed) return;
      run = next;
      for (final item in next.items) {
        if (item.answer != null) _answers[item.id] = item.answer!;
      }
    } on ApiFailure catch (failure) {
      if (!_disposed) error = failure.message;
    } catch (_) {
      if (!_disposed) error = '문제 연결을 확인하지 못했어요. 다시 불러와주세요.';
    } finally {
      if (!_disposed) {
        busy = false;
        notifyListeners();
      }
    }
  }

  Future<void> start() => _load(
    () => repository.startRun(
      clientRequestId: requestId,
      questionIds: questionIds,
      rated: rated,
      sourceSubmissionId: sourceSubmissionId,
      reviewId: reviewId,
    ),
  );
  Future<void> reload() =>
      run == null ? start() : _load(() => repository.run(run!.id));
  Future<void> submit() async {
    if (!canSubmit) return;
    final payload = _pendingAnswers ??= Map.unmodifiable(_answers);
    // Local validation failures do not lock answers; definitive server
    // rejections allow correction, uncertain writes keep the original payload.
    await _load(() async {
      try {
        return await repository.submit(run!, payload);
      } on ApiFailure catch (e) {
        if (e.statusCode == 409 && e.code == 'ANSWERS_ALREADY_FINAL') {
          return repository.run(run!.id);
        }
        if (e.kind == ApiFailureKind.rejected &&
            (e.statusCode == null || e.statusCode == 422)) {
          _pendingAnswers = null;
        }
        rethrow;
      }
    });
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
