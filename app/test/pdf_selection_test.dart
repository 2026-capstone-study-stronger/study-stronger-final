import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/data/pdf_selection_repository.dart';
import 'package:study_stronger/features/submissions/pdf_selection_controller.dart';
import 'package:study_stronger/models/pdf_selection.dart';
import 'package:study_stronger/models/submission.dart';

import 'pdf_fixture.dart';

const limits = PdfSelectionCapabilities(
  rangeAvailable: true,
  pageSelectionAvailable: true,
  maxSourcePages: 400,
  maxSourceBytes: 10 * 1024 * 1024,
  maxRangePages: 20,
  maxSubmissionPages: 20,
);

void main() {
  test(
    'non-contiguous page numbers and preview share values without filling gaps',
    () {
      final c = PdfSelectionController(totalPages: 400, available: 17);
      addTearDown(c.dispose);
      c.setNumbers('11, 2, 7');
      expect(c.selection!.pages, [2, 7, 11]);
      c.switchMode(PdfSelectionMode.individual);
      c.toggle(2);
      c.switchMode(PdfSelectionMode.numbers);
      expect(c.numbers, '7, 11');
      c.switchMode(PdfSelectionMode.range);
      expect(c.first, isEmpty);
      expect(c.last, isEmpty);
      expect(c.selection!.pages, [7, 11]);
      c.switchMode(PdfSelectionMode.individual);
      expect(c.selection!.pages, [7, 11]);
      expect(c.jumpTo(401), isFalse);
      expect(c.jumpTo(384), isTrue);
      expect(c.currentPage, 384);
    },
  );
  test('inclusive 384 to 400 allows 17 pages but 18 is blocked; invalid values never submit', () {
    final c = PdfSelectionController(totalPages: 400, available: 17);
    addTearDown(c.dispose);
    c.switchMode(PdfSelectionMode.range);
    c.setRange('384', '400');
    expect(c.selection!.pages.length, 17);
    expect(c.selection!.label, '384~400페이지');
    c.setRange('383', '400');
    expect(c.selection, isNull);
    expect(c.error, contains('17페이지'));
    c.setRange('400', '384');
    expect(c.selection, isNull);
    c.switchMode(PdfSelectionMode.numbers);
    for (final bad in ['', '0', '-1', '1, 1', '401', '1,', '1.5', 'a']) {
      c.setNumbers(bad);
      expect(c.selection, isNull, reason: bad);
    }
  });
  test('capabilities distinguish missing support, source and remaining submission limits', () {
    expect(limits.remaining(3), 17);
    expect(limits.remaining(20), 0);
    expect(limits.remaining(25), 0);
    expect(() => PdfSelectionCapabilities.fromJson({}), throwsFormatException);
    expect(
      PdfPageSelection(
        [2, 7, 11],
        totalPages: 400,
        available: 17,
      ).filename('필기.pdf'),
      '필기_2-7-11.pdf',
    );
  });
  test('multipart repeated pages and range use exclusive forms, preserve auth and verify output count', () async {
    String body = '';
    var writes = 0;
    final client = ApiClient(
      config: const ApiConfig(
        baseUrl: 'https://test.invalid/api/v1',
        localDevelopment: false,
      ),
      accessToken: () => 'unit-test-session',
      client: MockClient((r) async {
        writes++;
        expect(r.url.path, '/api/v1/files/pdf-range');
        expect(r.headers['Authorization'], 'Bearer unit-test-session');
        body = utf8.decode(r.bodyBytes);
        return http.Response.bytes(
          samplePdf(pages: 3),
          200,
          headers: {'content-type': 'application/pdf'},
        );
      }),
    );
    final repo = ApiPdfSelectionRepository(client);
    final source = StudyAttachment(
      id: 'original',
      name: 'notes.pdf',
      bytes: samplePdf(pages: 400),
    );
    final selection = PdfPageSelection(
      [11, 2, 7],
      totalPages: 400,
      available: 17,
    );
    expect(writes, 0);
    final output = await repo.extract(
      source: source,
      selection: selection,
      mode: PdfSelectionMode.numbers,
      limits: limits,
      attachedPages: 3,
    );
    expect(output.name, 'notes_2-7-11.pdf');
    expect(RegExp('name="pages"').allMatches(body).length, 3);
    expect(body, isNot(contains('name="firstPage"')));
    expect(body.indexOf('\r\n2\r\n'), lessThan(body.indexOf('\r\n7\r\n')));
    expect(body.indexOf('\r\n7\r\n'), lessThan(body.indexOf('\r\n11\r\n')));
    await repo.extract(
      source: source,
      selection: PdfPageSelection(
        [384, 385, 386],
        totalPages: 400,
        available: 17,
      ),
      mode: PdfSelectionMode.range,
      limits: limits,
      attachedPages: 3,
    );
    expect(body, contains('name="firstPage"'));
    expect(body, contains('name="lastPage"'));
    expect(body, isNot(contains('name="pages"')));
    expect(writes, 2);
  });
  test('failed extraction can retry with original selection; no fallback or phantom attachment', () async {
    var fail = true, writes = 0;
    final client = ApiClient(
      config: const ApiConfig(baseUrl: 'https://test.invalid/api/v1'),
      client: MockClient((r) async {
        writes++;
        if (fail) return http.Response('{}', 503);
        return http.Response.bytes(
          samplePdf(pages: 1),
          200,
          headers: {'content-type': 'application/pdf'},
        );
      }),
    );
    final repo = ApiPdfSelectionRepository(client);
    final source = StudyAttachment(
      id: 'original',
      name: 'notes.pdf',
      bytes: samplePdf(pages: 2),
    );
    final selection = PdfPageSelection([2], totalPages: 2, available: 1);
    Future<StudyAttachment> extract() => repo.extract(
      source: source,
      selection: selection,
      mode: PdfSelectionMode.individual,
      limits: limits,
      attachedPages: 19,
    );
    await expectLater(extract(), throwsA(isA<ApiFailure>()));
    expect(selection.pages, [2]);
    expect(source.name, 'notes.pdf');
    fail = false;
    expect((await extract()).name, 'notes_2.pdf');
    expect(writes, 2);
    await expectLater(
      repo.extract(
        source: source,
        selection: selection,
        mode: PdfSelectionMode.individual,
        limits: limits,
        attachedPages: 20,
      ),
      throwsFormatException,
    );
    expect(writes, 2);
  });
  test(
    'HTML success and mismatched extracted PDF count are not attached',
    () async {
      final source = StudyAttachment(
        id: 'original',
        name: 'notes.pdf',
        bytes: samplePdf(pages: 2),
      );
      final selection = PdfPageSelection([2], totalPages: 2, available: 1);
      for (final response in [
        http.Response('<html>proxy</html>', 200),
        http.Response.bytes(
          samplePdf(pages: 2),
          200,
          headers: {'content-type': 'application/pdf'},
        ),
      ]) {
        final repo = ApiPdfSelectionRepository(
          ApiClient(
            config: const ApiConfig(baseUrl: 'https://test.invalid/api/v1'),
            client: MockClient((_) async => response),
          ),
        );
        await expectLater(
          repo.extract(
            source: source,
            selection: selection,
            mode: PdfSelectionMode.individual,
            limits: limits,
            attachedPages: 19,
          ),
          throwsA(isA<ApiFailure>()),
        );
      }
    },
  );
}
