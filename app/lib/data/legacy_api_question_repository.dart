import '../api/api_client.dart';
import '../api/api_failure.dart';
import '../api/study_api.dart' show serverId, ApiPage;
import '../models/server_practice.dart';

/// Public 0.10 routes only. This never falls back to /dev or demo grading.
class LegacyApiQuestionRepository {
  const LegacyApiQuestionRepository(this.client);
  final ApiClient client;

  Map<String, String> pagination(int limit, int offset) {
    if (limit < 1 || limit > 100 || offset < 0) {
      throw ArgumentError('Invalid page');
    }
    return {'limit': '$limit', 'offset': '$offset'};
  }

  Future<ServerPage<T>> _page<T>(
    String path,
    T Function(Map<String, dynamic>) parse, {
    int limit = 20,
    int offset = 0,
    Map<String, String> filters = const {},
  }) async {
    final data = await client.request(
      'GET',
      path,
      query: {...pagination(limit, offset), ...filters},
    );
    final page = ApiPage.fromJson(data);
    if (page.hasMore == null) invalidPracticeResponse();
    return ServerPage(List.unmodifiable(page.items.map(parse)), page.hasMore!);
  }

  Future<ServerPage<ServerQuestion>> questions({
    String? subjectId,
    String? unitId,
    int limit = 20,
    int offset = 0,
  }) => _page(
    '/questions',
    ServerQuestion.fromJson,
    limit: limit,
    offset: offset,
    filters: {
      if (subjectId != null) 'subjectId': serverId(subjectId),
      if (unitId != null) 'unitId': serverId(unitId),
    },
  );
  Future<ServerQuestion> question(String id) async => ServerQuestion.fromJson(
    await client.request('GET', '/questions/${serverId(id)}'),
  );

  Future<ServerPage<ImmediateReviewQuestion>> immediateQuestions({
    int offset = 0,
  }) => _page(
    '/reviews/immediate-questions',
    ImmediateReviewQuestion.fromJson,
    offset: offset,
  );

  Future<ServerQuestionRun> startRun({
    required String clientRequestId,
    required List<String> questionIds,
    bool rated = false,
    String? sourceSubmissionId,
    String? reviewId,
  }) async {
    if (rated && (sourceSubmissionId != null || reviewId != null)) {
      throw ArgumentError('Rated runs cannot be linked to a review');
    }
    if (questionIds.isEmpty ||
        questionIds.length > 50 ||
        questionIds.toSet().length != questionIds.length) {
      throw ArgumentError('Invalid questions');
    }
    return ServerQuestionRun.fromJson(
      await client.request(
        'POST',
        '/question-runs',
        requireBearer: rated,
        body: {
          'clientRequestId': serverId(clientRequestId),
          'questionIds': questionIds.map(serverId).toList(),
          if (rated) 'ratingMode': 'RATED',
          if (sourceSubmissionId != null)
            'sourceSubmissionId': serverId(sourceSubmissionId),
          if (reviewId != null) 'reviewId': serverId(reviewId),
        },
      ),
    );
  }

  Future<ServerPage<ServerQuestionRun>> runs({
    int limit = 20,
    int offset = 0,
  }) => _page(
    '/question-runs',
    ServerQuestionRun.fromJson,
    limit: limit,
    offset: offset,
  );
  Future<ServerQuestionRun> run(String id) async => ServerQuestionRun.fromJson(
    await client.request('GET', '/question-runs/${serverId(id)}'),
  );

  Future<ServerQuestionRun> submit(
    ServerQuestionRun run,
    Map<String, String> answers,
  ) async {
    if (answers.length != run.items.length ||
        run.items.any((i) => !answers.containsKey(i.id))) {
      throw const ApiFailure(ApiFailureKind.rejected, '모든 문항의 답을 입력해주세요.');
    }
    for (final item in run.items) {
      final answer = answers[item.id]!.trim();
      if (answer.isEmpty ||
          answer.length > 256 ||
          (item.question.format == 'INTEGER' &&
              !RegExp(r'^[+-]?[0-9]{1,128}$').hasMatch(answer)) ||
          (item.question.format == 'CHOICE' &&
              !item.question.choices.any((c) => c.id == answer))) {
        throw const ApiFailure(
          ApiFailureKind.rejected,
          '정수 답 또는 등록된 보기를 선택해주세요.',
        );
      }
    }
    return ServerQuestionRun.fromJson(
      await client.request(
        'POST',
        '/question-runs/${serverId(run.id)}/answers',
        requireBearer: run.rated,
        body: {
          'answers': [
            for (final item in run.items)
              {'itemId': item.id, 'answer': answers[item.id]!.trim()},
          ],
        },
      ),
    );
  }

  Future<Map<String, dynamic>> learningReferences(String questionId) => client
      .request('GET', '/questions/${serverId(questionId)}/learning-references');

  Future<ServerPage<ServerReviewTask>> reviews({
    int limit = 50,
    int offset = 0,
  }) => _page(
    '/reviews',
    ServerReviewTask.fromJson,
    limit: limit,
    offset: offset,
  );
  Future<ServerPage<ServerRecall>> recalls({int limit = 20, int offset = 0}) =>
      _page('/recalls', ServerRecall.fromJson, limit: limit, offset: offset);
  Future<ServerRecall> recall(String id) async => ServerRecall.fromJson(
    await client.request('GET', '/recalls/${serverId(id)}'),
  );
  Future<ServerRecall> submitRecall(
    ServerRecall recall,
    Map<int, String> answers,
  ) async {
    if (answers.length != recall.questions.length ||
        answers.isEmpty ||
        answers.length > 100 ||
        recall.questions.any((q) => !answers.containsKey(q.number)) ||
        answers.values.any((v) => v.trim().isEmpty || v.length > 20000)) {
      throw const ApiFailure(ApiFailureKind.rejected, '모든 회상 질문에 답을 입력해주세요.');
    }
    return ServerRecall.fromJson(
      await client.request(
        'POST',
        '/recalls/${serverId(recall.id)}/answers',
        body: {
          'answers': [
            for (final q in recall.questions)
              {'questionNo': q.number, 'answer': answers[q.number]},
          ],
        },
      ),
    );
  }
}
