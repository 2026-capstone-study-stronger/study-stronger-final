import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'core/request_id.dart';
import 'features/study/study_flow.dart';
import 'models/submission.dart';

import 'data/study_repository.dart';
import 'data/math_grades_repository.dart';
import 'app_dependencies.dart';
import 'navigation/app_shell.dart';
import 'theme/app_theme.dart';
import 'features/feedback/detailed_feedback_page.dart';
import 'data/feedback_repository.dart';
import 'models/app_profile.dart';
import 'theme/b3_layout.dart';
import 'theme/b3_components.dart';
import 'api/api_failure.dart';

class MyApp extends StatefulWidget {
  const MyApp({
    super.key,
    this.createRepository = createStudyRepository,
    this.profile,
    this.onLogout,
    this.onPreviewUpgrade,
    this.mathGradesRepository,
    this.onBetaSurvey,
  });
  final AppProfile? profile;
  final VoidCallback? onLogout;
  final ValueChanged<String>? onPreviewUpgrade;
  final MathGradesRepository? mathGradesRepository;
  final VoidCallback? onBetaSurvey;

  /// The app owns and disposes the repository produced by this factory.
  final StudyRepository Function() createRepository;

  @override
  State<MyApp> createState() => _MyAppState();
}

class _MyAppState extends State<MyApp> {
  late final repository = widget.createRepository();
  late Future<void> _loading = repository.initialize();
  @override
  void dispose() {
    repository.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: '공부해야 강해짐',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.light,
      builder: (context, child) => B3Scope(
        enabled: widget.profile != null,
        repository: repository,
        child: child!,
      ),
      routes: {
        if (repository.isDemo)
          '/feedback-preview': (_) => DetailedFeedbackPage(
            repository: createExampleFeedbackRepository(),
            query: const FeedbackQuery(
              submissionId: 'feedback-example',
              itemIndex: 0,
            ),
          ),
      },
      home: repository.isDemo
          ? _shell()
          : FutureBuilder<void>(
              future: _loading,
              builder: (context, snapshot) {
                if (snapshot.connectionState != ConnectionState.done) {
                  if (widget.profile != null) {
                    return B3Page(
                      title: '연결 중',
                      child: b3Stack([
                        const Center(child: Gonggang(size: 126, pose: 'study')),
                        b3Heading('기록을 불러오고 있어요'),
                        const LinearProgressIndicator(),
                      ]),
                    );
                  }
                  return const Scaffold(
                    body: Center(child: CircularProgressIndicator()),
                  );
                }
                if (snapshot.hasError) {
                  if (widget.profile != null) {
                    return B3Page(
                      title: '연결 확인',
                      footer: [
                        B3Button(
                          label: '다시 연결하기',
                          radius: 18,
                          onPressed: () => setState(
                            () => _loading = repository.initialize(),
                          ),
                        ),
                        b3Link('시작 화면으로 돌아가기', widget.onLogout),
                      ],
                      child: b3Stack([
                        const Center(
                          child: Gonggang(size: 126, pose: 'history'),
                        ),
                        b3Heading('잠깐, 연결을 확인해주세요'),
                        B3Card(
                          child: Text(
                            snapshot.error is ApiFailure
                                ? (snapshot.error as ApiFailure).message
                                : '서버에 연결하지 못했어요. 접속 설정과 연결 상태를 확인한 뒤 다시 시도해주세요.',
                          ),
                        ),
                      ]),
                    );
                  }
                  return Scaffold(
                    body: Center(
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          const Text('서버에 연결하지 못했어요. 주소·접속 설정을 확인해주세요.'),
                          FilledButton(
                            onPressed: () => setState(
                              () => _loading = repository.initialize(),
                            ),
                            child: const Text('다시 연결'),
                          ),
                        ],
                      ),
                    ),
                  );
                }
                return _shell();
              },
            ),
    );
  }

  Widget _shell() => _SharedPdfReceiver(
    repository: repository,
    child: AppShell(
      repository: repository,
      profile: widget.profile,
      onLogout: widget.onLogout,
      onPreviewUpgrade: widget.onPreviewUpgrade,
      mathGradesRepository: widget.mathGradesRepository,
      onBetaSurvey: widget.onBetaSurvey,
    ),
  );
}

class _SharedPdfReceiver extends StatefulWidget {
  const _SharedPdfReceiver({required this.repository, required this.child});
  final StudyRepository repository;
  final Widget child;

  @override
  State<_SharedPdfReceiver> createState() => _SharedPdfReceiverState();
}

class _SharedPdfReceiverState extends State<_SharedPdfReceiver> {
  StreamSubscription<dynamic>? _subscription;
  StudyAttachment? _queuedPdf;
  bool _openingPdf = false;

  @override
  void initState() {
    super.initState();
    if (!kIsWeb &&
        defaultTargetPlatform == TargetPlatform.android &&
        !widget.repository.isDemo) {
      _subscription = const EventChannel('study_stronger/shared_pdf')
          .receiveBroadcastStream()
          .listen(
            _open,
            onError: (Object error) {
              if (!mounted) return;
              ScaffoldMessenger.of(context).showSnackBar(
                const SnackBar(
                  content: Text('공유 PDF를 읽지 못했어요. 10MB 이하 PDF 한 개를 다시 공유해주세요.'),
                ),
              );
            },
          );
    }
  }

  void _open(dynamic data) {
    if (!mounted || data is! Map || data['bytes'] is! Uint8List) return;
    final name = data['name'];
    _queuedPdf = StudyAttachment(
      id: newRequestId(),
      name: name is String ? name : '공유한 노트.pdf',
      bytes: data['bytes'] as Uint8List,
    );
    if (_openingPdf) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('현재 제출을 닫으면 새로 공유한 PDF를 열어요.')),
      );
    } else {
      unawaited(_openQueuedPdf());
    }
  }

  Future<void> _openQueuedPdf() async {
    final pdf = _queuedPdf;
    if (!mounted || pdf == null) return;
    _openingPdf = true;
    _queuedPdf = null;
    final b3 = B3Scope.active(context);
    try {
      await Navigator.of(context).push<void>(
        MaterialPageRoute(
          builder: (_) => StudyFlow(
            repository: widget.repository,
            b3: b3,
            directSubmission: true,
            sharedPdf: pdf,
          ),
        ),
      );
    } finally {
      _openingPdf = false;
      if (mounted && _queuedPdf != null) unawaited(_openQueuedPdf());
    }
  }

  @override
  void dispose() {
    _subscription?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
