import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/api/study_api.dart';
import 'package:study_stronger/data/api_study_repository.dart';

void main() {
  test(
    'runtime Bearer follows token changes on JSON, multipart and image reads',
    () async {
      String? token = 'session-one';
      final requests = <http.Request>[];
      final client = ApiClient(
        config: const ApiConfig(
          baseUrl: 'https://example.test/api/v1',
          developmentToken: 'legacy-not-for-service',
        ),
        accessToken: () => token,
        client: MockClient((r) async {
          requests.add(r);
          return r.url.path.endsWith('/content')
              ? http.Response.bytes([1, 2, 3], 200)
              : http.Response('{}', 200);
        }),
      );
      addTearDown(client.close);
      await client.request('GET', '/me');
      token = 'session-two';
      await client.uploadFile(
        filename: 'test.png',
        bytes: [1, 2, 3],
        clientUploadId: newRequestId(),
      );
      await client.download('/files/test/content');
      token = null;
      await client.request('GET', '/connection');
      expect(requests.map((r) => r.headers['authorization']), [
        'Bearer session-one',
        'Bearer session-two',
        'Bearer session-two',
        null,
      ]);
      expect(
        requests.every(
          (r) =>
              !r.headers.containsKey('x-study-token') &&
              !r.headers.containsKey('x-study-local'),
        ),
        isTrue,
      );
      expect(
        requests[1].headers['content-type'],
        startsWith('multipart/form-data'),
      );
    },
  );

  test('logout 204 is a successful empty response', () async {
    final client = ApiClient(
      client: MockClient((_) async => http.Response('', 204)),
    );
    addTearDown(client.close);
    expect(await client.request('POST', '/auth/logout'), isEmpty);
  });

  test(
    'a service 401 is not retried or silently converted to development access',
    () async {
      var count = 0;
      final client = ApiClient(
        accessToken: () => null,
        client: MockClient((r) async {
          count++;
          expect(r.headers['x-study-token'], isNull);
          return http.Response('{"errorCode":"LOGIN_REQUIRED"}', 401);
        }),
      );
      addTearDown(client.close);
      await expectLater(
        client.request('POST', '/sessions', body: {}),
        throwsA(
          isA<ApiFailure>().having((e) => e.code, 'code', 'LOGIN_REQUIRED'),
        ),
      );
      expect(count, 1);
    },
  );

  for (final version in ['0.10.0', '0.90.0']) {
    test(
      '$version without a supported service login fails before private reads',
      () async {
        var count = 0;
        final repo = ApiStudyRepository(
          StudyApi(
            ApiClient(
              client: MockClient((r) async {
                count++;
                expect(r.url.path, endsWith('/connection'));
                return http.Response(jsonEncode({'apiVersion': version}), 200);
              }),
            ),
          ),
        );
        addTearDown(repo.dispose);
        await expectLater(repo.initialize(), throwsA(isA<ApiFailure>()));
        expect(count, 1);
      },
    );
  }

  test(
    '0.10 curriculum and study repository accept an injected service token',
    () async {
      const subject = '11111111-1111-4111-8111-111111111111';
      const unit = '22222222-2222-4222-8222-222222222222';
      final repo = ApiStudyRepository(
        StudyApi(
          ApiClient(
            accessToken: () => 'runtime-only',
            client: MockClient((r) async {
              expect(r.headers['authorization'], 'Bearer runtime-only');
              final path = r.url.path;
              final Object data = path.endsWith('/connection')
                  ? {'apiVersion': '0.10.0'}
                  : path.endsWith('/subjects')
                  ? {
                      'items': [
                        {'subjectId': subject, 'code': 'MATH'},
                      ],
                    }
                  : path.endsWith('/units')
                  ? {
                      'items': [
                        {
                          'unitId': unit,
                          'name': '공통수학1',
                          'code': 'MATH-2022-CM1',
                          'parentUnitId': null,
                        },
                      ],
                    }
                  : {'items': []};
              return http.Response(
                jsonEncode(data),
                200,
                headers: {'content-type': 'application/json; charset=utf-8'},
              );
            }),
          ),
        ),
      );
      addTearDown(repo.dispose);
      await repo.initialize();
      expect(repo.subjects.single.name, '공통수학1');
      expect(repo.sessions, isEmpty);
    },
  );
}
