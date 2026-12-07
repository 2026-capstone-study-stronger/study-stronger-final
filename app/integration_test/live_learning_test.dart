import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:integration_test/integration_test.dart';
import 'package:study_stronger/api/study_api.dart';
import 'package:study_stronger/data/api_study_repository.dart';
import 'package:study_stronger/data/attachment_service.dart';
import 'package:study_stronger/data/recall_bank_repository.dart';
import 'package:study_stronger/data/service_auth_repository.dart';
import 'package:study_stronger/widgets/math_text.dart';
import 'package:study_stronger/features/questions/question_bank_page.dart';
import 'package:study_stronger/features/questions/question_history_page.dart';
import 'package:study_stronger/features/questions/question_library_page.dart';
import 'package:study_stronger/features/recall/recall_bank_pages.dart';
import 'package:study_stronger/features/study/study_controller.dart';
import 'package:study_stronger/features/study/study_flow.dart';
import 'package:study_stronger/features/submissions/b3_transcription_page.dart';
import 'package:study_stronger/features/submissions/submission_form.dart';
import 'package:study_stronger/models/recall_bank.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/theme/app_theme.dart';
import 'package:study_stronger/theme/b3_layout.dart';

import 'live_grades_test.dart' show until, tap, text;

const enabled = bool.fromEnvironment('RUN_LIVE_UI_TESTS');

// Only the OS file chooser is supplied by the harness. The production form,
// validation, upload transport, evaluation worker and result screens are real.
class FixtureSelection extends AttachmentService {
  FixtureSelection(this.bytes);
  final Uint8List bytes;
  @override
  Future<List<StudyAttachment>> pick() async => [
    StudyAttachment(id: 'synthetic-image', name: 'extrema.png', bytes: bytes),
  ];
}

