import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/study_api.dart';
import 'package:study_stronger/data/api_study_repository.dart';
import 'package:study_stronger/models/study.dart';

const subjectId = '11111111-1111-4111-8111-111111111111';
const unitId = '22222222-2222-4222-8222-222222222222';
const sessionId = '33333333-3333-4333-8333-333333333333';
const submissionId = '44444444-4444-4444-8444-444444444444';

void main() {
  test('untimed session retries same request and maps submission without timer calls', () async {
    final requests = <Map<String, dynamic>>[];
    final paths = <String>[];
    final repo = ApiStudyRepository(
      StudyApi(
        ApiClient(
          client: MockClient((r) async {
            paths.add(r.url.path);
            requests.add(jsonDecode(r.body) as Map<String, dynamic>);
            return http.Response(
              jsonEncode(
                requests.length == 1
                    ? {'message': 'retry'}
                    : {'sessionId': sessionId},
              ),
              requests.length == 1 ? 503 : 200,
            );
          }),
        ),
      ),
    );
    addTearDown(repo.dispose);
    const unit = StudyUnit(id: unitId, name: '단원', serverId: unitId);
    final session = StudySession(
      id: 'local-untimed',
      subject: StudySubject(
        id: subjectId,
        serverSubjectId: subjectId,
        name: '수학',
        units: const [unit],
      ),
      units: const [unit],
      startedAt: DateTime(2026),
      endedAt: DateTime(2026),
      studyDuration: Duration.zero,
      totalDuration: Duration.zero,
      timeMeasured: false,
    );
    await expectLater(
      repo.saveUntimedSession(session),
      throwsA(isA<Exception>()),
    );
    await repo.saveUntimedSession(session);
    await repo.saveUntimedSession(session);
    expect(requests.length, 2);
    expect(requests[0]['clientRequestId'], requests[1]['clientRequestId']);
    expect(requests[1]['unitId'], unitId);
    expect(paths.every((p) => p.endsWith('/sessions')), isTrue);
    expect(repo.sessions.single, same(session));
  });

  test('reload restores submitted CREATED sessions without counting a running timer', () async {
    final repo = ApiStudyRepository(
      StudyApi(
        ApiClient(
          client: MockClient((r) async {
            final path = r.url.path.replaceFirst('/api/v1', '');
            final Object response = switch (path) {
              '/connection' => {'apiVersion': '0.9.0'},
              '/subjects' => {
                'items': [
                  {'subjectId': subjectId, 'code': 'MATH'},
                ],
              },
              '/subjects/$subjectId/units' => {
                'items': [
                  {
                    'unitId': unitId,
                    'code': 'TEST',
                    'name': '단원',
                    'parentUnitId': null,
                  },
                ],
              },
              '/sessions' => {
                'items': [
                  {
                    'sessionId': sessionId,
                    'unitId': unitId,
                    'timerStatus': 'CREATED',
                    'startedAt': null,
                    'endedAt': null,
                    'activeSeconds': 0,
                  },
                  {
                    'sessionId': 'unused',
                    'unitId': unitId,
                    'timerStatus': 'CREATED',
                  },
                  {
                    'sessionId': 'timed',
                    'unitId': unitId,
                    'timerStatus': 'FINISHED',
                    'startedAt': '2026-11-12T09:00:00Z',
                    'endedAt': '2026-11-12T09:10:00Z',
                    'activeSeconds': 600,
                  },
                ],
              },
              '/submissions' => {
                'items': [
                  {
                    'submissionId': submissionId,
                    'sessionId': sessionId,
                    'createdAt': '2026-11-12T10:00:00Z',
                    'fileIds': [],
                    'type': 'SOLUTION',
                  },
                ],
              },
              _ => {'status': 'NOT_REQUESTED'},
            };
            return http.Response(
              jsonEncode(response),
              200,
              headers: {'content-type': 'application/json; charset=utf-8'},
            );
          }),
        ),
      ),
    );
    addTearDown(repo.dispose);
    await repo.initialize();
    expect(repo.sessions.length, 2);
    final restored = repo.sessions.firstWhere((s) => s.id == sessionId);
    expect(restored.timeMeasured, isFalse);
    expect(restored.studyDuration, Duration.zero);
    expect(repo.submissions.records.single.session, same(restored));
    expect(repo.sessions.last.timeMeasured, isTrue);
  });
}
