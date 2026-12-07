import 'package:flutter/foundation.dart';

import '../../data/submission_repository.dart';
import '../../models/evaluation_notice.dart';
import '../../models/submission.dart';

/// Observes app-wide state, independent of whichever screen is visible.
/// Only a running -> terminal transition creates a notice, never seeded history.
class EvaluationInbox extends ChangeNotifier {
  EvaluationInbox(this.store) {
    _snapshot();
    store.addListener(_changed);
  }
  final SubmissionRepository store;
  final Map<String, SubmissionStatus> _previous = {};
  final List<EvaluationNotice> _notices = [];
  int _sequence = 0;
  List<EvaluationNotice> get notices => List.unmodifiable(_notices.reversed);
  bool get isDemo => store.isDemo;
  String? get errorMessage => store.errorMessage;
  int get unreadCount => _notices.where((n) => !n.isRead).length;
  List<StudySubmission> get active => store.records
      .where((r) => r.status == SubmissionStatus.analyzing)
      .toList();
  void _snapshot() {
    for (final record in store.records) {
      _previous[record.id] = record.status;
    }
  }

  void _changed() {
    for (final record in store.records.reversed) {
      final wasRunning = _previous[record.id] == SubmissionStatus.analyzing;
      if (wasRunning && record.status != SubmissionStatus.analyzing) {
        _notices.add(
          EvaluationNotice(
            id: ++_sequence,
            submissionId: record.id,
            recordTitle: record.title,
            status: record.status,
            createdAt: DateTime.now(),
            isExample: record.isExample,
          ),
        );
      }
    }
    _snapshot();
    notifyListeners();
  }

  void markRead(int id) {
    for (final notice in _notices) {
      if (notice.id == id) notice.isRead = true;
    }
    notifyListeners();
  }

  void markAllRead() {
    for (final notice in _notices) {
      notice.isRead = true;
    }
    notifyListeners();
  }

  @override
  void dispose() {
    store.removeListener(_changed);
    super.dispose();
  }
}
