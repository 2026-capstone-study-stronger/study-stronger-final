import 'package:file_selector/file_selector.dart';
import 'package:dart_pdf_reader/dart_pdf_reader.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_file_dialog/flutter_file_dialog.dart';

import '../models/submission.dart';

class AttachmentService {
  AttachmentService({this.allowSourcePdf = false});
  final bool allowSourcePdf;
  static const maxPages = 20;
  static const maxSourcePdfPages = 400;
  static const maxFiles = maxPages;
  static final _pageCounts = Expando<int>();
  static const maxBytes = 10 * 1024 * 1024;
  static const types = XTypeGroup(
    label: '사진·PDF',
    extensions: ['jpg', 'jpeg', 'png', 'pdf'],
    mimeTypes: ['image/jpeg', 'image/png', 'application/pdf'],
    uniformTypeIdentifiers: ['public.jpeg', 'public.png', 'com.adobe.pdf'],
  );

  static void validateFiles(List<StudyAttachment> files) {
    if (files.isEmpty) throw const FormatException('사진이나 PDF를 1개 이상 첨부해주세요.');
    if (files.length > maxFiles) {
      throw const FormatException('사진과 PDF를 합쳐 20쪽까지 제출할 수 있어요.');
    }
    for (final file in files) {
      if (![
        'jpg',
        'jpeg',
        'png',
        'pdf',
      ].contains(file.name.split('.').last.toLowerCase())) {
        throw const FormatException('JPG, JPEG, PNG, PDF 파일만 선택할 수 있어요.');
      }
      if (file.bytes.isEmpty || file.bytes.length > maxBytes) {
        throw const FormatException('빈 파일은 첨부할 수 없으며 파일당 10MB까지 지원해요.');
      }
    }
  }

  static Future<int> countPages(StudyAttachment file) async =>
      file.isPdf ? inspectPdfPages(file) : 1;

  static int? knownPages(StudyAttachment file) =>
      file.isPdf ? _pageCounts[file] : 1;

  /// Inspect the original locally before the user confirms extraction. The
  /// submission's 20-page cap applies to the selected output, not this source.
  static Future<int> inspectPdfPages(StudyAttachment file) async {
    validateFiles([file]);
    if (!file.isPdf) throw const FormatException('PDF 파일을 선택해주세요.');
    if (_pageCounts[file] case final int count) return count;
    try {
      final count = await (() async {
        final doc = await PDFParser(ByteStream(file.bytes)).parse();
        return (await (await doc.catalog).getPages()).pageCount;
      })().timeout(const Duration(seconds: 8));
      if (count < 1) throw const FormatException();
      _pageCounts[file] = count;
      return count;
    } catch (_) {
      throw const FormatException('PDF를 읽지 못했어요. 암호 없는 정상 PDF로 다시 선택해주세요.');
    }
  }

  static Future<int> validatePageLimit(List<StudyAttachment> files) async {
    validateFiles(files);
    var total = 0;
    for (final file in files) {
      var pages = knownPages(file);
      if (pages == null) {
        try {
          final doc = await PDFParser(ByteStream(file.bytes))
              .parse()
              .timeout(const Duration(seconds: 8));
          final catalog = await doc.catalog;
          pages = (await catalog.getPages()).pageCount;
          if (pages < 1) throw const FormatException();
          _pageCounts[file] = pages;
        } catch (_) {
          throw FormatException(
            '${file.name}: PDF 쪽 수를 확인하지 못했어요. 암호 없는 정상 PDF로 다시 선택해주세요.',
          );
        }
      }
      total += pages;
      if (total > maxPages) {
        throw const FormatException(
          '사진과 PDF를 합쳐 20쪽까지 제출할 수 있어요. PDF는 전체 쪽 수로 계산해요.',
        );
      }
    }
    return total;
  }

  Future<List<StudyAttachment>> pick() async {
    final files = await openFiles(acceptedTypeGroups: [types]);
    if (files.length > maxFiles) {
      throw const FormatException('한 번에 파일을 20개까지 선택해주세요.');
    }
    final result = <StudyAttachment>[];
    for (final file in files) {
      final extension = file.name.split('.').last.toLowerCase();
      if (!['jpg', 'jpeg', 'png', 'pdf'].contains(extension)) {
        throw const FormatException('JPG, JPEG, PNG, PDF 파일만 선택할 수 있어요.');
      }
      final length = await file.length();
      if (length == 0 || length > maxBytes) {
        throw const FormatException('빈 파일은 첨부할 수 없으며 파일당 10MB까지 지원해요.');
      }
      result.add(
        StudyAttachment(
          id: 'attachment-${DateTime.now().microsecondsSinceEpoch}-${result.length}',
          name: file.name,
          bytes: await file.readAsBytes(),
        ),
      );
    }
    if (result.isNotEmpty) {
      if (allowSourcePdf) {
        for (final file in result.where((f) => f.isPdf)) {
          if (await inspectPdfPages(file) > maxSourcePdfPages) {
            throw const FormatException('원본 PDF는 최대 400페이지까지 지원해요.');
          }
        }
      } else {
        await validatePageLimit(result);
      }
    }
    return result;
  }

  Future<void> save(StudyAttachment attachment) async {
    if (!kIsWeb && defaultTargetPlatform == TargetPlatform.android) {
      await FlutterFileDialog.saveFile(
        params: SaveFileDialogParams(
          data: attachment.bytes,
          fileName: attachment.name,
        ),
      );
      return;
    }
    String path = attachment.name;
    if (!kIsWeb) {
      final location = await getSaveLocation(suggestedName: attachment.name);
      if (location == null) return;
      path = location.path;
    }
    await XFile.fromData(
      attachment.bytes,
      name: attachment.name,
      mimeType: attachment.isPdf
          ? 'application/pdf'
          : 'image/${attachment.name.toLowerCase().endsWith('.png') ? 'png' : 'jpeg'}',
    ).saveTo(path);
  }
}
