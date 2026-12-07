import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/data/service_auth_repository.dart';
import 'package:study_stronger/features/auth/b3_app.dart';
import 'package:study_stronger/features/profile/math_grades_pages.dart';
import 'package:study_stronger/theme/b3_components.dart';

const enabled = bool.fromEnvironment('RUN_LIVE_UI_TESTS');
const questionId = String.fromEnvironment('LIVE_BKT_QUESTION_ID');

Future<void> until(
  WidgetTester tester,
  bool Function() ready,
  String label,
) async {
  final end = DateTime.now().add(const Duration(seconds: 90));
  while (!ready()) {
    if (DateTime.now().isAfter(end)) fail('UI did not become ready: $label');
    await tester.pump(const Duration(milliseconds: 150));
  }
  await tester.pump(const Duration(milliseconds: 300));
}

Future<void> tap(WidgetTester tester, Finder finder) async {
  await until(tester, () {
    if (finder.evaluate().isEmpty) return false;
    final buttons = find.ancestor(
      of: finder.last,
      matching: find.byType(B3Button),
    );
    if (buttons.evaluate().any(
      (e) => (e.widget as B3Button).onPressed == null,
    )) {
      return false;
    }
    final material = find.ancestor(
      of: finder.last,
      matching: find.byWidgetPredicate((w) => w is ButtonStyleButton),
    );
    return material.evaluate().every(
      (e) => (e.widget as ButtonStyleButton).onPressed != null,
    );
  }, 'requested UI control exists and is enabled');
  await tester.ensureVisible(finder.last);
  await tester.pump(const Duration(milliseconds: 150));
  await tester.tap(finder.last);
  await tester.pump(const Duration(milliseconds: 350));
}

Future<void> text(WidgetTester tester, String label) =>
    tap(tester, find.text(label));

Future<void> editor(WidgetTester tester) async {
  await text(tester, '성적 수정하기');
  await until(
    tester,
    () =>
        find.byKey(const ValueKey('math-enable-SCHOOL')).evaluate().isNotEmpty,
    'grade editor loaded from HTTPS',
  );
}

Future<void> save(WidgetTester tester, {bool deleting = false}) async {
  await text(tester, '저장하기');
  if (deleting) await text(tester, '삭제하고 저장');
  await until(
    tester,
    () => find.byType(MathGradesOverviewPage).evaluate().isNotEmpty,
    'saved grade overview',
  );
}

Map<String, dynamic> grade(int n, int scale) => {
  'grade': n,
  'gradeScale': scale,
  'examDate': null,
};

Future<Map<String, dynamic>> profile(ApiClient api) =>
    api.request('GET', '/me');

Future<void> grades(ApiClient api, Object? school, Object? mock) async {
  final user = await profile(api);
  expect(user['mathGrades'], {
    'SCHOOL': school,
    'MOCK': mock,
    'CSAT': grade(2, 9),
  });
}

Future<List<dynamic>> events(ApiClient api) async =>
    (await api.request(
          'GET',
          '/me/mastery/events',
          query: {'limit': '100'},
        ))['items']
        as List;

