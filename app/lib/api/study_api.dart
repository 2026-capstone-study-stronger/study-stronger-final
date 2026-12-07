import 'api_client.dart';
import 'api_failure.dart';
import '../models/transcription.dart';

bool isServerId(String value) => RegExp(
  r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$',
).hasMatch(value);
String serverId(String value) {
  if (!isServerId(value)) {
    throw const ApiFailure(ApiFailureKind.rejected, '서버에서 받은 식별자가 필요해요.');
  }
  return value;
}

/// Request DTOs follow API_008_openapi.json. UI local ids never become UUIDs.
class SessionCreateRequest {
  SessionCreateRequest({
    required this.clientRequestId,
    required this.subjectId,
    required List<String> unitIds,
  }) : unitIds = List.unmodifiable(unitIds);
  final String clientRequestId, subjectId;
  final List<String> unitIds;
  Map<String, dynamic> toJson() {
    if (unitIds.length > 1) {
      throw const ApiFailure(
        ApiFailureKind.rejected,
        '복수 단원 저장 방식은 팀 협의가 필요해요.',
      );
    }
    return {
      'clientRequestId': serverId(clientRequestId),
      'subjectId': serverId(subjectId),
      'sessionKind': 'FILE_STUDY',
      if (unitIds.isNotEmpty) 'unitId': serverId(unitIds.single),
    };
  }
}

class SubmissionCreateRequest {
  SubmissionCreateRequest({
    required this.clientRequestId,
    required this.sessionId,
    required this.type,
    required this.inputMethod,
    required List<String> fileIds,
  }) : fileIds = List.unmodifiable(fileIds);
  final String clientRequestId, sessionId, type, inputMethod;
  final List<String> fileIds;
  Map<String, dynamic> toJson() {
    if (!['CONCEPT_NOTE', 'PROBLEM_SOLVING', 'MIXED'].contains(type) ||
        !['PDF', 'CAMERA', 'GALLERY'].contains(inputMethod) ||
        fileIds.isEmpty ||
        fileIds.length > 20 ||
        fileIds.toSet().length != fileIds.length) {
      throw const ApiFailure(ApiFailureKind.rejected, '제출 유형·파일 정보를 확인해주세요.');
    }
    return {
      'clientRequestId': serverId(clientRequestId),
      'sessionId': serverId(sessionId),
      'type': type,
      'inputMethod': inputMethod,
      'fileIds': fileIds.map(serverId).toList(),
    };
  }
}

class ApiPage {
  ApiPage({required this.items, this.total, this.hasMore});
  final List<Map<String, dynamic>> items;
  final int? total;
  final bool? hasMore;
  factory ApiPage.fromJson(Map<String, dynamic> json) {
    final items = json['items'];
    if (items is! List ||
        items.any((e) => e is! Map<String, dynamic>) ||
        (json['total'] != null &&
            (json['total'] is! int || (json['total'] as int) < 0)) ||
        (json['hasMore'] != null && json['hasMore'] is! bool)) {
      throw const ApiFailure(
        ApiFailureKind.invalidResponse,
        '목록 응답 형식을 확인해주세요.',
      );
    }
    return ApiPage(
      items: List.unmodifiable(items.cast<Map<String, dynamic>>()),
      total: json['total'] as int?,
      hasMore: json['hasMore'] as bool?,
    );
  }
}

enum RemoteJobState {
  waitingIntegration,
  queued,
  running,
  succeeded,
  completed,
  failed,
  cancelled,
  rejected,
  unknown,
}

enum RemoteProcessingStage { transcribing, waitingConfirm, evaluating, unknown }

