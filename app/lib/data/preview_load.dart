import 'package:flutter/foundation.dart';

import '../api/api_failure.dart';

enum PreviewLoadScenario { normal, failure, empty, timeout }

enum PreviewLoadPhase { ready, loading, empty, failed }

/// Local, controllable request states. Does not simulate a remote connection.
class PreviewLoad extends ChangeNotifier {
  PreviewLoad({this.delay = const Duration(milliseconds: 650)});
  final Duration delay;
  PreviewLoadPhase phase = PreviewLoadPhase.ready;
  ApiFailure? error;
  bool _disposed = false;
  int _generation = 0;
  Future<void> load([
    PreviewLoadScenario scenario = PreviewLoadScenario.normal,
  ]) async {
    if (phase == PreviewLoadPhase.loading) return;
    final generation = ++_generation;
    phase = PreviewLoadPhase.loading;
    error = null;
    notifyListeners();
    await Future<void>.delayed(delay);
    if (_disposed || generation != _generation) return;
    error = switch (scenario) {
      PreviewLoadScenario.failure => const ApiFailure(
        ApiFailureKind.network,
        '목록을 불러오지 못했어요.',
      ),
      PreviewLoadScenario.timeout => const ApiFailure(
        ApiFailureKind.timeout,
        '응답 시간이 길어지고 있어요.',
      ),
      _ => null,
    };
    phase = error != null
        ? PreviewLoadPhase.failed
        : scenario == PreviewLoadScenario.empty
        ? PreviewLoadPhase.empty
        : PreviewLoadPhase.ready;
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
