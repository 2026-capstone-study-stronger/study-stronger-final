import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../api/api_client.dart';
import '../api/api_failure.dart';
import '../api/session_http_client.dart';
import '../models/service_auth.dart';
import 'session_store.dart';
import 'platform_session_store.dart';
import '../models/math_grades.dart';

/// Service sessions with serialized, complete-pair persistence and one refresh.
class ServiceAuthRepository extends ChangeNotifier implements SessionAuthority {
  ServiceAuthRepository({
    required this.config,
    http.Client? client,
    http.Client Function()? authenticatedClientFactory,
    SessionStore? store,
  }) : _store = store ?? MemorySessionStore(),
       _authenticatedClientFactory =
           authenticatedClientFactory ?? http.Client.new,
       _public = ApiClient(
         client: client ?? http.Client(),
         config: config,
         accessToken: () => null,
       );
  factory ServiceAuthRepository.configured() {
    const config = ApiConfig(
      baseUrl: String.fromEnvironment(
        'API_BASE_URL',
        defaultValue: 'https://v010.15-134-69-148.sslip.io/api/v1',
      ),
      localDevelopment: false,
      timeout: Duration(seconds: 30),
    );
    return ServiceAuthRepository(
      config: config,
      store: createSessionStore(config.baseUrl),
    );
  }

  final ApiConfig config;
  final ApiClient _public;
  final SessionStore _store;
  Future<void> _storageQueue = Future.value();
  Future<ServiceSession?>? _restoring;
  final http.Client Function() _authenticatedClientFactory;
  ServiceSession? _session;
  ServiceSession? get session => _session;
  @override
  String? get accessToken => _session?.accessToken;
  @override
  int get accountRevision => _revision;
  int _revision = 0;
  bool _disposed = false, _refreshUncertain = false;
  Future<void>? _refreshing;
  Future<ServiceSession>? _guestLogin;

  Future<void> _save(ServiceSession? session) {
    final next = _storageQueue.then(
      (_) => _store.write(session == null ? null : jsonEncode(session.toJson())),
    );
    _storageQueue = next.catchError((Object _) {});
    return next;
  }

  Future<ServiceSession?> restore() async {
    final pending = _restoring;
    if (pending != null) return pending;
    final next = _restore();
    _restoring = next;
    try {
      return await next;
    } finally {
      if (identical(_restoring, next)) _restoring = null;
    }
  }

  Future<ServiceSession?> _restore() async {
    if (_session != null) return _session;
    final revision = _revision;
    await _storageQueue;
    final raw = await _store.read();
    _check(revision);
    if (raw == null) return null;
    ServiceSession restored;
    try {
      restored = ServiceSession.fromJson(jsonDecode(raw) as Map<String, dynamic>);
    } catch (_) {
      await _save(null);
      return null;
    }
    if (!restored.refreshExpiresAt.isAfter(DateTime.now()) ||
        (restored.user.guestExpiresAt?.isBefore(DateTime.now()) ?? false)) {
      await _save(null);
      return null;
    }
    _install(restored);
    final activeRevision = _revision;
    try {
      if (!restored.accessExpiresAt.isAfter(DateTime.now())) await refresh();
      final user = await me();
      _check(activeRevision);
      if (_session == null || user.id != restored.user.id) invalidAuthResponse();
      return _session;
    } on ApiFailure catch (error) {
      _check(activeRevision);
      _install(null);
      if (error.statusCode == 401 || error.code == 'LOGIN_REQUIRED') {
        await _save(null);
        return null;
      }
      rethrow;
    }
  }

  ApiClient createClient({http.Client? client}) => ApiClient(
    client: SessionHttpClient(
      client ?? _authenticatedClientFactory(),
      this,
      Uri.parse(config.baseUrl),
    ),
    config: config,
    accessToken: () => accessToken,
  );

  void _check(int revision) {
    if (_disposed || revision != _revision) throw sessionChanged;
  }

  void _install(ServiceSession? session, {bool newAccount = true}) {
    if (_disposed) throw sessionChanged;
    if (newAccount) {
      _revision++;
      _refreshing = null;
    }
    _session = session;
    _refreshUncertain = false;
    notifyListeners();
  }

