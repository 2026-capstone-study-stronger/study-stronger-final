import 'package:http/http.dart' as http;

import '../api/api_client.dart';
import '../api/api_failure.dart';
import '../api/study_api.dart';
import '../models/study.dart';
import '../models/submission.dart';
import '../models/submission_draft.dart';
import 'study_repository.dart';
import 'submission_transfer.dart';
import 'api_submission_repository.dart';
import 'api_evaluation_feedback_repository.dart';
import 'api_question_repository.dart';
import 'api_learning_repository.dart';
import 'question_repository.dart';
import 'pdf_selection_repository.dart';

class ApiStudyRepository extends StudyRepository
    implements QuestionBankProvider {
  ApiStudyRepository(this.api) : submissions = ApiSubmissionRepository(api);
  factory ApiStudyRepository.configured() => ApiStudyRepository(
    StudyApi(
      ApiClient(
        client: http.Client(),
        config: const ApiConfig(
          baseUrl: String.fromEnvironment(
            'API_BASE_URL',
            defaultValue: 'http://127.0.0.1:18000/api/v1',
          ),
        ),
      ),
    ),
  );
  final StudyApi api;
  late final _pdfSelection = ApiPdfSelectionRepository(api.client);
  @override
  PdfSelectionRepository? get pdfSelection =>
      supportsPdfRange ? _pdfSelection : null;
  bool get supportsServiceFeatures => _supportsServiceFeatures;
  bool _supportsServiceFeatures = false;
  bool get supportsPdfRange => supportsServiceFeatures && _pdfRangeAvailable;
  bool get supportsPdfPageSelection =>
      supportsPdfRange && _pdfPageSelectionAvailable;
  bool _pdfRangeAvailable = false;
  bool _pdfPageSelectionAvailable = false;
  bool _pdfPageMappingAvailable = false;
  bool get supportsTextbookMapping =>
      supportsPdfPageSelection &&
      _pdfPageMappingAvailable &&
      _pdfSelection.textbookApi != null;
  @override
  late final ApiQuestionRepository questionBank = ApiQuestionRepository(
    api.client,
  );
  late final learning = ApiLearningRepository(api.client);
  String serverSessionId(String id) => serverId(_serverSessions[id] ?? id);
  bool aiEvaluationAvailable = false;
  @override
  late final feedback = ApiEvaluationFeedbackRepository(api);
  @override
  bool get isDemo => false;
  @override
  final ApiSubmissionRepository submissions;
  final _subjects = <StudySubject>[];
  final _sessions = <StudySession>[];
  final _serverSessions = <String, String>{};

  String? _active, _startRequest;
  String? _selection;
  final _untimedRequests = <String, String>{};
  @override
  List<StudySubject> get subjects => List.unmodifiable(_subjects);
  @override
  List<StudySession> get sessions => List.unmodifiable(_sessions);
  Future<List<Map<String, dynamic>>> list(String path) async {
    final all = <Map<String, dynamic>>[];
    for (var offset = 0; ; offset += 100) {
      final data = await api.client.request(
        'GET',
        path,
        query: {'limit': '100', 'offset': '$offset'},
      );
      final items = (data['items'] as List).cast<Map<String, dynamic>>();
      all.addAll(items);
      if (items.length < 100) return all;
    }
  }

  @override
  Future<void> initialize() async {
    final connection = await api.checkConnection();
    aiEvaluationAvailable = connection['aiEvaluationAvailable'] == true;
    _pdfRangeAvailable = connection['pdfRangeAvailable'] == true;
    _pdfPageSelectionAvailable =
        connection['pdfPageSelectionAvailable'] == true;
    _pdfPageMappingAvailable = connection['pdfPageMappingAvailable'] == true;
    final version = (connection['apiVersion'] as String? ?? '').split('.');
    if (version.length < 2 ||
        version[0] != '0' ||
        !['9', '10'].contains(version[1])) {
      throw const ApiFailure(
        ApiFailureKind.rejected,
        '지원되는 학습 API(0.9 또는 0.10) 연결이 필요해요.',
      );
    }
    if (version[1] == '10' && !api.client.hasServiceSession) {
      throw const ApiFailure(
        ApiFailureKind.integrationWaiting,
        '이 서버는 개인 로그인이 필요해요. 새 로그인 연결을 준비하고 있어요.',
      );
    }
    _supportsServiceFeatures =
        version[1] == '10' && api.client.hasServiceSession;
    final math = (await api.subjects()).items.singleWhere(
      (s) => s['code'] == 'MATH',
    );
    final units = (await api.units(math['subjectId'] as String)).items;
    _subjects.clear();
    for (final course in units.where((u) => u['parentUnitId'] == null)) {
      final children = units
          .where((u) => u['parentUnitId'] == course['unitId'])
          .toList();
      _subjects.add(
        StudySubject(
          id: course['unitId'] as String,
          name: course['name'] as String,
          courseCode: course['code'] as String,
          serverSubjectId: math['subjectId'] as String,
          serverCourseId: course['unitId'] as String,
          units: [
            for (final u in children.isEmpty ? [course] : children)
              StudyUnit(
                id: u['unitId'] as String,
                serverId: u['unitId'] as String,
                code: u['code'] as String,
                name: u['name'] as String,
              ),
          ],
        ),
      );
    }
    if (_subjects.isEmpty) throw const FormatException('서버에 과정 사전이 없습니다.');
    final savedSubmissions = await list('/submissions');
    final submittedSessionIds = savedSubmissions
        .map((s) => s['sessionId'])
        .toSet();
    _sessions.clear();
    for (final s in await list('/sessions')) {
      final measured = s['timerStatus'] == 'FINISHED';
      final untimed =
          s['timerStatus'] == 'CREATED' &&
          submittedSessionIds.contains(s['sessionId']);
      if (!measured && !untimed) continue;
      final subject = _subjects
          .where(
            (c) =>
                c.units.any((u) => u.id == s['unitId']) || c.id == s['unitId'],
          )
          .firstOrNull;
      if (subject == null) continue;
      final start = DateTime.parse(
        (measured
                ? s['startedAt']
                : (s['createdAt'] ??
                      savedSubmissions.firstWhere(
                        (r) => r['sessionId'] == s['sessionId'],
                      )['createdAt']))
            as String,
      ).toLocal();
      final end = measured
          ? DateTime.parse(s['endedAt'] as String).toLocal()
          : start;
      _sessions.add(
        StudySession(
          id: s['sessionId'] as String,
          subject: subject,
          units: subject.units.where((u) => u.id == s['unitId']).toList(),
          startedAt: start,
          endedAt: end,
          studyDuration: measured
              ? Duration(seconds: s['activeSeconds'] as int)
              : Duration.zero,
          totalDuration: end.difference(start),
          timeMeasured: measured,
        ),
      );
    }
    for (final s in savedSubmissions) {
      final session = _sessions
          .where((r) => r.id == s['sessionId'])
          .firstOrNull;
      if (session == null) continue;
      final attachments = <StudyAttachment>[];
      // Original files are loaded when reopening a persisted submission.
      for (final id in s['fileIds'] as List) {
        final f = await api.client.request('GET', '/files/$id');
        attachments.add(
          StudyAttachment(
            id: id as String,
            name:
                '$id.${f['mimeType'] == 'application/pdf'
                    ? 'pdf'
                    : f['mimeType'] == 'image/png'
                    ? 'png'
                    : 'jpg'}',
            bytes: await api.client
                .download('/files/$id/content')
                .then((v) => http.Response.bytes(v, 200).bodyBytes),
          ),
        );
      }
      submissions.publish(
        StudySubmission(
          id: s['submissionId'] as String,
          session: session,
          title:
              s['title'] is String && (s['title'] as String).trim().isNotEmpty
              ? s['title'] as String
              : '${session.units.map((u) => u.name).join(' · ')} ${s['type'] == 'CONCEPT_NOTE' ? '개념 정리' : '풀이'}',
          content: '',
          type: s['type'] == 'CONCEPT_NOTE'
              ? OutputType.concept
              : OutputType.solution,
          attachments: attachments,
          createdAt: DateTime.parse(s['createdAt'] as String).toLocal(),
          clientRequestId: s['clientRequestId'] as String?,
          isExample: false,
        ),
      );
      await submissions.refreshEvaluation(s['submissionId'] as String);
    }
    submissions.monitor();
    notifyListeners();
  }

  @override
  Future<void> beginSession(StudySubject subject, List<StudyUnit> units) async {
    if (units.length != 1) {
      throw const ApiFailure(
        ApiFailureKind.rejected,
        '현재 서버 연동에서는 단원을 하나 선택해주세요.',
      );
    }
    final selection = '${subject.id}:${units.single.id}';
    if (_selection != null && _selection != selection && _active != null) {
      throw const ApiFailure(
        ApiFailureKind.rejected,
        '이전 학습의 서버 접수를 먼저 확인해주세요.',
      );
    }
    _selection = selection;
    _startRequest ??= newRequestId();
    final s = await api.createSession(
      SessionCreateRequest(
        clientRequestId: _startRequest!,
        subjectId: subject.serverSubjectId!,
        unitIds: [units.single.serverId!],
      ),
    );
    _active = s['sessionId'] as String;
    await api.timer(_active!, 'start');
  }

  @override
  Future<void> changeTimer(String action) async {
    await api.timer(_active!, action);
  }

  @override
  Future<void> saveSession(StudySession session) async {
    final id = _active!;
    await api.timer(id, 'finish');
    _serverSessions[session.id] = id;
    if (!_sessions.any((s) => s.id == session.id)) _sessions.add(session);
    _active = null;
    _startRequest = null;
    _selection = null;
    notifyListeners();
  }

  @override
  SubmissionTransfer createSubmissionTransfer() => ApiSubmissionTransfer(this);

  @override
  Future<void> saveUntimedSession(StudySession session) async {
    if (_active != null) {
      throw const ApiFailure(ApiFailureKind.rejected, '진행 중인 학습을 먼저 마쳐주세요.');
    }
    if (session.units.length != 1) {
      throw const ApiFailure(ApiFailureKind.rejected, '단원을 하나 선택해주세요.');
    }
    if (_serverSessions.containsKey(session.id)) return;
    final response = await api.createSession(
      SessionCreateRequest(
        clientRequestId: _untimedRequests.putIfAbsent(session.id, newRequestId),
        subjectId: session.subject.serverSubjectId!,
        unitIds: [session.units.single.serverId!],
      ),
    );
    _serverSessions[session.id] = response['sessionId'] as String;
    _sessions.add(session);
    notifyListeners();
  }

  @override
  void dispose() {
    submissions.dispose();
    api.client.close();
    subjectLoad.dispose();
    historyLoad.dispose();
    super.dispose();
  }
}

