import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/data/pdf_preview.dart';
import 'package:study_stronger/data/pdf_selection_repository.dart';
import 'package:study_stronger/features/submissions/pdf_selection_page.dart';
import 'package:study_stronger/models/pdf_selection.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/theme/app_theme.dart';

import 'pdf_fixture.dart';

const _limits = PdfSelectionCapabilities(
  rangeAvailable: true,
  pageSelectionAvailable: true,
  maxSourcePages: 400,
  maxSourceBytes: 10485760,
  maxRangePages: 20,
  maxSubmissionPages: 20,
);

class _Preview implements PdfPreviewSession {
  final requests = <int>[];
  bool closed = false;
  @override
  int get pageCount => 400;
  @override
  Future<Uint8List> render(int page, {required int width}) async {
    requests.add(page);
    return base64Decode(
      'iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAIAAAB7QOjdAAAAD0lEQVR4nGNU1rdlYGAAAAK/AJGRIf66AAAAAElFTkSuQmCC',
    );
  }

  @override
  Future<void> dispose() async {
    closed = true;
  }
}

class _Repository extends PdfSelectionRepository {
  int writes = 0, mappings = 0;
  bool fail = false;
  List<int>? mapped, sent;
  Completer<StudyAttachment>? pending;
  @override
  Future<PdfSelectionCapabilities> capabilities() async => _limits;
  @override
  Future<List<int>> resolveBookRange({
    required StudyAttachment source,
    required String first,
    required String last,
  }) {
    mappings++;
    expect(first, '101');
    expect(last, '102');
    return mapped == null
        ? super.resolveBookRange(source: source, first: first, last: last)
        : Future.value(mapped!);
  }

  @override
  Future<StudyAttachment> extract({
    required StudyAttachment source,
    required PdfPageSelection selection,
    required PdfSelectionMode mode,
    required PdfSelectionCapabilities limits,
    required int attachedPages,
  }) async {
    writes++;
    sent = selection.pages;
    if (fail) {
      throw const ApiFailure(ApiFailureKind.network, '추출 실패 · 선택은 유지돼요.');
    }
    if (pending != null) return pending!.future;
    return StudyAttachment(
      id: 'extracted',
      name: selection.filename(source.name),
      bytes: samplePdf(pages: selection.pages.length),
    );
  }
}

Future<void> _show(
  WidgetTester tester,
  _Repository repository,
  _Preview preview, {
  double scale = 1,
  bool previewFails = false,
  ValueChanged<StudyAttachment?>? result,
}) async {
  await tester.pumpWidget(
    MaterialApp(
      theme: AppTheme.light,
      builder: (context, child) => MediaQuery(
        data: MediaQuery.of(context)
            .copyWith(textScaler: TextScaler.linear(scale)),
        child: child!,
      ),
      home: Builder(
        builder: (context) => Scaffold(
          body: TextButton(
            child: const Text('PDF 열기'),
            onPressed: () async {
              final value = await Navigator.push<StudyAttachment>(
                context,
                MaterialPageRoute(
                  builder: (_) => PdfSelectionPage(
                    source: StudyAttachment(
                      id: 'source',
                      name: 'notes.pdf',
                      bytes: samplePdf(pages: 400),
                    ),
                    totalPages: 400,
                    attachedPages: 3,
                    repository: repository,
                    previewLoader: (_) async {
                      if (previewFails) throw StateError('render unavailable');
                      return preview;
                    },
                  ),
                ),
              );
              result?.call(value);
            },
          ),
        ),
      ),
    ),
  );
  await tester.tap(find.text('PDF 열기'));
  await tester.pumpAndSettle();
}

