import 'package:flutter/foundation.dart';

import '../../api/api_client.dart' show newRequestId;
import '../../api/api_failure.dart';
import '../../data/api_learning_repository.dart';
import '../../models/learning_context.dart';
import '../../models/server_practice.dart';

class SessionReviewController extends ChangeNotifier {
  SessionReviewController(this.repository);
  final ApiLearningRepository repository;
  String? sessionId, error;
  ReviewDifficulty difficulty = ReviewDifficulty.all;
  LearningContextSnapshot? context;
  ReviewCandidatesSnapshot? candidates;
  bool busy = false, pendingWrite = false, _disposed = false;
  int _generation = 0;
  String _requestId = newRequestId();
  bool get canStart =>
      !busy && sessionId != null && (candidates?.availableCount ?? 0) > 0;

  Future<void> select(String id, ReviewDifficulty level) async {
    if (pendingWrite || _disposed) return;
    final generation = ++_generation;
    sessionId = id;
    difficulty = level;
    context = null;
    candidates = null;
    error = null;
    busy = true;
    _requestId = newRequestId();
    notifyListeners();
    try {
      final values = await Future.wait<Object>([
        repository.context(id),
        repository.candidates(id, difficulty: level),
      ]);
      if (_disposed || generation != _generation) return;
      final scope = values[0] as LearningContextSnapshot;
      final found = values[1] as ReviewCandidatesSnapshot;
      if (scope.sessionId != id || found.sessionId != id) {
        throw const ApiFailure(
          ApiFailureKind.invalidResponse,
          '선택한 학습의 응답을 확인해주세요.',
        );
      }
      context = scope;
      candidates = found;
    } catch (failure) {
      if (!_disposed && generation == _generation) error = _message(failure);
    } finally {
      if (!_disposed && generation == _generation) {
        busy = false;
        notifyListeners();
      }
    }
  }

  Future<ServerQuestionRun?> start() async {
    if (!canStart || _disposed) return null;
    busy = true;
    pendingWrite = true;
    error = null;
    notifyListeners();
    try {
      final run = await repository.startReview(
        requestId: _requestId,
        sessionId: sessionId!,
        difficulty: difficulty,
        count: candidates!.availableCount.clamp(1, 5),
      );
      return _disposed ? null : run;
    } catch (failure) {
      if (!_disposed) {
        error = _message(failure);
        if (failure is ApiFailure &&
            failure.kind == ApiFailureKind.rejected &&
            failure.statusCode != 409) {
          pendingWrite = false;
        }
      }
      return null;
    } finally {
      if (!_disposed) {
        busy = false;
        notifyListeners();
      }
    }
  }

  Future<void> reloadAfterRun() async {
    if (_disposed || sessionId == null) return;
    pendingWrite = false;
    await select(sessionId!, difficulty);
  }

  String _message(Object failure) =>
      failure is ApiFailure ? failure.message : '복습 범위를 불러오지 못했어요. 다시 확인해주세요.';
  @override
  void dispose() {
    _disposed = true;
    _generation++;
    super.dispose();
  }
}
