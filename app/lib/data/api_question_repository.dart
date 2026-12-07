import 'dart:typed_data';

import '../api/api_failure.dart';
import '../models/subject_rating.dart';
import 'question_repository.dart';
import 'legacy_api_question_repository.dart';

class ApiQuestionRepository extends LegacyApiQuestionRepository
    implements QuestionRepository, QuestionDiscoveryRepository {
  const ApiQuestionRepository(super.client);

  Future<List<CourseRating>> ratings() async => CourseRating.listFromJson(
    await client.request('GET', '/ratings', requireBearer: true),
  );

  Future<CourseLeaderboard> leaderboard(
    String courseCode, {
    int offset = 0,
  }) async => CourseLeaderboard.fromJson(
    await client.request(
      'GET',
      '/ratings/leaderboard',
      requireBearer: true,
      query: {'courseCode': courseCode, 'limit': '20', 'offset': '$offset'},
    ),
    courseCode,
  );

  Future<Map<String, dynamic>> coverage() =>
      client.request('GET', '/questions/coverage');
  @override
  Future<Map<String, dynamic>> catalog() async {
    final result = await client.request('GET', '/questions/catalog');
    try {
      final coverage = await client.request('GET', '/questions/coverage');
      if (coverage['total'] is num) result['coverage'] = coverage;
    } catch (_) {
      /* Browsing remains available if statistics fail. */
    }
    return result;
  }

  @override
  Future<Map<String, dynamic>> collections({
    String? courseId,
    String? unitId,
  }) => client.request(
    'GET',
    '/questions/collections',
    query: {'courseId': ?courseId, 'unitId': ?unitId},
  );
  @override
  Future<QuestionPage> explore({
    String? courseId,
    String? unitId,
    String difficulty = 'ALL',
    String? collectionKey,
    int offset = 0,
  }) async => QuestionPage.fromJson(
    await client.request(
      'GET',
      '/questions/explore',
      query: {
        'courseId': ?courseId,
        'unitId': ?unitId,
        'difficulty': difficulty,
        'collectionKey': ?collectionKey,
        'offset': '$offset',
        'limit': '20',
      },
    ),
  );
  Future<Map<String, dynamic>> rawRuns({
    int offset = 0,
    String status = 'ALL',
  }) => client.request(
    'GET',
    '/question-runs',
    query: {'limit': '20', 'offset': '$offset', 'status': status},
  );
  @override
  Future<QuestionPage> list({int offset = 0}) async {
    final data = await client.request(
      'GET',
      '/questions',
      query: {'limit': '20', 'offset': '$offset'},
    );
    if (offset == 0) {
      try {
        final coverage = await client.request('GET', '/questions/coverage');
        if ([
          'total',
          'withCorrectRate',
          'published',
        ].every((key) => coverage[key] is num)) {
          data['coverage'] = coverage;
        }
      } catch (_) {
        /* Question access remains available when statistics fail. */
      }
    }
    return QuestionPage.fromJson(data);
  }

  @override
  Future<QuestionPage> forSubmission(
    String submissionId, {
    int? itemIndex,
  }) async => QuestionPage.fromJson(
    await client.request(
      'GET',
      '/submissions/$submissionId/review-questions',
      query: {'itemIndex': ?itemIndex?.toString()},
    ),
  );
  @override
  Future<QuestionPage> forReview(String reviewId) async =>
      QuestionPage.fromJson(
        await client.request('GET', '/reviews/$reviewId/questions'),
      );
  @override
  Future<Map<String, dynamic>> start(
    String questionId,
    String requestId, {
    String? reviewId,
    String? sourceSubmissionId,
  }) => client.request(
    'POST',
    '/question-runs',
    body: {
      'clientRequestId': requestId,
      'questionIds': [questionId],
      'reviewId': ?reviewId,
      'sourceSubmissionId': ?sourceSubmissionId,
    },
  );
  @override
  Future<Map<String, dynamic>> answer(
    String runId,
    String itemId,
    String answer,
  ) async {
    try {
      return await client.request(
        'POST',
        '/question-runs/$runId/answers',
        body: {
          'answers': [
            {'itemId': itemId, 'answer': answer},
          ],
        },
      );
    } on ApiFailure {
      // A lost response can follow a successful commit. Read before retrying.
      try {
        final run = await client.request('GET', '/question-runs/$runId');
        if (run['status'] == 'COMPLETED') return run;
      } catch (_) {
        /* Preserve the original write error. */
      }
      rethrow;
    }
  }

  @override
  Future<Uint8List> image(String path) async =>
      Uint8List.fromList(await client.download(path));
}
