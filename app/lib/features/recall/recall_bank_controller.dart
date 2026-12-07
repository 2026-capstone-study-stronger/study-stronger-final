import 'dart:async';

import 'package:flutter/foundation.dart';

import '../../api/api_client.dart' show newRequestId;
import '../../api/api_failure.dart';
import '../../data/recall_bank_repository.dart';
import '../../models/recall_bank.dart';

class RecallBankSetupController extends ChangeNotifier {
  RecallBankSetupController(this.repository, this.sessionId);
  final RecallBankRepository repository;
  String? sessionId;
  RecallBankConfig? config;
  List<String>? concepts;
  Set<RecallBankType> selected = {
    RecallBankType.ox,
    RecallBankType.short,
    RecallBankType.essay,
  };
  bool busy = false, uncertain = false, _disposed = false;
  String? error, errorCode, _requestId;
  Set<RecallBankType>? _frozenTypes;
  int _generation = 0;
  bool get canChange => !busy && !uncertain;
  bool get canStart =>
      !busy &&
      (uncertain ||
          (config?.available == true &&
              sessionId != null &&
              concepts?.isNotEmpty == true &&
              selected.isNotEmpty &&
              selected.length <= config!.maxQuestions));

  Future<void> load([String? session]) async {
    if (_disposed || !canChange) return;
    if (session != null) sessionId = session;
    final generation = ++_generation;
    busy = true;
    error = null;
    errorCode = null;
    concepts = null;
    notifyListeners();
    try {
      final next = await repository.config();
      if (_disposed || generation != _generation) return;
      config = next;
      selected = selected.intersection(next.types.toSet());
      if (!next.available) {
        error = '새 기억 꺼내기 기능을 준비하고 있어요.';
      } else if (sessionId != null) {
        final codes = await repository.concepts(sessionId!);
        if (_disposed || generation != _generation) return;
        concepts = codes;
      }
    } catch (e) {
      if (_disposed || generation != _generation) return;
      error = recallBankError(e);
      errorCode = e is ApiFailure ? e.code : null;
    } finally {
      if (!_disposed && generation == _generation) {
        busy = false;
        notifyListeners();
      }
    }
  }

  void toggle(RecallBankType type) {
    if (!canChange || !(config?.types.contains(type) ?? false)) return;
    selected = {...selected};
    selected.contains(type) ? selected.remove(type) : selected.add(type);
    _requestId = null;
    _frozenTypes = null;
    error = null;
    errorCode = null;
    notifyListeners();
  }

  Future<RecallBankAttempt?> create() async {
    if (!canStart || _disposed) return null;
    _requestId ??= newRequestId();
    _frozenTypes ??= Set.unmodifiable(selected);
    busy = true;
    error = null;
    errorCode = null;
    notifyListeners();
    try {
      final attempt = await repository.create(
        sessionId!,
        _requestId!,
        _frozenTypes!,
      );
      if (_disposed) return null;
      if (attempt.sessionId != sessionId) throw const FormatException('학습 불일치');
      uncertain = false;
      _requestId = null;
      _frozenTypes = null;
      return attempt;
    } catch (e) {
      if (!_disposed) {
        uncertain =
            recallWriteUncertain(e) ||
            (e is ApiFailure && e.code == 'RECALL_REQUEST_CONFLICT');
        if (!uncertain) {
          _requestId = null;
          _frozenTypes = null;
        }
        error = recallBankError(e);
        errorCode = e is ApiFailure ? e.code : null;
      }
      return null;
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
    _generation++;
    super.dispose();
  }
}

/// Drafts are local until submit. Unknown writes keep an immutable payload;
/// readback always precedes an explicit retry. No automatic POST retries.
class RecallBankAttemptController extends ChangeNotifier {
  RecallBankAttemptController(
    this.repository,
    this.attempt, {
    this.pollInterval = const Duration(seconds: 3),
    this.maxPolls = 30,
  }) {
    for (final q in attempt.questions) {
      _answers[q.number] = q.answer ?? '';
    }
  }
  final RecallBankRepository repository;
  final Duration pollInterval;
  final int maxPolls;
  RecallBankAttempt attempt;
  final _answers = <int, String>{};
  Map<int, String> get answers => Map.unmodifiable(_answers);
  Map<int, String>? _frozen;
  bool busy = false, pending = false, _disposed = false, _active = false;
  int index = 0, _polls = 0;
  String? error;
  Timer? _timer;
  bool get editing => !attempt.saved && !pending && !busy;
  bool get protectsDraft => !attempt.saved;
  bool get pollingExhausted => _polls >= maxPolls;
  int get blankCount => _answers.values.where((a) => a.trim().isEmpty).length;
  RecallBankQuestion get question => attempt.questions[index];

