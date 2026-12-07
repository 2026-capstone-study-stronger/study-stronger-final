import 'dart:convert';
import 'package:http/http.dart' as http;

/// baseUrl: https://v010.15-134-69-148.sslip.io/api/v1
/// accessToken is the existing service access token, including guest sessions.
class RecallBankApi {
  RecallBankApi(this.baseUrl, this.accessToken, {http.Client? client})
      : client = client ?? http.Client();
  final String baseUrl;
  final String accessToken;
  final http.Client client;

  Future<Map<String, dynamic>> _request(String path,
      {Map<String, dynamic>? body}) async {
    final uri = Uri.parse('${baseUrl.replaceFirst(RegExp(r"/$"), "")}/recall-bank$path');
    final headers = {
      'Authorization': 'Bearer $accessToken',
      'Content-Type': 'application/json',
    };
    final response = await (body == null
        ? client.get(uri, headers: headers)
        : client.post(uri, headers: headers, body: jsonEncode(body)))
        .timeout(const Duration(seconds: 30));
    Map<String, dynamic> data;
    try {
      data = jsonDecode(response.body) as Map<String, dynamic>;
    } on FormatException {
      throw RecallBankException(response.statusCode, 'INVALID_RESPONSE',
          '서버 응답을 확인하지 못했습니다. 잠시 후 다시 시도하세요.');
    } on TypeError {
      throw RecallBankException(response.statusCode, 'INVALID_RESPONSE',
          '서버 응답을 확인하지 못했습니다. 잠시 후 다시 시도하세요.');
    }
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw RecallBankException(response.statusCode,
          data['errorCode'] as String? ?? 'HTTP_ERROR',
          data['message'] as String? ?? '요청을 처리하지 못했습니다.');
    }
    return data;
  }

  Future<Map<String, dynamic>> config() => _request('/config');
  Future<Map<String, dynamic>> concepts(String sessionId) =>
      _request('/sessions/$sessionId/concepts');
  Future<Map<String, dynamic>> createAttempt(
      String sessionId, String clientRequestId,
      {Map<String, int> countsByType = const {'OX': 1, 'SHORT': 1, 'ESSAY': 1}}) =>
      _request('/attempts', body: {
        'sessionId': sessionId,
        'clientRequestId': clientRequestId,
        'countsByType': countsByType,
        'prioritizeWeak': true,
      });
  Future<Map<String, dynamic>> attempt(String attemptId) =>
      _request('/attempts/$attemptId');
  Future<Map<String, dynamic>> submit(
      String attemptId, Map<int, String> answers) =>
      _request('/attempts/$attemptId/answers', body: {
        'answers': answers.entries
            .map((e) => {'questionNo': e.key, 'answer': e.value}).toList(),
      });
  Future<Map<String, dynamic>> history({String? sessionId}) => _request(
      sessionId == null ? '/attempts' : '/attempts?sessionId=${Uri.encodeQueryComponent(sessionId)}');
  Future<Map<String, dynamic>> provenance(String questionId) =>
      _request('/questions/${Uri.encodeComponent(questionId)}/provenance');
  Future<Map<String, dynamic>> observations() => _request('/observations');
  void close() => client.close();
}

class RecallBankException implements Exception {
  RecallBankException(this.status, this.code, this.message);
  final int status;
  final String code;
  final String message;
  @override
  String toString() => '$code: $message';
}
