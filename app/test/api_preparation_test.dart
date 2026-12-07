import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/api/study_api.dart';

const id = '11111111-1111-4111-8111-111111111111';
Matcher kind(ApiFailureKind value) =>
    isA<ApiFailure>().having((e) => e.kind, 'kind', value);

void main() {
  test('server 0.8.1 connection, development header, status and multipart boundary', () async {
    var calls = 0;
    final client = ApiClient(
      config: const ApiConfig(developmentToken: 'test-development-key'),
      client: MockClient((request) async {
        calls++;
        expect(request.headers['X-Study-Token'], 'test-development-key');
        if (request.url.path.endsWith('/connection')) {
          return http.Response('{"status":"ok","apiVersion":"0.8.1"}', 200);
        }
        expect(request.url.path, '/api/v1/files');
        expect(
          request.headers['content-type'],
          startsWith('multipart/form-data; boundary='),
        );
        expect(request.body, contains('clientUploadId'));
        expect(request.body, contains(id));
        return http.Response('{"fileId":"$id"}', 201);
      }),
    );
    addTearDown(client.close);
    final api = StudyApi(client);
    expect((await api.checkConnection())['status'], 'ok');
    await api.upload(
      filename: 'study.pdf',
      bytes: [37, 80, 68, 70],
      clientUploadId: id,
    );
    expect(calls, 2);
    expect(
      ProcessingSnapshot.fromJson({'status': 'PROCESSING'}).jobState,
      RemoteJobState.running,
    );
    expect(
      ProcessingSnapshot.fromJson({'status': 'COMPLETED'}).jobState,
      RemoteJobState.completed,
    );
    expect(
      () => ProcessingSnapshot.fromJson({'status': 123}),
      throwsA(kind(ApiFailureKind.invalidResponse)),
    );
  });

  test('prepared requests match required/allowed fields in team OpenAPI', () {
    final spec = jsonDecode(
      File('docs/contracts/API_008_openapi.json').readAsStringSync(),
    ) as Map;
    final schemas = spec['components']['schemas'] as Map;
    final requests = {
      'SessionCreate': SessionCreateRequest(
        clientRequestId: id,
        subjectId: id,
        unitIds: [id],
      ).toJson(),
      'SubmissionCreateV1': SubmissionCreateRequest(
        clientRequestId: id,
        sessionId: id,
        type: 'CONCEPT_NOTE',
        inputMethod: 'PDF',
        fileIds: [id],
      ).toJson(),
    };
    for (final entry in requests.entries) {
      final schema = schemas[entry.key] as Map;
      final allowed = (schema['properties'] as Map).keys;
      expect(entry.value.keys.every(allowed.contains), isTrue);
      expect(
        (schema['required'] as List).every(entry.value.containsKey),
        isTrue,
      );
    }
    expect(
      () => SessionCreateRequest(
        clientRequestId: id,
        subjectId: id,
        unitIds: [id, id],
      ).toJson(),
      throwsA(kind(ApiFailureKind.rejected)),
    );
    expect(
      () => SessionCreateRequest(
        clientRequestId: id,
        subjectId: 'common1',
        unitIds: [],
      ).toJson(),
      throwsA(kind(ApiFailureKind.rejected)),
    );
    expect(requests['SubmissionCreateV1']!.containsKey('title'), isFalse);
  });
  test('GET uses v1 address, local header and decodes Korean JSON', () async {
    final api = ApiClient(
      client: MockClient((r) async {
        expect(r.url.toString(), 'http://127.0.0.1:8000/api/v1/subjects');
        expect(r.headers['X-Study-Local'], '1');
        return http.Response.bytes(
          utf8.encode('{"items":[{"name":"수학"}]}'),
          200,
        );
      }),
    );
    addTearDown(api.close);
    expect((await StudyApi(api).subjects()).items.single['name'], '수학');
  });
  test(
    'AI_NOT_CONFIGURED is waiting, not failed; no automatic retry',
    () async {
      var calls = 0;
      final api = ApiClient(
        client: MockClient((r) async {
          calls++;
          return http.Response('{"errorCode":"AI_NOT_CONFIGURED"}', 503);
        }),
      );
      addTearDown(api.close);
      await expectLater(
        StudyApi(api).evaluate(id),
        throwsA(kind(ApiFailureKind.integrationWaiting)),
      );
      expect(calls, 1);
    },
  );
  test('read timeout and write uncertainty are different', () async {
    for (final method in ['GET', 'POST']) {
      final api = ApiClient(
        config: const ApiConfig(timeout: Duration(milliseconds: 2)),
        client: MockClient((r) => Completer<http.Response>().future),
      );
      addTearDown(api.close);
      await expectLater(
        api.request(method, '/sessions'),
        throwsA(
          kind(
            method == 'GET'
                ? ApiFailureKind.timeout
                : ApiFailureKind.outcomeUnknown,
          ),
        ),
      );
    }
  });
  test('invalid JSON cannot turn into successful empty data', () async {
    final api = ApiClient(
      client: MockClient((r) async => http.Response('<html>Error</html>', 200)),
    );
    addTearDown(api.close);
    await expectLater(
      api.request('GET', '/subjects'),
      throwsA(kind(ApiFailureKind.invalidResponse)),
    );
    await expectLater(
      api.request('POST', '/submissions'),
      throwsA(kind(ApiFailureKind.outcomeUnknown)),
    );
    expect(
      () => ApiPage.fromJson({'items': 'bad'}),
      throwsA(kind(ApiFailureKind.invalidResponse)),
    );
  });
  test(
    'missing counts and scores remain null; unknown status is preserved',
    () {
      final page = ApiPage.fromJson({'items': [], 'hasMore': false});
      expect(page.total, isNull);
      final state = ProcessingSnapshot.fromJson({
        'processingStatus': 'SUCCEEDED',
        'gradingStatus': 'NOT_CONFIGURED',
      });
      expect(state.jobState, RemoteJobState.succeeded);
      expect(state.evaluationStatus, 'NOT_CONFIGURED');
      expect(state.score, isNull);
      expect(state.exp, isNull);
      expect(
        ProcessingSnapshot.fromJson({'processingStatus': 'NEW_STATE'}).jobState,
        RemoteJobState.unknown,
      );
      expect(
        ProcessingSnapshot.fromJson({'processingStatus': 'NEW_STATE'})
            .rawStatus,
        'NEW_STATE',
      );
    },
  );
  test('request ids are unique UUID v4', () {
    final ids = List.generate(100, (_) => newRequestId());
    expect(ids.toSet().length, 100);
    expect(ids.every(isServerId), isTrue);
    expect(ids.every((s) => s[14] == '4'), isTrue);
  });
}
