import 'package:http/http.dart' as http;

import 'api_failure.dart';

abstract interface class SessionAuthority {
  String? get accessToken;
  int get accountRevision;
  Future<void> refresh();
  void rejectSession(int revision);
}

const sessionChanged = ApiFailure(
  ApiFailureKind.rejected,
  '로그인 상태가 바뀌었어요. 다시 시작해주세요.',
  code: 'SESSION_CHANGED',
);

/// A fresh request is built for each send, including multipart uploads.
/// Only a definite 401 can trigger one replay; network/write failures cannot.
class SessionHttpClient extends http.BaseClient {
  SessionHttpClient(this.inner, this.authority, this.base);
  final http.Client inner;
  final SessionAuthority authority;
  final Uri base;
  bool _closed = false;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    if (_closed) throw sessionChanged;
    if (request.url.origin != base.origin ||
        !request.url.path.startsWith('${base.path}/')) {
      throw const ApiFailure(ApiFailureKind.rejected, '인증된 서버 내부 요청만 허용해요.');
    }
    final revision = authority.accountRevision;
    final sentToken = authority.accessToken;
    final bytes = await request.finalize().toBytes();
    final headers = Map<String, String>.from(request.headers)
      ..removeWhere(
        (key, _) => [
          'authorization',
          'x-study-token',
          'x-study-local',
          'content-length',
        ].contains(key.toLowerCase()),
      );

    void checkAccount() {
      if (_closed || revision != authority.accountRevision) {
        throw sessionChanged;
      }
    }

    Future<http.Response> perform() async {
      checkAccount();
      final replay = http.Request(request.method, request.url)
        ..followRedirects = false
        ..persistentConnection = request.persistentConnection
        ..headers.addAll(headers)
        ..bodyBytes = bytes;
      final token = authority.accessToken;
      if (token != null) replay.headers['Authorization'] = 'Bearer $token';
      final response = await http.Response.fromStream(await inner.send(replay));
      checkAccount();
      return response;
    }

    var response = await perform();
    final noRefresh = [
      '/auth/social',
      '/auth/signup',
      '/auth/refresh',
      '/auth/logout',
    ].any((path) => request.url.path == '${base.path}$path');
    if (response.statusCode == 401 && sentToken != null && !noRefresh) {
      if (sentToken == authority.accessToken) await authority.refresh();
      checkAccount();
      response = await perform();
      if (response.statusCode == 401) {
        authority.rejectSession(revision);
        throw const ApiFailure(
          ApiFailureKind.rejected,
          '다시 로그인해주세요.',
          code: 'LOGIN_REQUIRED',
          statusCode: 401,
        );
      }
    }
    return http.StreamedResponse(
      Stream.value(response.bodyBytes),
      response.statusCode,
      headers: response.headers,
      contentLength: response.bodyBytes.length,
      request: request,
      reasonPhrase: response.reasonPhrase,
      isRedirect: response.isRedirect,
    );
  }

  @override
  void close() {
    _closed = true;
    inner.close();
  }
}
