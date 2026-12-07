import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/study_api.dart';
import 'package:study_stronger/data/api_study_repository.dart';
import 'package:study_stronger/app.dart';
import 'package:study_stronger/data/attachment_service.dart';
import 'package:study_stronger/data/feedback_repository.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/data/submission_store.dart';
import 'package:study_stronger/data/evaluation_fixtures.dart';
import 'package:study_stronger/features/feedback/detailed_feedback_page.dart';
import 'package:study_stronger/features/history/history_page.dart';
import 'package:study_stronger/features/review/review_pages.dart';
import 'package:study_stronger/features/study/study_controller.dart';
import 'package:study_stronger/features/study/study_flow.dart';
import 'package:study_stronger/features/submissions/b3_evaluation_page.dart';
import 'package:study_stronger/features/submissions/b3_transcription_page.dart';
import 'package:study_stronger/features/submissions/submission_form.dart';
import 'package:study_stronger/models/app_profile.dart';
import 'package:study_stronger/models/detailed_feedback.dart';
import 'package:study_stronger/models/study.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/theme/app_theme.dart';
import 'package:study_stronger/theme/b3_layout.dart';

class B3Attachments extends AttachmentService {
  int sequence = 0;
  @override
  Future<List<StudyAttachment>> pick() async => [
    StudyAttachment(
      id: 'photo-${++sequence}',
      name: '풀이-$sequence.png',
      bytes: File('test/fixtures/sample-study.png').readAsBytesSync(),
    ),
  ];
}

InMemoryStudyRepository repository() => InMemoryStudyRepository(
  withDemoRecords: true,
  transferDelay: Duration.zero,
  submissionStore: SubmissionStore(
    saveDelay: Duration.zero,
    service: const DummyEvaluationService(delay: Duration(milliseconds: 40)),
  ),
);
StudySession session(StudyRepository repo) => StudySession(
  id: 'b3-new-session',
  subject: repo.subjects[3],
  units: [repo.subjects[3].units[1]],
  startedAt: DateTime(2026, 11, 12, 12),
  endedAt: DateTime(2026, 11, 12, 12, 25),
  studyDuration: const Duration(minutes: 25),
  totalDuration: const Duration(minutes: 25),
);

