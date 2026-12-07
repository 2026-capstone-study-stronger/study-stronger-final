import 'pdf_fixture.dart';

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/app.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/data/submission_repository.dart';
import 'package:study_stronger/data/submission_transfer.dart';
import 'package:study_stronger/features/notifications/evaluation_inbox.dart';
import 'package:study_stronger/features/submissions/submission_controller.dart';
import 'package:study_stronger/features/submissions/submission_form.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/models/submission_draft.dart';

// Deliberately independent of SubmissionStore and DummyEvaluationService.
class ContractCache extends SubmissionRepository {
  final values = <StudySubmission>[];
  void publish(StudySubmission value) {
    values.removeWhere((old) => old.id == value.id);
    values.add(value);
    notifyListeners();
  }

  @override
  List<StudySubmission> get records => List.unmodifiable(values);
  @override
  StudySubmission get(String id) => values.singleWhere((r) => r.id == id);
  @override
  StudySubmission? forSession(String sessionId) =>
      values.where((r) => r.session.id == sessionId).firstOrNull;
  @override
  StudySubmission? forRequest(String clientRequestId) =>
      values.where((r) => r.clientRequestId == clientRequestId).firstOrNull;
  @override
  Future<void> evaluate(String id, {bool retry = false}) async =>
      publish(get(id).withStatus(SubmissionStatus.analyzing));
  @override
  Future<void> refreshEvaluation(String id) async {}
  @override
  TranscriptionDraft? transcription(String id) => null;
  @override
  void updateTranscription(String id, TranscriptionDraft draft) =>
      throw UnsupportedError('Not exercised by this test adapter');
  @override
  Future<void> confirmTranscription(String id) async =>
      throw UnsupportedError('Not exercised by this test adapter');
  @override
  Future<bool> cancelUnrecognizedEvaluation(String id) async => false;
  @override
  Future<StudySubmission> replaceAttachment({
    required String submissionId,
    required String attachmentId,
    required StudyAttachment replacement,
  }) async => throw UnsupportedError('Not exercised by this test adapter');
}

class ContractTransfer implements SubmissionTransfer {
  ContractTransfer(this.cache);
  final ContractCache cache;
  final uploadCalls = <String>[];
  final uploadRequestIds = <String>[];
  List<UploadedAttachment> received = [];
  int writes = 0, reads = 0;
  bool rejectPreparation = false, loseResponse = false, failRead = false;
  String? failFile;
  Completer<void>? uploadGate;

  @override
  Future<void> prepare(SubmissionDraft draft) async {
    if (rejectPreparation) {
      throw const ApiFailure(ApiFailureKind.rejected, 'Unsupported selection');
    }
  }

  @override
  Future<String> upload(StudyAttachment file, String clientUploadId) async {
    uploadCalls.add(file.id);
    uploadRequestIds.add(clientUploadId);
    if (uploadGate != null) await uploadGate!.future;
    if (file.id == failFile) {
      failFile = null;
      throw const ApiFailure(ApiFailureKind.network, 'Upload interrupted');
    }
    return 'adapter-file-${file.id}-$clientUploadId';
  }

  @override
  Future<StudySubmission> create(
    SubmissionDraft draft,
    List<UploadedAttachment> uploaded,
  ) async {
    writes++;
    received = uploaded;
    final record = StudySubmission(
      id: 'adapter-record',
      session: draft.session,
      title: draft.title,
      content: '',
      type: draft.type,
      attachments: draft.files,
      createdAt: draft.session.endedAt,
      clientRequestId: draft.clientRequestId,
    );
    cache.publish(record);
    if (loseResponse) {
      throw const ApiFailure(ApiFailureKind.outcomeUnknown, 'Response lost');
    }
    return record;
  }

  @override
  Future<StudySubmission?> findByRequest(String clientRequestId) async {
    reads++;
    if (failRead) throw const ApiFailure(ApiFailureKind.network, 'Read failed');
    return cache.forRequest(clientRequestId);
  }
}

class ContractStudyRepository extends StudyRepository {
  @override
  final ContractCache submissions = ContractCache();
  late final transfer = ContractTransfer(submissions);
  bool disposed = false;
  @override
  final subjects = [
    StudySubject(
      id: 'course',
      name: '주입한 과목',
      units: [const StudyUnit(id: 'unit', name: '주입한 단원')],
    ),
  ];
  @override
  List<StudySession> get sessions => [];
  @override
  Future<void> saveSession(StudySession session) async {}
  @override
  SubmissionTransfer createSubmissionTransfer() => transfer;
  @override
  void dispose() {
    disposed = true;
    submissions.dispose();
    subjectLoad.dispose();
    historyLoad.dispose();
    super.dispose();
  }
}

