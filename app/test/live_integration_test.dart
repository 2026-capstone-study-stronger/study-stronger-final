// ignore_for_file: curly_braces_in_flow_control_structures
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/study_api.dart';
import 'package:study_stronger/data/api_study_repository.dart';
import 'package:study_stronger/data/api_submission_repository.dart';
import 'package:study_stronger/features/study/study_controller.dart';
import 'package:study_stronger/features/submissions/submission_controller.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/models/study.dart';

import 'pdf_fixture.dart';

const id = '11111111-1111-4111-8111-111111111111';
const course = '22222222-2222-4222-8222-222222222222';
const unit = '33333333-3333-4333-8333-333333333333';
Map<String, dynamic> fixture(String name) =>
    jsonDecode(File('test/fixtures/$name').readAsStringSync())
        as Map<String, dynamic>;
void main() {
  test(
    'read failure preserves running state and a later result recovers',
    () async {
      var broken = true;
      final client = ApiClient(
        client: MockClient((r) async {
          if (broken) return http.Response('unavailable', 503);
          if (r.url.path.endsWith('/status'))
            return http.Response('{"status":"COMPLETED"}', 200);
          return http.Response(
            jsonEncode({
              'items': [
                {'itemIndex': 0, 'result': fixture('live_result.json')},
              ],
            }),
            200,
            headers: {'content-type': 'application/json; charset=utf-8'},
          );
        }),
      );
      final repo = ApiSubmissionRepository(StudyApi(client));
      addTearDown(() {
        repo.dispose();
        client.close();
      });
      final subject = StudySubject(id: course, name: '실제 과정', units: const []);
      repo.publish(
        StudySubmission(
          id: id,
          session: StudySession(
            id: unit,
            subject: subject,
            units: const [],
            startedAt: DateTime(2026),
            endedAt: DateTime(2026),
            studyDuration: Duration.zero,
            totalDuration: Duration.zero,
          ),
          title: '저장된 제출',
          content: '',
          type: OutputType.solution,
          attachments: const [],
          createdAt: DateTime(2026),
          status: SubmissionStatus.analyzing,
          isExample: false,
        ),
      );
      await repo.refreshEvaluation(id);
      expect(repo.get(id).status, SubmissionStatus.analyzing);
      expect(repo.errorMessage, isNotNull);
      broken = false;
      await repo.refreshEvaluation(id);
      expect(repo.get(id).status, SubmissionStatus.completed);
      expect(repo.errorMessage, isNull);
      expect(await repo.cancelUnrecognizedEvaluation(id), isFalse);
    },
  );
  test(
    'real repository drives session timer upload confirmation and item results',
    () async {
      final calls = <String>[];
      String state = 'QUEUED';
      Map<String, dynamic>? confirmed;
      final repo = ApiStudyRepository(
        StudyApi(
          ApiClient(
            client: MockClient((r) async {
              final p = r.url.path.replaceFirst('/api/v1', '');
              calls.add('${r.method} $p');
              Object body = {};
              if (p == '/connection') {
                body = {'apiVersion': '0.9.0'};
              } else if (p == '/subjects')
                body = {
                  'items': [
                    {'subjectId': id, 'code': 'MATH', 'name': '수학'},
                  ],
                };
              else if (p == '/subjects/$id/units')
                body = {
                  'items': [
                    {
                      'unitId': course,
                      'code': 'MATH-2022-CAL1',
                      'name': '미적분Ⅰ',
                      'parentUnitId': null,
                    },
                    {
                      'unitId': unit,
                      'code': 'MATH-2022-CAL1-DIFF',
                      'name': '미분',
                      'parentUnitId': course,
                    },
                  ],
                };
              else if (r.method == 'GET' &&
                  ['/sessions', '/submissions'].contains(p))
                body = {'items': []};
              else if (p == '/sessions') {
                expect(jsonDecode(r.body)['unitId'], unit);
                body = {'sessionId': id};
              } else if (p.startsWith('/sessions/'))
                body = {'sessionId': id};
              else if (p == '/files')
                body = {'fileId': id};
              else if (p == '/submissions') {
                final request = jsonDecode(r.body);
                expect(request['sessionId'], id);
                expect(request['inputMethod'], 'PDF');
                body = {
                  'submissionId': id,
                  'createdAt': '2026-10-28T00:00:00Z',
                };
              } else if (p.endsWith('/evaluate'))
                body = {'status': 'QUEUED'};
              else if (p.endsWith('/status'))
                body = {
                  'status': state,
                  'stage': state == 'WAITING_CONFIRM'
                      ? 'WAITING_CONFIRM'
                      : 'EVALUATING',
                };
              else if (p.endsWith('/transcription/confirm')) {
                confirmed = jsonDecode(r.body);
                body = {'status': 'QUEUED'};
              } else if (p.endsWith('/transcription'))
                body = fixture('live_transcription.json');
              else if (p.endsWith('/image'))
                return http.Response('', 404);
              else if (p.endsWith('/result'))
                body = {
                  'items': [
                    {
                      'itemIndex': 0,
                      'status': 'COMPLETED',
                      'result': fixture('live_result.json'),
                    },
                  ],
                };
              else
                fail('Unexpected request $p');
              return http.Response(
                jsonEncode(body),
                200,
                headers: {'content-type': 'application/json'},
              );
            }),
          ),
        ),
      );
      addTearDown(repo.dispose);
      await repo.initialize();
      expect(repo.sessions, isEmpty);
      expect(repo.submissions.records, isEmpty);
      final study = StudyController(repository: repo);
      addTearDown(study.dispose);
      study.selectSubject(repo.subjects.single);
      study.toggleUnit(repo.subjects.single.units.single);
      study.prepare();
      await study.start();
      await study.pauseOrResume();
      await study.pauseOrResume();
      await study.finish();
      expect(
        calls,
        containsAllInOrder([
          'POST /sessions',
          'POST /sessions/$id/start',
          'POST /sessions/$id/pause',
          'POST /sessions/$id/resume',
          'POST /sessions/$id/finish',
        ]),
      );
      final submit = SubmissionController(repo);
      addTearDown(submit.dispose);
      final record = (await submit.submit(
        session: study.result!,
        title: '실제 입력',
        type: OutputType.solution,
        files: [
          StudyAttachment(id: 'local', name: 'study.pdf', bytes: samplePdf()),
        ],
      ))!;
      expect(record.isExample, isFalse);
      expect(record.title, '실제 입력');
      await repo.submissions.evaluate(record.id);
      expect(repo.submissions.get(id).status, SubmissionStatus.analyzing);
      state = 'WAITING_CONFIRM';
      await repo.submissions.refreshEvaluation(id);
      expect(repo.submissions.get(id).status, SubmissionStatus.needsConfirm);
      var draft = repo.submissions.transcription(id)!;
      expect(draft.questions, isEmpty);
      expect(draft.checks.single.originalReading, contains('f(-1)'));
      draft = draft.updateReading(
        draft.checks.single.key,
        reading: '수정한 풀이',
        confirmed: true,
      );
      repo.submissions.updateTranscription(id, draft);
      await repo.submissions.confirmTranscription(id);
      expect(confirmed!['version'], 1);
      expect(confirmed!['answers'], isEmpty);
      expect((confirmed!['edits'] as List).single['content'], '수정한 풀이');
      state = 'COMPLETED';
      await repo.submissions.refreshEvaluation(id);
      final result = repo.submissions.get(id);
      expect(result.status, SubmissionStatus.completed);
      expect(result.evaluation!.questions.single.grade, 'B');
      expect(
        result.evaluation!.questions.single.feedback!.strength,
        contains('도함수'),
      );
    },
  );
  test('result adapter uses server itemIndex and never computes rewards', () {
    final p = fixture('live_result.json');
    final mapped = parseResult({
      'items': [
        {'itemIndex': 7, 'status': 'COMPLETED', 'result': p},
      ],
    });
    expect(mapped.questions.single.itemIndex, 7);
    expect(mapped.questions.single.grade, 'B');
    expect(mapped.questions.single.levels.keys, isNot(contains('최종 답')));
  });
}