Future<void> _press(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<void> _jump(WidgetTester tester, String value) async {
  await _press(tester, find.text('페이지 이동'));
  await tester.enterText(find.byKey(const Key('pdf-jump-input')), value);
  await _press(tester, find.text('이동'));
  await tester.pump(const Duration(milliseconds: 500));
  await tester.pumpAndSettle();
}

void main() {
  setUp(() {});
  testWidgets(
    '400-page browse, separate selection, jump and retry keep chosen pages',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(390, 844));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final repository = _Repository(), preview = _Preview();
      StudyAttachment? result;
      await _show(
        tester,
        repository,
        preview,
        result: (value) => result = value,
      );
      await tester.enterText(
        find.byKey(const Key('pdf-number-input')),
        '2, 7, 11',
      );
      await tester.pumpAndSettle();
      await _press(tester, find.text('개별 선택'));
      expect(preview.requests.length, lessThan(25));
      expect(repository.writes, 0);
      await _jump(tester, '7');
      await _press(tester, find.byKey(const ValueKey('pdf-view-8')));
      expect(find.text('8 / 400'), findsOneWidget);
      expect(find.text('선택한 3페이지 첨부'), findsOneWidget);
      await _press(tester, find.byKey(const ValueKey('pdf-toggle-8')));
      expect(find.text('선택한 4페이지 첨부'), findsOneWidget);
      await _press(tester, find.byKey(const Key('pdf-selected-only')));
      expect(find.text('전체 400 보기'), findsOneWidget);
      await _jump(tester, '384');
      expect(find.text('384 / 400'), findsOneWidget);
      expect(find.byKey(const ValueKey('pdf-view-384')), findsOneWidget);
      expect(find.text('선택한 4페이지 첨부'), findsOneWidget);
      repository.fail = true;
      await _press(tester, find.byKey(const Key('pdf-attach')));
      expect(find.text('추출 실패 · 선택은 유지돼요.'), findsOneWidget);
      expect(repository.sent, [2, 7, 8, 11]);
      repository.fail = false;
      await _press(tester, find.byKey(const Key('pdf-attach')));
      expect(repository.writes, 2);
      expect(result?.name, 'notes_2-7-8-11.pdf');
      expect(preview.closed, isTrue);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'book range waits for mapper; actual extraction uses resolved PDF indexes',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(390, 844));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final repository = _Repository();
      await _show(tester, repository, _Preview());
      await tester.enterText(find.byKey(const Key('pdf-number-input')), '2');
      await _press(tester, find.text('시작·끝'));
      expect(find.text('선택한 1페이지 첨부'), findsOneWidget);
      await tester.enterText(find.byKey(const Key('pdf-book-first')), '101');
      await tester.enterText(find.byKey(const Key('pdf-book-last')), '102');
      await _press(tester, find.byKey(const Key('pdf-book-apply')));
      expect(find.textContaining('책 페이지 연결 준비 중'), findsOneWidget);
      expect(find.text('선택한 1페이지 첨부'), findsOneWidget);
      expect(repository.writes, 0);
      repository.mapped = [4, 5];
      await _press(tester, find.byKey(const Key('pdf-book-apply')));
      expect(find.text('4 / 400'), findsOneWidget);
      expect(find.text('선택한 2페이지 첨부'), findsOneWidget);
      await _press(tester, find.byKey(const Key('pdf-attach')));
      expect(repository.sent, [4, 5]);
      expect(repository.mappings, 2);
    },
  );

  testWidgets(
    'preview failure does not block valid number selection; over limit cannot write',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(390, 844));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final repository = _Repository();
      await _show(tester, repository, _Preview(), previewFails: true);
      expect(find.text('미리보기를 표시하지 못했어요.'), findsOneWidget);
      await tester.enterText(
        find.byKey(const Key('pdf-number-input')),
        List.generate(18, (i) => i + 1).join(','),
      );
      await tester.pumpAndSettle();
      expect(find.textContaining('선택 한도 초과'), findsOneWidget);
      await _press(tester, find.byKey(const Key('pdf-attach')));
      expect(repository.writes, 0);
      await tester.enterText(find.byKey(const Key('pdf-number-input')), '2, 7');
      await _press(tester, find.byKey(const Key('pdf-attach')));
      expect(repository.sent, [2, 7]);
    },
  );

  testWidgets(
    'single in-flight extraction and cancel leave no duplicate result',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(390, 844));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final repository = _Repository()..pending = Completer<StudyAttachment>();
      await _show(tester, repository, _Preview());
      await tester.enterText(find.byKey(const Key('pdf-number-input')), '7');
      await _press(tester, find.byKey(const Key('pdf-attach')));
      await _press(tester, find.byKey(const Key('pdf-attach')));
      expect(repository.writes, 1);
      expect(find.text('페이지 준비 중'), findsOneWidget);
      repository.pending!.complete(
        StudyAttachment(id: 'ready', name: 'one.pdf', bytes: samplePdf()),
      );
      await tester.pumpAndSettle();
      expect(find.text('PDF 열기'), findsOneWidget);
    },
  );

  testWidgets(
    '320px, double text and keyboard remain scrollable without overflow',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 568));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await _show(tester, _Repository(), _Preview(), scale: 2);
      await _press(tester, find.text('개별 선택'));
      expect(tester.takeException(), isNull);
      await _press(tester, find.text('시작·끝'));
      await tester.enterText(find.byKey(const Key('pdf-book-first')), '101');
      tester.view.viewInsets = const FakeViewPadding(bottom: 240);
      addTearDown(tester.view.resetViewInsets);
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.byKey(const Key('pdf-book-last')));
      expect(tester.takeException(), isNull);
    },
  );
}
