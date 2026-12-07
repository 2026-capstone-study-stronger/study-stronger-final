import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/api/textbook_api.dart';

const fileId = '11111111-1111-5111-8111-111111111111';
const uploadId = '22222222-2222-4222-8222-222222222222';
const root = '/api/v1';
const mappingPath = '$root/files/$fileId/page-mapping';
const now = '2026-04-30T15:11:12Z';
final pdf = Uint8List.fromList([...ascii.encode('%PDF-1.7\n'), 255, 0, 224]);

Map<String, dynamic> get file => {
  'fileId': fileId,
  'assetKind': 'SOURCE_PDF',
  'status': 'READY',
  'mimeType': 'application/pdf',
  'byteSize': pdf.length,
  'pageCount': 3,
  'sha256': 'a' * 64,
  'clientUploadId': uploadId,
  'createdAt': now,
  'verifiedAt': now,
  'contentUrl': '$root/files/$fileId/content',
};

Map<String, dynamic> summary(String state) => {
  'fileId': fileId,
  'status': state,
  'pageCount': 3,
  'algorithmVersion': 'book-pages-v1',
  'createdAt': state == 'NOT_REQUESTED' ? null : now,
  'updatedAt': state == 'NOT_REQUESTED' ? null : now,
  'errorCode': state == 'FAILED' ? 'ANALYSIS_FAILED' : null,
};

Map<String, dynamic> page(int p, List<int> books) => {
  'pdfPage': p,
  'bookPages': books,
  'label': p == 1 ? 'i' : null,
  'method': books.isEmpty ? 'UNKNOWN' : 'MANUAL',
  'confidence': books.isEmpty ? 'LOW' : 'CONFIRMED',
  'needsConfirmation': books.isEmpty,
  'reason': books.isEmpty ? 'ANALYSIS_FAILED' : null,
  'manual': books.isNotEmpty,
};

http.Response json(Object data, [int status = 200]) => http.Response(
  jsonEncode(data),
  status,
  headers: {'content-type': 'application/json'},
);

TextbookApi apiFor(http.Response Function(http.Request) handler) {
  final client = ApiClient(
    client: MockClient((r) async {
      expect(r.url.origin, 'https://api.example');
      expect(r.headers['authorization'], 'Bearer service-token');
      expect(r.headers.containsKey('x-study-token'), isFalse);
      expect(r.headers.containsKey('x-study-local'), isFalse);
      return handler(r);
    }),
    config: const ApiConfig(baseUrl: 'https://api.example/api/v1/'),
    accessToken: () => 'service-token',
  );
  addTearDown(client.close);
  return TextbookApi(client);
}

final invalid = throwsA(
  isA<ApiFailure>().having(
    (e) => e.kind,
    'kind',
    ApiFailureKind.invalidResponse,
  ),
);
Matcher rejected(String code) => throwsA(
  isA<ApiFailure>()
      .having((e) => e.kind, 'kind', ApiFailureKind.rejected)
      .having((e) => e.code, 'code', code),
);

