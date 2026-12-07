import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import 'api_failure.dart';

export '../core/request_id.dart';

class ApiConfig {
  const ApiConfig({
    this.baseUrl = const String.fromEnvironment(
      'API_BASE_URL',
      defaultValue: String.fromEnvironment(
        'STUDY_API_BASE_URL',
        defaultValue: 'http://127.0.0.1:8000/api/v1',
      ),
    ),
    this.developmentToken = const String.fromEnvironment('STUDY_DEV_TOKEN'),
    this.accessToken = '',
    this.localDevelopment = true,
    this.sameOriginBrowserSession = false,
    this.timeout = const Duration(seconds: 15),
  });
  final String baseUrl;
  final String developmentToken;
  final String accessToken;
  final bool localDevelopment, sameOriginBrowserSession;
  final Duration timeout;
}

/// Shared transport. Service tokens come from the runtime login session, never
/// dart-define. Legacy 0.9 development access remains an explicit separate mode.
/// No automatic retries for writes with uncertain outcomes.
class ApiClient {
  ApiClient({
    required this.client,
    this.config = const ApiConfig(),
    this.accessToken,
  });
  final http.Client client;
  final ApiConfig config;
  final String? Function()? accessToken;
  String? sessionAccessToken;

  bool _hasBrowserSessionFor(Uri? uri) =>
      config.sameOriginBrowserSession &&
      uri?.scheme == 'https' &&
      Uri.base.scheme == 'https' &&
      uri!.origin == Uri.base.origin;

  bool get hasServiceSession =>
      accessToken != null ||
      _hasBrowserSessionFor(Uri.tryParse(config.baseUrl));

  Map<String, String> _headers() {
    if (config.sameOriginBrowserSession) {
      return {'Accept': 'application/json'};
    }
    if (accessToken != null) {
      final token = accessToken!();
      return {
        'Accept': 'application/json',
        if (token != null && token.isNotEmpty) 'Authorization': 'Bearer $token',
      };
    }
    final token = sessionAccessToken ?? config.accessToken;
    if (token.isNotEmpty) {
      return {'Accept': 'application/json', 'Authorization': 'Bearer $token'};
    }
    return {
      'Accept': 'application/json',
      if (config.localDevelopment) 'X-Study-Local': '1',
      if (config.developmentToken.isNotEmpty)
        'X-Study-Token': config.developmentToken,
    };
  }

  Uri _uri(String path, [Map<String, dynamic>? query]) {
    final base = Uri.parse(config.baseUrl);
    if (!['http', 'https'].contains(base.scheme) ||
        base.host.isEmpty ||
        base.userInfo.isNotEmpty ||
        base.hasQuery ||
        base.hasFragment ||
        !path.startsWith('/') ||
        path.contains('..') ||
        path.contains('?')) {
      throw const ApiFailure(ApiFailureKind.rejected, '서버 주소와 요청 경로를 확인해주세요.');
    }
    return base.replace(
      path: '${base.path.replaceFirst(RegExp(r'/$'), '')}$path',
      queryParameters: query,
    );
  }

  void _prepare(http.BaseRequest request, {required bool requireBearer}) {
    final headers = _headers();
    final browserSession = _hasBrowserSessionFor(request.url);
    if (config.sameOriginBrowserSession && !browserSession) {
      throw const ApiFailure(ApiFailureKind.rejected, '테스트 웹 주소에서 다시 접속해 주세요.');
    }
    if (requireBearer) {
      if (!headers.containsKey('Authorization') && !browserSession) {
        throw const ApiFailure(
          ApiFailureKind.rejected,
          '다시 로그인해주세요.',
          code: 'LOGIN_REQUIRED',
          statusCode: 401,
        );
      }
      request.followRedirects = false;
    }
    request.headers.addAll(headers);
  }

  Future<Map<String, dynamic>> request(
    String method,
    String path, {
    Map<String, dynamic>? body,
    Map<String, dynamic>? query,
    bool requireBearer = false,
    Set<int>? successCodes,
  }) async {
    final request = http.Request(method, _uri(path, query));
    _prepare(request, requireBearer: requireBearer);
    if (body != null) {
      request.headers['Content-Type'] = 'application/json';
      request.body = jsonEncode(body);
    }
    return _send(request, successCodes: successCodes);
  }

  Future<Map<String, dynamic>> uploadFile({
    required String filename,
    required List<int> bytes,
    required String clientUploadId,
    bool textbook = false,
  }) async {
    final request = http.MultipartRequest(
      'POST',
      _uri(textbook ? '/files/textbook' : '/files'),
    );
    _prepare(request, requireBearer: textbook);
    request.fields['clientUploadId'] = clientUploadId;
    request.files.add(
      http.MultipartFile.fromBytes('file', bytes, filename: filename),
    );
    return _send(request, successCodes: textbook ? const {200} : null);
  }

