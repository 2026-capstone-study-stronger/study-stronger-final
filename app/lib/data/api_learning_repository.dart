import '../api/api_client.dart';
import '../api/study_api.dart' show serverId;
import '../models/learning_context.dart';
import '../models/server_practice.dart';

/// The deployed 0.10 learning-context contract (separate from old main schema).
class ApiLearningRepository {
  const ApiLearningRepository(this.client);
  final ApiClient client;

  Future<LearningContextSnapshot> context(String sessionId) async =>
      LearningContextSnapshot.fromJson(
        await client.request(
          'GET',
          '/sessions/${serverId(sessionId)}/learning-context',
        ),
      );

  Future<Map<String, dynamic>> classification(String id) =>
      client.request('GET', '/learning-classifications/${serverId(id)}');

  Future<ReviewCandidatesSnapshot> candidates(
    String sessionId, {
    ReviewDifficulty difficulty = ReviewDifficulty.all,
    List<String> conceptKeys = const [],
    int limit = 20,
  }) async {
    _selection(conceptKeys, limit);
    return ReviewCandidatesSnapshot.fromJson(
      await client.request(
        'GET',
        '/sessions/${serverId(sessionId)}/review-candidates',
        query: {
          'difficulty': difficulty.name.toUpperCase(),
          'limit': '$limit',
          if (conceptKeys.isNotEmpty) 'conceptKeys': conceptKeys,
        },
      ),
    );
  }

  Future<ServerQuestionRun> startReview({
    required String requestId,
    required String sessionId,
    ReviewDifficulty difficulty = ReviewDifficulty.all,
    int count = 5,
    List<String> conceptKeys = const [],
    String? reviewTaskId,
  }) async {
    _selection(conceptKeys, count);
    return ServerQuestionRun.fromJson(
      await client.request(
        'POST',
        '/question-runs',
        body: {
          'clientRequestId': serverId(requestId),
          'sessionId': serverId(sessionId),
          'difficulty': difficulty.name.toUpperCase(),
          'count': count,
          if (conceptKeys.isNotEmpty) 'conceptKeys': conceptKeys,
          if (reviewTaskId != null) 'reviewTaskId': serverId(reviewTaskId),
        },
      ),
    );
  }

  Future<ServerRecall> createRecall({
    required String requestId,
    required String sessionId,
    Map<String, int>? countsByType,
  }) async => ServerRecall.fromJson(
    await client.request(
      'POST',
      '/recalls',
      body: {
        'clientRequestId': serverId(requestId),
        'sessionId': serverId(sessionId),
        'countsByType': ?countsByType,
      },
    ),
  );
  Future<Map<String, dynamic>> evaluateRecall(String id) =>
      client.request('POST', '/recalls/${serverId(id)}/evaluate');
  Future<ServerRecall> recallResult(String id) async => ServerRecall.fromJson(
    await client.request('GET', '/recalls/${serverId(id)}/result'),
  );

  void _selection(List<String> keys, int count) {
    if (count < 1 ||
        count > 50 ||
        keys.length > 100 ||
        keys.any((k) => k.trim().isEmpty) ||
        keys.toSet().length != keys.length) {
      throw ArgumentError('Invalid review selection');
    }
  }
}
