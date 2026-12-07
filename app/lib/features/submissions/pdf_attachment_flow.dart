import 'package:flutter/material.dart';

import '../../data/attachment_service.dart';
import '../../data/study_repository.dart';
import '../../models/submission.dart';
import 'pdf_selection_page.dart';

/// Build a new batch first; cancel/error leaves the caller's existing files
/// untouched. Server extraction is not submission or evaluation.
Future<List<StudyAttachment>?> preparePdfAttachments({
  required BuildContext context,
  required StudyRepository repository,
  required List<StudyAttachment> picked,
  required List<StudyAttachment> existing,
  String? sourceFileId,
}) async {
  var pages = existing.isEmpty
      ? 0
      : await AttachmentService.validatePageLimit(existing);
  final prepared = <StudyAttachment>[];
  for (final source in picked) {
    if (pages >= AttachmentService.maxPages) {
      throw const FormatException('사진과 PDF를 합쳐 20페이지까지 제출할 수 있어요.');
    }
    var selected = source;
    final count = source.isPdf
        ? await AttachmentService.inspectPdfPages(source)
        : 1;
    if (count > 400) {
      throw const FormatException('원본 PDF는 최대 400페이지까지 지원해요.');
    }
    if (source.isPdf &&
        (sourceFileId != null ||
            (count > 1 && repository.pdfSelection != null))) {
      if (!context.mounted) return null;
      final result = await Navigator.push<StudyAttachment>(
        context,
        MaterialPageRoute(
          builder: (_) => PdfSelectionPage(
            source: source,
            sourceFileId: sourceFileId,
            totalPages: count,
            attachedPages: pages,
            repository: repository.pdfSelection,
          ),
        ),
      );
      if (result == null || !context.mounted) return null;
      selected = result;
    }
    final selectedPages = selected.isPdf
        ? await AttachmentService.inspectPdfPages(selected)
        : 1;
    pages += selectedPages;
    if (pages > AttachmentService.maxPages) {
      throw const FormatException('사진과 PDF를 합쳐 20페이지까지 제출할 수 있어요.');
    }
    prepared.add(selected);
  }
  return prepared;
}
