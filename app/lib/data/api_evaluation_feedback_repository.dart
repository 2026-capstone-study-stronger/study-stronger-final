import 'dart:typed_data';
import 'dart:ui' as ui;

import '../api/api_failure.dart';
import '../api/study_api.dart';
import '../models/detailed_feedback.dart';
import 'feedback_repository.dart';

/// Uses only the server's existing GET result/transcription/page-image routes.
/// No grading request is made here and no example data is used as a fallback.
class ApiEvaluationFeedbackRepository implements FeedbackRepository {
  const ApiEvaluationFeedbackRepository(this.api);
  final StudyApi api;

  @override
  Future<FeedbackBundle?> load(FeedbackQuery query) async {
    if (query.itemIndex < 0) throw const FormatException('잘못된 문항입니다.');
    Json result;
    try {
      result = await api.result(query.submissionId);
    } on ApiFailure catch (e) {
      if (e.code == 'RESULT_NOT_READY') return null;
      rethrow;
    }
    _owned(result, query.submissionId);
    Json? raw;
    Object? detailed;
    if (result['items'] != null) {
      if (result['contractVersion'] != 'AI_20261027') {
        throw const FormatException('지원하지 않는 평가 계약입니다.');
      }
      final rows = objects(result['items']);
      final indexes = rows.map((r) => r['itemIndex']).toList();
      if (indexes.any((i) => i is! int || i < 0) ||
          indexes.toSet().length != indexes.length) {
        throw const FormatException('평가 문항 식별자가 올바르지 않아요.');
      }
      final row = rows
          .where((r) => r['itemIndex'] == query.itemIndex)
          .firstOrNull;
      if (row == null || row['status'] != 'COMPLETED') return null;
      raw = object(row['result']);
      detailed = row['detailedFeedback'];
    } else if (query.itemIndex == 0) {
      // W4 stored results use a single result envelope, not an items array.
      raw = result;
    }
    if (raw == null) return null;
    _owned(raw, query.submissionId);
    if (raw['status'] != 'COMPLETED' || raw['evaluation'] == null) return null;
    final e = object(raw['evaluation']);
    if ((e['itemIndex'] ?? 0) != query.itemIndex) {
      throw const FormatException('평가 문항이 일치하지 않아요.');
    }

    final blocks = <FeedbackBlock>[];
    final pages = <FeedbackSourcePage>[];
    String? sourceNotice;
    Json? transcription;
    try {
      transcription = await api.transcription(query.submissionId);
    } catch (_) {
      sourceNotice = '풀이 자료를 불러오지 못했어요. 평가 내용은 아래에서 확인할 수 있어요.';
    }
    if (transcription != null) {
      _owned(transcription, query.submissionId);
      if (e['transcriptionId'] == null ||
          e['transcriptionVersion'] == null ||
          transcription['transcriptionId'] != e['transcriptionId'] ||
          transcription['version'] != e['transcriptionVersion']) {
        sourceNotice = '평가에 사용된 풀이와 현재 풀이의 버전을 확인할 수 없어 위치 표시를 생략했어요.';
      } else {
        final items = objects(transcription['items']);
        if (query.itemIndex >= items.length) {
          sourceNotice = '이 문항의 풀이 자료가 없어 위치 표시를 생략했어요.';
        } else {
          final item = items[query.itemIndex];
          for (final b in [
            ...objects(item['printedBlocks']),
            ...objects(item['studentBlocks']),
          ]) {
            blocks.add(
              FeedbackBlock(
                id: b['blockId'] as String,
                page: b['page'] as int,
                text: b['content'] as String,
                bbox: (b['bbox'] as List?)
                    ?.map((n) => (n as num).toDouble())
                    .toList(),
              ),
            );
          }
          final knownPages = objects(transcription['pages'])
              .map((p) => p['page'])
              .toSet();
          final pageNumbers = blocks.map((b) => b.page).toSet().toList()
            ..sort();
          for (final page in pageNumbers) {
            if (!knownPages.contains(page)) continue;
            try {
              final bytes = Uint8List.fromList(
                await api.client.download(
                  '/submissions/${serverId(query.submissionId)}/pages/$page/image',
                ),
              );
              final codec = await ui.instantiateImageCodec(bytes);
              try {
                final frame = await codec.getNextFrame();
                try {
                  pages.add(
                    FeedbackSourcePage(
                      number: page,
                      width: frame.image.width.toDouble(),
                      height: frame.image.height.toDouble(),
                      bytes: bytes,
                    ),
                  );
                } finally {
                  frame.image.dispose();
                }
              } finally {
                codec.dispose();
              }
            } catch (_) {
              sourceNotice = '일부 풀이 이미지를 불러오지 못했어요. 읽은 풀이와 평가 내용으로 확인해주세요.';
            }
          }
        }
      }
    }
    final basic = evaluationFeedbackBundle(
      e,
      query.itemIndex,
      blocks: blocks,
      pages: pages,
      sourceNotice: sourceNotice,
    );
    return _withDetailedFeedback(basic, detailed);
  }

  static void _owned(Json envelope, String submissionId) {
    if (envelope['submissionId'] != submissionId) {
      throw const FormatException('제출물이 일치하지 않아요.');
    }
  }
}