Future<void> show(
  WidgetTester tester,
  StudyRepository repo,
  Widget page, {
  double scale = 1,
  bool settle = true,
  GlobalKey<NavigatorState>? navigatorKey,
}) async {
  await tester.pumpWidget(
    MaterialApp(
      key: UniqueKey(),
      theme: AppTheme.light,
      navigatorKey: navigatorKey,
      builder: (context, child) => B3Scope(
        enabled: true,
        repository: repo,
        child: MediaQuery(
          data: MediaQuery.of(context)
              .copyWith(textScaler: TextScaler.linear(scale)),
          child: child!,
        ),
      ),
      home: page,
    ),
  );
  if (settle) {
    await tester.pumpAndSettle();
  } else {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

Future<void> press(WidgetTester tester, String text) async {
  final finder = find.text(text);
  await tester.ensureVisible(finder);
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets(
    'B3 detailed feedback keeps repeated block diagnoses and empty recommendations',
    (tester) async {
      final repo = repository();
      addTearDown(repo.dispose);
      final json = jsonDecode(
        File('assets/examples/feedback_live.json').readAsStringSync(),
      ) as Map<String, dynamic>;
      json['similarQuestions'] = [];
      final diagnoses = json['diagnoses'] as List;
      final diagnosis = Map<String, dynamic>.from(diagnoses.first as Map);
      diagnosis['misconception'] = {
        'name': '시험용 오개념',
        'studentBelief': '기울기가 양수이면 항상 극대라고 생각함',
      };
      json['diagnoses'] = [
        diagnosis,
        {...diagnosis, 'errorTypeLabel': '두 번째 진단'},
      ];
      final feedback = DetailedFeedback.fromJson(json);
      expect(feedback.diagnoses.first.studentBelief, '기울기가 양수이면 항상 극대라고 생각함');
      await show(
        tester,
        repo,
        DetailedFeedbackPage(
          repository: CallbackFeedbackRepository(
            (_) async => FeedbackBundle(feedback: feedback, isExample: true),
          ),
          query: const FeedbackQuery(submissionId: 'feedback', itemIndex: 0),
        ),
      );
      expect(find.text('힌트 접기 ⌃'), findsOneWidget);
      expect(find.text('두 번째 진단'), findsOneWidget);
      expect(
        find.text('추가 확인이 필요한 결과예요.'),
        feedback.needsReview ? findsOneWidget : findsNothing,
      );
      final empty = find.text('아직 연결된 추천 문제가 없어요. 위의 피드백과 개념을 먼저 확인해보세요.');
      await tester.ensureVisible(empty);
      await tester.pumpAndSettle();
      expect(empty, findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  for (final size in [const Size(390, 844), const Size(320, 568)]) {
    testWidgets(
      'B3 file submit automatically evaluates, opens item feedback and review $size',
      (tester) async {
        await tester.binding.setSurfaceSize(size);
        addTearDown(() => tester.binding.setSurfaceSize(null));
        final repo = repository(), files = B3Attachments();
        addTearDown(repo.dispose);
        final learning = session(repo);
        await repo.saveSession(learning);
        await show(
          tester,
          repo,
          SubmissionForm(
            repository: repo,
            session: learning,
            attachmentService: files,
          ),
        );
        await press(tester, '제출하고 평가받기');
        expect(find.text('제목을 입력해주세요.'), findsOneWidget);
        await tester.enterText(
          find.byKey(const Key('submission-title')),
          '내 풀이',
        );
        await press(tester, '사진 · PDF 추가');
        expect(find.text('풀이-1.png'), findsOneWidget);
        await press(tester, '교체');
        expect(find.text('풀이-2.png'), findsOneWidget);
        expect(find.text('풀이-1.png'), findsNothing);
        await press(tester, '제출하고 평가받기');
        expect(
          repo.submissions.records.first.status,
          SubmissionStatus.completed,
        );
        expect(find.text('결과 확인'), findsOneWidget);
        await press(tester, '문항별 결과 보기');
        expect(find.text('어떤 문항을 살펴볼까요?'), findsOneWidget);
        await press(tester, '문항 1');
        expect(find.text('문항별 첨삭'), findsOneWidget);
        await press(tester, '이 개념 복습하기');
        expect(find.text('복습할 내용'), findsOneWidget);
        await press(tester, '첫 번째 개념 복습하기');
        await tester.ensureVisible(find.byKey(const Key('review-choice-1')));
        await tester.tap(find.byKey(const Key('review-choice-1')));
        await tester.pumpAndSettle();
        await press(tester, '힌트 펼치기 ⌄');
        await press(tester, '정답 확인하기');
        expect(find.text('정답 · 극소'), findsOneWidget);
        await press(tester, '다음 개념 복습하기');
        await tester.ensureVisible(find.byKey(const Key('review-choice-1')));
        await tester.tap(find.byKey(const Key('review-choice-1')));
        await tester.pumpAndSettle();
        await press(tester, '정답 확인하기');
        expect(find.text('다시 한 번\n살펴봐요.'), findsOneWidget);
        await press(tester, '다시 풀어보기');
        await tester.ensureVisible(find.byKey(const Key('review-choice-0')));
        await tester.tap(find.byKey(const Key('review-choice-0')));
        await tester.pumpAndSettle();
        await press(tester, '정답 확인하기');
        expect(find.text('정답 · 증가한다'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  }

  testWidgets(
    'B3 OCR list opens one photo item, edits, confirms all and resumes evaluation',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(390, 844));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final repo = repository();
      addTearDown(repo.dispose);
      final record = (await tester.runAsync(
        () => repo.submissions.submit(
          session: session(repo),
          title: '확인 예시',
          content: '',
          type: OutputType.solution,
          attachments: [
            StudyAttachment(
              id: 'test-photo',
              name: 'photo.png',
              bytes: File('test/fixtures/sample-study.png').readAsBytesSync(),
            ),
          ],
          scenario: DemoScenario.multipleChecks,
        ),
      ))!;
      await tester.runAsync(() => repo.submissions.evaluate(record.id));
      expect(
        repo.submissions.get(record.id).status,
        SubmissionStatus.needsConfirm,
      );
      final originalDraft = repo.submissions.transcription(record.id)!;
      final firstCheck = originalDraft.checks.first;
      repo.submissions.updateTranscription(
        record.id,
        TranscriptionDraft(
          checks: [
            ReadingCheck(
              blockId: firstCheck.blockId,
              originalReading: '[판독 불가]',
              imageBytes: File('test/fixtures/sample-study.png')
                  .readAsBytesSync(),
            ),
            ...originalDraft.checks.skip(1),
          ],
          questions: originalDraft.questions,
          version: originalDraft.version,
          isExample: true,
        ),
      );
      final key = GlobalKey<NavigatorState>();
      await show(
        tester,
        repo,
        const Scaffold(body: Text('평가 화면')),
        navigatorKey: key,
      );
      key.currentState!.push(
        MaterialPageRoute<void>(
          builder: (_) => B3TranscriptionPage(repository: repo, id: record.id),
        ),
      );
      await tester.pumpAndSettle();
      await tester.runAsync(() async {
        await tester.tap(find.text('첫 확인 항목부터 살펴보기'));
        await tester.pump();
        await Future<void>.delayed(const Duration(milliseconds: 100));
      });
      await tester.pumpAndSettle();
      await press(tester, '사진 전체 보기 · 확대 ›');
      final enlarged = tester.widget<Image>(
        find.descendant(
          of: find.byType(AlertDialog),
          matching: find.byType(Image),
        ),
      );
      final displayBytes = (enlarged.image as MemoryImage).bytes;
      displayBytes[0] =
          displayBytes[0]; // Browser-compatible writable display copy.
      expect(
        identical(
          displayBytes,
          repo.submissions.transcription(record.id)!.checks.first.imageBytes,
        ),
        isFalse,
      );
      await press(tester, '닫기');
      expect(find.text('이 부분을 읽지 못했어요.'), findsOneWidget);
      expect(find.text('[판독 불가]'), findsNothing);
      expect(
        tester
            .widget<InkWell>(find.widgetWithText(InkWell, '이 항목 확인 완료 → 다음'))
            .onTap,
        isNull,
      );
      await press(tester, '간단 수정하기 ›');
      await tester.enterText(find.byType(TextFormField), '5 + k = 10 · 수정');
      await tester.pumpAndSettle();
      for (var i = 0; i < 3; i++) {
        await press(tester, '이 항목 확인 완료 → 다음');
      }
      await tester.ensureVisible(find.byKey(const Key('b3-answer-0-5')));
      await tester.tap(find.byKey(const Key('b3-answer-0-5')));
      await tester.pumpAndSettle();
      await press(tester, '이 항목 확인 완료 → 다음');
      await tester.ensureVisible(find.byKey(const Key('b3-answer-1-3')));
      await tester.tap(find.byKey(const Key('b3-answer-1-3')));
      await tester.pumpAndSettle();
      await press(tester, '이 항목 확인 완료 → 다음');
      expect(repo.submissions.transcription(record.id)!.isComplete, isTrue);
      expect(
        repo.submissions.transcription(record.id)!.checks.first.edited,
        isTrue,
      );
      expect(find.text('확인이 모두 끝났어요'), findsOneWidget);
      await press(tester, '확인하고 채점 시작하기');
      expect(
        repo.submissions.get(record.id).status,
        SubmissionStatus.completed,
      );
      expect(find.text('평가 화면'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'B3 timer keeps running across tabs and finish opens submission',
    (tester) async {
      final repo = repository();
      await tester.pumpWidget(
        MyApp(
          createRepository: () => repo,
          profile: const AppProfile(nickname: '공강이친구', preview: true),
          onLogout: () {},
        ),
      );
      await tester.pumpAndSettle();
      await press(tester, '공부하기');
      await tester.tap(find.byKey(const Key('study-subject-selector')));
      await tester.pumpAndSettle();
      await press(tester, '공통수학1');
      await press(tester, repo.subjects.first.units.first.name);
      await press(tester, '이 단원으로 계속하기');
      await press(tester, '공부 시작하기');
      expect(find.text('지금은 나에게 집중'), findsOneWidget);
      await tester.tap(find.byKey(const Key('app-tab-history')));
      await tester.pumpAndSettle();
      expect(find.text('나의 기록'), findsOneWidget);
      await tester.tap(find.byKey(const Key('app-tab-home')));
      await tester.pumpAndSettle();
      await press(tester, '공부 이어가기');
      expect(find.byKey(const Key('study-time')), findsOneWidget);
      await press(tester, '공부 마치고 풀이 올리기');
      await press(tester, '종료하기');
      expect(find.byKey(const Key('submission-title')), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  for (final scale in [1.0, 2.0]) {
    testWidgets('B3 all main page families fit 320px and scale $scale', (
      tester,
    ) async {
      await tester.binding.setSurfaceSize(const Size(320, 568));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final repo = repository();
      final study = StudyController(repository: repo);
      addTearDown(() {
        study.dispose();
        repo.dispose();
      });
      study.selectSubject(repo.subjects[3]);
      study.toggleUnit(study.subject!.units.first);
      study.prepare();
      await show(
        tester,
        repo,
        StudyFlow(repository: repo, controller: study, b3: true),
        scale: scale,
      );
      expect(tester.takeException(), isNull);
      await press(tester, '직접 설정하기 ›');
      await tester.enterText(
        find.byKey(const Key('custom-goal-minutes')),
        '45',
      );
      await tester.pumpAndSettle();
      expect(study.goalMinutes, 45);
      expect(tester.takeException(), isNull);
      await show(tester, repo, HistoryPage(repository: repo), scale: scale);
      expect(tester.takeException(), isNull);
      await press(tester, '캘린더');
      expect(tester.takeException(), isNull);
      await press(tester, '통계');
      expect(tester.takeException(), isNull);
      await show(tester, repo, ReviewListPage(repository: repo), scale: scale);
      expect(tester.takeException(), isNull);
      await press(tester, '첫 번째 개념 복습하기');
      await tester.ensureVisible(find.byKey(const Key('review-choice-1')));
      await tester.tap(find.byKey(const Key('review-choice-1')));
      await tester.pumpAndSettle();
      await press(tester, '정답 확인하기');
      expect(tester.takeException(), isNull);
      final remote = ApiStudyRepository(
        StudyApi(
          ApiClient(client: MockClient((_) async => http.Response('{}', 200))),
        ),
      );
      addTearDown(remote.dispose);
      for (final status in SubmissionStatus.values) {
        final r = StudySubmission(
          id: 'state-${status.name}',
          session: session(repo),
          title: '상태 예시',
          content: '',
          type: OutputType.solution,
          attachments: const [],
          createdAt: DateTime.now(),
          status: status,
          evaluation: status == SubmissionStatus.completed
              ? generalEvaluation
              : null,
        );
        remote.submissions.publish(r);
        await show(
          tester,
          remote,
          B3EvaluationPage(repository: remote, id: r.id),
          scale: scale,
          settle: status != SubmissionStatus.analyzing,
        );
        expect(tester.takeException(), isNull, reason: status.name);
      }
      final feedback = DetailedFeedback.fromJson(
        jsonDecode(
          File('assets/examples/feedback_live.json').readAsStringSync(),
        ) as Map<String, dynamic>,
      );
      final bundle = FeedbackBundle(feedback: feedback, isExample: false);
      await show(
        tester,
        repo,
        DetailedFeedbackPage(
          repository: CallbackFeedbackRepository((_) async => bundle),
          query: const FeedbackQuery(submissionId: 'feedback', itemIndex: 0),
        ),
        scale: scale,
      );
      expect(tester.takeException(), isNull);
      expect(find.text('힌트 접기 ⌃'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }
}
