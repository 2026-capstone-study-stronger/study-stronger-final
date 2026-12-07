import 'package:flutter/foundation.dart';

import '../../models/pdf_selection.dart';

/// State only. No renderer, upload, extraction or submission is triggered by
/// changing modes, typing a page number or inspecting a local preview.
class PdfSelectionController extends ChangeNotifier {
  PdfSelectionController({required this.totalPages, required this.available}) {
    if (totalPages < 1 || totalPages > 400 || available < 0 || available > 20) {
      throw ArgumentError('Invalid PDF selection limits');
    }
  }
  final int totalPages;
  int available;
  PdfSelectionMode mode = PdfSelectionMode.numbers;
  String numbers = '', first = '', last = '';
  int currentPage = 1;
  final Set<int> _pages = {};
  bool _bookResolved = false;

  void updateAvailable(int value) {
    available = value.clamp(0, 20);
    notifyListeners();
  }

  List<int>? get selectedPages {
    switch (mode) {
      case PdfSelectionMode.individual:
        return _pages.toList()..sort();
      case PdfSelectionMode.numbers:
        if (numbers.trim().isEmpty) return [];
        final tokens = numbers.split(',').map((n) => n.trim()).toList();
        if (tokens.any((n) => !RegExp(r'^[0-9]+$').hasMatch(n))) return null;
        final pages = tokens.map(int.tryParse).toList();
        if (pages.any((p) => p == null || p < 1 || p > totalPages) ||
            pages.toSet().length != pages.length) {
          return null;
        }
        return pages.cast<int>()..sort();
      case PdfSelectionMode.range:
        if (_bookResolved || (first.isEmpty && last.isEmpty)) {
          return _pages.toList()..sort();
        }
        final start = int.tryParse(first), end = int.tryParse(last);
        if (start == null ||
            end == null ||
            start < 1 ||
            end > totalPages ||
            start > end) {
          return null;
        }
        return List.generate(end - start + 1, (i) => start + i);
    }
  }

  String? get error {
    final pages = selectedPages;
    if (pages == null) {
      return mode == PdfSelectionMode.range
          ? '문서 안의 시작·끝 페이지를 순서대로 입력해주세요.'
          : '1~$totalPages 사이의 페이지를 중복 없이 입력해주세요.';
    }
    if (pages.length > available) return '최대 $available페이지까지 첨부할 수 있어요.';
    if (pages.isEmpty) return '첨부할 페이지를 선택해주세요.';
    return null;
  }

  PdfPageSelection? get selection => error == null
      ? PdfPageSelection(
          selectedPages!,
          totalPages: totalPages,
          available: available,
        )
      : null;

  void _sync() {
    // Entering range mode from separated pages starts a new range; merely
    // returning to the other modes must not erase the previous selection.
    if (mode == PdfSelectionMode.range && first.isEmpty && last.isEmpty) return;
    final pages = selectedPages;
    if (pages != null) {
      _pages
        ..clear()
        ..addAll(pages);
    }
  }

  void setNumbers(String value) {
    numbers = value;
    _sync();
    notifyListeners();
  }

  void setRange(String start, String end) {
    _bookResolved = false;
    first = start;
    last = end;
    _sync();
    notifyListeners();
  }

  void switchMode(PdfSelectionMode next) {
    if (next == mode) return;
    _sync();
    final pages = _pages.toList()..sort();
    if (next == PdfSelectionMode.range) {
      // Range inputs are PRINTED book numbers. Never prefill them with PDF
      // indexes or replace a separated selection merely by switching tabs.
      first = '';
      last = '';
      _bookResolved = false;
    } else if (next == PdfSelectionMode.numbers) {
      numbers = pages.join(', ');
    }
    mode = next;
    notifyListeners();
  }

  void toggle(int page) {
    if (page < 1 || page > totalPages || mode != PdfSelectionMode.individual) {
      return;
    }
    if (!_pages.remove(page)) _pages.add(page);
    numbers = (_pages.toList()..sort()).join(', ');
    notifyListeners();
  }

  bool jumpTo(int page) {
    if (page < 1 || page > totalPages) return false;
    currentPage = page;
    notifyListeners();
    return true;
  }

  void applyResolvedBookRange(String start, String end, List<int> pdfPages) {
    final validated = PdfPageSelection(
      pdfPages,
      totalPages: totalPages,
      available: available,
    );
    _pages
      ..clear()
      ..addAll(validated.pages);
    numbers = validated.pages.join(', ');
    first = start;
    last = end;
    _bookResolved = true;
    notifyListeners();
  }
}