StudySession sessionFor(StudyRepository repo) => StudySession(
  id: 'session',
  subject: repo.subjects.first,
  units: repo.subjects.first.units,
  startedAt: DateTime(2026, 10, 28),
  endedAt: DateTime(2026, 10, 28, 0, 1),
  studyDuration: const Duration(minutes: 1),
  totalDuration: const Duration(minutes: 1),
);

StudyAttachment file(String id, [int byte = 1]) => StudyAttachment(
  id: id,
  name: '$id.pdf',
  bytes: samplePdf(marker: byte),
);

void main() {
  late ContractStudyRepository repo;
  late SubmissionController controller;
  setUp(() {
    repo = ContractStudyRepository();
    controller = SubmissionController(repo);
  });
  tearDown(() {
    controller.dispose();
    repo.dispose();
  });

  Future<StudySubmission?> send(List<StudyAttachment> files) =>
      controller.submit(
        session: sessionFor(repo),
        title: '제목',
        type: OutputType.solution,
        files: files,
      );

  test(
    'controller and inbox work with independent repository and transport',
    () async {
      final inbox = EvaluationInbox(repo.submissions);
      addTearDown(inbox.dispose);
      expect(controller.previewControls, isNull);
      final record = (await send([file('a')]))!;
      expect(record.id, 'adapter-record');
      expect(
        repo.transfer.received.single.uploadedId,
        startsWith('adapter-file-'),
      );
      expect(repo.transfer.received.single.localId, 'a');
      await repo.submissions.evaluate(record.id);
      repo.submissions.publish(record.withStatus(SubmissionStatus.completed));
      expect(inbox.notices.single.submissionId, record.id);
      expect(inbox.unreadCount, 1);
    },
  );

  test(
    'partial retry keeps successful upload and failed upload request id',
    () async {
      repo.transfer.failFile = 'b';
      final files = [file('a'), file('b')];
      expect(await send(files), isNull);
      final requestId = controller.clientRequestId;
      final uploadedId = controller.uploads['a']!.uploadedId;
      expect(await send(files), isNotNull);
      expect(repo.transfer.uploadCalls, ['a', 'b', 'b']);
      expect(
        repo.transfer.uploadRequestIds[1],
        repo.transfer.uploadRequestIds[2],
      );
      expect(controller.clientRequestId, requestId);
      expect(controller.uploads['a']!.uploadedId, uploadedId);
    },
  );

  test(
    'changed bytes invalidate uploaded file even when local id is reused',
    () async {
      repo.transfer.failFile = 'b';
      await send([file('a'), file('b')]);
      final requestId = controller.clientRequestId;
      final uploadId = controller.uploads['a']!.clientUploadId;
      await send([file('a', 2), file('b')]);
      expect(repo.transfer.uploadCalls, ['a', 'b', 'a', 'b']);
      expect(controller.clientRequestId, isNot(requestId));
      expect(controller.uploads['a']!.clientUploadId, isNot(uploadId));
    },
  );

  test(
    'uncertain submission locks writes and survives failed readback',
    () async {
      repo.transfer.loseResponse = true;
      expect(await send([file('a')]), isNull);
      expect(controller.outcomeUnknown, isTrue);
      expect(await send([file('b')]), isNull);
      expect(repo.transfer.writes, 1);
      repo.transfer.failRead = true;
      expect(await controller.reconcile(), isNull);
      expect(controller.outcomeUnknown, isTrue);
      expect(controller.busy, isFalse);
      repo.transfer.failRead = false;
      expect(await controller.reconcile(), isNotNull);
      expect(controller.outcomeUnknown, isFalse);
      expect(repo.transfer.reads, 2);
      expect(repo.transfer.writes, 1);
    },
  );

  test(
    'adapter preflight rejects unsupported selections before upload',
    () async {
      repo.transfer.rejectPreparation = true;
      expect(await send([file('a')]), isNull);
      expect(repo.transfer.uploadCalls, isEmpty);
      expect(repo.transfer.writes, 0);
    },
  );

  testWidgets('submission form hides preview controls for another adapter', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        home: SubmissionForm(repository: repo, session: sessionFor(repo)),
      ),
    );
    expect(find.text('예시 평가 시나리오'), findsNothing);
    expect(find.text('전송 상태 미리보기'), findsNothing);
    expect(find.text('주입한 과목'), findsOneWidget);
  });

  testWidgets('app factory selects and disposes its injected repository', (
    tester,
  ) async {
    final injected = ContractStudyRepository();
    await tester.pumpWidget(MyApp(createRepository: () => injected));
    await tester.pumpAndSettle();
    expect(find.text('주입한 과목'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpAndSettle();
    expect(injected.disposed, isTrue);
  });
}