class ApiSubmissionTransfer implements SubmissionTransfer {
  ApiSubmissionTransfer(this.repository);
  final ApiStudyRepository repository;
  SubmissionDraft? _draft;
  @override
  Future<void> prepare(SubmissionDraft draft) async {
    _draft = draft;
    if (!repository._serverSessions.containsKey(draft.session.id) &&
        !isServerId(draft.session.id)) {
      throw const ApiFailure(
        ApiFailureKind.rejected,
        '서버 학습 세션 저장을 먼저 확인해주세요.',
      );
    }
  }

  @override
  Future<String> upload(StudyAttachment f, String requestId) async =>
      (await repository.api.upload(
            filename: f.name,
            bytes: f.bytes,
            clientUploadId: requestId,
          ))['fileId']
          as String;
  StudySubmission _record(Map<String, dynamic> data, SubmissionDraft draft) {
    final r = StudySubmission(
      id: data['submissionId'] as String,
      session: draft.session,
      title: draft.title,
      content: '',
      type: draft.type,
      attachments: draft.files,
      createdAt: DateTime.parse(data['createdAt'] as String).toLocal(),
      clientRequestId: draft.clientRequestId,
      isExample: false,
    );
    repository.submissions.publish(r);
    return r;
  }

  @override
  Future<StudySubmission> create(
    SubmissionDraft draft,
    List<UploadedAttachment> uploaded,
  ) async {
    final data = await repository.api.submit(
      SubmissionCreateRequest(
        clientRequestId: draft.clientRequestId,
        sessionId:
            repository._serverSessions[draft.session.id] ?? draft.session.id,
        type: draft.type == OutputType.concept
            ? 'CONCEPT_NOTE'
            : 'PROBLEM_SOLVING',
        inputMethod: draft.files.any((f) => f.isPdf) ? 'PDF' : 'GALLERY',
        fileIds: uploaded.map((u) => u.uploadedId).toList(),
      ),
    );
    return _record(data, draft);
  }

  @override
  Future<StudySubmission?> findByRequest(String clientRequestId) async {
    final rows = await repository.list('/submissions');
    final row = rows
        .where((r) => r['clientRequestId'] == clientRequestId)
        .firstOrNull;
    return row == null ? null : _record(row, _draft!);
  }
}