  Future<Map<String, dynamic>> _send(
    http.BaseRequest request, {
    Set<int>? successCodes,
  }) async {
    final isRead = request.method == 'GET';
    try {
      final response = await (() async {
        final streamed = await client.send(request);
        return http.Response.fromStream(streamed);
      })().timeout(config.timeout);
      if (response.statusCode == 204) return {};
      dynamic decoded;
      try {
        decoded = jsonDecode(utf8.decode(response.bodyBytes));
      } catch (_) {
        throw ApiFailure(
          response.statusCode >= 200 && response.statusCode < 300
              ? (isRead
                    ? ApiFailureKind.invalidResponse
                    : ApiFailureKind.outcomeUnknown)
              : ApiFailureKind.rejected,
          '서버 응답을 확인하지 못했어요.',
          statusCode: response.statusCode,
        );
      }
      if (decoded is! Map<String, dynamic>) {
        throw ApiFailure(
          isRead
              ? ApiFailureKind.invalidResponse
              : ApiFailureKind.outcomeUnknown,
          '서버 응답 형식이 예상과 달라요.',
        );
      }
      if (response.statusCode < 200 || response.statusCode >= 300) {
        final detail = decoded['detail'] is Map
            ? decoded['detail'] as Map
            : decoded;
        final code = detail['errorCode'] is String
            ? detail['errorCode'] as String
            : null;
        throw ApiFailure(
          code == 'AI_NOT_CONFIGURED'
              ? ApiFailureKind.integrationWaiting
              : ApiFailureKind.rejected,
          switch (code) {
            'AI_NOT_CONFIGURED' =>
              '이 서버는 AI 평가 연결 전이에요. 제출한 자료는 저장되며 평가 연결 후 다시 요청할 수 있어요.',
            'LEARNING_CONTEXT_NOT_READY' =>
              '학습 자료의 범위 분류를 기다리고 있어요. 분류가 끝나면 회상·복습을 시작할 수 있어요.',
            'NO_REVIEW_CANDIDATES' ||
            'NO_QUESTIONS_AVAILABLE' => '지금 제공할 수 있는 복습 문항이 없어요.',
            'AUTH_CONFIG_REQUIRED' => '소셜 로그인 제공자 설정을 기다리고 있어요.',
            'SIGNUP_POLICY_NOT_CONFIGURED' => '회원가입 동의 정책을 준비하고 있어요.',
            'RATING_UNAVAILABLE' => 'Rating 평가를 준비 중이에요. 잠시 후 다시 확인해주세요.',
            'RUN_REQUEST_CONFLICT' => '같은 시작 요청에 다른 내용이 있어요. 풀이 기록을 확인해주세요.',
            'ANSWER_ITEMS_MISMATCH' => '이번 회차의 모든 문항에 답안을 입력해주세요.',
            'INTEGER_ANSWER_REQUIRED' => '정수 형식으로 답안을 입력해주세요.',
            _ => '요청을 처리하지 못했어요. 다시 확인해주세요.',
          },
          code: code,
          statusCode: response.statusCode,
        );
      }
      if (successCodes != null && !successCodes.contains(response.statusCode)) {
        throw ApiFailure(
          ApiFailureKind.invalidResponse,
          '서버 응답 상태를 확인해주세요.',
          statusCode: response.statusCode,
        );
      }
      return decoded;
    } on TimeoutException {
      throw ApiFailure(
        isRead ? ApiFailureKind.timeout : ApiFailureKind.outcomeUnknown,
        isRead
            ? '응답 시간이 길어지고 있어요. 다시 불러와주세요.'
            : '응답을 확인하지 못했어요. 다시 보내기 전에 처리 결과를 확인해주세요.',
      );
    } on http.ClientException {
      throw ApiFailure(
        isRead ? ApiFailureKind.network : ApiFailureKind.outcomeUnknown,
        isRead
            ? '서버에 연결하지 못했어요. 연결 상태를 확인해주세요.'
            : '전송 결과를 확인하지 못했어요. 다시 보내기 전에 처리 결과를 확인해주세요.',
      );
    }
  }

