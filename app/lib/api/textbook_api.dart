import 'dart:typed_data';

import 'api_client.dart';
import 'api_failure.dart';

typedef TextbookFile = ({
  String fileId,
  int pageCount,
  int byteSize,
  String sha256,
  DateTime createdAt,
});
typedef TextbookListPage = ({
  List<TextbookFile> items,
  bool hasMore,
  int? nextOffset,
});
typedef TextbookStatus = ({
  String fileId,
  String algorithmVersion,
  int pageCount,
  String status,
  String? errorCode,
  DateTime? createdAt,
  DateTime? updatedAt,
});
typedef TextbookPage = ({
  int pdfPage,
  List<int> bookPages,
  String? label,
  String method,
  String confidence,
  bool needsConfirmation,
  String? reason,
  bool manual,
});
typedef TextbookMapping = ({
  TextbookStatus summary,
  List<TextbookPage> pages,
  List<String> warnings,
});
typedef TextbookSegment = ({
  int firstBookPage,
  int lastBookPage,
  int firstPdfPage,
  int lastPdfPage,
});
typedef TextbookRange = ({
  int firstBookPage,
  int lastBookPage,
  int? firstPdfPage,
  int? lastPdfPage,
  List<int> pdfPages,
  List<TextbookSegment> segments,
  List<int> missingBookPages,
  Map<int, List<int>> ambiguousBookPages,
  bool needsConfirmation,
});

typedef _Json = Map<String, dynamic>;

final _uuid = RegExp(
  r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
  caseSensitive: false,
);
final _sha = RegExp(r'^[0-9a-f]{64}$');
const _maxSourcePages = 400;
const _maxSourceBytes = 10 * 1024 * 1024;
const _maxRangePages = 20;
const _maxBookPage = 9999;

Never _invalid() => throw const ApiFailure(
  ApiFailureKind.invalidResponse,
  '교재 서버 응답 형식이 예상과 달라요.',
);
Never _reject(String code) => throw ApiFailure(
  ApiFailureKind.rejected,
  '교재 파일과 선택한 쪽수를 확인해주세요.',
  code: code,
);

T _as<T>(Object? value) => value is T ? value : _invalid();

T? _nullable<T>(_Json row, String key) {
  if (!row.containsKey(key)) _invalid();
  return row[key] == null ? null : _as<T>(row[key]);
}

int _positive(Object? value, {int? max}) =>
    value is int && value >= 1 && (max == null || value <= max)
    ? value
    : _invalid();

DateTime _date(Object? value) =>
    DateTime.tryParse(_as<String>(value)) ?? _invalid();

DateTime? _optionalDate(_Json row, String key) {
  final value = _nullable<String>(row, key);
  return value == null ? null : _date(value);
}

bool _increasing(List<int> values) {
  for (var i = 1; i < values.length; i++) {
    if (values[i - 1] >= values[i]) return false;
  }
  return true;
}

List<int> _numbers(Object? raw, {required int max}) {
  final numbers = _as<List>(raw).map((n) => _positive(n, max: max)).toList();
  if (!_increasing(numbers)) _invalid();
  return List.unmodifiable(numbers);
}

TextbookFile _file(_Json row) {
  final id = _as<String>(row['fileId']);
  final sha = _as<String>(row['sha256']);
  if (!_uuid.hasMatch(id) ||
      !_sha.hasMatch(sha) ||
      row['assetKind'] != 'SOURCE_PDF' ||
      row['status'] != 'READY' ||
      row['mimeType'] != 'application/pdf') {
    _invalid();
  }
  return (
    fileId: id,
    pageCount: _positive(row['pageCount']),
    byteSize: _positive(row['byteSize']),
    sha256: sha,
    createdAt: _date(row['createdAt']),
  );
}

TextbookStatus _summary(_Json row, String fileId) {
  const stages = {'NOT_REQUESTED', 'QUEUED', 'RUNNING', 'READY', 'FAILED'};
  final status = _as<String>(row['status']);
  final version = _as<String>(row['algorithmVersion']);
  if (row['fileId'] != fileId || !stages.contains(status) || version.isEmpty) {
    _invalid();
  }
  return (
    fileId: fileId,
    algorithmVersion: version,
    status: status,
    pageCount: _positive(row['pageCount']),
    errorCode: _nullable<String>(row, 'errorCode'),
    createdAt: _optionalDate(row, 'createdAt'),
    updatedAt: _optionalDate(row, 'updatedAt'),
  );
}

