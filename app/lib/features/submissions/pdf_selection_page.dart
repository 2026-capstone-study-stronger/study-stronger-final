import 'dart:async';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter/gestures.dart';

import '../../api/api_failure.dart';
import '../../api/textbook_api.dart';
import '../../core/request_id.dart';
import '../../data/pdf_preview.dart';
import '../../data/pdf_selection_repository.dart';
import '../../models/pdf_selection.dart';
import '../../models/submission.dart';
import '../../navigation/app_overlays.dart';
import '../../theme/app_theme.dart';
import '../../theme/b3_components.dart';
import '../../theme/b3_layout.dart';
import 'pdf_selection_controller.dart';

/// Approved Figma P13–P22. Selection, local rendering and extraction are separate.
class PdfSelectionPage extends StatefulWidget {
  const PdfSelectionPage({
    super.key,
    required this.source,
    required this.totalPages,
    required this.attachedPages,
    this.repository,
    this.sourceFileId,
    this.previewLoader = LocalPdfPreview.open,
  });
  final StudyAttachment source;
  final int totalPages, attachedPages;
  final PdfSelectionRepository? repository;
  final String? sourceFileId;
  final PdfPreviewLoader previewLoader;

  @override
  State<PdfSelectionPage> createState() => _PdfSelectionPageState();
}

class _PdfSelectionPageState extends State<PdfSelectionPage> {
  late final _selection = PdfSelectionController(
    totalPages: widget.totalPages,
    available: (20 - widget.attachedPages).clamp(0, 20),
  );
  final _numbers = TextEditingController();
  final _first = TextEditingController();
  final _last = TextEditingController();
  final _strip = ScrollController();
  PdfSelectionCapabilities? _limits;
  PdfPreviewSession? _preview;
  bool _loadingPreview = true, _loadingLimits = true;
  bool _busy = false, _mapping = false, _selectedOnly = false;
  String? _capabilityError, _actionError;
  int _previewGeneration = 0;
  late final String _mappingUploadId = newRequestId();
  late String? _mappingFileId = widget.sourceFileId;
  TextbookMapping? _bookMapping;
  bool _bookApplied = false;
  bool _mappingFailed = false;
  TextbookApi? get _bookApi =>
      _limits?.bookMappingAvailable == true &&
          _limits?.pageSelectionAvailable == true
      ? widget.repository?.textbookApi
      : null;
  PdfPageSelection? get _attachmentSelection =>
      _selection.mode == PdfSelectionMode.range && !_bookApplied
      ? null
      : _selection.selection;

  @override
  void initState() {
    super.initState();
    _selection.addListener(_update);
    unawaited(_loadLimits());
    unawaited(_loadPreview());
  }

  bool get _locked => _busy || _mapping;
  void _update() {
    if (mounted) setState(() {});
  }

  String _message(Object error, String fallback) => switch (error) {
    ApiFailure e => e.message,
    FormatException e => e.message,
    _ => fallback,
  };

  Future<void> _loadLimits() async {
    setState(() => _loadingLimits = true);
    try {
      final repository = widget.repository;
      if (repository == null) {
        throw const FormatException('예시 모드에서는 PDF 추출 서버에 연결하지 않아요.');
      }
      final limits = await repository.capabilities();
      if (!mounted) return;
      if (widget.totalPages > limits.maxSourcePages ||
          widget.source.bytes.length > limits.maxSourceBytes) {
        throw const FormatException('원본 PDF의 페이지 수와 파일 크기 한도를 확인해주세요.');
      }
      _limits = limits;
      _capabilityError = null;
      _selection.updateAvailable(limits.remaining(widget.attachedPages));
    } catch (e) {
      if (mounted) {
        _limits = null;
        _capabilityError = _message(e, 'PDF 선택 서버에 연결하지 못했어요.');
      }
    } finally {
      if (mounted) setState(() => _loadingLimits = false);
    }
  }

