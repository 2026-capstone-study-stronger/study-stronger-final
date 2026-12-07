import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/study_api.dart';
import 'package:study_stronger/data/api_study_repository.dart';
import 'package:study_stronger/features/submissions/submission_form.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/theme/b3_components.dart';

import 'api010_fixtures.dart';
import 'pdf_fixture.dart';

class _PdfStudy extends ApiStudyRepository {
  _PdfStudy(super.api);

  @override
  bool get supportsPdfRange => true;
  @override
  bool get supportsPdfPageSelection => true;
}

Future<void> _press(WidgetTester tester, String label) async {
  await tester.pump();
  final target = find.text(label);
  await tester.ensureVisible(target);
  await tester.tap(target);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets(
    'shared PDF survives cancel and failed crop, then uploads only the selected pages',
    (tester) async {
      var crops = 0;
      final cropped = samplePdf(pages: 2);
      final original = samplePdf(pages: 400);
      final calls = <String>[];
      http.Response jsonResponse(Object value, [int status = 200]) =>
          http.Response(
            jsonEncode(value),
            status,
            headers: {'content-type': 'application/json; charset=utf-8'},
          );
      final repo = _PdfStudy(
        StudyApi(
          ApiClient(
            config: const ApiConfig(baseUrl: serverBase),
            accessToken: () => 'synthetic-token',
            client: MockClient((request) async {
              final endpoint = request.url.path;
              if (endpoint.endsWith('/connection')) {
                return jsonResponse({
                  'pdfRangeAvailable': true,
                  'pdfPageSelectionAvailable': true,
                  'pdfRangeLimits': {
                    'maxSourcePages': 400,
                    'maxSourceBytes': 10 * 1024 * 1024,
                    'maxRangePages': 20,
                    'maxSubmissionPages': 20,
                  },
                });
              }
              calls.add(endpoint);
              if (endpoint.endsWith('/pdf-range')) {
                expect(request.headers['accept'], 'application/pdf');
                expect(request.bodyBytes.length, greaterThan(original.length));
                if (++crops == 1) {
                  expect(
                    request.body,
                    contains('name="firstPage"\r\n\r\n399\r\n'),
                  );
                  expect(
                    request.body,
                    contains('name="lastPage"\r\n\r\n400\r\n'),
                  );
                  return jsonResponse({'errorCode': 'TEST'}, 503);
                }
                expect(
                  RegExp('name="pages"[^\r\n]*(?:\r\n[^\r\n]+)*\r\n\r\n(\\d+)')
                      .allMatches(request.body)
                      .map((entry) => entry.group(1)),
                  ['398', '400'],
                );
                return http.Response.bytes(
                  cropped,
                  200,
                  headers: {'content-type': 'application/pdf'},
                );
              }
              if (endpoint.endsWith('/files')) {
                expect(request.body, contains('filename='));
                expect(request.body, contains(utf8.decode(cropped)));
                expect(request.bodyBytes.length, lessThan(original.length));
                return jsonResponse({'fileId': questionId});
              }
              if (request.method == 'POST' &&
                  endpoint.endsWith('/submissions')) {
                expect(jsonDecode(request.body)['fileIds'], [questionId]);
                expect(jsonDecode(request.body)['inputMethod'], 'PDF');
                return jsonResponse({
                  'submissionId': itemId,
                  'createdAt': '2026-11-24T00:00:00Z',
                });
              }
              throw StateError('${request.method} $endpoint');
            }),
          ),
        ),
      );
      addTearDown(repo.dispose);
      final now = DateTime(2026, 11, 24);
      final session = StudySession(
        id: userId,
        subject: StudySubject(id: unitId, name: '미적분Ⅰ', units: []),
        units: const [],
        startedAt: now,
        endedAt: now,
        studyDuration: Duration.zero,
        totalDuration: Duration.zero,
      );
      await tester.pumpWidget(
        MaterialApp(
          home: SubmissionForm(
            repository: repo,
            session: session,
            sharedPdf: StudyAttachment(
              id: 'shared',
              name: '노트.pdf',
              bytes: original,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('PDF 페이지 선택'), findsOneWidget);
      expect(calls, isEmpty);
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();

      await _press(tester, '공유 PDF 다시 첨부');
      final pages = find.byKey(const Key('pdf-number-input'));
      await tester.enterText(pages, '399, 400');
      await _press(tester, '선택한 2페이지 첨부');
      expect(find.text('PDF 페이지 선택'), findsOneWidget);
      expect(calls.length, 1);

      await tester.enterText(pages, '400, 400');
      await tester.pumpAndSettle();
      expect(
        tester.widget<B3Button>(find.byKey(const Key('pdf-attach'))).onPressed,
        isNull,
      );
      await tester.enterText(pages, '400, 398');
      await _press(tester, '선택한 2페이지 첨부');
      expect(find.text('노트_398-400.pdf'), findsOneWidget);
      expect(find.text('공유 PDF 다시 첨부'), findsNothing);
      expect(calls.length, 2);
      final title = find.byType(TextFormField).first;
      await tester.ensureVisible(title);
      await tester.enterText(title, '공유한 풀이');
      await _press(tester, '산출물 제출하기');
      expect(
        repo.submissions.records.single.attachments.single.bytes,
        orderedEquals(cropped),
      );
      expect(calls.map((path) => path.split('/').last), [
        'pdf-range',
        'pdf-range',
        'files',
        'submissions',
      ]);
      expect(tester.takeException(), isNull);
    },
  );
}
