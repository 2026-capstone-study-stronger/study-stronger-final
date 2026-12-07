// lib/에 복사하고 flutter pub add http. 토큰 영구 보관은 앱의 보안 저장소에서 처리한다.
// onSessionChanged에는 새 토큰 쌍을 원자적으로 저장하고, null이면 삭제하는 콜백을 전달한다.
import 'dart:convert';
import 'dart:typed_data';
import 'package:http/http.dart' as http;

class StudyApiException implements Exception {
  final int statusCode;
  final String errorCode;
  final String message;
  StudyApiException(this.statusCode, this.errorCode, this.message);
  @override
  String toString() => '$statusCode $errorCode: $message';
}

class StudyApi {
  final http.Client _client;
  final Uri _base;
  final Future<void> Function(Map<String, dynamic>? tokens)? onSessionChanged;
  String? _accessToken;
  String? _refreshToken;
  Future<void>? _refreshing;
  int _accountRevision = 0;

  StudyApi({http.Client? client, String? baseUrl, String? accessToken,
      String? refreshToken, this.onSessionChanged})
      : _client = client ?? http.Client(),
        _base = Uri.parse(baseUrl ?? const String.fromEnvironment('API_BASE_URL')),
        _accessToken = accessToken,
        _refreshToken = refreshToken {
    if (!['http', 'https'].contains(_base.scheme) || _base.host.isEmpty ||
        _base.path != '/api/v1' || _base.hasQuery || _base.hasFragment || _base.userInfo.isNotEmpty) {
      throw ArgumentError('API_BASE_URL은 http(s)://서버주소:포트/api/v1 형식이어야 합니다.');
    }
  }

  Map<String, String> _headers(bool includeToken) => {
    'Accept': 'application/json',
    if (includeToken && _accessToken != null) 'Authorization': 'Bearer $_accessToken',
  };

  Uri _uri(String path, [Map<String, String>? query]) {
    if (!path.startsWith('/') || path.startsWith('//') || path.contains('?') || path.contains('#')) {
      throw ArgumentError('API 내부 경로만 사용하세요.');
    }
    return _base.replace(path: '${_base.path}$path', queryParameters: query);
  }