  Future<void> _require010() async {
    Map<String, dynamic> data;
    try {
      data = await _public.request('GET', '/connection');
    } on ApiFailure catch (error) {
      if (error.statusCode == 401 || error.statusCode == 404) {
        throw const ApiFailure(
          ApiFailureKind.integrationWaiting,
          '새 인증 서버 연결을 확인해주세요. 기존 개발 연결은 계속 사용할 수 있어요.',
          code: 'AUTH_DEPLOYMENT_REQUIRED',
        );
      }
      rethrow;
    }
    if (data['apiVersion'] is! String ||
        !(data['apiVersion'] as String).startsWith('0.10.')) {
      throw const ApiFailure(
        ApiFailureKind.integrationWaiting,
        '새 로그인은 서버 0.10 배포 후 이용할 수 있어요. 기존 개발 연결은 계속 사용할 수 있어요.',
        code: 'AUTH_DEPLOYMENT_REQUIRED',
      );
    }
  }

  Future<ServiceSession> guestLogin() async {
    final pending = _guestLogin;
    if (pending != null) return pending;
    final next = _createGuest();
    _guestLogin = next;
    try {
      return await next;
    } finally {
      if (identical(_guestLogin, next)) _guestLogin = null;
    }
  }

  Future<ServiceSession> _createGuest() async {
    if (_session != null) throw sessionChanged;
    final revision = _revision;
    await _require010();
    _check(revision);
    final result = await _public.request(
      'POST',
      '/auth/guest',
      body: {'timezone': 'Asia/Seoul'},
    );
    _check(revision);
    final session = ServiceSession.fromJson(result);
    await _save(session);
    _check(revision);
    _install(session);
    return session;
  }

  Future<T> _authenticated<T>(Future<T> Function(ApiClient) action) async {
    // Uses a separate connection so disposing a study repository cannot close
    // the public refresh connection, or the authentication owner itself.
    final client = createClient();
    try {
      return await action(client);
    } finally {
      client.close();
    }
  }

  Future<ServiceUser> me() => _profileRequest('GET');

  Future<ServiceUser> updateMathGrades(MathGradesPatch patch) async {
    if (_session?.user.mathGrades == null) {
      throw const ApiFailure(
        ApiFailureKind.integrationWaiting,
        '수학 성적 연결을 준비하고 있어요. 잠시 뒤 다시 확인해주세요.',
        code: 'MATH_GRADES_DEPLOYMENT_REQUIRED',
      );
    }
    if (patch.isEmpty) return me();
    return _profileRequest('PATCH', body: {'mathGrades': patch.toJson()});
  }

  Future<ServiceUser> _profileRequest(
    String method, {
    Map<String, dynamic>? body,
  }) async {
    final revision = _revision;
    final before = _session?.user.id;
    final user = await _authenticated(
      (client) async =>
          ServiceUser.fromJson(await client.request(method, '/me', body: body)),
    );
    _check(revision);
    if (before == null || user.id != before) invalidAuthResponse();
    // Keep the latest rotated token pair, rather than the pair captured at GET.
    _session = _session!.withUser(user);
    notifyListeners();
    return user;
  }

  Future<List<ConsentPolicy>> policy() async {
    final data = await _public.request('GET', '/auth/policy');
    final items = data['consents'];
    if (items is! List || items.any((v) => v is! Map<String, dynamic>)) {
      invalidAuthResponse();
    }
    return List.unmodifiable(
      items.cast<Map<String, dynamic>>().map(ConsentPolicy.fromJson),
    );
  }

  /// The provider adapter must obtain a fresh OIDC ID token with this nonce.
  /// No SDK, access-token substitution, email or UUID login is performed here.
  Future<LoginAttempt> beginSocial(SocialProvider provider) async {
    final revision = _revision;
    await _require010();
    _check(revision);
    final data = await _authenticated(
      (client) => client.request(
        'POST',
        '/auth/attempts',
        body: {'provider': provider.name.toUpperCase()},
      ),
    );
    _check(revision);
    return LoginAttempt(
      provider: provider,
      token: authString(data, 'loginAttemptToken'),
      nonce: authString(data, 'nonce'),
      expiresAt: authDate(data, 'expiresAt'),
      accountRevision: revision,
    );
  }

