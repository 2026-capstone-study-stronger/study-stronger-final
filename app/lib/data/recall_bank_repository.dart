import '../api/api_client.dart';
import '../api/api_failure.dart';
import '../api/study_api.dart' show serverId;
import '../models/recall_bank.dart';

abstract class RecallBankRepository {
  Future<RecallBankConfig> config();
  Future<List<String>> concepts(String sessionId);
  Future<RecallBankAttempt> create(
    String sessionId,
    String requestId,
    Set<RecallBankType> types,
  );
  Future<RecallBankAttempt> read(String id);
  Future<RecallBankAttempt> submit(
    RecallBankAttempt attempt,
    Map<int, String> answers,
  );
  Future<RecallBankHistory> history(String sessionId, {int offset = 0});
}

/// Uses the caller's runtime Bearer client and token rotation. Does not own it.
class ApiRecallBankRepository implements RecallBankRepository {
  ApiRecallBankRepository(this.client);
  final ApiClient client;
  Future<Map<String, dynamic>> _request(
    String method,
    String path, {
    Map<String, dynamic>? body,
    Map<String, dynamic>? query,
  }) async {
    try {
      return await client.request(
        method,
        '/recall-bank$path',
        body: body,
        query: query,
      );
    } on ApiFailure catch (e) {
      throw ApiFailure(
        e.kind,
        recallBankError(e),
        code: e.code,
        statusCode: e.statusCode,
      );
    }
  }

  @override
  Future<RecallBankConfig> config() async =>
      RecallBankConfig.fromJson(await _request('GET', '/config'));
  @override
  Future<List<String>> concepts(String sessionId) async {
    final data = await _request(
      'GET',
      '/sessions/${serverId(sessionId)}/concepts',
    );
    return List<String>.unmodifiable(
      (data['conceptCodes'] as List).cast<String>(),
    );
  }

  @override
  Future<RecallBankAttempt> create(
    String sessionId,
    String requestId,
    Set<RecallBankType> types,
  ) async {
    if (types.isEmpty) {
      throw const ApiFailure(ApiFailureKind.rejected, '유형을 하나 이상 선택해주세요.');
    }
    return RecallBankAttempt.fromJson(
      await _request(
        'POST',
        '/attempts',
        body: {
          'sessionId': serverId(sessionId),
          'clientRequestId': serverId(requestId),
          'countsByType': {
            for (final type in RecallBankType.values)
              if (types.contains(type)) type.code: 1,
          },
          'prioritizeWeak': true,
        },
      ),
    );
  }

  @override
  Future<RecallBankAttempt> read(String id) async {
    final attempt = RecallBankAttempt.fromJson(
      await _request('GET', '/attempts/${serverId(id)}'),
    );
    if (attempt.id != id) throw const FormatException('회상 식별자 불일치');
    return attempt;
  }

  @override
  Future<RecallBankAttempt> submit(
    RecallBankAttempt attempt,
    Map<int, String> answers,
  ) async {
    if (answers.length != attempt.questions.length ||
        attempt.questions.any((q) {
          final a = answers[q.number];
          return a == null ||
              a.runes.length > 4000 ||
              (q.hasChoices &&
                  a.isNotEmpty &&
                  !q.choices.any((c) => c.id == a));
        })) {
      throw const ApiFailure(
        ApiFailureKind.rejected,
        '문항별 답안과 보기, 4,000자 제한을 확인해주세요.',
      );
    }
    return RecallBankAttempt.fromJson(
      await _request(
        'POST',
        '/attempts/${serverId(attempt.id)}/answers',
        body: {
          'answers': [
            for (final q in attempt.questions)
              {'questionNo': q.number, 'answer': answers[q.number]},
          ],
        },
      ),
    );
  }

  @override
  Future<RecallBankHistory> history(String sessionId, {int offset = 0}) async =>
      RecallBankHistory.fromJson(
        await _request(
          'GET',
          '/attempts',
          query: {
            'sessionId': serverId(sessionId),
            'limit': '20',
            'offset': '$offset',
          },
        ),
      );
}

String recallBankError(Object e) => e is ApiFailure
    ? switch (e.code) {
        'LEARNING_CONTEXT_NOT_READY' =>
          '아직 회상에 사용할 개념이 없어요. 평가를 마친 학습을 선택하거나 잠시 뒤 다시 확인해주세요.',
        'RECALL_SOURCE_UNAVAILABLE' =>
          '이 학습에서 제공할 문항이 부족해요. 다른 유형을 선택해서 다시 시작해주세요.',
        'RECALL_ALREADY_SUBMITTED' => '이미 제출된 답안이에요. 저장된 결과를 다시 확인해주세요.',
        'RECALL_REQUEST_CONFLICT' =>
          '이 요청으로 이미 준비한 회상이 있어요. 같은 요청의 결과를 먼저 확인해주세요.',
        'INVALID_CHOICE_ID' => '표시된 보기에서 답안을 다시 선택해주세요.',
        'RECALL_BANK_DISABLED' ||
        'RECALL_BANK_NOT_INSTALLED' => '새 기억 꺼내기 기능을 준비하고 있어요. 잠시 뒤 다시 확인해주세요.',
        _ when e.statusCode == 401 => '로그인 연결이 만료됐어요. 다시 로그인해주세요.',
        _ when e.statusCode == 404 => '이 계정에서 해당 회상 기록을 찾을 수 없어요.',
        _ => e.message,
      }
    : '연결 또는 응답을 확인하지 못했어요. 입력한 답안은 이 화면에 유지돼요.';

bool recallWriteUncertain(Object e) =>
    e is! ApiFailure ||
    e.kind != ApiFailureKind.rejected ||
    (e.statusCode ?? 0) >= 500;
