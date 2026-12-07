import 'dart:convert';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/attachment_service.dart';
import 'package:study_stronger/models/submission.dart';

import 'pdf_fixture.dart';

StudyAttachment pdf(int pages) => StudyAttachment(
  id: '$pages',
  name: '$pages.pdf',
  bytes: samplePdf(pages: pages),
);
StudyAttachment image(String id) =>
    StudyAttachment(id: id, name: '$id.PNG', bytes: Uint8List.fromList([1]));
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test(
    'the image codec can decode a read-only attachment via its preview',
    () async {
      final original = base64Decode(
        'iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAIAAAB7QOjdAAAAD0lEQVR4nGNU1rdlYGAAAAK/AJGRIf66AAAAAElFTkSuQmCC',
      );
      final attachment = StudyAttachment(
        id: 'png',
        name: 'test.png',
        bytes: original,
      );
      expect(() => attachment.bytes[0] = 0, throwsUnsupportedError);
      expect(attachment.previewBytes, orderedEquals(original));

      final codec = await ui.instantiateImageCodec(attachment.previewBytes);
      try {
        final frame = await codec.getNextFrame();
        expect(frame.image.width, 2);
        expect(frame.image.height, 1);
        frame.image.dispose();
      } finally {
        codec.dispose();
      }
    },
  );

  test(
    '20 PDF pages accepted; 21 pages rejected even in a single file',
    () async {
      expect(await AttachmentService.validatePageLimit([pdf(20)]), 20);
      await expectLater(
        AttachmentService.validatePageLimit([pdf(21)]),
        throwsFormatException,
      );
    },
  );
  test(
    'mixed PNG JPEG and PDF use page totals instead of file counts',
    () async {
      final book = pdf(18);
      expect(
        await AttachmentService.validatePageLimit([
          book,
          image('a'),
          image('b'),
        ]),
        20,
      );
      expect(AttachmentService.knownPages(book), 18);
      await expectLater(
        AttachmentService.validatePageLimit([
          book,
          image('a'),
          image('b'),
          image('c'),
        ]),
        throwsFormatException,
      );
      expect(
        await AttachmentService.validatePageLimit(
          List.generate(20, (i) => image('$i')),
        ),
        20,
      );
    },
  );
  test(
    'malformed PDF is rejected and a corrected replacement can be read',
    () async {
      await expectLater(
        AttachmentService.validatePageLimit([
          StudyAttachment(
            id: 'broken',
            name: 'broken.pdf',
            bytes: Uint8List.fromList([37, 80, 68, 70]),
          ),
        ]),
        throwsFormatException,
      );
      expect(await AttachmentService.validatePageLimit([pdf(1)]), 1);
    },
  );
}
