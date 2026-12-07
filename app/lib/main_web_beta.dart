import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:web/web.dart' as web;

import 'api/api_client.dart';
import 'api/api_failure.dart';
import 'api/study_api.dart';
import 'app.dart';
import 'data/api_study_repository.dart';
import 'data/math_grades_repository.dart';
import 'models/app_profile.dart';
import 'models/math_grades.dart';
import 'models/service_auth.dart';

const _studentSurveyUrl =
    'https://docs.google.com/forms/d/e/1FAIpQLSft1aojoUxr6DRH2ry_FQ7wYzbm7m1_6DGo7zMhLlEH57Es3A/viewform';

/// The beta domain authenticates /api/v1 with its own HttpOnly session cookie.
Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final transport = _BrowserSessionClient();
  final api = ApiClient(
    client: transport,
    config: ApiConfig(
      baseUrl: Uri.base.resolve('/api/v1').toString(),
      localDevelopment: false,
      sameOriginBrowserSession: true,
    ),
  );
  try {
    final user = ServiceUser.fromJson(await api.request('GET', '/me'));
    if (user.isGuest) {
      transport.close();
      web.window.location.replace('/');
      return;
    }
    runApp(
      MyApp(
        profile: AppProfile(
          nickname: user.nickname,
          preview: false,
          serviceUserId: user.id,
          serverConnectionLabel: '개인 서버 연결 · 웹 테스트',
        ),
        createRepository: () => ApiStudyRepository(StudyApi(api)),
        mathGradesRepository: _BrowserMathGrades(api),
        onBetaSurvey: () => web.window.open(
          _studentSurveyUrl,
          '_blank',
          'noopener,noreferrer',
        ),
        onLogout: () async {
          try {
            final response = await transport
                .post(Uri.base.resolve('/beta-auth/logout'))
                .timeout(const Duration(seconds: 10));
            web.window.location.replace(
              response.statusCode == 204 ? '/' : '/?notice=logout',
            );
          } catch (_) {
            web.window.location.replace('/?notice=logout');
          }
        },
      ),
    );
  } on ApiFailure catch (error) {
    transport.close();
    if (error.statusCode != 401) {
      web.window.location.replace('/?notice=connection');
    }
  }
}

class _BrowserSessionClient extends http.BaseClient {
  final _client = http.Client();

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    if (request.url.scheme != 'https' ||
        request.url.origin != Uri.base.origin) {
      throw const ApiFailure(ApiFailureKind.rejected, '테스트 웹 주소에서 다시 접속해 주세요.');
    }
    final response = await _client.send(request);
    if (response.statusCode == 401 && request.url.path.startsWith('/api/v1/')) {
      web.window.location.replace('/?notice=expired');
    }
    return response;
  }

  @override
  void close() => _client.close();
}

class _BrowserMathGrades implements MathGradesRepository {
  _BrowserMathGrades(this.api);

  final ApiClient api;

  @override
  bool get isExample => false;

  @override
  Future<MathGrades> load() async => _read(await api.request('GET', '/me'));

  @override
  Future<MathGrades> save(MathGradesPatch patch) async => _read(
    await api.request('PATCH', '/me', body: {'mathGrades': patch.toJson()}),
  );

  MathGrades _read(Map<String, dynamic> body) {
    return ServiceUser.fromJson(body).mathGrades ??
        (throw const ApiFailure(
          ApiFailureKind.integrationWaiting,
          '수학 성적 연결을 준비하고 있어요. 잠시 뒤 다시 확인해 주세요.',
          code: 'MATH_GRADES_DEPLOYMENT_REQUIRED',
        ));
  }
}