class ProcessingSnapshot {
  const ProcessingSnapshot({
    this.jobState,
    this.timerStatus,
    this.evaluationStatus,
    this.rawStatus,
    this.stage,
    this.rawStage,
    this.score,
    this.exp,
  });
  final RemoteJobState? jobState;
  final String? timerStatus, evaluationStatus, rawStatus;
  final RemoteProcessingStage? stage;
  final String? rawStage;
  final num? score, exp;
  factory ProcessingSnapshot.fromJson(Map<String, dynamic> json) {
    if ([
          'status',
          'processingStatus',
          'timerStatus',
          'gradingStatus',
          'stage',
        ].any((key) => json[key] != null && json[key] is! String) ||
        ['score', 'exp'].any((key) => json[key] != null && json[key] is! num)) {
      throw const ApiFailure(
        ApiFailureKind.invalidResponse,
        '처리 상태 응답 형식을 확인해주세요.',
      );
    }
    return ProcessingSnapshot(
      rawStatus: (json['status'] ?? json['processingStatus']) as String?,
      rawStage: json['stage'] as String?,
      stage: switch (json['stage']) {
        'TRANSCRIBING' => RemoteProcessingStage.transcribing,
        'WAITING_CONFIRM' => RemoteProcessingStage.waitingConfirm,
        'EVALUATING' => RemoteProcessingStage.evaluating,
        null => null,
        _ => RemoteProcessingStage.unknown,
      },
      jobState: switch (json['status'] ?? json['processingStatus']) {
        'WAITING_INTEGRATION' => RemoteJobState.waitingIntegration,
        'QUEUED' => RemoteJobState.queued,
        'RUNNING' || 'PROCESSING' => RemoteJobState.running,
        'SUCCEEDED' => RemoteJobState.succeeded,
        'COMPLETED' => RemoteJobState.completed,
        'FAILED' => RemoteJobState.failed,
        'CANCELLED' => RemoteJobState.cancelled,
        'REJECTED' => RemoteJobState.rejected,
        null => null,
        _ => RemoteJobState.unknown,
      },
      timerStatus: json['timerStatus'] as String?,
      evaluationStatus: json['gradingStatus'] as String?,
      score: json['score'] as num?,
      exp: json['exp'] as num?,
    );
  }
}

/// Prepared endpoints, not yet a screen repository. No server is contacted at startup.
class StudyApi {
  StudyApi(this.client);
  final ApiClient client;
  Future<Map<String, dynamic>> checkConnection() =>
      client.request('GET', '/connection');
  Future<ApiPage> subjects() async =>
      ApiPage.fromJson(await client.request('GET', '/subjects'));
  Future<ApiPage> units(String subjectId) async => ApiPage.fromJson(
    await client.request('GET', '/subjects/${serverId(subjectId)}/units'),
  );
  Future<ApiPage> concepts(String unitId) async => ApiPage.fromJson(
    await client.request('GET', '/units/${serverId(unitId)}/concepts'),
  );
  Future<Map<String, dynamic>> upload({
    required String filename,
    required List<int> bytes,
    required String clientUploadId,
  }) => client.uploadFile(
    filename: filename,
    bytes: bytes,
    clientUploadId: serverId(clientUploadId),
  );
  Future<Map<String, dynamic>> createSession(SessionCreateRequest request) =>
      client.request('POST', '/sessions', body: request.toJson());
  Future<Map<String, dynamic>> timer(String id, String action) {
    if (!['start', 'pause', 'resume', 'finish'].contains(action)) {
      throw ArgumentError('Unknown timer action');
    }
    return client.request('POST', '/sessions/${serverId(id)}/$action');
  }

  Future<Map<String, dynamic>> submit(SubmissionCreateRequest request) =>
      client.request('POST', '/submissions', body: request.toJson());
  Future<Map<String, dynamic>> status(String id) =>
      client.request('GET', '/submissions/${serverId(id)}/status');
  Future<Map<String, dynamic>> result(String id) =>
      client.request('GET', '/submissions/${serverId(id)}/result');
  Future<Map<String, dynamic>> transcription(String id) =>
      client.request('GET', '/submissions/${serverId(id)}/transcription');
  Future<Map<String, dynamic>> confirmTranscription(
    String id,
    TranscriptionDraft draft,
  ) => client.request(
    'POST',
    '/submissions/${serverId(id)}/transcription/confirm',
    body: draft.toConfirmationJson(),
  );
  Future<Map<String, dynamic>> evaluate(String id) =>
      client.request('POST', '/submissions/${serverId(id)}/evaluate');
  Future<ApiPage> history(String start, String end) async => ApiPage.fromJson(
    await client.request(
      'GET',
      '/history',
      query: {'startDate': start, 'endDate': end},
    ),
  );
  Future<Map<String, dynamic>> statistics(String start, String end) =>
      client.request(
        'GET',
        '/statistics',
        query: {'startDate': start, 'endDate': end},
      );
  Future<Map<String, dynamic>> calendar(String start, String end) => client
      .request('GET', '/calendar', query: {'startDate': start, 'endDate': end});
}