TextbookPage _page(_Json row, int expected) {
  final books = _numbers(row['bookPages'], max: _maxBookPage);
  if (_positive(row['pdfPage']) != expected || books.length > 2) _invalid();
  return (
    pdfPage: expected,
    bookPages: books,
    label: _nullable<String>(row, 'label'),
    method: _as<String>(row['method']),
    confidence: _as<String>(row['confidence']),
    needsConfirmation: _as<bool>(row['needsConfirmation']),
    reason: _nullable<String>(row, 'reason'),
    manual: _as<bool>(row['manual']),
  );
}

/// Account-owned PDF sources and page mapping only. No study session, upload
/// of an extracted selection, or submission is started by this client.
class TextbookApi {
  TextbookApi(this._client);
  final ApiClient _client;

  String _source(String id) {
    if (!_uuid.hasMatch(id)) _reject('INVALID_FILE_ID');
    return '/files/${id.toLowerCase()}';
  }

  String _mapping(String id) => '${_source(id)}/page-mapping';

  Future<_Json> _request(
    String method,
    String path, {
    _Json? body,
    Map<String, String>? query,
    Set<int> successCodes = const {200},
  }) => _client.request(
    method,
    path,
    body: body,
    query: query,
    requireBearer: true,
    successCodes: successCodes,
  );

  void _checkSource(List<int> bytes) {
    if (bytes.length > _maxSourceBytes) _reject('UPLOAD_SIZE_LIMIT');
    if (!ApiClient.hasPdfHeader(bytes)) _reject('INVALID_SOURCE');
  }

  Future<String> register(
    List<int> bytes,
    String filename,
    String uploadId,
  ) async {
    _checkSource(bytes);
    if (filename.trim().isEmpty) _reject('INVALID_FILENAME');
    if (!_uuid.hasMatch(uploadId)) _reject('INVALID_UPLOAD_ID');
    final row = await _client.uploadFile(
      bytes: bytes,
      filename: filename,
      clientUploadId: uploadId,
      textbook: true,
    );
    final file = _file(row);
    if (row['clientUploadId'] != uploadId.toLowerCase() ||
        file.byteSize != bytes.length ||
        file.pageCount > _maxSourcePages) {
      _invalid();
    }
    return file.fileId;
  }

  Future<TextbookListPage> list({int offset = 0}) async {
    if (offset < 0) _reject('INVALID_OFFSET');
    final row = await _request(
      'GET',
      '/files',
      query: {'limit': '50', 'offset': '$offset'},
    );
    final raw = _as<List>(row['items']);
    final hasMore = _as<bool>(row['hasMore']);
    if ((hasMore && raw.isEmpty) || raw.length > 50) _invalid();
    final items = <TextbookFile>[];
    for (final value in raw) {
      final file = _as<_Json>(value);
      if (_as<String>(file['assetKind']) == 'SOURCE_PDF' &&
          _as<String>(file['status']) == 'READY') {
        items.add(_file(file));
      }
    }
    // Offset counts all server rows, including images filtered from this page.
    return (
      items: List<TextbookFile>.unmodifiable(items),
      hasMore: hasMore,
      nextOffset: hasMore ? offset + raw.length : null,
    );
  }

  Future<Uint8List> download(String fileId) async =>
      _client.downloadPdf('${_source(fileId)}/content');

  Future<TextbookStatus> analyze(
    String fileId, {
    bool retryFailed = false,
  }) async {
    final row = await _request(
      'POST',
      '${_mapping(fileId)}/analyze',
      query: retryFailed ? {'retryFailed': 'true'} : null,
      successCodes: const {200, 202},
    );
    final result = _summary(row, fileId.toLowerCase());
    if (result.status == 'NOT_REQUESTED') _invalid();
    return result;
  }

  Future<TextbookStatus> status(String fileId) async => _summary(
    await _request('GET', '${_mapping(fileId)}/status'),
    fileId.toLowerCase(),
  );

  Future<TextbookMapping> mapping(String fileId) async {
    final row = await _request('GET', _mapping(fileId));
    final summary = _summary(row, fileId.toLowerCase());
    final raw = _as<List>(row['pages']);
    if ((summary.status != 'READY' && summary.status != 'FAILED') ||
        raw.length != summary.pageCount ||
        raw.length > _maxSourcePages) {
      _invalid();
    }
    final pages = [
      for (var i = 0; i < raw.length; i++) _page(_as<_Json>(raw[i]), i + 1),
    ];
    return (
      summary: summary,
      pages: List<TextbookPage>.unmodifiable(pages),
      warnings: List<String>.unmodifiable(
        _as<List>(row['warnings']).map((w) => _as<String>(w)),
      ),
    );
  }

  Future<TextbookRange> range(String fileId, int first, int last) async {
    if (first < 1 || first > last || last > _maxBookPage) {
      _reject('INVALID_BOOK_RANGE');
    }
    final row = await _request(
      'POST',
      '${_mapping(fileId)}/range',
      body: {'firstBookPage': first, 'lastBookPage': last},
    );
    return _readRange(row, first, last);
  }

