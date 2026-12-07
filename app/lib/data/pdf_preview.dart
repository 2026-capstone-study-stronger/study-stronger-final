import 'dart:typed_data';
import 'dart:ui' as ui;
import 'dart:math' as math;

import 'package:pdfrx/pdfrx.dart';

import '../models/submission.dart';

/// Local rendering only. Opening or browsing a document never uploads it.
abstract class PdfPreviewSession {
  int get pageCount;
  Future<Uint8List> render(int page, {required int width});
  Future<void> dispose();
}

typedef PdfPreviewLoader = Future<PdfPreviewSession> Function(StudyAttachment);

class LocalPdfPreview implements PdfPreviewSession {
  LocalPdfPreview._(this._document);
  final PdfDocument _document;
  final _cache = <String, Future<Uint8List>>{};
  Future<void> _queue = Future.value();
  bool _closed = false;

  static Future<PdfPreviewSession> open(StudyAttachment source) async {
    await pdfrxFlutterInitialize();
    final document = await PdfDocument.openData(
      Uint8List.fromList(source.bytes),
      sourceName: source.id,
      allowDataOwnershipTransfer: false,
    );
    return LocalPdfPreview._(document);
  }

  @override
  int get pageCount => _document.pages.length;

  @override
  Future<Uint8List> render(int page, {required int width}) {
    if (_closed || page < 1 || page > pageCount) {
      return Future.error(StateError('PDF preview unavailable'));
    }
    final pixels = width.clamp(100, 1200);
    final key = '$page:$pixels';
    final cached = _cache.remove(key);
    if (cached != null) {
      _cache[key] = cached;
      return cached;
    }
    // Serialize expensive renders, bound the cache, and retain only PNG bytes.
    final result = _queue.then((_) async {
      if (_closed) throw StateError('PDF preview closed');
      final source = _document.pages[page - 1];
      if (!source.width.isFinite ||
          !source.height.isFinite ||
          source.width <= 0 ||
          source.height <= 0) {
        throw StateError('Invalid PDF page size');
      }
      final scale = math.min(
        pixels / source.width,
        1800 / math.max(source.width, source.height),
      );
      final image = await source.render(
        fullWidth: source.width * scale,
        fullHeight: source.height * scale,
      );
      if (image == null) throw StateError('PDF rendering failed');
      ui.Image? decoded;
      try {
        decoded = await image.createImage();
        final png = await decoded.toByteData(format: ui.ImageByteFormat.png);
        if (png == null) throw StateError('PDF rendering failed');
        return png.buffer.asUint8List(png.offsetInBytes, png.lengthInBytes);
      } finally {
        decoded?.dispose();
        image.dispose();
      }
    });
    _queue = result.then<void>((_) {}, onError: (Object _) {});
    _cache[key] = result;
    if (_cache.length > 24) _cache.remove(_cache.keys.first);
    result.then<void>((_) {}, onError: (Object _) => _cache.remove(key));
    return result;
  }

  @override
  Future<void> dispose() async {
    if (_closed) return;
    _closed = true;
    await _queue;
    _cache.clear();
    await _document.dispose();
  }
}
