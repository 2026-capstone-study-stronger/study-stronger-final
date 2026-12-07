import 'dart:async';
import 'dart:collection';

import 'package:flutter/foundation.dart';

import '../../models/evaluation_notice.dart';

/// Only controls temporary presentation. Dismissing never deletes inbox history.
class EvaluationPopupController extends ChangeNotifier {
  EvaluationPopupController({this.duration = const Duration(seconds: 6)});
  final Duration duration;
  final Queue<EvaluationNotice> _queue = Queue();
  final Set<int> _shown = {};
  EvaluationNotice? current;
  Timer? _timer;

  void enqueue(Iterable<EvaluationNotice> notices) {
    for (final notice in notices) {
      if (_shown.add(notice.id)) _queue.add(notice);
    }
    if (current == null) _next();
  }

  void dismiss() {
    _timer?.cancel();
    current = null;
    _next();
  }

  void _next() {
    if (_queue.isNotEmpty) {
      current = _queue.removeFirst();
      _timer = Timer(duration, dismiss);
    }
    notifyListeners();
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }
}
