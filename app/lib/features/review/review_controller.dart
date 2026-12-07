import 'package:flutter/foundation.dart';

import '../../models/review.dart';

class ReviewController extends ChangeNotifier {
  ReviewController(this.concepts, {this.index = 0});
  final List<ReviewConcept> concepts;
  int index;
  int? answer;
  bool result = false, hint = false;
  ReviewConcept get concept => concepts[index];
  bool get correct => answer == concept.question!.correct;
  void select(int value) {
    if (result) return;
    answer = value;
    notifyListeners();
  }

  void revealHint() {
    hint = true;
    notifyListeners();
  }

  void check() {
    if (answer == null || result) return;
    result = true;
    notifyListeners();
  }

  void retry() {
    answer = null;
    result = false;
    notifyListeners();
  }

  bool next() {
    final nextIndex = concepts.indexWhere((c) => c.question != null, index + 1);
    if (nextIndex < 0) return false;
    index = nextIndex;
    answer = null;
    result = false;
    hint = false;
    notifyListeners();
    return true;
  }
}
