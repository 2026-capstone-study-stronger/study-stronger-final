import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/study_api.dart';
import 'package:study_stronger/models/transcription.dart';

void main() {
  test('confirmation API sends fetched version and itemIndex answers without answer keys', () async {
    const id = '11111111-1111-4111-8111-111111111111';
    final calls = <http.Request>[];
    final client = ApiClient(
      client: MockClient((r) async {
        calls.add(r);
        return http.Response('{}', r.method == 'GET' ? 200 : 202);
      }),
    );
    addTearDown(client.close);
    final api = StudyApi(client);
    await api.transcription(id);
    final draft = TranscriptionDraft(
      checks: [],
      questions: [
        FinalAnswerCheck(
          itemIndex: 4,
          question: '풀이 확인',
          choices: [],
          answer: 'x=3',
        ),
      ],
      version: 7,
    );
    await api.confirmTranscription(id, draft);
    expect(calls.first.url.path, '/api/v1/submissions/$id/transcription');
    expect(
      calls.last.url.path,
      '/api/v1/submissions/$id/transcription/confirm',
    );
    expect(jsonDecode(calls.last.body), {
      'version': 7,
      'edits': [],
      'answers': [
        {'itemIndex': 4, 'finalAnswer': 'x=3'},
      ],
    });
    expect(calls.length, 2);
    expect(draft.version, 7);
  });
}