  Future<void> _loadPreview() async {
    final generation = ++_previewGeneration;
    final previous = _preview;
    setState(() {
      _preview = null;
      _loadingPreview = true;
    });
    if (previous != null) unawaited(previous.dispose());
    final opening = widget.previewLoader(widget.source);
    try {
      final preview = await opening.timeout(const Duration(seconds: 20));
      if (!mounted || generation != _previewGeneration) {
        await preview.dispose();
        return;
      }
      if (preview.pageCount != widget.totalPages) {
        await preview.dispose();
        throw const FormatException('PDF 페이지 수가 일치하지 않아요.');
      }
      setState(() => _preview = preview);
    } catch (_) {
      // Dispose a document that finishes opening after the UI timed out.
      unawaited(
        opening.then<void>((p) {
          if (_preview != p) unawaited(p.dispose());
        }, onError: (Object _) {}),
      );
    } finally {
      if (mounted && generation == _previewGeneration) {
        setState(() => _loadingPreview = false);
      }
    }
  }

  @override
  void dispose() {
    _previewGeneration++;
    _selection.removeListener(_update);
    _selection.dispose();
    _numbers.dispose();
    _first.dispose();
    _last.dispose();
    _strip.dispose();
    final preview = _preview;
    if (preview != null) unawaited(preview.dispose());
    super.dispose();
  }

  void _switch(PdfSelectionMode mode) {
    if (_locked) return;
    FocusScope.of(context).unfocus();
    _selection.switchMode(mode);
    _numbers.text = _selection.numbers;
    if (mode == PdfSelectionMode.range) {
      _bookApplied = false;
      _first.clear();
      _last.clear();
    }
    setState(() => _actionError = null);
    _scrollToCurrent();
  }

  void _jump(int page) {
    if (_locked || !_selection.jumpTo(page)) return;
    if (_selectedOnly && !(_selection.selectedPages ?? []).contains(page)) {
      setState(() => _selectedOnly = false);
    }
    _scrollToCurrent();
  }

