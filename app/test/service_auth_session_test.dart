import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/data/service_auth_repository.dart';
import 'package:study_stronger/models/service_auth.dart';

import 'api010_fixtures.dart';

http.Response json(Object value, [int status = 200]) => http.Response(
  jsonEncode(value),
  status,
  headers: {'content-type': 'application/json; charset=utf-8'},
);

ServiceAuthRepository makeAuth({
  Future<http.Response> Function(http.Request)? public,
  Future<http.Response> Function(http.Request)? private,
}) => ServiceAuthRepository(
  config: const ApiConfig(
    baseUrl: serverBase,
    developmentToken: 'must-not-send',
  ),
  client: MockClient(
    public ??
        (r) async => r.url.path.endsWith('/connection')
            ? json({'apiVersion': '0.10.0'})
            : json(sessionJson(), 201),
  ),
  authenticatedClientFactory: () =>
      MockClient(private ?? (r) async => json(userJson())),
);

Matcher apiCode(String code) =>
    isA<ApiFailure>().having((e) => e.code, 'errorCode', code);

void main() {
  test('public guest flow sends neither legacy nor Bearer; duplicate taps issue once', () async {
    var issued = 0;
    final auth = makeAuth(
      public: (r) async {
        expect(r.headers['authorization'], isNull);
        expect(r.headers['x-study-token'], isNull);
        expect(r.headers['x-study-local'], isNull);
        if (r.url.path.endsWith('/connection')) {
          return json({'apiVersion': '0.10.0'});
        }
        issued++;
        expect(jsonDecode(r.body), {'timezone': 'Asia/Seoul'});
        return json(sessionJson(), 201);
      },
    );
    addTearDown(auth.dispose);
    await Future.wait([auth.guestLogin(), auth.guestLogin()]);
    expect(issued, 1);
    expect(auth.session!.user.id, userId);
    expect(auth.session.toString(), isNot(contains('access-one')));
  });

  for (final version in ['0.9.0', '0.90.0']) {
    test('$version refuses new login before issuing a guest', () async {
      var count = 0;
      final auth = makeAuth(
        public: (r) async {
          count++;
          expect(r.url.path, endsWith('/connection'));
          return json({'apiVersion': version});
        },
      );
      addTearDown(auth.dispose);
      await expectLater(
        auth.guestLogin(),
        throwsA(apiCode('AUTH_DEPLOYMENT_REQUIRED')),
      );
      expect(count, 1);
      expect(auth.session, isNull);
    });
  }

  test('two concurrent 401s share exactly one refresh and preserve write UUID/body', () async {
    var refreshes = 0;
    final gate = Completer<void>();
    final sent = <http.Request>[];
    final auth = makeAuth(
      public: (r) async {
        expect(r.headers['authorization'], isNull);
        if (r.url.path.endsWith('/connection')) {
          return json({'apiVersion': '0.10.0'});
        }
        if (r.url.path.endsWith('/refresh')) {
          refreshes++;
          expect(jsonDecode(r.body), {'refreshToken': 'refresh-one'});
          await gate.future;
          return json(sessionJson('two'));
        }
        return json(sessionJson(), 201);
      },
    );
    addTearDown(auth.dispose);
    await auth.guestLogin();
    final client = auth.createClient(
      client: MockClient((r) async {
        sent.add(r);
        return r.headers['authorization'] == 'Bearer access-one'
            ? json({'errorCode': 'ACCESS_EXPIRED'}, 401)
            : json({'ok': true});
      }),
    );
    addTearDown(client.close);
    final work = Future.wait([
      client.request('POST', '/sessions', body: {'clientRequestId': runId}),
      client.request('GET', '/me'),
    ]);
    await Future<void>.delayed(Duration.zero);
    expect(refreshes, 1);
    gate.complete();
    await work;
    expect(sent.length, 4);
    expect(
      sent.where((r) => r.method == 'POST').map((r) => r.body).toSet().length,
      1,
    );
    expect(
      sent
          .where((r) => r.headers['authorization'] == 'Bearer access-two')
          .length,
      2,
    );
    expect(sent.every((r) => !r.headers.containsKey('x-study-token')), isTrue);
    expect(auth.session!.refreshToken, 'refresh-two');
  });

  test(
    'multipart 401 rebuilds exact bytes, boundary and upload UUID',
    () async {
      final sent = <http.Request>[];
      final auth = makeAuth(
        public: (r) async => r.url.path.endsWith('/connection')
            ? json({'apiVersion': '0.10.0'})
            : json(
                sessionJson(r.url.path.endsWith('/refresh') ? 'two' : 'one'),
              ),
      );
      addTearDown(auth.dispose);
      await auth.guestLogin();
      final client = auth.createClient(
        client: MockClient((r) async {
          sent.add(r);
          return sent.length == 1 ? json({}, 401) : json({'fileId': itemId});
        }),
      );
      addTearDown(client.close);
      await client.uploadFile(
        filename: '풀이.png',
        bytes: [137, 80, 78, 71],
        clientUploadId: runId,
      );
      expect(sent.length, 2);
      expect(sent[0].bodyBytes, sent[1].bodyBytes);
      expect(sent[0].headers['content-type'], sent[1].headers['content-type']);
      expect(
        utf8.decode(sent.last.bodyBytes, allowMalformed: true),
        contains(runId),
      );
    },
  );

  test(
    'protected image bytes also refresh using Bearer without URL tokens',
    () async {
      final auth = makeAuth(
        public: (r) async => r.url.path.endsWith('/connection')
            ? json({'apiVersion': '0.10.0'})
            : json(
                sessionJson(r.url.path.endsWith('/refresh') ? 'two' : 'one'),
              ),
      );
      addTearDown(auth.dispose);
      await auth.guestLogin();
      final client = auth.createClient(
        client: MockClient((r) async {
          expect(r.url.query, isEmpty);
          return r.headers['authorization'] == 'Bearer access-one'
              ? json({}, 401)
              : http.Response.bytes([137, 80, 78, 71], 200);
        }),
      );
      addTearDown(client.close);
      expect(await client.download('/files/$itemId/content'), [
        137,
        80,
        78,
        71,
      ]);
    },
  );

  test('refresh 401 clears session without fallback, guest issuance or another retry', () async {
    var issued = 0, reads = 0;
    final auth = makeAuth(
      public: (r) async {
        if (r.url.path.endsWith('/connection')) {
          return json({'apiVersion': '0.10.0'});
        }
        if (r.url.path.endsWith('/refresh')) {
          return json({'errorCode': 'SESSION_EXPIRED'}, 401);
        }
        issued++;
        return json(sessionJson());
      },
    );
    addTearDown(auth.dispose);
    await auth.guestLogin();
    final client = auth.createClient(
      client: MockClient((r) async {
        reads++;
        return json({}, 401);
      }),
    );
    addTearDown(client.close);
    await expectLater(
      client.request('GET', '/me'),
      throwsA(apiCode('SESSION_EXPIRED')),
    );
    expect(auth.session, isNull);
    expect(issued, 1);
    expect(reads, 1);
  });

  test(
    'uncertain refresh retains tokens and cannot reuse rotated refresh blindly',
    () async {
      var refreshes = 0;
      final auth = makeAuth(
        public: (r) async {
          if (r.url.path.endsWith('/connection')) {
            return json({'apiVersion': '0.10.0'});
          }
          if (r.url.path.endsWith('/refresh')) {
            refreshes++;
            throw http.ClientException('offline');
          }
          return json(sessionJson());
        },
      );
      addTearDown(auth.dispose);
      await auth.guestLogin();
      await expectLater(auth.refresh(), throwsA(isA<ApiFailure>()));
      expect(auth.session, isNotNull);
      await expectLater(
        auth.refresh(),
        throwsA(apiCode('REFRESH_OUTCOME_UNKNOWN')),
      );
      expect(refreshes, 1);
    },
  );

  for (final status in [401, 403]) {
    test(
      '$status does not cause repeated refresh or shared-account fallback',
      () async {
        var refreshes = 0, privateCalls = 0;
        final auth = makeAuth(
          public: (r) async {
            if (r.url.path.endsWith('/connection')) {
              return json({'apiVersion': '0.10.0'});
            }
            if (r.url.path.endsWith('/refresh')) refreshes++;
            return json(sessionJson(refreshes > 0 ? 'two' : 'one'));
          },
        );
        addTearDown(auth.dispose);
        await auth.guestLogin();
        final client = auth.createClient(
          client: MockClient((r) async {
            privateCalls++;
            expect(r.headers['x-study-token'], isNull);
            return json({}, status);
          }),
        );
        addTearDown(client.close);
        await expectLater(
          client.request('GET', '/me'),
          throwsA(isA<ApiFailure>()),
        );
        expect(refreshes, status == 401 ? 1 : 0);
        expect(privateCalls, status == 401 ? 2 : 1);
      },
    );
  }

  test('network write failures are not retried', () async {
    var calls = 0;
    final auth = makeAuth();
    addTearDown(auth.dispose);
    await auth.guestLogin();
    final client = auth.createClient(
      client: MockClient((r) async {
        calls++;
        throw http.ClientException('offline');
      }),
    );
    addTearDown(client.close);
    await expectLater(
      client.request('POST', '/sessions', body: {}),
      throwsA(
        isA<ApiFailure>().having(
          (e) => e.kind,
          'kind',
          ApiFailureKind.outcomeUnknown,
        ),
      ),
    );
    expect(calls, 1);
  });

  test('logout invalidates old account responses and accepts 204', () async {
    final lateResponse = Completer<http.Response>();
    final auth = makeAuth(private: (r) async => http.Response('', 204));
    addTearDown(auth.dispose);
    await auth.guestLogin();
    final client = auth.createClient(
      client: MockClient((r) => lateResponse.future),
    );
    addTearDown(client.close);
    final pending = expectLater(
      client.request('GET', '/sessions'),
      throwsA(apiCode('SESSION_CHANGED')),
    );
    await Future<void>.delayed(Duration.zero);
    await auth.logout();
    lateResponse.complete(json({'items': []}));
    await pending;
    expect(auth.session, isNull);
  });

  test(
    'nonce/social/signup contract retains guest identity and explicit consent',
    () async {
      final privateRequests = <http.Request>[];
      final auth = makeAuth(
        public: (r) async {
          if (r.url.path.endsWith('/connection')) {
            return json({'apiVersion': '0.10.0'});
          }
          if (r.url.path.endsWith('/policy')) {
            return json({
              'consents': [
                {
                  'purposeCode': 'LEARNING',
                  'noticeVersion': 'v1',
                  'required': true,
                  'noticeUrl': 'https://example.test/privacy',
                },
              ],
            });
          }
          return json(sessionJson());
        },
        private: (r) async {
          privateRequests.add(r);
          expect(r.headers['authorization'], 'Bearer access-one');
          if (r.url.path.endsWith('/attempts')) {
            return json({
              'loginAttemptToken': 'attempt-test',
              'nonce': 'nonce-test',
              'expiresIn': 300,
              'expiresAt': '2035-01-01T00:05:00Z',
            });
          }
          if (r.url.path.endsWith('/social')) {
            return json({
              'needsSignup': true,
              'registrationToken': 'registration-test',
              'registrationExpiresIn': 600,
              'registrationExpiresAt': '2035-01-01T00:10:00Z',
            });
          }
          return json(sessionJson('member'));
        },
      );
      addTearDown(auth.dispose);
      await auth.guestLogin();
      final attempt = await auth.beginSocial(SocialProvider.google);
      expect(attempt.nonce, 'nonce-test');
      final ticket = (await auth.finishSocial(attempt, 'fresh-oidc-id-token'))!;
      final policy = await auth.policy();
      await expectLater(
        auth.signup(
          ticket: ticket,
          nickname: '학생',
          policies: policy,
          accepted: {},
        ),
        throwsA(isA<ApiFailure>()),
      );
      expect(privateRequests.length, 2);
      await auth.signup(
        ticket: ticket,
        nickname: ' 학생 ',
        policies: policy,
        accepted: {'LEARNING': true},
      );
      expect(jsonDecode(privateRequests[1].body), {
        'provider': 'GOOGLE',
        'idToken': 'fresh-oidc-id-token',
        'loginAttemptToken': 'attempt-test',
      });
      expect(jsonDecode(privateRequests.last.body), {
        'registrationToken': 'registration-test',
        'nickname': '학생',
        'timezone': 'Asia/Seoul',
        'consents': [
          {'purposeCode': 'LEARNING', 'noticeVersion': 'v1', 'accepted': true},
        ],
      });
      expect(auth.accessToken, 'access-member');
    },
  );

  test(
    'logout network error clears local identity but reports failure',
    () async {
      final auth = makeAuth(
        private: (r) async => throw http.ClientException('offline'),
      );
      addTearDown(auth.dispose);
      await auth.guestLogin();
      await expectLater(auth.logout(), throwsA(isA<ApiFailure>()));
      expect(auth.session, isNull);
    },
  );
}