  /// Stateless extraction; unlike a submission this creates no durable record.
  /// Keep authentication/401 rotation in the injected SessionHttpClient. Each
  /// repeated `pages` part has no filename so FastAPI receives a form value.
  Future<Uint8List> extractPdfPages({
    required String filename,
    required List<int> bytes,
    required int maxBytes,
    List<int>? pages,
    int? firstPage,
    int? lastPage,
    bool requireBearer = false,
  }) async {
    final base = Uri.parse(config.baseUrl);
    if (!['http', 'https'].contains(base.scheme) ||
        base.host.isEmpty ||
        base.userInfo.isNotEmpty ||
        base.hasQuery ||
        base.hasFragment) {
      throw const ApiFailure(ApiFailureKind.rejected, '서버 주소를 확인해주세요.');
    }
    if (pages != null
        ? (firstPage != null || lastPage != null || pages.isEmpty)
        : (firstPage == null || lastPage == null || firstPage > lastPage)) {
      throw const FormatException('PDF 페이지 선택 방식을 확인해주세요.');
    }
    final request = http.MultipartRequest(
      'POST',
      base.replace(
        path: '${base.path.replaceFirst(RegExp(r'/$'), '')}/files/pdf-range',
      ),
    );
    _prepare(request, requireBearer: requireBearer);
    request.headers['Accept'] = 'application/pdf';
    if (pages != null) {
      request.files.addAll(
        pages.map((page) => http.MultipartFile.fromString('pages', '$page')),
      );
    } else {
      request.fields.addAll({
        'firstPage': '$firstPage',
        'lastPage': '$lastPage',
      });
    }
    request.files.add(
      http.MultipartFile.fromBytes('file', bytes, filename: filename),
    );
    try {
      final response = await (() async => http.Response.fromStream(
        await client.send(request),
      ))().timeout(config.timeout);
      if (response.statusCode != 200) {
        String? code;
        try {
          final decoded = jsonDecode(utf8.decode(response.bodyBytes));
          final detail = decoded['detail'] is Map ? decoded['detail'] : decoded;
          code = detail['errorCode'] as String?;
        } catch (_) {
          /* Preserve status even when a proxy returns HTML. */
        }
        throw ApiFailure(
          response.statusCode == 404 || response.statusCode == 405
              ? ApiFailureKind.integrationWaiting
              : ApiFailureKind.rejected,
          'PDF 페이지를 추출하지 못했어요. 원본과 선택값은 유지됩니다.',
          statusCode: response.statusCode,
          code: code,
        );
      }
      final data = response.bodyBytes;
      if (data.length > maxBytes ||
          data.length < 5 ||
          ascii.decode(data.sublist(0, 5), allowInvalid: true) != '%PDF-' ||
          response.headers['content-type']?.split(';').first.trim() !=
              'application/pdf') {
        throw const ApiFailure(
          ApiFailureKind.invalidResponse,
          '선택 PDF 응답을 확인하지 못했어요. 다시 시도해주세요.',
        );
      }
      return data;
    } on TimeoutException {
      throw const ApiFailure(
        ApiFailureKind.timeout,
        '페이지 추출 시간이 길어지고 있어요. 같은 선택으로 다시 시도할 수 있어요.',
      );
    } on http.ClientException {
      throw const ApiFailure(
        ApiFailureKind.network,
        '서버에 연결하지 못했어요. 같은 선택으로 다시 시도해주세요.',
      );
    }
  }

  static bool hasPdfHeader(List<int> bytes) =>
      bytes.length >= 5 &&
      ascii.decode(bytes.take(5).toList(), allowInvalid: true) == '%PDF-';

  Future<Uint8List> downloadPdf(String path) async {
    final request = http.Request('GET', _uri(path));
    _prepare(request, requireBearer: true);
    request.headers['Accept'] = 'application/pdf';
    try {
      return await (() async {
        final response = await client.send(request);
        final type = response.headers['content-type']?.split(';').first.trim();
        final success = response.statusCode == 200;
        if (success && type != 'application/pdf') {
          await response.stream.listen((_) {}).cancel();
          throw const ApiFailure(
            ApiFailureKind.invalidResponse,
            '저장한 PDF를 열지 못했어요.',
          );
        }
        final data = BytesBuilder(copy: false);
        final maxBytes = success ? 10 * 1024 * 1024 : 64 * 1024;
        await for (final chunk in response.stream) {
          if (data.length + chunk.length > maxBytes) {
            if (success) {
              throw const FormatException('교재 PDF는 10MiB까지 열 수 있어요.');
            }
            break;
          }
          data.add(chunk);
        }
        final bytes = data.takeBytes();
        if (!success) {
          String? code;
          try {
            final decoded = jsonDecode(utf8.decode(bytes));
            if (decoded is Map) {
              final detail = decoded['detail'] is Map
                  ? decoded['detail'] as Map
                  : decoded;
              if (detail['errorCode'] is String) code = detail['errorCode'];
            }
          } on FormatException {
            // An upstream proxy can return an empty or non-JSON error.
          }
          throw ApiFailure(
            ApiFailureKind.rejected,
            '저장한 PDF를 열지 못했어요.',
            code: code,
            statusCode: response.statusCode,
          );
        }
        if (!hasPdfHeader(bytes)) {
          throw const FormatException('저장한 PDF 형식을 확인해주세요.');
        }
        return bytes;
      })().timeout(config.timeout);
    } on TimeoutException {
      throw const ApiFailure(ApiFailureKind.timeout, 'PDF 응답 시간이 길어지고 있어요.');
    } on http.ClientException {
      throw const ApiFailure(ApiFailureKind.network, '서버에 연결하지 못했어요.');
    }
  }

  Future<List<int>> download(String path) async {
    if (!path.startsWith('/') || path.contains('..') || path.contains('://')) {
      throw const ApiFailure(ApiFailureKind.rejected, '파일 경로를 확인해주세요.');
    }
    final base = Uri.parse(config.baseUrl);
    final relative = path.startsWith('/api/v1/') ? path.substring(7) : path;
    final uri = base.replace(
      path: '${base.path.replaceFirst(RegExp(r'/$'), '')}$relative',
    );
    final response = await client
        .get(uri, headers: _headers())
        .timeout(config.timeout);
    if (response.statusCode != 200) {
      throw const ApiFailure(ApiFailureKind.network, '파일을 불러오지 못했어요.');
    }
    return response.bodyBytes;
  }

  void close() => client.close();
}
