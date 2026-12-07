import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/data/api_question_repository.dart';
import 'package:study_stronger/data/service_auth_repository.dart';
import 'package:study_stronger/features/auth/b3_app.dart';
import 'package:study_stronger/features/practice/server_practice_pages.dart';
import 'package:study_stronger/features/review/server_review_panel.dart';
import 'package:study_stronger/navigation/app_shell.dart';
import 'package:study_stronger/theme/app_theme.dart';

import 'api010_fixtures.dart';

http.Response json(Object value, [int status = 200]) => http.Response(
  jsonEncode(value),
  status,
  headers: {'content-type': 'application/json; charset=utf-8'},
);
Future<void> press(WidgetTester tester, String label) async {
  final target = find.text(label).last;
  await tester.ensureVisible(target);
  await tester.tap(target);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets(
    '0.10 entry refuses a 0.9 server without offering shared-account fallback',
    (tester) async {
      final auth = ServiceAuthRepository(
        config: const ApiConfig(baseUrl: serverBase),
        client: MockClient((r) async => json({'apiVersion': '0.9.0'})),
      );
      addTearDown(auth.dispose);
      await tester.pumpWidget(
        B3App(authRepository: auth, allowLegacyConnection: false),
      );
      await tester.pumpAndSettle();
      await press(tester, '게스트로 체험하기');
      expect(find.textContaining('서버 0.10 배포 후'), findsOneWidget);
      expect(find.text('기존 개발 서버로 계속하기'), findsNothing);
      expect(find.byType(AppShell), findsNothing);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets(
    '0.10 guest enters its own repository and logout clears the app shell',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(390, 844));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final auth = ServiceAuthRepository(
        config: const ApiConfig(baseUrl: serverBase),
        client: MockClient(
          (r) async => r.url.path.endsWith('/connection')
              ? json({'apiVersion': '0.10.0'})
              : json(sessionJson(), 201),
        ),
        authenticatedClientFactory: () => MockClient((r) async {
          expect(r.headers['authorization'], 'Bearer access-one');
          final path = r.url.path;
          if (path.endsWith('/logout')) return http.Response('', 204);
          if (path.endsWith('/connection')) {
            return json({'apiVersion': '0.10.0'});
          }
          if (path.endsWith('/catalog')) return json({'courses': []});
          if (path.endsWith('/subjects')) {
            return json({
              'items': [
                {'subjectId': userId, 'code': 'MATH'},
              ],
            });
          }
          if (path.endsWith('/units')) {
            return json({
              'items': [
                {
                  'unitId': versionId,
                  'code': 'MATH-2022-CAL1',
                  'name': '미적분Ⅰ',
                  'parentUnitId': null,
                },
                {
                  'unitId': unitId,
                  'code': 'MATH-2022-CAL1-DIF',
                  'name': '미분',
                  'parentUnitId': versionId,
                },
              ],
            });
          }
          return json({'items': [], 'hasMore': false});
        }),
      );
      addTearDown(auth.dispose);
      await tester.pumpWidget(
        B3App(authRepository: auth, allowLegacyConnection: false),
      );
      await tester.pumpAndSettle();
      await press(tester, '게스트로 체험하기');
      expect(find.text('테스트 게스트 님  ›'), findsOneWidget);
      expect(
        tester.widget<AppShell>(find.byType(AppShell)).repository.isDemo,
        false,
      );
      await tester.tap(find.byKey(const Key('app-tab-problems')));
      await tester.pumpAndSettle();
      expect(find.text('선택한 조건에 제공할 문제가 없어요. 다른 난이도를 선택해보세요.'), findsOneWidget);
      await tester.tap(find.byKey(const Key('app-tab-home')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('home-account')));
      await tester.pumpAndSettle();
      expect(find.text('게스트 · 개인 서버 연결'), findsOneWidget);
      await press(tester, '로그아웃');
      await press(tester, '로그아웃');
      expect(find.byType(AppShell), findsNothing);
      expect(auth.session, isNull);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  for (final setting in [(390.0, 844.0, 1.0), (320.0, 568.0, 2.0)]) {
    testWidgets(
      'service answer/result fits ${setting.$1}px at text scale ${setting.$3}',
      (tester) async {
        await tester.binding.setSurfaceSize(Size(setting.$1, setting.$2));
        addTearDown(() => tester.binding.setSurfaceSize(null));
        var sent = 0;
        final client = ApiClient(
          config: const ApiConfig(baseUrl: serverBase),
          accessToken: () => 'test',
          client: MockClient((r) async {
            if (r.url.path.endsWith('/answers')) {
              sent++;
              expect(jsonDecode(r.body), {
                'answers': [
                  {'itemId': itemId, 'answer': 'option-five'},
                ],
              });
              return json(runJson(completed: true));
            }
            return json(runJson());
          }),
        );
        addTearDown(client.close);
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.light,
            builder: (_, child) => MediaQuery(
              data: MediaQueryData(
                size: Size(setting.$1, setting.$2),
                textScaler: TextScaler.linear(setting.$3),
              ),
              child: child!,
            ),
            home: ServerPracticePage(
              repository: ApiQuestionRepository(client),
              questionId: questionId,
            ),
          ),
        );
        await tester.pumpAndSettle();
        await press(tester, '5');
        await press(tester, '정답 확인하기');
        expect(find.text('정답이에요'), findsOneWidget);
        expect(sent, 1);
        expect(tester.takeException(), isNull);
        await tester.pumpWidget(const SizedBox.shrink());
      },
    );
  }

  testWidgets(
    'review schedule empty response does not create a completion action',
    (tester) async {
      final client = ApiClient(
        config: const ApiConfig(baseUrl: serverBase),
        client: MockClient((r) async => json({'items': [], 'hasMore': false})),
      );
      addTearDown(client.close);
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light,
          home: Scaffold(
            body: ServerReviewPanel(repository: ApiQuestionRepository(client)),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('표시할 복습 일정이 없어요.'), findsOneWidget);
      expect(find.text('복습 완료'), findsNothing);
      expect(tester.takeException(), isNull);
    },
  );
}