void main() {
  test(
    'register and explicit replay reuse supplied UUID; no enqueue or submission',
    () async {
      var calls = 0;
      final api = apiFor((r) {
        calls++;
        expect(r.method, 'POST');
        expect(r.url.path, '$root/files/textbook');
        expect(r.headers['content-type'], startsWith('multipart/form-data;'));
        final body = latin1.decode(r.bodyBytes);
        expect(body, contains('name="clientUploadId"\r\n\r\n$uploadId\r\n'));
        expect(body, contains('name="file"; filename="text.pdf"'));
        expect(body, contains(latin1.decode(pdf)));
        return json({...file, 'reused': calls > 1});
      });
      expect(await api.register(pdf, 'text.pdf', uploadId), fileId);
      expect(await api.register(pdf, 'text.pdf', uploadId), fileId);
      expect(calls, 2);
    },
  );

  test('owned list paginates by raw rows including image-only pages', () async {
    final api = apiFor((r) {
      expect(r.method, 'GET');
      expect(r.url.path, '$root/files');
      expect(r.url.queryParameters.keys, unorderedEquals(['limit', 'offset']));
      if (r.url.queryParameters['offset'] == '0') {
        return json({
          'items': [
            {
              ...file,
              'assetKind': 'SOURCE_IMAGE',
              'mimeType': 'image/png',
              'pageCount': null,
            },
          ],
          'hasMore': true,
        });
      }
      expect(r.url.queryParameters['offset'], '1');
      return json({
        'items': [file],
        'hasMore': false,
      });
    });
    final first = await api.list();
    expect(first.items, isEmpty);
    expect(first.nextOffset, 1);
    final last = await api.list(offset: first.nextOffset!);
    expect(last.items.single.fileId, fileId);
    expect(last.items.single.pageCount, 3);
    expect(last.nextOffset, isNull);
  });

  test(
    'download is a private API request and returns unmodified PDF bytes',
    () async {
      final api = apiFor((r) {
        expect(r.method, 'GET');
        expect(r.url.path, '$root/files/$fileId/content');
        expect(r.url.hasQuery, isFalse);
        expect(r.headers['accept'], 'application/pdf');
        return http.Response.bytes(
          pdf,
          200,
          headers: {'content-type': 'application/pdf'},
        );
      });
      expect(await api.download(fileId), pdf);
    },
  );

  test(
    'status is read-only; analyze is bodyless and retries failed jobs only explicitly',
    () async {
      var calls = 0;
      final api = apiFor((r) {
        calls++;
        expect(r.bodyBytes, isEmpty);
        if (calls == 1) {
          expect(r.method, 'GET');
          expect(r.url.path, '$mappingPath/status');
          return json(summary('NOT_REQUESTED'));
        }
        expect(r.method, 'POST');
        expect(r.url.path, '$mappingPath/analyze');
        if (calls == 2) {
          expect(r.url.hasQuery, isFalse);
          return json(summary('FAILED'));
        }
        expect(r.url.queryParameters, {'retryFailed': 'true'});
        return json(summary('QUEUED'), 202);
      });
      expect((await api.status(fileId)).createdAt, isNull);
      expect((await api.analyze(fileId)).errorCode, 'ANALYSIS_FAILED');
      expect((await api.analyze(fileId, retryFailed: true)).status, 'QUEUED');
      expect(calls, 3);
    },
  );

  test(
    'FAILED mapping preserves every physical page, spread, labels and warnings',
    () async {
      final api = apiFor((r) {
        expect(r.method, 'GET');
        expect(r.url.path, mappingPath);
        return json({
          ...summary('FAILED'),
          'pages': [
            page(1, []),
            page(2, [31, 32]),
            page(3, [33]),
          ],
          'warnings': ['ANALYSIS_FAILED'],
        });
      });
      final map = await api.mapping(fileId);
      expect(map.summary.status, 'FAILED');
      expect(map.pages.map((p) => p.pdfPage), [1, 2, 3]);
      expect(map.pages.first.bookPages, isEmpty);
      expect(map.pages.first.label, 'i');
      expect(map.pages.first.needsConfirmation, isTrue);
      expect(map.pages[1].manual, isTrue);
      expect(map.pages[1].bookPages, [31, 32]);
      expect(map.warnings, ['ANALYSIS_FAILED']);
    },
  );

  test(
    'range preserves holes, ambiguous candidates and nullable endpoints',
    () async {
      final api = apiFor((r) {
        expect(r.method, 'POST');
        expect(r.url.path, '$mappingPath/range');
        expect(jsonDecode(r.body), {'firstBookPage': 1, 'lastBookPage': 4});
        return json({
          'firstBookPage': 1,
          'lastBookPage': 4,
          'firstPdfPage': null,
          'lastPdfPage': 7,
          'pdfPages': [2, 3, 7],
          'missingBookPages': [1, 3],
          'ambiguousBookPages': {
            '2': [2, 3],
          },
          'segments': [
            {
              'firstBookPage': 4,
              'lastBookPage': 4,
              'firstPdfPage': 7,
              'lastPdfPage': 7,
            },
          ],
          'needsConfirmation': true,
        });
      });
      final range = await api.range(fileId, 1, 4);
      expect(range.needsConfirmation, isTrue);
      expect(range.pdfPages, [2, 3, 7]);
      expect(range.firstPdfPage, isNull);
      expect(range.lastPdfPage, 7);
      expect(range.ambiguousBookPages, {
        2: [2, 3],
      });
      expect(range.missingBookPages, [1, 3]);
      expect(range.segments.single.firstBookPage, 4);
    },
  );

  test(
    'correct distinguishes spread, confirmed unnumbered, and remove',
    () async {
      final sent = <Object?>[];
      final api = apiFor((r) {
        expect(r.method, 'PATCH');
        expect(r.url.path, '$mappingPath/anchors');
        final anchor = jsonDecode(r.body)['anchors'].single;
        expect(anchor['pdfPage'], 2);
        expect(anchor.containsKey('bookPages'), isTrue);
        sent.add(anchor['bookPages']);
        return json({
          'fileId': fileId,
          'updatedPdfPages': [2],
        });
      });
      await api.correct(fileId, 2, [5, 6]);
      await api.correct(fileId, 2, []);
      await api.correct(fileId, 2, null);
      expect(sent, [
        [5, 6],
        [],
        null,
      ]);
    },
  );

  test(
    'extract sends only exact repeated filename-less pages, in caller order',
    () async {
      var calls = 0;
      final api = apiFor((r) {
        calls++;
        expect(r.method, 'POST');
        expect(r.url.path, '$root/files/pdf-range');
        expect(r.headers['accept'], 'application/pdf');
        final body = latin1.decode(r.bodyBytes);
        expect(body, contains('name="file"; filename="source.pdf"'));
        expect(body, contains(latin1.decode(pdf)));
        expect(body, isNot(contains('firstPage')));
        expect(body, isNot(contains('lastPage')));
        final parts = RegExp(r'name="pages"\r\n\r\n(\d+)\r\n').allMatches(body);
        expect(parts.map((m) => m.group(1)), ['7', '2', '4']);
        return http.Response.bytes(
          pdf,
          200,
          headers: {'content-type': 'application/pdf'},
        );
      });
      expect(await api.extract(pdf, [7, 2, 4]), pdf);
      expect(calls, 1);
    },
  );

  test(
    'invalid IDs, anchors, ranges and extraction limits never reach transport',
    () async {
      final api = apiFor((_) => fail('unexpected send'));
      await expectLater(api.download('../me'), rejected('INVALID_FILE_ID'));
      await expectLater(
        api.register(pdf, 'book.pdf', 'id'),
        rejected('INVALID_UPLOAD_ID'),
      );
      await expectLater(
        api.correct(fileId, 1, [2, 1]),
        rejected('INVALID_ANCHORS'),
      );
      await expectLater(
        api.range(fileId, 9, 1),
        rejected('INVALID_BOOK_RANGE'),
      );
      for (final pages in <List<int>>[
        [],
        [0],
        [401],
        [1, 1],
        List.generate(21, (i) => i + 1),
      ]) {
        await expectLater(
          api.extract(pdf, pages),
          rejected('INVALID_PDF_RANGE'),
        );
      }
      await expectLater(
        api.extract(Uint8List(10 * 1024 * 1024 + 1), [1]),
        rejected('UPLOAD_SIZE_LIMIT'),
      );
    },
  );

  test(
    'auth rejection, 404 privacy, mapping conflict and validation keep their backend codes',
    () async {
      final authless = ApiClient(
        client: MockClient((_) async => fail('legacy credentials sent')),
      );
      addTearDown(authless.close);
      await expectLater(
        TextbookApi(authless).list(),
        rejected('LOGIN_REQUIRED'),
      );
      for (final (status, code) in [
        (401, 'LOGIN_REQUIRED'),
        (404, 'FILE_NOT_FOUND'),
      ]) {
        final api = apiFor(
          (_) => json({
            'detail': {'errorCode': code},
          }, status),
        );
        await expectLater(
          api.download(fileId),
          throwsA(
            isA<ApiFailure>()
                .having((e) => e.statusCode, 'HTTP', status)
                .having((e) => e.code, 'code', code),
          ),
        );
      }
      final pending = apiFor(
        (_) => json({'errorCode': 'MAPPING_NOT_READY'}, 409),
      );
      await expectLater(pending.mapping(fileId), rejected('MAPPING_NOT_READY'));
      final limited = apiFor(
        (_) => json({'errorCode': 'INVALID_PDF_RANGE'}, 422),
      );
      await expectLater(
        limited.extract(pdf, [2]),
        rejected('INVALID_PDF_RANGE'),
      );
    },
  );

  test(
    'malformed successes fail closed for JSON, partial mapping and binary responses',
    () async {
      await expectLater(
        apiFor((_) => http.Response('[]', 200)).list(),
        invalid,
      );
      await expectLater(
        apiFor(
          (_) => json({...file, 'clientUploadId': fileId}),
        ).register(pdf, 'book.pdf', uploadId),
        invalid,
      );
      await expectLater(
        apiFor((_) => json(summary('SOME_NEW_STAGE'))).status(fileId),
        invalid,
      );
      await expectLater(
        apiFor(
          (_) => json({
            ...summary('READY'),
            'pages': [page(1, [])],
            'warnings': [],
          }),
        ).mapping(fileId),
        invalid,
      );
      await expectLater(
        apiFor(
          (_) => json({
            'fileId': fileId,
            'updatedPdfPages': [3],
          }),
        ).correct(fileId, 2, null),
        invalid,
      );
      await expectLater(
        apiFor(
          (_) => http.Response.bytes(
            pdf,
            200,
            headers: {'content-type': 'text/html'},
          ),
        ).download(fileId),
        invalid,
      );
      await expectLater(
        apiFor(
          (_) => http.Response(
            'not PDF',
            200,
            headers: {'content-type': 'application/pdf'},
          ),
        ).extract(pdf, [1]),
        invalid,
      );
    },
  );
}
