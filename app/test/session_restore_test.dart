import 'dart:convert';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/data/service_auth_repository.dart';
import 'package:study_stronger/data/session_store.dart';
import 'package:study_stronger/models/math_grades.dart';
import 'api010_fixtures.dart';

http.Response response(Object data, [int status = 200]) => http.Response(
  jsonEncode(data), status,
  headers: {'content-type': 'application/json'},
);

ServiceAuthRepository repository(MemorySessionStore store, {
  Future<http.Response> Function(http.Request)? public,
  Future<http.Response> Function(http.Request)? private,
}) => ServiceAuthRepository(
  config: const ApiConfig(baseUrl: serverBase),
  store: store,
  client: MockClient(public ?? (r) async => r.url.path.endsWith('/connection')
      ? response({'apiVersion': '0.10.0'}) : response(sessionJson(), 201)),
  authenticatedClientFactory: () => MockClient(private ?? (r) async => response(userJson())),
);

void main() {
  test('reopening reloads independent grades and preserves CSAT after edits', () async {
    final store = MemorySessionStore();
    var profile = <String, dynamic>{
      ...userJson(),
      'mathGrades': {
        'SCHOOL': null,
        'MOCK': null,
        'CSAT': {'grade': 2, 'gradeScale': 9, 'examDate': null},
      },
    };
    Future<http.Response> private(http.Request request) async {
      if (request.method == 'PATCH') {
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        final changes = body['mathGrades'] as Map<String, dynamic>;
        expect(changes.containsKey('CSAT'), isFalse);
        profile = {
          ...profile,
          'mathGrades': {
            ...profile['mathGrades'] as Map<String, dynamic>,
            ...changes,
          },
        };
      }
      return response(profile);
    }
    final first = repository(store,
      public: (request) async {
        if (request.url.path.endsWith('/connection')) {
          return response({'apiVersion': '0.10.0'});
        }
        expect(request.url.path, endsWith('/auth/guest'));
        return response({...sessionJson(), 'user': profile}, 201);
      },
      private: private,
    );
    await first.guestLogin();
    await first.updateMathGrades(MathGradesPatch({
      MathExamType.school: MathGrade(grade: 3, scale: 5),
      MathExamType.mock: MathGrade(grade: 6, scale: 9),
    }));
    first.dispose();
    final reopened = repository(store,
      public: (_) async => throw StateError('Do not create another guest'),
      private: private,
    );
    addTearDown(reopened.dispose);
    final restored = (await reopened.restore())!;
    expect(restored.user.id, userId);
    expect(restored.user.mathGrades!.school, MathGrade(grade: 3, scale: 5));
    expect(restored.user.mathGrades!.mock, MathGrade(grade: 6, scale: 9));
    expect(restored.user.mathGrades!.csat, MathGrade(grade: 2, scale: 9));
    final updated = await reopened.updateMathGrades(
      MathGradesPatch({MathExamType.mock: null}),
    );
    expect(updated.mathGrades!.school, MathGrade(grade: 3, scale: 5));
    expect(updated.mathGrades!.mock, isNull);
    expect(updated.mathGrades!.csat, MathGrade(grade: 2, scale: 9));
    final serialized = reopened.session!.toJson()['user'] as Map<String, dynamic>;
    expect((serialized['mathGrades'] as Map)['CSAT'],
      {'grade': 2, 'gradeScale': 9, 'examDate': null});
    expect(jsonDecode(store.value!)['refreshToken'], 'refresh-one');
  });

  test('reopening restores the same guest without issuing another identity', () async {
    final store = MemorySessionStore();
    final first = repository(store);
    await first.guestLogin();
    first.dispose();
    var publicRequests = 0;
    final reopened = repository(store, public: (r) async {
      publicRequests++;
      throw StateError('No new login expected');
    });
    addTearDown(reopened.dispose);
    final restored = await reopened.restore();
    expect(restored!.user.id, userId);
    expect(restored.refreshToken, 'refresh-one');
    expect(publicRequests, 0);
  });

  test('expired access rotates and persists a complete new pair before use', () async {
    final old = sessionJson()..['accessExpiresAt'] = '2020-01-01T00:00:00Z';
    final store = MemorySessionStore()..value = jsonEncode(old);
    var refreshes = 0;
    final auth = repository(store, public: (r) async {
      expect(r.url.path, endsWith('/auth/refresh'));
      expect(store.value, isNull);
      expect(jsonDecode(r.body), {'refreshToken': 'refresh-one'});
      refreshes++;
      return response(sessionJson('two'));
    }, private: (r) async {
      expect(r.headers['authorization'], 'Bearer access-two');
      expect(jsonDecode(store.value!)['refreshToken'], 'refresh-two');
      return response(userJson());
    });
    addTearDown(auth.dispose);
    expect((await auth.restore())!.accessToken, 'access-two');
    expect(refreshes, 1);
  });

  test('uncertain refresh is removed from disk and never reused after restart', () async {
    final old = sessionJson()..['accessExpiresAt'] = '2020-01-01T00:00:00Z';
    final store = MemorySessionStore()..value = jsonEncode(old);
    final auth = repository(store, public: (r) async => throw http.ClientException('offline'));
    addTearDown(auth.dispose);
    await expectLater(auth.restore(), throwsA(isA<ApiFailure>()));
    expect(store.value, isNull);
    final reopened = repository(store, public: (r) async => throw StateError('No request expected'));
    addTearDown(reopened.dispose);
    expect(await reopened.restore(), isNull);
  });

  test('offline identity check retains the saved pair and creates no new guest', () async {
    final store = MemorySessionStore()..value = jsonEncode(sessionJson());
    final auth = repository(store, public: (r) async => throw StateError('No guest expected'),
      private: (r) async => throw http.ClientException('offline'));
    addTearDown(auth.dispose);
    await expectLater(auth.restore(), throwsA(isA<ApiFailure>()));
    expect(jsonDecode(store.value!)['refreshToken'], 'refresh-one');
    expect(auth.session, isNull);
  });

  test('corrupted and expired saved sessions clear without creating guests', () async {
    for (final raw in ['broken json', jsonEncode(sessionJson()..['refreshExpiresAt'] = '2020-01-01T00:00:00Z')]) {
      final store = MemorySessionStore()..value = raw;
      final auth = repository(store, public: (r) async => throw StateError('No request expected'));
      addTearDown(auth.dispose);
      expect(await auth.restore(), isNull);
      expect(store.value, isNull);
    }
  });

  test('logout removes the saved session even when remote logout fails', () async {
    final store = MemorySessionStore();
    final auth = repository(store, private: (r) async {
      expect(store.value, isNull);
      throw http.ClientException('offline');
    });
    addTearDown(auth.dispose);
    await auth.guestLogin();
    await expectLater(auth.logout(), throwsA(isA<ApiFailure>()));
    expect(auth.session, isNull);
    expect(store.value, isNull);
  });
}