  void _scrollToCurrent() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !_strip.hasClients) return;
      final pages = _selection.selectedPages ?? [];
      final index = _selectedOnly
          ? pages.indexOf(_selection.currentPage)
          : _selection.currentPage - 1;
      if (index < 0) return;
      _strip.jumpTo(
        (index * 124.0 - 124).clamp(0.0, _strip.position.maxScrollExtent),
      );
    });
  }

  Future<void> _jumpDialog() async {
    if (_locked) return;
    final input = TextEditingController(text: '${_selection.currentPage}');
    String? error;
    final page = await showDialog<int>(
      context: context,
      builder: (dialogContext) => StatefulBuilder(
        builder: (context, update) {
          void apply() {
            final value = int.tryParse(input.text.trim());
            if (value == null || value < 1 || value > widget.totalPages) {
              update(() => error = '1~${widget.totalPages} 사이로 입력해주세요.');
              return;
            }
            Navigator.pop(dialogContext, value);
          }

          return AppAlertDialog(
            title: const Text('페이지 이동'),
            content: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Text('위 미리보기와 아래 목록이 함께 이동해요.'),
                const SizedBox(height: 12),
                TextField(
                  key: const Key('pdf-jump-input'),
                  controller: input,
                  autofocus: true,
                  keyboardType: TextInputType.number,
                  textInputAction: TextInputAction.go,
                  decoration: InputDecoration(
                    labelText: '이동할 PDF 페이지',
                    helperText: 'PDF 순서 1~${widget.totalPages}',
                    errorText: error,
                  ),
                  onSubmitted: (_) => apply(),
                ),
                const SizedBox(height: 8),
                b3Caption('첨부 선택은 유지돼요.'),
              ],
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(dialogContext),
                child: const Text('취소'),
              ),
              TextButton(onPressed: apply, child: const Text('이동')),
            ],
          );
        },
      ),
    );
    // The dialog route can still be animating while its TextField is mounted.
    await Future<void>.delayed(const Duration(milliseconds: 250));
    input.dispose();
    if (mounted && page != null) _jump(page);
  }

  Future<void> _applyBookRange({bool retry = false}) async {
    final first = _first.text.trim(), last = _last.text.trim();
    final start = int.tryParse(first), end = int.tryParse(last);
    if (start == null ||
        end == null ||
        start < 1 ||
        end < start ||
        end > 9999) {
      setState(() => _actionError = '책의 시작·끝 페이지를 1~9999 사이에서 순서대로 입력해주세요.');
      return;
    }
    setState(() {
      _mapping = true;
      _bookApplied = false;
      _actionError = null;
    });
    try {
      final repository = widget.repository;
      if (repository == null) {
        throw const FormatException('책 페이지 연결 준비 중이에요.');
      }
      final api = _bookApi;
      List<int> pages;
      int? jump;
      if (api == null) {
        pages = await repository.resolveBookRange(
          source: widget.source,
          first: first,
          last: last,
        );
      } else {
        final id = _mappingFileId ??= await api.register(
          widget.source.bytes,
          widget.source.name,
          _mappingUploadId,
        );
        if (!mounted) return;
        var job = await api.analyze(id, retryFailed: retry);
        final timer = Stopwatch()..start();
        while (mounted && (job.status == 'QUEUED' || job.status == 'RUNNING')) {
          if (timer.elapsed > const Duration(seconds: 180)) {
            throw const FormatException('교재 분석을 기다리고 있어요. 잠시 후 범위를 다시 확인해주세요.');
          }
          await Future<void>.delayed(const Duration(seconds: 2));
          if (!mounted) return;
          job = await api.status(id);
        }
        if (!mounted) return;
        final mapping = await api.mapping(id);
        if (!mounted) return;
        if (mapping.pages.length != widget.totalPages) {
          throw const FormatException('교재 원본과 분석의 PDF 페이지 수가 달라요.');
        }
        setState(() {
          _bookMapping = mapping;
          _mappingFailed = job.status == 'FAILED';
        });
        final range = await api.range(id, start, end);
        if (!mounted) return;
        if (range.pdfPages.any((page) => page > widget.totalPages)) {
          throw const FormatException('선택 범위가 원본 PDF를 벗어났어요.');
        }
        jump = range.firstPdfPage ?? range.pdfPages.firstOrNull;
        if (jump != null) {
          _selection.jumpTo(jump);
          _scrollToCurrent();
        }
        final missing = range.missingBookPages;
        final ambiguous = range.ambiguousBookPages;
        if (missing.isNotEmpty || ambiguous.isNotEmpty) {
          final messages = [
            if (missing.isNotEmpty) '누락된 책 쪽수 ${_shortList(missing)}',
            if (ambiguous.isNotEmpty) '중복 책 쪽수 ${_shortList(ambiguous.keys)}',
          ];
          throw FormatException(
            '${messages.join(' · ')}. PDF를 이동해 쪽수를 보정해주세요.',
          );
        }
        if (range.pdfPages.length > _selection.available) {
          throw FormatException('최대 ${_selection.available}페이지까지 첨부할 수 있어요.');
        }
        if (range.needsConfirmation && !await _confirmBookRange(range)) return;
        pages = range.pdfPages;
      }
      if (!mounted) return;
      _selection.applyResolvedBookRange(first, last, pages);
      _numbers.text = _selection.numbers;
      _selection.jumpTo(jump ?? pages.first);
      setState(() => _bookApplied = true);
      _scrollToCurrent();
    } catch (e) {
      if (mounted) {
        setState(() => _actionError = _message(e, '책 페이지를 찾지 못했어요. 선택은 유지돼요.'));
      }
    } finally {
      if (mounted) setState(() => _mapping = false);
    }
  }

  String _shortList(Iterable<int> pages) =>
      '${pages.take(12).join(', ')}${pages.length > 12 ? ' 외 ${pages.length - 12}쪽' : ''}';

  Future<bool> _confirmBookRange(TextbookRange range) async =>
      await showDialog<bool>(
        context: context,
        builder: (dialog) => AppAlertDialog(
          title: const Text('매핑된 PDF 페이지 확인'),
          content: Text(
            'PDF ${range.pdfPages.join(', ')}쪽을 적용할까요?\n'
            '불연속 구간은 사이의 면을 건너뛰며 펼침면은 PDF 한 면 전체가 첨부돼요.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialog, false),
              child: const Text('검토 계속'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(dialog, true),
              child: const Text('이 범위 적용'),
            ),
          ],
        ),
      ) ??
      false;

  Future<void> _editBookPage() async {
    final api = _bookApi;
    final id = _mappingFileId;
    if (_locked || api == null || id == null || _bookMapping == null) return;
    final page = _selection.currentPage;
    final row = _bookMapping!.pages[page - 1];
    var value = row.bookPages.join(', ');
    final result = await showDialog<({List<int>? books})>(
      context: context,
      builder: (dialog) => StatefulBuilder(
        builder: (context, refresh) {
          final parts = value
              .split(',')
              .map((part) => int.tryParse(part.trim()))
              .toList();
          final valid =
              parts.length <= 2 &&
              parts.every((n) => n != null && n >= 1 && n <= 9999) &&
              parts.toSet().length == parts.length;
          return AppAlertDialog(
            title: Text('PDF $page쪽의 책 쪽수'),
            content: TextFormField(
              initialValue: value,
              keyboardType: TextInputType.text,
              decoration: const InputDecoration(
                labelText: '책 쪽수',
                helperText: '펼침면은 쉼표로 구분',
              ),
              onChanged: (text) => refresh(() => value = text),
            ),
            actions: [
              if (row.manual)
                TextButton(
                  onPressed: () => Navigator.pop(dialog, (books: null)),
                  child: const Text('보정 삭제'),
                ),
              TextButton(
                onPressed: () => Navigator.pop(dialog, (books: <int>[])),
                child: const Text('쪽수 없음'),
              ),
              TextButton(
                onPressed: valid
                    ? () => Navigator.pop(dialog, (
                        books: parts.cast<int>()..sort(),
                      ))
                    : null,
                child: const Text('쪽수 저장'),
              ),
            ],
          );
        },
      ),
    );
    if (!mounted || result == null) return;
    setState(() {
      _mapping = true;
      _bookApplied = false;
      _actionError = null;
    });
    try {
      await api.correct(id, page, result.books);
      final mapping = await api.mapping(id);
      if (mounted) setState(() => _bookMapping = mapping);
    } catch (error) {
      if (mounted) {
        setState(
          () => _actionError = _message(error, '보정 결과를 확인하지 못했어요. 다시 조회해주세요.'),
        );
      }
    } finally {
      if (mounted) setState(() => _mapping = false);
    }
  }

  Future<void> _attach() async {
    final selection = _attachmentSelection;
    final limits = _limits;
    if (_locked ||
        selection == null ||
        limits == null ||
        widget.repository == null) {
      return;
    }
    FocusScope.of(context).unfocus();
    setState(() {
      _busy = true;
      _actionError = null;
    });
    try {
      final result = await widget.repository!.extract(
        source: widget.source,
        selection: selection,
        // A book range has already been resolved into actual PDF indexes.
        mode: selection.isContinuous
            ? PdfSelectionMode.range
            : PdfSelectionMode.individual,
        limits: limits,
        attachedPages: widget.attachedPages,
      );
      if (mounted) Navigator.pop(context, result);
    } catch (e) {
      if (mounted) {
        setState(
          () =>
              _actionError = _message(e, '페이지를 추출하지 못했어요. 같은 선택으로 다시 시도해주세요.'),
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !_busy,
    child: Scaffold(
      backgroundColor: AppColors.background,
      body: SafeArea(
        child: Center(
          child: SizedBox(
            width: 390,
            child: DefaultTextStyle.merge(
              style: const TextStyle(height: 1.5, letterSpacing: 0),
              child: LayoutBuilder(
                builder: (context, box) {
                  final compact =
                      box.maxHeight < 570 ||
                      MediaQuery.textScalerOf(context).scale(14) > 20;
                  final headerContent = B3Header(
                    title: 'PDF 페이지 선택',
                    titleFontSize: 22,
                    onBack: _busy ? () {} : () => Navigator.pop(context),
                  );
                  final header = compact
                      ? headerContent
                      : SizedBox(height: 64, child: headerContent);
                  final filename = Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 16,
                      vertical: 6,
                    ),
                    child: Text(
                      '${widget.source.name} · PDF ${widget.totalPages}페이지',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 12,
                        color: AppColors.muted,
                      ),
                    ),
                  );
                  if (compact) {
                    return SingleChildScrollView(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          header,
                          filename,
                          SizedBox(height: 320, child: _upper()),
                          SizedBox(height: 320, child: _lower()),
                          _footer(),
                        ],
                      ),
                    );
                  }
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      header,
                      filename,
                      Expanded(
                        child: Column(
                          children: [
                            Expanded(flex: 55, child: _upper()),
                            Expanded(flex: 45, child: _lower()),
                          ],
                        ),
                      ),
                      _footer(),
                    ],
                  );
                },
              ),
            ),
          ),
        ),
      ),
    ),
  );

  Widget _upper() => Padding(
    padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
    child: Column(
      children: [
        LayoutBuilder(
          builder: (context, box) {
            final narrow = box.maxWidth < 340;
            final gap = narrow ? 4.0 : 8.0;
            Widget arrow(bool next) => SizedBox(
              width: narrow ? 44 : 48,
              height: 48,
              child: _outline(
                label: next ? '다음 PDF 페이지' : '이전 PDF 페이지',
                onTap:
                    _locked ||
                        (next
                            ? _selection.currentPage == widget.totalPages
                            : _selection.currentPage == 1)
                    ? null
                    : () => _jump(_selection.currentPage + (next ? 1 : -1)),
                child: Transform.rotate(
                  angle: next ? 0 : math.pi,
                  child: const B3Icon('pdf-chevron', size: 18),
                ),
              ),
            );
            return Row(
              children: [
                SizedBox(
                  width: narrow ? 84 : 100,
                  height: 48,
                  child: _outline(
                    label: '페이지 이동',
                    onTap: _locked ? null : _jumpDialog,
                    child: const FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text('페이지 이동', style: TextStyle(fontSize: 14)),
                    ),
                  ),
                ),
                SizedBox(width: gap),
                arrow(false),
                SizedBox(width: gap),
                Expanded(
                  child: Semantics(
                    label:
                        '현재 PDF ${_selection.currentPage}, 전체 ${widget.totalPages}페이지',
                    child: FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Row(
                        children: [
                          Text(
                            '${_selection.currentPage} / ${widget.totalPages}',
                            style: const TextStyle(
                              fontSize: 18,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          const Text(
                            ' 페이지',
                            style: TextStyle(
                              fontSize: 12,
                              color: AppColors.muted,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
                SizedBox(width: gap),
                arrow(true),
              ],
            );
          },
        ),
        const SizedBox(height: 12),
        Expanded(
          child: _loadingPreview
              ? const Center(child: CircularProgressIndicator())
              : _preview == null
              ? _previewFailure()
              : InteractiveViewer(
                  minScale: 1,
                  maxScale: 4,
                  child: _PdfImage(
                    key: ValueKey(
                      'preview-${_selection.currentPage}-$_previewGeneration',
                    ),
                    preview: _preview!,
                    page: _selection.currentPage,
                    width: 1000,
                    error: _previewFailure,
                  ),
                ),
        ),
      ],
    ),
  );

  Widget _previewFailure() => B3Card(
    radius: 12,
    borderWidth: 1,
    child: SingleChildScrollView(
      child: b3Stack([
        const Text(
          '미리보기를 표시하지 못했어요.',
          style: TextStyle(fontWeight: FontWeight.w700, fontSize: 18),
        ),
        const Text('PDF 페이지 번호로 계속 선택할 수 있어요.', style: TextStyle(fontSize: 14)),
        OutlinedButton(
          onPressed: _locked ? null : _loadPreview,
          child: const Text('다시 불러오기'),
        ),
      ]),
    ),
  );

  Widget _lower() => Container(
    width: double.infinity,
    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
    decoration: const BoxDecoration(
      color: Colors.white,
      border: Border.symmetric(horizontal: BorderSide(color: AppColors.border)),
    ),
    child: Column(
      children: [
        Row(
          children: [
            for (final mode in PdfSelectionMode.values) ...[
              if (mode.index != 0) const SizedBox(width: 4),
              Expanded(
                child: SizedBox(
                  height: 44,
                  child: _outline(
                    label: ['페이지 번호', '시작·끝', '개별 선택'][mode.index],
                    selected: _selection.mode == mode,
                    onTap: _locked ? null : () => _switch(mode),
                    child: FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text(
                        ['페이지 번호', '시작·끝', '개별 선택'][mode.index],
                        style: const TextStyle(fontSize: 14),
                      ),
                    ),
                  ),
                ),
              ),
            ],
          ],
        ),
        const SizedBox(height: 8),
        Expanded(
          child: _selection.mode == PdfSelectionMode.individual && !_busy
              ? _individual()
              : SingleChildScrollView(child: _form()),
        ),
      ],
    ),
  );

  Widget _form() {
    if (_busy) {
      return _notice(
        '선택한 ${_selection.selectedPages!.length}페이지를 준비하고 있어요.\n처리가 끝나면 첨부 목록으로 돌아가요.',
        soft: true,
      );
    }
    return b3Stack([
      if (_selection.mode == PdfSelectionMode.numbers) ...[
        _field('첨부할 PDF 페이지 번호', _numbers, const Key('pdf-number-input'), (
          value,
        ) {
          _selection.setNumbers(value);
          setState(() => _actionError = null);
        }),
        b3Caption('여러 페이지는 쉼표로 구분해요. 예: 2, 7, 11'),
        if (_selection.selectedPages?.isNotEmpty ?? false)
          _notice(
            '${_pageList()}페이지 선택됨\n입력 순서와 관계없이 원본 순서로 첨부해요.',
            soft: _selection.error == null,
          ),
      ] else ...[
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: _field(
                '시작 책 페이지',
                _first,
                const Key('pdf-book-first'),
                (_) => setState(() {
                  _bookApplied = false;
                  _actionError = null;
                }),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: _field(
                '끝 책 페이지',
                _last,
                const Key('pdf-book-last'),
                (_) => setState(() {
                  _bookApplied = false;
                  _actionError = null;
                }),
              ),
            ),
          ],
        ),
        b3Caption(
          '책에 인쇄된 페이지 번호를 입력해주세요.\nPDF 순서와 다를 수 있어요.\n범위 적용 전까지 현재 선택은 유지돼요.',
        ),
        OutlinedButton(
          key: const Key('pdf-book-apply'),
          onPressed: _locked || _first.text.isEmpty || _last.text.isEmpty
              ? null
              : () => _applyBookRange(),
          child: Text(_mapping ? '책 페이지 찾는 중…' : '범위 적용'),
        ),
        if (_bookMapping case final mapping?) ...[
          Text(
            'PDF ${_selection.currentPage}쪽 · 책 '
            '${mapping.pages[_selection.currentPage - 1].bookPages.join(', ').isEmpty ? '쪽수 미확인' : mapping.pages[_selection.currentPage - 1].bookPages.join(', ')}',
          ),
          TextButton(
            onPressed: _locked ? null : _editBookPage,
            child: const Text('현재 쪽수 보정'),
          ),
        ],
        if (_mappingFailed)
          TextButton(
            onPressed: _locked || _first.text.isEmpty || _last.text.isEmpty
                ? null
                : () => _applyBookRange(retry: true),
            child: const Text('교재 분석 다시 시도'),
          ),
      ],
      if (_selection.error != null &&
          (_selection.selectedPages?.isNotEmpty ?? _numbers.text.isNotEmpty))
        _notice(_selection.error!),
      if (_actionError != null) _notice(_actionError!),
    ], spacing: 8);
  }

  Widget _individual() => LayoutBuilder(
    builder: (context, box) {
      Widget strip() {
        final selected = _selection.selectedPages ?? [];
        final count = _selectedOnly ? selected.length : widget.totalPages;
        if (count == 0) {
          return Center(child: b3Caption('선택한 페이지가 없어요. 전체 목록에서 선택해주세요.'));
        }
        return ScrollConfiguration(
          behavior: const _PdfScrollBehavior(),
          child: ListView.builder(
            key: const Key('pdf-page-strip'),
            controller: _strip,
            scrollDirection: Axis.horizontal,
            itemExtent: 124,
            itemCount: count,
            itemBuilder: (context, index) {
              final page = _selectedOnly ? selected[index] : index + 1;
              return Padding(
                padding: const EdgeInsets.only(right: 8),
                child: _PdfThumbnail(
                  page: page,
                  selected: selected.contains(page),
                  current: page == _selection.currentPage,
                  preview: _preview,
                  generation: _previewGeneration,
                  onView: _locked ? null : () => _jump(page),
                  onSelect: _locked
                      ? null
                      : () {
                          _selection.toggle(page);
                          _numbers.text = _selection.numbers;
                          setState(() => _actionError = null);
                        },
                ),
              );
            },
          ),
        );
      }

      final tools = Container(
        constraints: const BoxConstraints(minHeight: 44),
        child: Row(
          children: [
            Expanded(
              child: b3Caption(_selectedOnly ? '선택한 페이지만 표시' : '좌우로 넘겨 선택해요.'),
            ),
            TextButton(
              key: const Key('pdf-selected-only'),
              onPressed: _locked
                  ? null
                  : () {
                      setState(() => _selectedOnly = !_selectedOnly);
                      _scrollToCurrent();
                    },
              child: Text(
                _selectedOnly
                    ? '전체 ${widget.totalPages} 보기'
                    : '선택한 ${_selection.selectedPages?.length ?? 0}만 보기',
                style: const TextStyle(fontSize: 12),
              ),
            ),
          ],
        ),
      );
      final errors =
          _actionError ??
          (_selection.selectedPages?.isNotEmpty == true
              ? _selection.error
              : null);
      final largeText = MediaQuery.textScalerOf(context).scale(12) > 18;
      if (box.maxHeight < 200 || errors != null || largeText) {
        return SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              tools,
              if (errors != null) _notice(errors),
              SizedBox(height: largeText ? 220 : 152, child: strip()),
            ],
          ),
        );
      }
      return Column(
        children: [
          tools,
          const SizedBox(height: 8),
          Expanded(child: strip()),
        ],
      );
    },
  );

  String _pageList() {
    final pages = _selection.selectedPages ?? [];
    return pages.length > 6
        ? '${pages.take(6).join(' · ')} 외 ${pages.length - 6}개'
        : pages.join(' · ');
  }

  Widget _footer() {
    final pages = _selection.selectedPages ?? [];
    final canAttach =
        !_locked &&
        !_loadingLimits &&
        _limits != null &&
        _attachmentSelection != null;
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        spacing: 4,
        children: [
          if (_capabilityError != null)
            Row(
              children: [
                Expanded(child: b3Caption(_capabilityError!)),
                TextButton(
                  onPressed: _locked ? null : _loadLimits,
                  child: const Text('재시도'),
                ),
              ],
            ),
          Text(
            _busy
                ? '추출 중 · 선택과 기존 첨부 유지'
                : pages.length > _selection.available
                ? '${pages.length} / ${_selection.available}페이지 · 선택 한도 초과'
                : '${pages.length}페이지 선택${pages.isEmpty ? '' : ' · ${_pageList()}페이지'}',
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(fontSize: 12, color: AppColors.muted),
          ),
          B3Button(
            key: const Key('pdf-attach'),
            label: _busy
                ? '페이지 준비 중'
                : _loadingLimits
                ? '연결 확인 중…'
                : '선택한 ${pages.length}페이지 첨부',
            onPressed: canAttach ? _attach : null,
          ),
          b3Caption(
            '기존 ${widget.attachedPages}페이지 포함 · 최대 ${_selection.available}페이지 선택 가능',
          ),
        ],
      ),
    );
  }

  Widget _field(
    String label,
    TextEditingController controller,
    Key key,
    ValueChanged<String> onChanged,
  ) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
    decoration: BoxDecoration(
      color: Colors.white,
      border: Border.all(color: AppColors.border),
      borderRadius: BorderRadius.circular(16),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 6,
      children: [
        Text(
          label,
          style: const TextStyle(fontSize: 14, color: AppColors.muted),
        ),
        TextField(
          key: key,
          controller: controller,
          enabled: !_locked,
          keyboardType: key == const Key('pdf-number-input')
              ? TextInputType.text
              : TextInputType.number,
          textInputAction: TextInputAction.done,
          style: const TextStyle(fontSize: 14),
          decoration: const InputDecoration(
            border: InputBorder.none,
            enabledBorder: InputBorder.none,
            focusedBorder: InputBorder.none,
            isDense: true,
            contentPadding: EdgeInsets.zero,
            hintText: '입력',
          ),
          onChanged: onChanged,
        ),
      ],
    ),
  );

  Widget _notice(String message, {bool soft = false}) => Container(
    width: double.infinity,
    padding: const EdgeInsets.all(12),
    decoration: BoxDecoration(
      color: soft ? AppColors.selected : AppColors.warm,
      borderRadius: BorderRadius.circular(12),
    ),
    child: Text(message, style: const TextStyle(fontSize: 12, height: 1.5)),
  );

  Widget _outline({
    required String label,
    required Widget child,
    required VoidCallback? onTap,
    bool selected = false,
  }) => Semantics(
    button: true,
    label: label,
    selected: selected,
    child: Material(
      color: selected ? AppColors.selected : Colors.white,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: BorderSide(color: selected ? AppColors.accent : AppColors.border),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Center(child: child),
      ),
    ),
  );
}