  Future<void> correct(String fileId, int pdf, List<int>? books) async {
    if (pdf < 1 ||
        pdf > _maxSourcePages ||
        (books != null &&
            (books.length > 2 ||
                !_increasing(books) ||
                books.any((b) => b < 1 || b > _maxBookPage)))) {
      _reject('INVALID_ANCHORS');
    }
    final row = await _request(
      'PATCH',
      '${_mapping(fileId)}/anchors',
      body: {
        'anchors': [
          {'pdfPage': pdf, 'bookPages': books},
        ],
      },
    );
    final updated = _numbers(row['updatedPdfPages'], max: _maxSourcePages);
    if (row['fileId'] != fileId.toLowerCase() ||
        updated.length != 1 ||
        updated.single != pdf) {
      _invalid();
    }
  }

  Future<Uint8List> extract(List<int> bytes, List<int> pages) async {
    _checkSource(bytes);
    // Preserve exact selected parts; never infer a range from the endpoints.
    final selected = List<int>.unmodifiable(pages);
    if (selected.isEmpty ||
        selected.length > _maxRangePages ||
        selected.toSet().length != selected.length ||
        selected.any((p) => p < 1 || p > _maxSourcePages)) {
      _reject('INVALID_PDF_RANGE');
    }
    // The caller also observes the deployment-specific /connection limits.
    return _client.extractPdfPages(
      filename: 'source.pdf',
      bytes: bytes,
      pages: selected,
      maxBytes: _maxSourceBytes,
      requireBearer: true,
    );
  }
}

TextbookRange _readRange(_Json row, int first, int last) {
  if (_positive(row['firstBookPage']) != first ||
      _positive(row['lastBookPage']) != last) {
    _invalid();
  }
  final pages = _numbers(row['pdfPages'], max: _maxSourcePages);
  final missing = _numbers(row['missingBookPages'], max: last);
  if (missing.any((book) => book < first)) _invalid();
  final ambiguous = <int, List<int>>{};
  for (final entry in _as<_Json>(row['ambiguousBookPages']).entries) {
    final book = int.tryParse(entry.key);
    final pdfs = _numbers(entry.value, max: _maxSourcePages);
    if (book == null ||
        '$book' != entry.key ||
        book < first ||
        book > last ||
        missing.contains(book) ||
        pdfs.length < 2 ||
        !pdfs.every(pages.contains)) {
      _invalid();
    }
    ambiguous[book] = pdfs;
  }
  final segments = <TextbookSegment>[];
  for (final raw in _as<List>(row['segments'])) {
    final s = _as<_Json>(raw);
    final start = _positive(s['firstBookPage'], max: last);
    final end = _positive(s['lastBookPage'], max: last);
    final from = _positive(s['firstPdfPage'], max: _maxSourcePages);
    final to = _positive(s['lastPdfPage'], max: _maxSourcePages);
    if (start < first ||
        end < start ||
        to < from ||
        (segments.isNotEmpty && segments.last.lastBookPage >= start) ||
        !pages.contains(from) ||
        !pages.contains(to)) {
      _invalid();
    }
    segments.add((
      firstBookPage: start,
      lastBookPage: end,
      firstPdfPage: from,
      lastPdfPage: to,
    ));
  }
  int? endpoint(String key, int book) {
    final pdf = _nullable<int>(row, key);
    if (pdf == null
        ? !missing.contains(book) && !ambiguous.containsKey(book)
        : !pages.contains(pdf) ||
              missing.contains(book) ||
              ambiguous.containsKey(book)) {
      _invalid();
    }
    return pdf;
  }

  final review = _as<bool>(row['needsConfirmation']);
  final firstPdf = endpoint('firstPdfPage', first);
  final lastPdf = endpoint('lastPdfPage', last);
  if (!review &&
      (segments.length != 1 ||
          missing.isNotEmpty ||
          ambiguous.isNotEmpty ||
          segments.single.firstBookPage != first ||
          segments.single.lastBookPage != last ||
          pages.first != firstPdf ||
          pages.last != lastPdf ||
          segments.single.firstPdfPage != firstPdf ||
          segments.single.lastPdfPage != lastPdf ||
          pages.length != pages.last - pages.first + 1)) {
    _invalid();
  }
  return (
    firstBookPage: first,
    lastBookPage: last,
    firstPdfPage: firstPdf,
    lastPdfPage: lastPdf,
    pdfPages: pages,
    segments: List.unmodifiable(segments),
    missingBookPages: missing,
    ambiguousBookPages: Map.unmodifiable(ambiguous),
    needsConfirmation: review,
  );
}
