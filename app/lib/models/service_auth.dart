import '../api/api_failure.dart';
import '../api/study_api.dart' show serverId;
import 'math_grades.dart';

Never invalidAuthResponse() => throw const ApiFailure(
  ApiFailureKind.invalidResponse,
  '로그인 응답을 확인하지 못했어요.',
);

String authString(Map<String, dynamic> json, String key) {
  final value = json[key];
  if (value is! String || value.isEmpty) invalidAuthResponse();
  return value;
}

DateTime authDate(Map<String, dynamic> json, String key) {
  final date = DateTime.tryParse(authString(json, key));
  if (date == null) invalidAuthResponse();
  return date;
}

class ServiceUser {
  const ServiceUser({
    required this.id,
    required this.nickname,
    required this.isGuest,
    this.guestExpiresAt,
    this.mathGrades,
  });
  final String id, nickname;
  final bool isGuest;
  final DateTime? guestExpiresAt;
  final MathGrades? mathGrades;

  factory ServiceUser.fromJson(Map<String, dynamic> json) {
    if (json['isGuest'] is! bool || json['status'] != 'ACTIVE') {
      invalidAuthResponse();
    }
    return ServiceUser(
      id: serverId(authString(json, 'userId')),
      nickname: authString(json, 'nickname'),
      isGuest: json['isGuest'] as bool,
      mathGrades: json.containsKey('mathGrades')
          ? MathGrades.fromJson(json['mathGrades'])
          : null,
      guestExpiresAt: json['guestExpiresAt'] == null
          ? null
          : authDate(json, 'guestExpiresAt'),
    );
  }
}

/// Runtime credentials. Never interpolate this object or its fields into logs.
class ServiceSession {
  const ServiceSession({
    required this.accessToken,
    required this.refreshToken,
    required this.accessExpiresAt,
    required this.refreshExpiresAt,
    required this.user,
  });
  final String accessToken, refreshToken;
  final DateTime accessExpiresAt, refreshExpiresAt;
  final ServiceUser user;
  ServiceSession withUser(ServiceUser next) => ServiceSession(
    accessToken: accessToken,
    refreshToken: refreshToken,
    accessExpiresAt: accessExpiresAt,
    refreshExpiresAt: refreshExpiresAt,
    user: next,
  );

  Map<String, dynamic> toJson() => {
    'needsSignup': false,
    'tokenType': 'Bearer',
    'accessToken': accessToken,
    'refreshToken': refreshToken,
    'accessExpiresAt': accessExpiresAt.toUtc().toIso8601String(),
    'refreshExpiresAt': refreshExpiresAt.toUtc().toIso8601String(),
    'user': {
      'userId': user.id,
      'nickname': user.nickname,
      'isGuest': user.isGuest,
      'status': 'ACTIVE',
      if (user.mathGrades != null)
        'mathGrades': {
          for (final type in MathExamType.values)
            type.code: user.mathGrades![type]?.toJson(),
        },
      'guestExpiresAt': user.guestExpiresAt?.toUtc().toIso8601String(),
    },
  };

  factory ServiceSession.fromJson(Map<String, dynamic> json) {
    if (json['needsSignup'] != false ||
        json['tokenType'] != 'Bearer' ||
        json['user'] is! Map<String, dynamic>) {
      invalidAuthResponse();
    }
    return ServiceSession(
      accessToken: authString(json, 'accessToken'),
      refreshToken: authString(json, 'refreshToken'),
      accessExpiresAt: authDate(json, 'accessExpiresAt'),
      refreshExpiresAt: authDate(json, 'refreshExpiresAt'),
      user: ServiceUser.fromJson(json['user'] as Map<String, dynamic>),
    );
  }

  @override
  String toString() => 'ServiceSession(credentials redacted)';
}

enum SocialProvider { google, kakao }

class LoginAttempt {
  const LoginAttempt({
    required this.provider,
    required this.token,
    required this.nonce,
    required this.expiresAt,
    required this.accountRevision,
  });
  final SocialProvider provider;
  final String token, nonce;
  final DateTime expiresAt;
  final int accountRevision;
  @override
  String toString() => 'LoginAttempt(credentials redacted)';
}

class SignupTicket {
  const SignupTicket(this.token, this.expiresAt, this.accountRevision);
  final String token;
  final DateTime expiresAt;
  final int accountRevision;
  @override
  String toString() => 'SignupTicket(credentials redacted)';
}

class ConsentPolicy {
  const ConsentPolicy({
    required this.purposeCode,
    required this.noticeVersion,
    required this.required,
    required this.noticeUrl,
  });
  final String purposeCode, noticeVersion;
  final bool required;
  final Uri noticeUrl;
  factory ConsentPolicy.fromJson(Map<String, dynamic> json) {
    final url = Uri.tryParse(authString(json, 'noticeUrl'));
    if (url == null ||
        !['http', 'https'].contains(url.scheme) ||
        url.host.isEmpty ||
        json['required'] is! bool) {
      invalidAuthResponse();
    }
    return ConsentPolicy(
      purposeCode: authString(json, 'purposeCode'),
      noticeVersion: authString(json, 'noticeVersion'),
      required: json['required'] as bool,
      noticeUrl: url,
    );
  }
}