  Map<String, dynamic> _json(http.Response response) {
    Map<String, dynamic>? payload;
    try {
      final value = jsonDecode(utf8.decode(response.bodyBytes));
      if (value is Map<String, dynamic>) payload = value;
    } catch (_) { /* 프록시 오류·빈 응답을 JSON으로 오인하지 않는다. */ }
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw StudyApiException(response.statusCode, payload?['errorCode']?.toString() ?? 'HTTP_ERROR',
          payload?['message']?.toString() ?? '서버 요청에 실패했습니다.');
    }
    if (response.statusCode == 204) return {};
    if (payload == null) throw StudyApiException(response.statusCode, 'INVALID_RESPONSE', 'JSON 응답을 확인하세요.');
    return payload;
  }

  Future<void> _installSession(Map<String, dynamic>? tokens, {bool replaceAccount = true}) async {
    if (replaceAccount) _accountRevision++;
    _accessToken = tokens?['accessToken'] as String?;
    _refreshToken = tokens?['refreshToken'] as String?;
    await onSessionChanged?.call(tokens);
  }

  Future<void> _performRefresh() async {
    final revision = _accountRevision;
    final refresh = _refreshToken;
    if (refresh == null) throw StudyApiException(401, 'LOGIN_REQUIRED', '다시 로그인하세요.');
    final response = await _client.post(_uri('/auth/refresh'),
        headers: {'Content-Type': 'application/json', 'Accept': 'application/json'},
        body: jsonEncode({'refreshToken': refresh})).timeout(const Duration(seconds: 30));
    if (revision != _accountRevision) throw StudyApiException(409, 'SESSION_CHANGED', '계정이 변경되었습니다.');
    if (response.statusCode == 401) await _installSession(null);
    final tokens = _json(response);
    await _installSession(tokens, replaceAccount: false);
  }

  // 한 앱 인스턴스의 동시 401은 한 번만 회전한다. refresh 요청은 자동 재전송하지 않는다.
  Future<void> refreshSession() async {
    final existing = _refreshing;
    if (existing != null) return existing;
    final pending = _performRefresh();
    _refreshing = pending;
    try { await pending; } finally { if (identical(_refreshing, pending)) _refreshing = null; }
  }

  Future<http.Response> _send(Future<http.Response> Function(Map<String, String>) sender,
      {bool includeToken = true, bool canRefresh = true}) async {
    final revision = _accountRevision;
    final sentAccessToken = _accessToken;
    var response = await sender(_headers(includeToken));
    if (revision != _accountRevision) throw StudyApiException(409, 'SESSION_CHANGED', '계정이 변경되었습니다.');
    if (response.statusCode == 401 && includeToken && canRefresh && _refreshToken != null) {
      if (_accessToken == sentAccessToken) await refreshSession();
      if (revision != _accountRevision) throw StudyApiException(409, 'SESSION_CHANGED', '다시 로그인하세요.');
      response = await sender(_headers(true));
      if (revision != _accountRevision) throw StudyApiException(409, 'SESSION_CHANGED', '계정이 변경되었습니다.');
    }
    return response;
  }

  Future<Map<String, dynamic>> get(String path, {Map<String, String>? query}) async =>
      _json(await _send((headers) => _client.get(_uri(path, query), headers: headers)
          .timeout(const Duration(seconds: 30))));

  Future<Map<String, dynamic>> _post(String path, Map<String, dynamic>? body,
      {bool includeToken = true, bool canRefresh = true}) async =>
      _json(await _send((headers) => _client.post(_uri(path),
          headers: {...headers, 'Content-Type': 'application/json'},
          body: body == null ? null : jsonEncode(body)).timeout(const Duration(seconds: 30)),
          includeToken: includeToken, canRefresh: canRefresh));

  Future<Map<String, dynamic>> post(String path, {Map<String, dynamic>? body}) => _post(path, body);

  Future<Map<String, dynamic>> patch(String path, {required Map<String, dynamic> body}) async =>
      _json(await _send((headers) => _client.patch(_uri(path),
          headers: {...headers, 'Content-Type': 'application/json'},
          body: jsonEncode(body)).timeout(const Duration(seconds: 30))));

  // Send only exam types edited by this screen; a null value deletes that type alone.
  Future<Map<String, dynamic>> updateMathGrades(Map<String, dynamic> changes) =>
      patch('/me', body: {'mathGrades': changes});

  Future<Map<String, dynamic>> loginAttempt(String provider) => _post('/auth/attempts', {'provider': provider});

  Future<Map<String, dynamic>> socialLogin({required String provider, required String idToken,
      required String loginAttemptToken}) async {
    final result = await _post('/auth/social', {'provider': provider, 'idToken': idToken,
        'loginAttemptToken': loginAttemptToken}, canRefresh: false);
    if (result['needsSignup'] == false) await _installSession(result);
    return result;
  }

  Future<Map<String, dynamic>> signup({required String registrationToken, required String nickname,
      required List<Map<String, dynamic>> consents, String timezone = 'Asia/Seoul',
      Map<String, dynamic>? mathGrades}) async {
    final result = await _post('/auth/signup', {'registrationToken': registrationToken,
        'nickname': nickname, 'timezone': timezone, 'consents': consents,
        if (mathGrades != null) 'mathGrades': mathGrades}, canRefresh: false);
    await _installSession(result);
    return result;
  }

  Future<Map<String, dynamic>> guestLogin({String timezone = 'Asia/Seoul'}) async {
    final result = await _post('/auth/guest', {'timezone': timezone}, includeToken: false, canRefresh: false);
    await _installSession(result);
    return result;
  }

  Future<void> logout() async {
    await post('/auth/logout');
    await _installSession(null);
  }

  Future<Map<String, dynamic>> me() => get('/me');
  Future<Map<String, dynamic>> signupPolicy() => get('/auth/policy');
  Future<Map<String, dynamic>> checkConnection() => get('/connection');
  Future<Map<String, dynamic>> subjects() => get('/subjects');
  Future<Map<String, dynamic>> units(String subjectId) => get('/subjects/$subjectId/units');

  Future<Map<String, dynamic>> createSession({required String clientRequestId,
      required String subjectId, String? unitId}) => post('/sessions', body: {
    'clientRequestId': clientRequestId, 'subjectId': subjectId, 'sessionKind': 'FILE_STUDY',
    if (unitId != null) 'unitId': unitId,
  });

  Future<Map<String, dynamic>> timer(String sessionId, String action) {
    if (!['start', 'pause', 'resume', 'finish'].contains(action)) throw ArgumentError('타이머 action을 확인하세요.');
    return post('/sessions/$sessionId/$action');
  }

  // 401 후 재전송할 때마다 multipart를 새로 만들고 같은 업로드 UUID/bytes를 유지한다.
  Future<Map<String, dynamic>> upload({required Uint8List bytes, required String filename,
      required String clientUploadId, bool textbook = false}) async => _json(await _send((headers) async {
    final request = http.MultipartRequest('POST', _uri(textbook ? '/files/textbook' : '/files'))
      ..headers.addAll(headers)
      ..fields['clientUploadId'] = clientUploadId
      ..files.add(http.MultipartFile.fromBytes('file', bytes, filename: filename));
    return http.Response.fromStream(await _client.send(request).timeout(const Duration(seconds: 120)));
  }));

  // Use the confirmed list, never expand firstPdfPage..lastPdfPage across a discontinuity.
  Future<Uint8List> extractPdfPages(Uint8List source, List<int> pages) async {
    final response = await _send((headers) async {
      final request = http.MultipartRequest('POST', _uri('/files/pdf-range'))
        ..headers.addAll({...headers, 'Accept': 'application/pdf'})
        ..files.add(http.MultipartFile.fromBytes('file', source, filename: 'source.pdf'))
        ..files.addAll(pages.map((p) => http.MultipartFile.fromString('pages', p.toString())));
      return http.Response.fromStream(await _client.send(request).timeout(const Duration(seconds: 120)));
    });
    if (response.statusCode != 200) _json(response);
    if (response.headers['content-type'] != 'application/pdf') {
      throw StudyApiException(response.statusCode, 'INVALID_RESPONSE', 'PDF 응답을 확인하세요.');
    }
    return response.bodyBytes;
  }

  Future<Map<String, dynamic>> submit({required String clientRequestId, required String sessionId,
      required List<String> fileIds, String type = 'PROBLEM_SOLVING', String inputMethod = 'PDF'}) =>
      post('/submissions', body: {'clientRequestId': clientRequestId, 'sessionId': sessionId,
        'type': type, 'inputMethod': inputMethod, 'fileIds': fileIds});

  Future<Map<String, dynamic>> evaluate(String submissionId, String clientRequestId) =>
      post('/submissions/$submissionId/evaluate', body: {'clientRequestId': clientRequestId});
  Future<Map<String, dynamic>> transcription(String submissionId) => get('/submissions/$submissionId/transcription');
  Future<Map<String, dynamic>> confirmTranscription(String submissionId, {required int version,
      List<Map<String, dynamic>> edits = const [], List<Map<String, dynamic>> answers = const []}) =>
      post('/submissions/$submissionId/transcription/confirm', body: {'version': version, 'edits': edits, 'answers': answers});
  Future<Map<String, dynamic>> result(String submissionId) => get('/submissions/$submissionId/result');
  Future<Map<String, dynamic>> status(String submissionId) => get('/submissions/$submissionId/status');

  Future<Uint8List> _bytes(String path) async {
    final response = await _send((headers) => _client.get(_uri(path), headers: headers)
        .timeout(const Duration(seconds: 120)));
    if (response.statusCode < 200 || response.statusCode >= 300) _json(response);
    return response.bodyBytes;
  }

  // Web에서도 인증 헤더로 bytes를 받은 뒤 Image.memory로 표시한다.
  Future<Uint8List> fileBytes(String fileId) => _bytes('/files/$fileId/content');
  Future<Uint8List> pageImage(String submissionId, int page) => _bytes('/submissions/$submissionId/pages/$page/image');

  void close() { _accountRevision++; _client.close(); }
}