class _PdfThumbnail extends StatelessWidget {
  const _PdfThumbnail({
    required this.page,
    required this.selected,
    required this.current,
    required this.preview,
    required this.generation,
    required this.onView,
    required this.onSelect,
  });
  final int page, generation;
  final bool selected, current;
  final PdfPreviewSession? preview;
  final VoidCallback? onView, onSelect;
  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(4),
    decoration: BoxDecoration(
      color: current ? AppColors.selected : null,
      borderRadius: BorderRadius.circular(12),
    ),
    child: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        SizedBox(
          height: 92,
          child: Stack(
            children: [
              Positioned.fill(
                child: Semantics(
                  button: true,
                  label: 'PDF $page페이지 미리보기',
                  child: GestureDetector(
                    key: ValueKey('pdf-view-$page'),
                    onTap: onView,
                    child: Container(
                      decoration: BoxDecoration(
                        color: Colors.white,
                        borderRadius: BorderRadius.circular(12),
                        border: Border.all(
                          color: selected ? AppColors.accent : AppColors.border,
                          width: selected ? 2 : 1,
                        ),
                      ),
                      clipBehavior: Clip.antiAlias,
                      child: preview == null
                          ? const Center(
                              child: Icon(
                                Icons.picture_as_pdf_outlined,
                                color: AppColors.muted,
                              ),
                            )
                          : _PdfImage(
                              key: ValueKey('thumb-$page-$generation'),
                              preview: preview!,
                              page: page,
                              width: 200,
                              error: () => const Center(
                                child: Icon(
                                  Icons.picture_as_pdf_outlined,
                                  color: AppColors.muted,
                                ),
                              ),
                            ),
                    ),
                  ),
                ),
              ),
              Positioned(
                right: 0,
                top: 0,
                child: Semantics(
                  label: 'PDF $page페이지 ${selected ? '선택 해제' : '첨부 선택'}',
                  toggled: selected,
                  button: true,
                  child: InkResponse(
                    key: ValueKey('pdf-toggle-$page'),
                    onTap: onSelect,
                    child: SizedBox(
                      width: 44,
                      height: 44,
                      child: Center(
                        child: Container(
                          width: 24,
                          height: 24,
                          decoration: BoxDecoration(
                            color: selected ? AppColors.accent : Colors.white,
                            shape: BoxShape.circle,
                            border: Border.all(
                              color: selected
                                  ? AppColors.accent
                                  : AppColors.muted,
                            ),
                          ),
                          child: selected
                              ? const Center(
                                  child: B3Icon('pdf-check', size: 16),
                                )
                              : null,
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 4),
        Text(
          '$page페이지',
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(
            fontSize: 12,
            color: selected ? AppColors.accent : AppColors.muted,
          ),
        ),
        if (current)
          const Padding(
            padding: EdgeInsets.only(top: 4),
            child: FittedBox(
              fit: BoxFit.scaleDown,
              child: Text(
                '지금 보는 페이지',
                style: TextStyle(fontSize: 12, color: AppColors.accent),
              ),
            ),
          ),
      ],
    ),
  );
}

class _PdfImage extends StatefulWidget {
  const _PdfImage({
    super.key,
    required this.preview,
    required this.page,
    required this.width,
    required this.error,
  });
  final PdfPreviewSession preview;
  final int page, width;
  final Widget Function() error;
  @override
  State<_PdfImage> createState() => _PdfImageState();
}

class _PdfImageState extends State<_PdfImage> {
  late final Future<Uint8List> _image = widget.preview.render(
    widget.page,
    width: widget.width,
  );
  @override
  Widget build(BuildContext context) => FutureBuilder<Uint8List>(
    future: _image,
    builder: (context, snapshot) => snapshot.hasError
        ? widget.error()
        : snapshot.hasData
        ? Image.memory(
            snapshot.data!,
            fit: BoxFit.contain,
            gaplessPlayback: true,
            errorBuilder: (_, _, _) => widget.error(),
          )
        : const Center(
            child: SizedBox.square(
              dimension: 20,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
          ),
  );
}

class _PdfScrollBehavior extends MaterialScrollBehavior {
  const _PdfScrollBehavior();
  @override
  Set<PointerDeviceKind> get dragDevices => PointerDeviceKind.values.toSet();
}