void main() {
  final binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets(
    'real v010 grade UI and secure app restoration',
    (tester) async {
      final auth = ServiceAuthRepository.configured();
      final uri = Uri.parse(auth.config.baseUrl);
      expect(uri.scheme, 'https');
      expect(uri.host, 'v010.15-134-69-148.sslip.io');
      expect(uri.path, '/api/v1');
      expect(questionId, isNotEmpty);
      runApp(B3App(authRepository: auth, allowLegacyConnection: false));
      await until(tester, () {
        if (find.byKey(const Key('home-account')).evaluate().isNotEmpty) {
          return true;
        }
        final welcome = find.byType(WelcomePage);
        return welcome.evaluate().isNotEmpty &&
            !tester.widget<WelcomePage>(welcome).busy;
      }, 'existing session restored or guest entry ready');
      final wasRestored = auth.session != null;
      final checks = <String>[];
      if (!wasRestored) {
        await text(tester, '게스트로 체험하기');
        await until(
          tester,
          () => find.byKey(const Key('home-account')).evaluate().isNotEmpty,
          'real guest home',
        );
        checks.add('guest login through the visible app');
      }
      final owner = auth.session!.user.id;
      final api = auth.createClient();

      if (!wasRestored) {
        // Seed an existing CSAT result only as a real-API test precondition.
        // Every SCHOOL/MOCK edit below is submitted through the actual UI.
        await api.request(
          'PATCH',
          '/me',
          body: {
            'mathGrades': {'CSAT': grade(2, 9)},
          },
        );
        await auth.me();
        final run = await api.request(
          'POST',
          '/question-runs',
          body: {
            'clientRequestId': newRequestId(),
            'questionIds': [questionId],
          },
        );
        final item = (run['items'] as List).first as Map;
        final answer = item['format'] == 'CHOICE'
            ? ((item['choices'] as List).first as Map)['id'].toString()
            : '0';
        await api.request(
          'POST',
          '/question-runs/${run['runId']}/answers',
          body: {
            'answers': [
              {'itemId': item['itemId'], 'answer': answer},
            ],
          },
        );
        final observed = await events(api);
        expect(observed, isNotEmpty);
        checks.add('real server-graded bank observation before grade UI edits');

        await tap(tester, find.byKey(const Key('home-account')));
        await text(tester, '수학 성적 입력하기');
        await tap(tester, find.byKey(const ValueKey('math-enable-SCHOOL')));
        await text(tester, '○  5등급제');
        await tap(tester, find.byKey(const ValueKey('math-grade-SCHOOL')));
        await text(tester, '3등급');
        await save(tester);
        await grades(api, grade(3, 5), null);
        checks.add('SCHOOL 3/5 saved by UI and reread over HTTPS');

        await editor(tester);
        await tap(tester, find.byKey(const ValueKey('math-enable-MOCK')));
        await tap(tester, find.byKey(const ValueKey('math-grade-MOCK')));
        await text(tester, '6등급');
        await save(tester);
        await grades(api, grade(3, 5), grade(6, 9));
        checks.add('MOCK 6/9 added without overwriting SCHOOL or CSAT');

        await editor(tester);
        await tap(tester, find.byKey(const ValueKey('math-grade-MOCK')));
        await text(tester, '4등급');
        await save(tester);
        await grades(api, grade(3, 5), grade(4, 9));
        checks.add('MOCK modified independently');

        await editor(tester);
        await tap(tester, find.byKey(const ValueKey('math-enable-SCHOOL')));
        await save(tester, deleting: true);
        await grades(api, null, grade(4, 9));
        checks.add('SCHOOL deletion preserves MOCK and CSAT');

        await editor(tester);
        await tap(tester, find.byKey(const ValueKey('math-enable-SCHOOL')));
        await text(tester, '○  9등급제');
        await tap(tester, find.byKey(const ValueKey('math-grade-SCHOOL')));
        await text(tester, '7등급');
        await save(tester);
        await grades(api, grade(7, 9), grade(4, 9));
        expect(await events(api), observed);
        final mastery = await api.request('GET', '/me/mastery');
        final items = mastery['items'] as List;
        expect(items.where((x) => (x['observations'] as num) > 0), isNotEmpty);
        expect(
          items
              .where((x) => x['observations'] == 0)
              .every((x) => x['source'] == 'SELF_REPORT'),
          isTrue,
        );
        checks.add(
          'SCHOOL 9-scale selection and observed BKT evidence preserved',
        );
        if (kIsWeb) await binding.takeScreenshot('grades-saved');

        final oldAccess = auth.session!.accessToken;
        await auth.refresh();
        expect(auth.session!.accessToken, isNot(oldAccess));
        expect(auth.session!.user.id, owner);
        await grades(api, grade(7, 9), grade(4, 9));
        checks.add('real refresh rotates and persists the complete pair');
      } else {
        await grades(api, grade(7, 9), grade(4, 9));
        await tap(tester, find.byKey(const Key('home-account')));
        await text(tester, '성적 보기·수정하기');
        await until(
          tester,
          () => find.text('내신 · 7등급 / 9등급제').evaluate().isNotEmpty,
          'saved SCHOOL grade visible after cold app restoration',
        );
        expect(find.text('모의고사 · 4등급 / 9등급제'), findsOneWidget);
        expect(await events(api), isNotEmpty);
        checks.add(
          'cold app re-open restores identity, rotated pair, grades and observations',
        );
      }
      binding.reportData = {
        'verification': {
          'passed': true,
          'platform': kIsWeb ? 'chrome' : 'android-emulator',
          'phase': wasRestored ? 'restored' : 'created',
          'ownerId': owner,
          'apiBase': auth.config.baseUrl,
          'grades': (await profile(api))['mathGrades'],
          'observationCount': (await events(api)).length,
          'checks': checks,
          'mockTransport': false,
          'externalAICalls': 0,
        },
      };
    },
    skip: !enabled,
    timeout: const Timeout(Duration(minutes: 8)),
  );
}