  void answer(int number, String value) {
    if (!editing ||
        !_answers.containsKey(number) ||
        value.runes.length > 4000) {
      return;
    }
    final q = attempt.questions.singleWhere((q) => q.number == number);
    if (q.hasChoices &&
        value.isNotEmpty &&
        !q.choices.any((c) => c.id == value)) {
      return;
    }
    _answers[number] = value;
    notifyListeners();
  }

  void move(int delta) {
    if (busy) return;
    index = (index + delta).clamp(0, attempt.questions.length - 1);
    notifyListeners();
  }

  void _accept(RecallBankAttempt next) {
    if (next.id != attempt.id ||
        next.sessionId != attempt.sessionId ||
        !listEquals(
          next.questions.map((q) => '${q.number}:${q.id}').toList(),
          attempt.questions.map((q) => '${q.number}:${q.id}').toList(),
        )) {
      throw const FormatException('회상 응답 불일치');
    }
    attempt = next;
    if (next.saved) {
      for (final q in next.questions) {
        _answers[q.number] = q.answer ?? _answers[q.number] ?? '';
      }
      pending = false;
    }
  }

  Future<void> submit() async {
    if (_disposed || busy || attempt.saved) return;
    _timer?.cancel();
    busy = true;
    error = null;
    final wasPending = pending;
    _frozen ??= Map.unmodifiable(_answers);
    pending = true;
    notifyListeners();
    try {
      if (wasPending) {
        final stored = await repository.read(attempt.id);
        if (_disposed) return;
        _accept(stored);
      }
      if (!attempt.saved) {
        final saved = await repository.submit(attempt, _frozen!);
        if (!_disposed) _accept(saved);
      }
    } catch (e) {
      if (_disposed) return;
      if (e is ApiFailure && e.code == 'RECALL_ALREADY_SUBMITTED') {
        try {
          final saved = await repository.read(attempt.id);
          if (!_disposed) _accept(saved);
        } catch (readError) {
          if (!_disposed) error = recallBankError(readError);
        }
        if (!_disposed && !attempt.saved) error ??= recallBankError(e);
      } else {
        error = recallBankError(e);
        if (!recallWriteUncertain(e)) {
          pending = false;
          _frozen = null;
        }
      }
    } finally {
      if (!_disposed) {
        busy = false;
        notifyListeners();
        _schedule();
      }
    }
  }

  Future<void> refresh({bool manual = true}) async {
    if (_disposed || busy) return;
    _timer?.cancel();
    if (manual) _polls = 0;
    busy = true;
    error = null;
    notifyListeners();
    try {
      final next = await repository.read(attempt.id);
      if (!_disposed) _accept(next);
    } catch (e) {
      if (!_disposed) error = recallBankError(e);
    } finally {
      if (!_disposed) {
        busy = false;
        notifyListeners();
        if (error == null) _schedule();
      }
    }
  }

  void setActive(bool active) {
    if (_disposed || _active == active) return;
    _active = active;
    _timer?.cancel();
    if (active) _schedule();
  }

  void _schedule() {
    _timer?.cancel();
    if (_disposed ||
        !_active ||
        busy ||
        attempt.status != 'GRADING' ||
        pollingExhausted) {
      return;
    }
    _timer = Timer(pollInterval, () {
      _polls++;
      refresh(manual: false);
    });
  }

  @override
  void dispose() {
    _disposed = true;
    _timer?.cancel();
    super.dispose();
  }
}

class RecallBankHistoryController extends ChangeNotifier {
  RecallBankHistoryController(this.repository, this.sessionId);
  final RecallBankRepository repository;
  final String sessionId;
  List<RecallBankAttempt> items = [];
  bool busy = false, hasMore = false, _disposed = false, _retryReset = true;
  String? error;
  int _offset = 0;
  Future<void> load({bool reset = true}) async {
    if (_disposed || busy) return;
    _retryReset = reset;
    busy = true;
    error = null;
    notifyListeners();
    try {
      final page = await repository.history(
        sessionId,
        offset: reset ? 0 : _offset,
      );
      if (_disposed) return;
      if (page.items.any((a) => a.sessionId != sessionId)) {
        throw const FormatException('학습 기록 불일치');
      }
      final all = reset ? <RecallBankAttempt>[] : [...items];
      final byId = {
        for (final r in all) r.id: r,
        for (final r in page.items) r.id: r,
      };
      items = byId.values.toList()
        ..sort((a, b) => b.createdAt.compareTo(a.createdAt));
      _offset = (reset ? 0 : _offset) + page.items.length;
      hasMore = page.hasMore && page.items.isNotEmpty;
    } catch (e) {
      if (!_disposed) error = recallBankError(e);
    } finally {
      if (!_disposed) {
        busy = false;
        notifyListeners();
      }
    }
  }

  Future<void> retry() => load(reset: _retryReset);
  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
