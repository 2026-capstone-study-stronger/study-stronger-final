import 'dart:convert';

import 'package:flutter/services.dart';

import '../models/detailed_feedback.dart';
import 'feedback_repository.dart';

/// Explicit preview data; never used as a fallback for real submissions.
class ExampleFeedbackRepository implements FeedbackRepository {
  @override
  Future<FeedbackBundle?> load(FeedbackQuery query) async {
    if (query.submissionId != 'feedback-example' || query.itemIndex != 0) {
      return null;
    }
    final json = jsonDecode(
      await rootBundle.loadString('assets/examples/feedback_live.json'),
    ) as Map<String, dynamic>;
    return FeedbackBundle(
      feedback: DetailedFeedback.fromJson(json),
      itemLabel: '1',
      isExample: true,
      pages: [
        FeedbackSourcePage(
          number: 1,
          width: 600,
          height: 420,
          isIllustration: true,
        ),
      ],
      blocks: [
        FeedbackBlock(
          id: 'p1-b1',
          page: 1,
          text: r"$f(x)=x^3-3x^2-9x+k$의 극값을 구하시오.",
          bbox: [.08, .10, .92, .24],
        ),
        FeedbackBlock(
          id: 'p1-b2',
          page: 1,
          text: r"$f'(x)=3x^2-6x-9=3(x-3)(x+1)$",
          bbox: [.08, .34, .92, .49],
        ),
        FeedbackBlock(
          id: 'p1-b3',
          page: 1,
          text: r'$x=3$에서 극대',
          bbox: [.08, .64, .82, .81],
        ),
      ],
    );
  }
}
