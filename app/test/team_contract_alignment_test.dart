import 'pdf_fixture.dart';

import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/attachment_service.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/data/submission_store.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/models/submission.dart';

void main() {
  test('catalog preserves DB hierarchy and codes without inventing UUIDs', () {
    final repo = InMemoryStudyRepository();
    addTearDown(repo.dispose);
    expect(repo.subjects.length, 7);
    expect(repo.subjects.every((c) => c.subjectCode == 'MATH'), isTrue);
    final units = repo.subjects.expand((c) => c.units).toList();
    expect(units.length, 22);
    expect(units.expand((u) => u.concepts).length, 120);
    expect(
      repo.subjects.every(
        (c) => c.serverCourseId == null && c.serverSubjectId == null,
      ),
      isTrue,
    );
    expect(units.every((u) => u.serverId == null), isTrue);
    for (final course in repo.subjects) {
      expect(
        course.units.every((u) => u.code!.startsWith('${course.courseCode}-')),
        isTrue,
      );
      for (final unit in course.units) {
        expect(
          unit.concepts.every((c) => c.code.startsWith('${unit.code}-')),
          isTrue,
        );
      }
    }
    expect(repo.subjects[3].units.map((u) => u.name), [
      '함수의 극한과 연속',
      '미분',
      '적분',
    ]);
    expect(repo.subjects[3].units[1].concepts.first.name, '미분계수');
  });

  test(
    'new submissions require files, reject text-only and unsupported files',
    () async {
      final repo = InMemoryStudyRepository(
        submissionStore: SubmissionStore(saveDelay: Duration.zero),
      );
      addTearDown(repo.dispose);
      final now = DateTime(2026, 10, 25);
      final session = StudySession(
        id: 'new',
        subject: repo.subjects.first,
        units: [repo.subjects.first.units.first],
        startedAt: now,
        endedAt: now,
        studyDuration: Duration.zero,
        totalDuration: Duration.zero,
      );
      StudyAttachment file(String name, List<int> bytes) => StudyAttachment(
        id: name,
        name: name,
        bytes: Uint8List.fromList(bytes),
      );
      Future<StudySubmission> submit(
        List<StudyAttachment> files, {
        String content = '',
      }) => repo.submissions.submit(
        session: session,
        title: '사진 학습',
        content: content,
        type: OutputType.solution,
        attachments: files,
        scenario: DemoScenario.normal,
      );
      await expectLater(submit([], content: '텍스트 풀이'), throwsArgumentError);
      await expectLater(submit([]), throwsFormatException);
      await expectLater(
        submit([
          file('old.heic', [1]),
        ]),
        throwsFormatException,
      );
      await expectLater(submit([file('empty.pdf', [])]), throwsFormatException);
      expect(repo.submissions.records, isEmpty);
      final saved = await submit([file('study.PDF', samplePdf())]);
      expect(saved.content, isEmpty);
      expect(saved.attachments.single.name, 'study.PDF');
    },
  );

  test('JPG/JPEG allowed; count and size checked at storage boundary', () {
    StudyAttachment file(String name, int length) =>
        StudyAttachment(id: name, name: name, bytes: Uint8List(length));
    expect(
      () => AttachmentService.validateFiles([
        file('photo.JPG', 1),
        file('photo.jpeg', 1),
      ]),
      returnsNormally,
    );
    expect(
      () => AttachmentService.validateFiles(
        List.generate(21, (i) => file('$i.pdf', 1)),
      ),
      throwsFormatException,
    );
    expect(
      () => AttachmentService.validateFiles([
        file('big.pdf', AttachmentService.maxBytes + 1),
      ]),
      throwsFormatException,
    );
  });
}
