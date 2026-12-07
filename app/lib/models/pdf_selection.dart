import 'dart:math' as math;

enum PdfSelectionMode { numbers, range, individual }

class PdfSelectionCapabilities {
  const PdfSelectionCapabilities({
    required this.rangeAvailable,
    required this.pageSelectionAvailable,
    this.bookMappingAvailable = false,
    required this.maxSourcePages,
    required this.maxSourceBytes,
    required this.maxRangePages,
    required this.maxSubmissionPages,
  });
  factory PdfSelectionCapabilities.fromJson(Map<String, dynamic> json) {
    final raw = json['pdfRangeLimits'];
    if (raw is! Map) throw const FormatException('PDF 선택 한도 정보를 확인할 수 없어요.');
    int limit(String key, int ceiling) {
      final value = raw[key];
      if (value is! int || value < 1) {
        throw const FormatException('PDF 선택 한도가 올바르지 않아요.');
      }
      return math.min(value, ceiling);
    }

    return PdfSelectionCapabilities(
      rangeAvailable: json['pdfRangeAvailable'] == true,
      pageSelectionAvailable: json['pdfPageSelectionAvailable'] == true,
      bookMappingAvailable: json['pdfPageMappingAvailable'] == true,
      maxSourcePages: limit('maxSourcePages', 400),
      maxSourceBytes: limit('maxSourceBytes', 10 * 1024 * 1024),
      maxRangePages: limit('maxRangePages', 20),
      maxSubmissionPages: limit('maxSubmissionPages', 20),
    );
  }
  final bool rangeAvailable, pageSelectionAvailable, bookMappingAvailable;
  final int maxSourcePages, maxSourceBytes, maxRangePages, maxSubmissionPages;
  int remaining(int attachedPages) {
    if (attachedPages < 0) throw ArgumentError.value(attachedPages);
    return math.max(
      0,
      math.min(maxRangePages, maxSubmissionPages - attachedPages),
    );
  }
}

/// One-based source indexes, always extracted in original document order.
class PdfPageSelection {
  PdfPageSelection(
    List<int> pages, {
    required int totalPages,
    required int available,
  }) : pages = List.unmodifiable([...pages]..sort()) {
    if (pages.isEmpty ||
        pages.toSet().length != pages.length ||
        pages.any((p) => p < 1 || p > totalPages) ||
        pages.length > available) {
      throw const FormatException('중복 없이 문서 안의 페이지를 한도 내에서 선택해주세요.');
    }
  }
  final List<int> pages;
  bool get isContinuous => pages.last - pages.first + 1 == pages.length;
  String get label => isContinuous
      ? (pages.length == 1
            ? '${pages.first}페이지'
            : '${pages.first}~${pages.last}페이지')
      : '${pages.join('·')}페이지';
  String filename(String original) {
    final base = original.toLowerCase().endsWith('.pdf')
        ? original.substring(0, original.length - 4)
        : original;
    final suffix = pages.length <= 5
        ? pages.join('-')
        : isContinuous
        ? '${pages.first}-${pages.last}'
        : '${pages.length}페이지선택';
    return '${base}_$suffix.pdf';
  }
}
