import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'api/api_client.dart';
import 'api/study_api.dart';
import 'data/api_study_repository.dart';
import 'data/api_submission_repository.dart';
import 'data/api_evaluation_feedback_repository.dart';
import 'data/feedback_repository.dart';
import 'data/study_repository.dart';
import 'features/submissions/record_pages.dart';
import 'models/detailed_feedback.dart';
import 'models/study.dart';
import 'models/submission.dart';
import 'theme/app_theme.dart';

/// Explicit, offline HTTP-response preview. Never selected by main.dart.
Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final result = jsonDecode(
    await rootBundle.loadString('assets/examples/evaluation_result.json'),
  ) as Map<String, dynamic>;
  final transcription = await rootBundle.loadString(
    'assets/examples/evaluation_transcription.json',
  );
  final repo = resultPreviewRepository(result, transcription);
  runApp(_PreviewApp(repository: repo, id: result['submissionId'] as String));
}

ApiStudyRepository resultPreviewRepository(
  Map<String, dynamic> result,
  String transcription,
) {
  final id = result['submissionId'] as String;
  final envelope = {
    'submissionId': id,
    'contractVersion': 'AI_20261027',
    'status': 'COMPLETED',
    'items': [
      {'itemIndex': 0, 'attemptNo': 1, 'status': 'COMPLETED', 'result': result},
    ],
  };
  final client = ApiClient(
    client: MockClient((request) async {
      final base = '/api/v1/submissions/$id';
      if (request.method != 'GET') return http.Response('{}', 405);
      if (request.url.path == '$base/result') {
        return http.Response(
          jsonEncode(envelope),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }
      if (request.url.path == '$base/transcription') {
        return http.Response(
          transcription,
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }
      // Team source example has no original photo. Show the transcription text.
      return http.Response('{}', 404);
    }),
  );
  final repo = _PreviewRepository(StudyApi(client));
  final seed = InMemoryStudyRepository(withDemoRecords: true);
  final session = seed.sessions.first;
  seed.dispose();
  repo.submissions.publish(
    StudySubmission(
      id: id,
      session: session,
      title: '평가 결과 → 첨삭 연결 예시',
      content: '',
      type: OutputType.solution,
      attachments: const [],
      createdAt: DateTime.now(),
      status: SubmissionStatus.completed,
      evaluation: parseResult(envelope),
      isExample: true,
    ),
  );
  return repo;
}

class _PreviewRepository extends ApiStudyRepository {
  _PreviewRepository(super.api);
  @override
  List<StudySession> get sessions => [
    for (final record in submissions.records) record.session,
  ];
  @override
  FeedbackRepository get feedback => CallbackFeedbackRepository((query) async {
    final bundle = await ApiEvaluationFeedbackRepository(api).load(query);
    return bundle == null
        ? null
        : FeedbackBundle(
            feedback: bundle.feedback,
            itemLabel: bundle.itemLabel,
            isExample: true,
            pages: bundle.pages,
            blocks: bundle.blocks,
            evaluationDetails: bundle.evaluationDetails,
            sourceNotice: bundle.sourceNotice,
          );
  });
}

class _PreviewApp extends StatefulWidget {
  const _PreviewApp({required this.repository, required this.id});
  final ApiStudyRepository repository;
  final String id;
  @override
  State<_PreviewApp> createState() => _PreviewAppState();
}

class _PreviewAppState extends State<_PreviewApp> {
  @override
  void dispose() {
    widget.repository.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: '평가 결과 → 첨삭 연결 예시',
    debugShowCheckedModeBanner: false,
    theme: AppTheme.light,
    builder: (context, child) => Column(
      children: [
        Container(
          color: AppColors.selected,
          padding: const EdgeInsets.all(8),
          width: double.infinity,
          child: const Text(
            '서버 응답 연결 예시 · 실제 서버 호출/AI 분석이 아닙니다.',
            textAlign: TextAlign.center,
            style: TextStyle(
              inherit: false,
              fontFamily: 'Noto Sans KR',
              fontSize: 12,
              color: AppColors.primary,
              height: 1.5,
            ),
          ),
        ),
        Expanded(child: child!),
      ],
    ),
    home: EvaluationPage(repository: widget.repository, id: widget.id),
  );
}
