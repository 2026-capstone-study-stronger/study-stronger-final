import '../api/api_client.dart';
import '../api/api_failure.dart';
import '../api/textbook_api.dart';
import '../models/pdf_selection.dart';
import '../models/submission.dart';
import 'attachment_service.dart';

/// Book numbers must be resolved explicitly by the team's mapping service.
/// There is intentionally no guessed endpoint, OCR, or constant-offset fallback.
abstract class PdfSelectionRepository {
  Future<PdfSelectionCapabilities> capabilities();
  TextbookApi? get textbookApi => null;
  Future<List<int>> resolveBookRange({
    required StudyAttachment source,
    required String first,
    required String last,
  }) => Future.error(
    const ApiFailure(
      ApiFailureKind.integrationWaiting,
      '책 페이지 연결 준비 중이에요. PDF 페이지 번호 또는 개별 선택을 이용해주세요.',
    ),
  );
  Future<StudyAttachment> extract({
    required StudyAttachment source,
    required PdfPageSelection selection,
    required PdfSelectionMode mode,
    required PdfSelectionCapabilities limits,
    required int attachedPages,
  });
}

/// Uses the same authenticated transport as submission; previewing stays local.
class ApiPdfSelectionRepository extends PdfSelectionRepository {
  ApiPdfSelectionRepository(
    this.client, {
    this.enableBookMapping = const bool.fromEnvironment(
      'TEXTBOOK_MAPPING_ENABLED',
    ),
  });
  final bool enableBookMapping;
  late final TextbookApi _textbookApi = TextbookApi(client);
  @override
  TextbookApi? get textbookApi => enableBookMapping ? _textbookApi : null;
  final ApiClient client;
  @override
  Future<PdfSelectionCapabilities> capabilities() async {
    final data = await client.request('GET', '/connection');
    if (data['pdfRangeAvailable'] != true || data['pdfRangeLimits'] is! Map) {
      throw const ApiFailure(
        ApiFailureKind.integrationWaiting,
        '이 서버는 PDF 페이지 선택 연결 준비 중이에요.',
      );
    }
    return PdfSelectionCapabilities.fromJson(data);
  }

  @override
  Future<StudyAttachment> extract({
    required StudyAttachment source,
    required PdfPageSelection selection,
    required PdfSelectionMode mode,
    required PdfSelectionCapabilities limits,
    required int attachedPages,
  }) async {
    if (!limits.rangeAvailable ||
        (mode != PdfSelectionMode.range && !limits.pageSelectionAvailable)) {
      throw const ApiFailure(
        ApiFailureKind.integrationWaiting,
        '이 서버는 PDF 페이지 선택 연결 준비 중이에요.',
      );
    }
    if (!source.isPdf ||
        source.bytes.isEmpty ||
        source.bytes.length > limits.maxSourceBytes) {
      throw const FormatException('원본 PDF의 파일 크기와 형식을 확인해주세요.');
    }
    final count = await AttachmentService.inspectPdfPages(source);
    if (count > limits.maxSourcePages) {
      throw FormatException('원본 PDF는 최대 ${limits.maxSourcePages}페이지까지 지원해요.');
    }
    final validated = PdfPageSelection(
      selection.pages,
      totalPages: count,
      available: limits.remaining(attachedPages),
    );
    if (mode == PdfSelectionMode.range && !validated.isContinuous) {
      throw const FormatException('떨어진 페이지는 개별 선택으로 첨부해주세요.');
    }
    final data = await client.extractPdfPages(
      filename: source.name,
      bytes: source.bytes,
      maxBytes: limits.maxSourceBytes,
      firstPage: mode == PdfSelectionMode.range ? validated.pages.first : null,
      lastPage: mode == PdfSelectionMode.range ? validated.pages.last : null,
      pages: mode == PdfSelectionMode.range ? null : validated.pages,
    );
    final result = StudyAttachment(
      id: newRequestId(),
      name: validated.filename(source.name),
      bytes: data,
    );
    if (await AttachmentService.inspectPdfPages(result) !=
        validated.pages.length) {
      throw const ApiFailure(
        ApiFailureKind.invalidResponse,
        '추출한 페이지 수가 선택과 다릅니다. 원본은 유지했어요.',
      );
    }
    return result;
  }
}
