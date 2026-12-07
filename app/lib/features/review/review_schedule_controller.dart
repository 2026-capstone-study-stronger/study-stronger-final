import 'package:flutter/foundation.dart';

import '../../api/api_failure.dart';
import '../../data/api_question_repository.dart';
import '../../models/server_practice.dart';

/// Reads schedules only. A solved question does not locally complete a schedule.
class ReviewScheduleController extends ChangeNotifier {
  ReviewScheduleController(this.repository);
  final ApiQuestionRepository repository;
  final _tasks = <ServerReviewTask>[];
  List<ServerReviewTask> get tasks {
    final sorted = [..._tasks]..sort((a, b) => a.dueAt.compareTo(b.dueAt));
    return List.unmodifiable(sorted);
  }

  bool busy = false, hasMore = true, _disposed = false;
  bool _retryReset = false;
  String? error;

  Future<void> load({bool reset = false}) async {
    if (busy || _disposed) return;
    busy = true;
    error = null;
    notifyListeners();
    final restarting = reset || _retryReset;
    try {
      final page = await repository.reviews(
        offset: restarting ? 0 : _tasks.length,
      );
      if (_disposed) return;
      if (restarting) _tasks.clear();
      for (final task in page.items) {
        if (!_tasks.any((saved) => saved.id == task.id)) _tasks.add(task);
      }
      hasMore = page.hasMore;
      _retryReset = false;
    } catch (failure) {
      if (!_disposed) {
        _retryReset = restarting;
        error = failure is ApiFailure
            ? failure.message
            : '복습 일정을 불러오지 못했어요. 다시 시도해주세요.';
      }
    } finally {
      if (!_disposed) {
        busy = false;
        notifyListeners();
      }
    }
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
