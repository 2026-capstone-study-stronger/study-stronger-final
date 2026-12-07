import 'package:flutter/foundation.dart';

import '../../data/feedback_repository.dart';
import '../../models/detailed_feedback.dart';

enum FeedbackLoadState { loading, ready, empty, failed }

class FeedbackController extends ChangeNotifier {
  FeedbackController(this.repository, this.query);
  final FeedbackRepository repository;
  final FeedbackQuery query;
  FeedbackLoadState state = FeedbackLoadState.loading;
  FeedbackBundle? bundle;
  String? selectedBlock;
  int selectedPage = 1;
  int _request = 0;
  bool _disposed = false;
  final Set<int> _revealed = {1};
  bool hintRevealed(int level) => _revealed.contains(level);
  void revealHint(int level) {
    _revealed.add(level);
    notifyListeners();
  }

  Future<void> load() async {
    final request = ++_request;
    state = FeedbackLoadState.loading;
    bundle = null;
    notifyListeners();
    try {
      final result = await repository.load(query);
      if (_disposed || request != _request) return;
      if (result != null && result.feedback.itemIndex != query.itemIndex) {
        throw const FormatException('문항 불일치');
      }
      bundle = result;
      state = result == null
          ? FeedbackLoadState.empty
          : FeedbackLoadState.ready;
      selectedPage = result?.pages.firstOrNull?.number ?? 1;
      selectedBlock = null;
      _revealed
        ..clear()
        ..add(1);
    } catch (_) {
      if (_disposed || request != _request) return;
      state = FeedbackLoadState.failed;
    }
    notifyListeners();
  }

  void selectBlock(String id) {
    selectedBlock = id;
    final block = bundle?.blocks.where((b) => b.id == id).firstOrNull;
    if (block != null) selectedPage = block.page;
    notifyListeners();
  }

  void selectPage(int page) {
    selectedPage = page;
    selectedBlock = null;
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _request++;
    super.dispose();
  }
}