  /// Returns a registration ticket for a new user, or installs an existing
  /// user's service session. Guest Bearer is retained throughout an upgrade.
  Future<SignupTicket?> finishSocial(
    LoginAttempt attempt,
    String idToken,
  ) async {
    _check(attempt.accountRevision);
    if (!attempt.expiresAt.isAfter(DateTime.now()) || idToken.trim().isEmpty) {
      throw const ApiFailure(ApiFailureKind.rejected, '소셜 로그인을 다시 시작해주세요.');
    }
    final data = await _authenticated(
      (client) => client.request(
        'POST',
        '/auth/social',
        body: {
          'provider': attempt.provider.name.toUpperCase(),
          'idToken': idToken,
          'loginAttemptToken': attempt.token,
        },
      ),
    );
    _check(attempt.accountRevision);
    if (data['needsSignup'] == true) {
      return SignupTicket(
        authString(data, 'registrationToken'),
        authDate(data, 'registrationExpiresAt'),
        _revision,
      );
    }
    final session = ServiceSession.fromJson(data);
    await _save(session);
    _check(attempt.accountRevision);
    _install(session);
    return null;
  }

  Future<void> signup({
    required SignupTicket ticket,
    required String nickname,
    required List<ConsentPolicy> policies,
    required Map<String, bool> accepted,
    MathGradesPatch? mathGrades,
  }) async {
    _check(ticket.accountRevision);
    final name = nickname.trim();
    if (!ticket.expiresAt.isAfter(DateTime.now()) ||
        name.isEmpty ||
        name.length > 40 ||
        policies.map((p) => p.purposeCode).toSet().length != policies.length ||
        policies.any((p) => p.required && accepted[p.purposeCode] != true) ||
        accepted.keys.any(
          (key) => !policies.any((p) => p.purposeCode == key),
        )) {
      throw const ApiFailure(ApiFailureKind.rejected, '닉네임과 필수 동의 항목을 확인해주세요.');
    }
    final data = await _authenticated(
      (client) => client.request(
        'POST',
        '/auth/signup',
        body: {
          'registrationToken': ticket.token,
          'nickname': name,
          'timezone': 'Asia/Seoul',
          if (mathGrades != null && !mathGrades.isEmpty)
            'mathGrades': mathGrades.toJson(),
          'consents': [
            for (final policy in policies)
              {
                'purposeCode': policy.purposeCode,
                'noticeVersion': policy.noticeVersion,
                'accepted': accepted[policy.purposeCode] ?? false,
              },
          ],
        },
      ),
    );
    _check(ticket.accountRevision);
    final session = ServiceSession.fromJson(data);
    await _save(session);
    _check(ticket.accountRevision);
    _install(session);
  }

  @override
  Future<void> refresh() async {
    final pending = _refreshing;
    if (pending != null) return pending;
    if (_refreshUncertain) {
      throw const ApiFailure(
        ApiFailureKind.outcomeUnknown,
        '로그인 갱신 결과를 확인하지 못했어요. 자동 재요청하지 않아요. 다시 로그인해주세요.',
        code: 'REFRESH_OUTCOME_UNKNOWN',
      );
    }
    final next = _performRefresh();
    _refreshing = next;
    try {
      await next;
    } finally {
      if (identical(_refreshing, next)) _refreshing = null;
    }
  }

  Future<void> _performRefresh() async {
    final session = _session;
    final revision = _revision;
    if (session == null) {
      throw const ApiFailure(
        ApiFailureKind.rejected,
        '다시 로그인해주세요.',
        code: 'LOGIN_REQUIRED',
        statusCode: 401,
      );
    }
    _refreshUncertain = true;
    try {
      // A rotating refresh token cannot be reused after an uncertain response.
      await _save(null);
      _check(revision);
      final data = await _public.request(
        'POST',
        '/auth/refresh',
        body: {'refreshToken': session.refreshToken},
      );
      _check(revision);
      final next = ServiceSession.fromJson(data);
      if (next.user.id != session.user.id) invalidAuthResponse();
      await _save(next);
      _check(revision);
      _install(next, newAccount: false);
    } on ApiFailure catch (error) {
      _check(revision);
      if (error.statusCode == 401) _install(null);
      rethrow;
    }
  }

  @override
  void rejectSession(int revision) {
    _check(revision);
    _install(null);
    _save(null).catchError((Object _) {});
  }

  /// Clear local identity even if remote revocation is unavailable. The caller
  /// must explain a network failure; do not claim server logout succeeded.
  Future<void> logout() async {
    // Invalidate in-flight reads/refreshes as soon as logout starts, before
    // waiting for remote revocation. Logout itself must not rotate a token.
    final revision = ++_revision;
    _refreshing = null;
    try {
      await _save(null);
      if (_session != null) {
        await _authenticated((c) => c.request('POST', '/auth/logout'));
      }
    } finally {
      if (!_disposed && revision == _revision) _install(null);
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _revision++;
    _session = null;
    _public.close();
    super.dispose();
  }
}
