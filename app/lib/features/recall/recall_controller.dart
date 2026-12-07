import 'package:flutter/foundation.dart';

import '../../api/api_client.dart' show newRequestId;
import '../../api/api_failure.dart';
import '../../data/recall_repository.dart';
import '../../models/server_practice.dart';

class RecallController extends ChangeNotifier {
  RecallController(this.repository, this.sessionId, {this.initialId});
  final RecallRepository repository;
  final String sessionId;
  final String? initialId;
  final requestId = newRequestId();
  ServerRecall? recall;
  final _answers = <int, String>{};
  Map<int, String> get answers => Map.unmodifiable(_answers);
  bool busy = false, pendingWrite = false, _disposed = false;
  int index = 0;
  String? error;
  bool get saved =>
      recall != null && ['SUBMITTED', 'EVALUATED'].contains(recall!.status);
  bool get completed =>
      saved &&
      recall!.status == 'EVALUATED' &&
      recall!.evaluationStatus == 'COMPLETED';
  bool get editing => recall?.status == 'READY' && !pendingWrite && !busy;
  bool get hasDraft => !saved && _answers.values.any((a) => a.isNotEmpty);
  bool get canSubmit =>
      !busy &&
      !saved &&
      recall != null &&
      recall!.questions.isNotEmpty &&
      recall!.questions.every(
        (q) =>
            (_answers[q.number]?.trim().isNotEmpty ?? false) &&
            _answers[q.number]!.length <= 20000,
      );
  void answer(int number, String value) {
    if (!editing) return;
    _answers[number] = value;
    notifyListeners();
  }

  void move(int delta) {
    if (busy || recall == null) return;
    index = (index + delta).clamp(0, recall!.questions.length - 1);
    notifyListeners();
  }

  void _accept(ServerRecall next) {
    if (next.questions.isEmpty ||
        next.questions.map((q) => q.number).toSet().length !=
            next.questions.length ||
        (recall != null && next.id != recall!.id)) {
      throw const FormatException('회상 응답 불일치');
    }
    recall = next;
    for (final q in next.questions) {
      if (q.answer != null) _answers[q.number] = q.answer!;
    }
  }

  Future<void> _load(Future<ServerRecall> Function() action) async {
    if (busy || _disposed) return;
    busy = true;
    error = null;
    notifyListeners();
    try {
      final next = await action();
      if (!_disposed) _accept(next);
    } catch (failure) {
      if (!_disposed) {
        error = failure is ApiFailure
            ? failure.message
            : '회상 내용을 확인하지 못했어요. 작성한 답변은 이 화면에 유지돼요.';
      }
    } finally {
      if (!_disposed) {
        busy = false;
        notifyListeners();
      }
    }
  }

  Future<void> start() => _load(
    () => initialId == null
        ? repository.create(sessionId, requestId)
        : repository.read(initialId!),
  );
  Future<void> refresh() =>
      recall == null ? start() : _load(() => repository.read(recall!.id));
  Future<void> submit() async {
    if (!canSubmit || _disposed) return;
    final payload = Map<int, String>.unmodifiable(_answers);
    pendingWrite = true;
    await _load(() async {
      try {
        final next = await repository.submit(recall!, payload);
        if (!['SUBMITTED', 'EVALUATED'].contains(next.status)) {
          throw const FormatException('저장 여부 불확실');
        }
        return next;
      } on ApiFailure catch (failure) {
        if (failure.kind == ApiFailureKind.rejected &&
            failure.statusCode != 409) {
          pendingWrite = false;
        }
        rethrow;
      }
    });
  }

  Future<void> retryEvaluation() async {
    if (!saved || recall!.evaluationStatus != 'FAILED') return;
    await _load(() async {
      await repository.evaluate(recall!.id);
      return repository.read(recall!.id);
    });
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
