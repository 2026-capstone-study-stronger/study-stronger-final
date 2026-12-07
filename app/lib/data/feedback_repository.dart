import '../models/detailed_feedback.dart';

class FeedbackQuery {
  const FeedbackQuery({required this.submissionId, required this.itemIndex});
  final String submissionId;
  final int itemIndex;
}

/// UI boundary shared by the current grading-result adapter and the independent
/// detailed-feedback example. New AI sections require a server contract first.
/// null means there is no detailed feedback yet, not a successful empty result.
abstract interface class FeedbackRepository {
  Future<FeedbackBundle?> load(FeedbackQuery query);
}

class CallbackFeedbackRepository implements FeedbackRepository {
  const CallbackFeedbackRepository(this.loader);
  final Future<FeedbackBundle?> Function(FeedbackQuery) loader;
  @override
  Future<FeedbackBundle?> load(FeedbackQuery query) => loader(query);
}