void main() {
  final binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets(
    'real v010 study, AI, bank, review and four recall screens',
    (t) async {
      final auth = ServiceAuthRepository.configured();
      expect(auth.config.baseUrl, 'https://v010.15-134-69-148.sslip.io/api/v1');
      await auth.guestLogin();
      final api = auth.createClient();
      final study = ApiStudyRepository(StudyApi(api));
      await study.initialize();
      final checks = <String>[];
      void mark(String message) {
        checks.add(message);
        debugPrint('LIVE_UI_CHECK $message');
      }

      final identities = <String, String>{'ownerId': auth.session!.user.id};
      var pageSequence = 0;
      Future<void> show(Widget page) async {
        runApp(
          MaterialApp(
            key: ValueKey(++pageSequence),
            theme: AppTheme.light,
            builder: (context, child) =>
                B3Scope(enabled: true, repository: study, child: child!),
            home: page,
          ),
        );
        await t.pump(const Duration(milliseconds: 400));
      }

      final subject = study.subjects.firstWhere(
        (s) => s.units.any((u) => u.code == 'MATH-2022-CAL1-DIFF'),
      );
      final unit = subject.units.firstWhere(
        (u) => u.code == 'MATH-2022-CAL1-DIFF',
      );
      final timer = StudyController(repository: study);
      await show(StudyFlow(repository: study, controller: timer, b3: true));
      await tap(t, find.byKey(const Key('study-subject-selector')));
      await tap(t, find.byKey(ValueKey('study-subject-${subject.id}')));
      await tap(t, find.byKey(ValueKey('study-unit-${unit.id}')));
      await tap(t, find.byKey(const Key('study-selection-continue')));
      await text(t, '공부 시작하기');
      await until(
        t,
        () => timer.step == StudyStep.timer,
        'HTTPS timer started',
      );
      await t.pump(const Duration(seconds: 2));
      await text(t, '일시정지');
      await until(
        t,
        () => !timer.saving && !timer.isRunning,
        'server timer paused',
      );
      await text(t, '다시 시작');
      await until(
        t,
        () => !timer.saving && timer.isRunning,
        'server timer resumed',
      );
      await text(t, '공부 마치고 풀이 올리기');
      await text(t, '종료하기');
      await until(t, () => timer.result != null, 'server timer finished');
      final session = timer.result!;
      final sid = study.serverSessionId(session.id);
      identities['sessionId'] = sid;
      final savedSession = await api.request('GET', '/sessions/$sid');
      expect(savedSession['timerStatus'], 'FINISHED');
      mark(
        'course/unit and start/pause/resume/finish through real timer screens',
      );

      final fixture = await http.get(
        Uri.parse('http://localhost:5174/image.png'),
      );
      expect(fixture.statusCode, 200);
      await show(
        SubmissionForm(
          repository: study,
          session: session,
          attachmentService: FixtureSelection(fixture.bodyBytes),
        ),
      );
      await t.enterText(
        find.byKey(const Key('submission-title')),
        '합성 검증 · 극값 풀이',
      );
      await text(t, '문제 풀이');
      await text(t, '사진 · PDF 추가');
      await until(
        t,
        () => find.text('extrema.png').evaluate().isNotEmpty,
        'fixture selected',
      );
      await text(t, '제출하고 평가받기');
      await until(
        t,
        () => study.submissions.records.isNotEmpty,
        'real upload and submission',
      );
      final submissionId = study.submissions.records.first.id;
      identities['submissionId'] = submissionId;
      final submission = await api.request('GET', '/submissions/$submissionId');
      final fid = (submission['fileIds'] as List).single;
      expect(await api.download('/files/$fid/content'), fixture.bodyBytes);
      mark('production upload UI preserves original PNG bytes on HTTPS server');

      final end = DateTime.now().add(const Duration(minutes: 8));
      while (study.submissions.get(submissionId).status !=
          SubmissionStatus.needsConfirm) {
        if (DateTime.now().isAfter(end)) fail('Real transcription not ready');
        final status = study.submissions.get(submissionId).status;
        expect(status, isNot(SubmissionStatus.failed));
        await study.submissions.refreshEvaluation(submissionId);
        await t.pump(const Duration(seconds: 1));
      }
      await text(t, '읽은 내용 확인');
      await until(
        t,
        () => find.byType(B3TranscriptionPage).evaluate().isNotEmpty,
        'actual transcription screen',
      );
      var steps = 0;
      while (find.text('확인하고 채점 시작하기').evaluate().isEmpty) {
        if (++steps > 40) fail('Transcription confirmation did not finish');
        if (find.text('첫 확인 항목부터 살펴보기').evaluate().isNotEmpty) {
          await text(t, '첫 확인 항목부터 살펴보기');
        }
        final field = find.widgetWithText(TextFormField, '최종 답');
        if (field.evaluate().isNotEmpty) {
          await t.enterText(field, 'local maximum at (1, -2)');
          await t.pump();
        } else if (find.text('직접 입력하기 ›').evaluate().isNotEmpty) {
          await text(t, '직접 입력하기 ›');
          await t.enterText(
            find.widgetWithText(TextFormField, '최종 답'),
            'local maximum at (1, -2)',
          );
        }
        await text(t, '이 항목 확인 완료 → 다음');
      }
      await binding.takeScreenshot('transcription-confirmed');
      await text(t, '확인하고 채점 시작하기');
      mark('real transcribed image and final answer confirmed through UI');
      while (study.submissions.get(submissionId).status !=
          SubmissionStatus.completed) {
        if (DateTime.now().isAfter(end)) {
          fail('Real AI evaluation did not complete');
        }
        expect(
          study.submissions.get(submissionId).status,
          isNot(SubmissionStatus.failed),
        );
        await study.submissions.refreshEvaluation(submissionId);
        await t.pump(const Duration(seconds: 1));
      }
      await text(t, '문항별 결과 보기');
      await text(t, '첨삭 보기 ›');
      await until(
        t,
        () => find.text('문항별 첨삭').evaluate().isNotEmpty,
        'actual detailed feedback',
      );
      await until(
        t,
        () =>
            find.text('첨삭을 불러오지 못했어요').evaluate().isEmpty &&
            find.byType(CircularProgressIndicator).evaluate().isEmpty,
        'AI feedback loaded',
      );
      expect(find.text('아직 상세 첨삭이 없어요'), findsNothing);
      await binding.takeScreenshot('ai-detailed-feedback');
      final observed =
          (await api.request('GET', '/me/mastery/events'))['items'] as List;
      expect(observed, isNotEmpty);
      mark(
        'actual worker result, detailed feedback screen and owned BKT observation',
      );

      await show(QuestionLibraryPage(repository: study.questionBank));
      await until(
        t,
        () => find.text('풀기').evaluate().isNotEmpty,
        'real bank catalog',
      );
      final level = find.byWidgetPredicate(
        (w) =>
            w is DropdownButtonFormField<String> &&
            w.key == const ValueKey('difficulty:ALL'),
      );
      await tap(t, level);
      await text(t, '쉬움');
      await until(
        t,
        () =>
            find.byKey(const ValueKey('difficulty:EASY')).evaluate().isNotEmpty,
        'bank difficulty selection',
      );
      // A linked review is selected from this actual evaluated submission.
      final linked = await study.questionBank.forSubmission(submissionId);
      expect(linked.items, isNotEmpty);
      final question = linked.items.first;
      await show(
        QuestionSolvePage(
          repository: study.questionBank,
          question: question,
          reviewId: linked.reviewId,
          sourceSubmissionId: submissionId,
        ),
      );
      await until(
        t,
        () => find.text('답안 제출').evaluate().isNotEmpty,
        'linked bank run',
      );
      // The image loads asynchronously and can move the lazy ListView form
      // outside its viewport. Reveal the actual pinned run's answer controls.
      await t.scrollUntilVisible(
        find.text('답안 제출'),
        400,
        scrollable: find.byType(Scrollable).first,
        maxScrolls: 40,
      );
      await t.pump(const Duration(milliseconds: 300));
      if (find.byType(TextField).evaluate().isNotEmpty) {
        await t.enterText(find.byType(TextField), '0');
      } else {
        await tap(t, find.byType(ChoiceChip));
      }
      await text(t, '답안 제출');
      await until(
        t,
        () =>
            find.text('정답입니다').evaluate().isNotEmpty ||
            find.text('오답입니다').evaluate().isNotEmpty,
        'server bank verdict',
      );
      await until(
        t,
        () =>
            find.byType(Image).evaluate().isNotEmpty &&
            find.byType(CircularProgressIndicator).evaluate().isEmpty,
        'question and explanation images',
      );
      expect(find.text('이미지를 표시하지 못했어요.'), findsNothing);
      await binding.takeScreenshot('linked-review-verdict');
      await show(QuestionHistoryPage(repository: study.questionBank));
      await text(t, '문제·답안·해설 다시 보기 ›');
      await until(
        t,
        () =>
            find.text('문제 풀이 결과').evaluate().isNotEmpty &&
            (find.text('정답이에요').evaluate().isNotEmpty ||
                find.text('다시 확인해봐요').evaluate().isNotEmpty),
        'restored saved question run',
      );
      mark(
        'bank catalog/difficulty, linked review, verdict, images and saved-run UI',
      );

      final bank = ApiRecallBankRepository(api);
      await show(
        RecallBankStartPage(study: study, sessionId: session.id, gateway: bank),
      );
      await until(
        t,
        () => find.text('선택한 유형에서 1문항씩 · 총 3문항').evaluate().isNotEmpty,
        'recall context and actual configuration',
      );
      await text(t, '객관식');
      await text(t, '기억 꺼내기 시작');
      await until(
        t,
        () => find.byType(RecallBankAttemptPage).evaluate().isNotEmpty,
        'four recall types created',
      );
      final initial = t
          .widget<RecallBankAttemptPage>(find.byType(RecallBankAttemptPage))
          .initial;
      identities['recallAttemptId'] = initial.id;
      expect(
        initial.questions.map((q) => q.type).toSet(),
        RecallBankType.values.toSet(),
      );
      for (var i = 0; i < initial.questions.length; i++) {
        final q = initial.questions[i];
        if (q.hasChoices) {
          await tap(
            t,
            find.byWidgetPredicate(
              (w) => w is MathText && w.text == q.choices.first.text,
            ),
          );
        } else {
          await t.enterText(
            find.byKey(ValueKey('recall-answer-${q.number}')),
            q.type == RecallBankType.short
                ? '0'
                : '도함수의 부호가 음에서 양으로 바뀌면 극소이며, 미분계수는 차분몫의 극한입니다.',
          );
        }
        await text(t, i == initial.questions.length - 1 ? '답안 제출' : '다음 문항');
      }
      await text(t, '제출하기');
      var graded = await bank.read(initial.id);
      final recallEnd = DateTime.now().add(const Duration(minutes: 3));
      while (graded.status == 'READY' || graded.status == 'GRADING') {
        if (DateTime.now().isAfter(recallEnd)) {
          fail('Real essay feedback timeout');
        }
        await t.pump(const Duration(seconds: 2));
        graded = await bank.read(initial.id);
      }
      expect(graded.status, isIn(['COMPLETED', 'NEEDS_REVIEW']));
      final essay = graded.questions.singleWhere(
        (q) => q.type == RecallBankType.essay,
      );
      expect(essay.result?.needsReview, isFalse);
      expect(essay.result?.score, isNotNull);
      final pendingReview = graded.questions
          .where((q) => q.result?.needsReview == true)
          .toList();
      for (final q in pendingReview) {
        // A bounded math rule intentionally defers expressions it cannot prove.
        // Never turn that case into a fabricated zero or a forced verdict.
        expect(q.type, RecallBankType.short);
        expect(q.result?.score, isNull);
      }
      // Open the saved server result through the same production result page.
      await show(RecallBankAttemptPage(gateway: bank, initial: graded));
      for (var i = 0; i < graded.questions.length; i++) {
        expect(graded.questions[i].result?.feedback, isNotNull);
        expect(find.text('올바른 개념 설명'), findsOneWidget);
        if (graded.questions[i].type == RecallBankType.essay) {
          await binding.takeScreenshot('recall-essay-feedback');
        }
        if (graded.questions[i].result?.needsReview == true) {
          expect(find.text('검토 대기 · 점수 미확정'), findsOneWidget);
          await binding.takeScreenshot('recall-short-review-pending');
        }
        if (i < graded.questions.length - 1) {
          await tap(t, find.byTooltip('다음 문항 결과'));
        }
      }
      await show(
        RecallBankHistoryPage(
          gateway: bank,
          sessionId: sid,
          sessions: {sid: '합성 검증 학습'},
        ),
      );
      await until(
        t,
        () => find.textContaining('내 답안과 피드백 보기').evaluate().isNotEmpty,
        'saved recall history',
      );
      final recallEvents =
          (await api.request('GET', '/recall-bank/observations'))['items']
              as List;
      expect(recallEvents.length, 4);
      expect(
        recallEvents.every((e) => e['bkt_status'] == 'NOT_APPLIED'),
        isTrue,
      );
      mark(
        'four recall types submitted by UI, real essay feedback, saved history, BKT NOT_APPLIED',
      );
      binding.reportData = {
        'verification': {
          'passed': true,
          'platform': 'chrome',
          'apiBase': auth.config.baseUrl,
          ...identities,
          'checks': checks,
          'mockTransport': false,
          'fileSelection':
              'harness supplies local synthetic PNG; OS chooser not tested',
          'recallAttemptStatus': graded.status,
          'reviewPendingTypes': pendingReview.map((q) => q.type.code).toList(),
          'realEssayVerdict': essay.result!.verdict,
          'realEssayScore': essay.result!.score,
          'externalAI': 'actual transcription, evaluation, detailed feedback and recall essay worker',
        },
      };
      await t.pumpWidget(const SizedBox());
      timer.dispose();
      study.dispose();
    },
    skip: !enabled,
    timeout: const Timeout(Duration(minutes: 15)),
  );
}
