// Opt-in only: writes synthetic test sessions/files to the configured team server.
// Never run this in the ordinary offline suite or with a private student photo.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/data/api_study_repository.dart';
import 'package:study_stronger/data/feedback_repository.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/models/submission_draft.dart';

void main() {
  const enabled = bool.fromEnvironment('RUN_LIVE_BACKEND_CHECK');
  TestWidgetsFlutterBinding.ensureInitialized();
  test(
    'live synthetic upload, grading, feedback and record reload',
    () async {
      final overrides = HttpOverrides.current;
      HttpOverrides.global = null;
      addTearDown(() => HttpOverrides.global = overrides);
      final repo = ApiStudyRepository.configured();
      addTearDown(repo.dispose);
      const mistake = bool.fromEnvironment('LIVE_MISTAKE_CASE');
      final reportFile = File(
        mistake
            ? 'artifacts/backend-20261112/live-mistake-report.json'
            : 'artifacts/backend-20261112/live-smoke-report.json',
      );
      reportFile.parent.createSync(recursive: true);
      const resume = String.fromEnvironment('LIVE_RESUME_SUBMISSION');
      final report = resume.isNotEmpty && reportFile.existsSync()
          ? Map<String, dynamic>.from(
              jsonDecode(reportFile.readAsStringSync()) as Map,
            )
          : <String, dynamic>{
              'startedAt': DateTime.now().toUtc().toIso8601String(),
            };
      void save() => reportFile.writeAsStringSync(
        const JsonEncoder.withIndent('  ').convert(report),
      );
      await repo.initialize();
      final connection = await repo.api.checkConnection();
      report['connection'] = connection;
      expect(connection['aiEvaluationAvailable'], isTrue);
      late String id;
      if (resume.isNotEmpty) {
        id = resume;
        report['resumed'] = true;
        expect(repo.submissions.records.any((r) => r.id == id), isTrue);
      } else {
        final subject = repo.subjects.firstWhere(
          (s) => mistake
              ? s.courseCode == 'MATH-2022-CAL1'
              : s.name.contains('공통수학1'),
        );
        final unit = subject.units.firstWhere(
          (u) => u.name.contains(mistake ? '미분' : '방정식'),
          orElse: () => subject.units.first,
        );
        final started = DateTime.now();
        await repo.beginSession(subject, [unit]);
        await repo.changeTimer('pause');
        await repo.changeTimer('resume');
        final timed = StudySession(
          id: newRequestId(),
          subject: subject,
          units: [unit],
          startedAt: started,
          endedAt: DateTime.now(),
          studyDuration: Duration.zero,
          totalDuration: DateTime.now().difference(started),
        );
        await repo.saveSession(timed);
        report['timerStartPauseResumeFinish'] = true;
        final now = DateTime.now();
        final session = StudySession(
          id: newRequestId(),
          subject: subject,
          units: [unit],
          startedAt: now,
          endedAt: now,
          studyDuration: Duration.zero,
          totalDuration: Duration.zero,
          timeMeasured: false,
        );
        await repo.saveUntimedSession(session);
        final file = StudyAttachment(
          id: newRequestId(),
          name: mistake
              ? 'synthetic-extrema-mistake.png'
              : 'synthetic-flow-check.png',
          bytes: File(
            mistake
                ? 'test/fixtures/handwritten-extrema-mistake.png'
                : 'test/fixtures/handwritten-equation.png',
          ).readAsBytesSync(),
        );
        final draft = SubmissionDraft(
          session: session,
          title: mistake ? '합성 오답 첨삭 연동 확인' : '합성 풀이 연동 확인',
          type: OutputType.solution,
          files: [file],
          clientRequestId: newRequestId(),
        );
        final transfer = repo.createSubmissionTransfer();
        await transfer.prepare(draft);
        final fileId = await transfer.upload(file, newRequestId());
        final downloaded = await repo.api.client.download(
          '/files/$fileId/content',
        );
        expect(downloaded, orderedEquals(file.bytes));
        report['originalBytesMatch'] = true;
        final submitted = await transfer.create(draft, [
          UploadedAttachment(localId: file.id, uploadedId: fileId),
        ]);
        id = submitted.id;
        report['unitCode'] = unit.code;
        report['syntheticMistakeCase'] = mistake;
        report['submissionId'] = id;
        save();
        await repo.submissions.evaluate(id);
      }
      report['submissionId'] = id;
      final deadline = DateTime.now().add(const Duration(minutes: 4));
      final states = List<String>.from(report['states'] as List? ?? []);
      while (DateTime.now().isBefore(deadline)) {
        await repo.submissions.refreshEvaluation(id);
        final record = repo.submissions.get(id);
        if (states.lastOrNull != record.status.name) {
          states.add(record.status.name);
        }
        report['states'] = states;
        if (record.status == SubmissionStatus.needsConfirm) {
          var draft = repo.submissions.transcription(id)!;
          report['confirmation'] = {
            'version': draft.version,
            'checks': [
              for (final c in draft.checks)
                {'key': c.key, 'reading': c.reading},
            ],
            'questions': [
              for (final q in draft.questions)
                {
                  'itemIndex': q.itemIndex,
                  'question': q.question,
                  'choices': q.choices,
                },
            ],
          };
          save();
          if (!const bool.fromEnvironment('LIVE_CONFIRM_SYNTHETIC')) {
            fail('합성 원본과 전사를 대조한 뒤 보고서의 제출 ID로 이어서 확인하세요.');
          }
          for (final check in draft.checks) {
            draft = draft.updateReading(check.key, confirmed: true);
          }
          for (final question in draft.questions) {
            // Confirm the answer written on the reviewed synthetic image, even
            // when deliberately wrong; never supply an answer key to grading.
            draft = draft.answerQuestion(
              question.itemIndex,
              mistake ? 'local maximum at (1, -2)' : 'x = 4',
            );
          }
          repo.submissions.updateTranscription(id, draft);
          await repo.submissions.confirmTranscription(id);
        } else if (record.status == SubmissionStatus.completed) {
          expect(record.isExample, isFalse);
          final question = record.evaluation!.questions.first;
          final bundle = await repo.feedback!.load(
            FeedbackQuery(submissionId: id, itemIndex: question.itemIndex),
          );
          expect(bundle, isNotNull);
          expect(bundle!.isExample, isFalse);
          expect(bundle.pages, isNotEmpty);
          report['grade'] = question.grade;
          report['sourceImageShown'] = bundle.pages.isNotEmpty;
          report['detailedHintCount'] = bundle.feedback.hints.length;
          report['detailedContractUsed'] = bundle.usesDetailedContract;
          report['diagnoses'] = bundle.feedback.diagnoses.length;
          report['hasModelFeedback'] = bundle.feedback.model != null;
          report['hasConceptCard'] = bundle.feedback.concept != null;
          report['feedbackNotice'] = bundle.feedbackNotice;
          final restored = ApiStudyRepository.configured();
          try {
            await restored.initialize();
            expect(
              restored.submissions.get(id).status,
              SubmissionStatus.completed,
            );
            expect(restored.submissions.get(id).session.timeMeasured, isFalse);
            report['persistedRecordReloaded'] = true;
          } finally {
            restored.dispose();
          }
          report['completedAt'] = DateTime.now().toUtc().toIso8601String();
          save();
          return;
        } else if (record.status != SubmissionStatus.analyzing) {
          report['lastError'] = repo.submissions.errorMessage;
          save();
          fail('실서버 처리 상태: ${record.status.name}');
        }
        save();
        await Future<void>.delayed(const Duration(seconds: 3));
      }
      fail('실서버 채점이 4분 안에 완료되지 않았습니다. 같은 제출의 상태를 다시 확인하세요.');
    },
    skip: !enabled,
    timeout: const Timeout(Duration(minutes: 6)),
  );
}