/// A failed/absent 07 response never removes the independently saved evaluation.
FeedbackBundle _withDetailedFeedback(FeedbackBundle basic, Object? value) {
  DetailedFeedback? detailed;
  String? notice;
  if (value == null) {
    notice = '상세 첨삭은 아직 제공되지 않았어요. 저장된 평가와 풀이를 확인할 수 있어요.';
  } else {
    try {
      final envelope = object(value);
      switch (envelope['status']) {
        case 'COMPLETED':
          if (envelope['contractVersion'] != 'FEEDBACK_20261101' ||
              envelope['version'] is! int ||
              (envelope['version'] as int) < 1 ||
              envelope['needsReview'] is! bool ||
              !['live', 'mock'].contains(envelope['mode'])) {
            throw const FormatException('상세 첨삭 계약 불일치');
          }
          final parsed = DetailedFeedback.fromJson(object(envelope['payload']));
          if (parsed.itemIndex != basic.feedback.itemIndex ||
              parsed.grade != basic.feedback.grade ||
              parsed.needsReview != envelope['needsReview']) {
            throw const FormatException('상세 첨삭 문항·평가 불일치');
          }
          // Either stage can require review; a later payload cannot clear it.
          detailed = basic.feedback.needsReview && !parsed.needsReview
              ? DetailedFeedback.fromJson({
                  ...object(envelope['payload']),
                  'needsReview': true,
                })
              : parsed;
          if (envelope['mode'] == 'mock') {
            notice = '서버 모의 첨삭 · 실제 AI 분석 결과가 아니에요.';
          }
        case 'FAILED':
          notice = '상세 첨삭을 만들지 못했어요. 저장된 평가 결과는 그대로 확인할 수 있어요.';
        case 'SKIPPED':
          notice = '이 문항은 상세 첨삭 대상이 아니에요. 저장된 평가를 확인해주세요.';
        default:
          notice = '상세 첨삭이 아직 준비되지 않았어요. 잠시 뒤 다시 확인해주세요.';
      }
    } catch (_) {
      detailed = null;
      notice = '상세 첨삭의 문항 정보를 확인하지 못했어요. 기존 평가 결과를 표시해요.';
    }
  }
  return FeedbackBundle(
    feedback: detailed ?? basic.feedback,
    itemLabel: basic.itemLabel,
    isExample: basic.isExample,
    pages: basic.pages,
    blocks: basic.blocks,
    sourceNotice: basic.sourceNotice,
    evaluationDetails: basic.evaluationDetails,
    feedbackNotice: notice,
    usesDetailedContract: detailed != null,
  );
}

/// A deterministic presentation adapter, not a new AI analysis.
FeedbackBundle evaluationFeedbackBundle(
  Json e,
  int itemIndex, {
  List<FeedbackBlock> blocks = const [],
  List<FeedbackSourcePage> pages = const [],
  String? sourceNotice,
  bool isExample = false,
}) {
  final summary = e['feedbackSummary'] == null
      ? <String, dynamic>{}
      : object(e['feedbackSummary']);
  final detail = e['feedbackDetail'] == null
      ? <String, dynamic>{}
      : object(e['feedbackDetail']);
  final marks = <FeedbackMark>[];
  final diagnoses = <FeedbackDiagnosis>[];
  final byId = {for (final b in blocks) b.id: b};
  for (final error in objects(e['errors'])) {
    final ids = strings(error['evidenceBlockIds']);
    final known = ids.where(byId.containsKey).toList();
    final label = error['advisory'] == true
        ? '보완 권장'
        : switch (error['type']) {
            'CALCULATION' || 'CALCULATION_ERROR' => '계산 확인',
            'CONCEPT' || 'CONCEPT_ERROR' => '개념 확인',
            'REASONING' || 'REASONING_ERROR' => '풀이 근거 확인',
            'NOTATION' || 'NOTATION_ERROR' => '표기 확인',
            _ => '풀이 확인',
          };
    for (final id in known) {
      if (!marks.any((m) => m.blockId == id)) {
        marks.add(
          FeedbackMark.fromJson({
            'blockId': id,
            'kind': error['advisory'] == true ? 'CHECK' : 'ERROR',
            'label': label,
          }),
        );
      }
    }
    diagnoses.add(
      FeedbackDiagnosis.fromJson({
        'blockId': known.firstOrNull ?? '',
        'errorTypeLabel': label,
        'studentQuote': known.map((id) => byId[id]!.text).join('\n'),
        'explanation': error['description'] as String,
      }),
    );
  }
  return FeedbackBundle(
    feedback: DetailedFeedback.fromEvaluation(
      itemIndex: itemIndex,
      grade: e['resultStatus'] == 'INVALID' ? null : e['grade'] as String?,
      needsReview:
          e['resultStatus'] == 'NEEDS_REVIEW' || e['isProvisional'] == true,
      summary: FeedbackSummary.fromJson({
        'headline': e['feedback'] as String? ?? '',
        'strength':
            summary['strength'] ?? strings(detail['strengths']).join('\n'),
        'nextAction': summary['nextAction'] ?? e['nextDirection'] ?? '',
      }),
      marks: marks,
      diagnoses: diagnoses,
    ),
    itemLabel: e['itemLabel'] as String?,
    isExample: isExample,
    blocks: blocks,
    pages: pages,
    sourceNotice: sourceNotice,
    evaluationDetails: EvaluationFeedbackDetails(
      criteria: [
        for (final c in objects(e['criteria']))
          EvaluationFeedbackCriterion(
            label: c['label'] as String,
            level: c['level'] as String,
            rationale: c['rationale'] as String? ?? '',
            evidenceBlockIds: strings(c['evidenceBlockIds']),
          ),
      ],
      concepts: [
        for (final c in objects(e['weakConcepts']))
          EvaluationFeedbackConcept(
            code: c['conceptId'] as String,
            name: c['name'] as String,
            reason: c['reason'] as String,
          ),
      ],
      conceptNotes: strings(detail['concepts']),
      nextQuestionDescriptions: strings(detail['nextQuestions']),
    ),
  );
}
