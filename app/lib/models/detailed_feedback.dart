import 'dart:typed_data';

typedef Json = Map<String, dynamic>;

Json object(Object? value) => value is Map
    ? Map<String, dynamic>.from(value)
    : throw const FormatException('첨삭 자료 형식을 확인할 수 없어요.');
List<Json> objects(Object? value) => value == null
    ? const []
    : (value as List).map(object).toList(growable: false);
List<String> strings(Object? value) =>
    value == null ? const [] : (value as List).cast<String>();

class DetailedFeedback {
  /// View data from the existing evaluation API. This does not manufacture a
  /// FEEDBACK_20261101 response or generate missing hints/solutions.
  DetailedFeedback.fromEvaluation({
    required this.itemIndex,
    required this.summary,
    required this.needsReview,
    this.grade,
    this.marks = const [],
    this.diagnoses = const [],
  }) : hints = const [],
       model = null,
       alternative = null,
       concept = null,
       visuals = const [],
       similarQuestions = const [],
       previous = const [],
       next = const [],
       flags = const [] {
    if (itemIndex < 0 || (grade != null && !['A', 'B', 'C'].contains(grade))) {
      throw const FormatException('평가 문항을 확인해주세요.');
    }
  }
  DetailedFeedback.fromJson(Json json)
    : itemIndex = json['itemIndex'] as int,
      grade = json['grade'] as String?,
      summary = FeedbackSummary.fromJson(object(json['summary'])),
      marks = objects(json['marks']).map(FeedbackMark.fromJson).toList(),
      diagnoses = objects(json['diagnoses'])
          .map(FeedbackDiagnosis.fromJson)
          .toList(),
      hints = objects(json['hints']).map(FeedbackHint.fromJson).toList(),
      model = json['modelFeedback'] == null
          ? null
          : ModelFeedback.fromJson(object(json['modelFeedback'])),
      alternative = AlternativeSolution.read(json['alternativeSolution']),
      concept = json['conceptCard'] == null
          ? null
          : FeedbackConcept.fromJson(object(json['conceptCard'])),
      visuals = objects(json['visuals']).map(FeedbackVisual.fromJson).toList(),
      similarQuestions = objects(json['similarQuestions'])
          .map(RelatedQuestion.fromJson)
          .toList(),
      previous = objects(object(json['nextSteps'])['prereq'])
          .map(FeedbackNextStep.fromJson)
          .toList(),
      next = objects(object(json['nextSteps'])['next'])
          .map(FeedbackNextStep.fromJson)
          .toList(),
      needsReview = json['needsReview'] as bool,
      flags = strings(json['flags']) {
    if (json['contractVersion'] != 'FEEDBACK_20261101' ||
        itemIndex < 0 ||
        (grade != null && !['A', 'B', 'C'].contains(grade))) {
      throw const FormatException('지원하지 않는 첨삭 결과입니다.');
    }
    if (hints.map((h) => h.level).toSet().length != hints.length) {
      throw const FormatException('힌트 단계가 중복됐어요.');
    }
  }
  final int itemIndex;
  final String? grade;
  final FeedbackSummary summary;
  final List<FeedbackMark> marks;
  final List<FeedbackDiagnosis> diagnoses;
  final List<FeedbackHint> hints;
  final ModelFeedback? model;
  final AlternativeSolution? alternative;
  final FeedbackConcept? concept;
  final List<FeedbackVisual> visuals;
  final List<RelatedQuestion> similarQuestions;
  final List<FeedbackNextStep> previous, next;
  final bool needsReview;
  final List<String> flags;
}

class FeedbackSummary {
  FeedbackSummary.fromJson(Json j)
    : headline = j['headline'] as String,
      strength = j['strength'] as String?,
      nextAction = j['nextAction'] as String,
      levelEstimate = j['levelEstimate'] == null
          ? null
          : RelatedQuestion.fromJson(object(j['levelEstimate']));
  final String headline, nextAction;
  final String? strength;
  final RelatedQuestion? levelEstimate;
}

class FeedbackMark {
  FeedbackMark.fromJson(Json j)
    : blockId = j['blockId'] as String,
      kind = j['kind'] as String,
      label = j['label'] as String {
    if (!['ERROR', 'CHECK', 'GOOD'].contains(kind)) {
      throw const FormatException('표시 종류를 확인해주세요.');
    }
  }
  final String blockId, kind, label;
}

class FeedbackDiagnosis {
  FeedbackDiagnosis.fromJson(Json j)
    : blockId = j['blockId'] as String,
      label = j['errorTypeLabel'] as String,
      quote = j['studentQuote'] as String,
      explanation = j['explanation'] as String,
      studentBelief = j['misconception'] == null
          ? null
          : object(j['misconception'])['studentBelief'] as String?,
      misconception = j['misconception'] == null
          ? null
          : object(j['misconception'])['name'] as String?;
  final String blockId, label, quote, explanation;
  final String? misconception, studentBelief;
  bool get isAdvisory => label == '보완 권장';
}

/// Optional, verified server content. Do not invent a second solution or expose
/// malformed/unverified optional content at the expense of the main feedback.
class AlternativeSolution {
  const AlternativeSolution(
    this.method,
    this.whyDifferent,
    this.steps,
    this.answer,
  );
  static AlternativeSolution? read(Object? value) {
    if (value is! Map || value['verified'] != true) return null;
    final method = value['method'],
        why = value['whyDifferent'],
        answer = value['answer'];
    final raw = value['steps'];
    if (method is! String ||
        why is! String ||
        answer is! String ||
        method.trim().isEmpty ||
        answer.trim().isEmpty ||
        raw is! List ||
        raw.isEmpty) {
      return null;
    }
    final steps = <String>[];
    for (final row in raw) {
      if (row is! Map || row['text'] is! String || row['verified'] != true) {
        return null;
      }
      steps.add(row['text'] as String);
    }
    return AlternativeSolution(method, why, List.unmodifiable(steps), answer);
  }

  final String method, whyDifferent, answer;
  final List<String> steps;
}

class FeedbackHint {
  FeedbackHint.fromJson(Json j)
    : level = j['level'] as int,
      text = j['text'] as String {
    if (level < 1 || level > 3) throw const FormatException('힌트 단계가 올바르지 않아요.');
  }
  final int level;
  final String text;
}

class FixedFeedbackLine {
  FixedFeedbackLine.fromJson(Json j)
    : original = j['original'] as String,
      fixed = j['fixed'] as String,
      verified = j['verified'] as bool?;
  final String original, fixed;
  final bool? verified;
}

class ModelFeedback {
  ModelFeedback.fromJson(Json j)
    : quote = j['quote'] as String,
      explanation = j['explanation'] as String,
      principle = j['principle'] as String?,
      habit = j['habit'] as String?,
      refutation = j['refutation'] == null
          ? null
          : object(j['refutation'])['text'] as String,
      refutationVerified =
          j['refutation'] != null &&
          object(j['refutation'])['verified'] == true,
      selfExplain = j['selfExplainPrompt'] as String,
      fixed = objects(j['fixedLines'])
          .map(FixedFeedbackLine.fromJson)
          .where((f) => f.verified != false)
          .toList();
  final String quote, explanation, selfExplain;
  final String? principle, habit, refutation;
  final bool refutationVerified;
  final List<FixedFeedbackLine> fixed;
}

class WorkedFeedbackExample {
  WorkedFeedbackExample.fromJson(Json j)
    : task = j['task'] as String,
      steps = strings(j['steps']),
      answer = j['answer'] as String,
      check = j['check'] as String;
  final String task, answer, check;
  final List<String> steps;
}

class FeedbackConcept {
  FeedbackConcept.fromJson(Json j)
    : name = j['name'] as String,
      code = j['conceptCode'] as String,
      standard = j['standardText'] as String,
      standardCode = j['standardCode'] as String,
      explanation = j['explanation'] as String,
      commonError = j['commonError'] as String,
      steps = strings(j['studySteps']),
      goals = object(j['levelGoals']).cast<String, String>(),
      artifact = j['checkArtifact'] as String,
      isDraft = object(j['source'])['status'] == 'DRAFT',
      example = j['workedExample'] == null
          ? null
          : WorkedFeedbackExample.fromJson(object(j['workedExample']));
  final String name,
      code,
      standard,
      standardCode,
      explanation,
      commonError,
      artifact;
  final List<String> steps;
  final Map<String, String> goals;
  final bool isDraft;
  final WorkedFeedbackExample? example;
}

class RelatedQuestion {
  RelatedQuestion.fromJson(Json j)
    : sourceKey = j['sourceKey'] as String,
      title = j['title'] as String? ?? '연결된 문항',
      reason = j['reason'] as String? ?? '',
      rate = (j['correctRate'] as num?)?.toDouble(),
      rateSource = j['rateSource'] as String?,
      band = j['band'] as String? {
    if (rate != null && (!rate!.isFinite || rate! < 0 || rate! > 1)) {
      throw const FormatException('정답률 범위를 확인해주세요.');
    }
  }
  final String sourceKey, title, reason;
  final double? rate;
  final String? rateSource, band;
  bool get hasRealRate =>
      rate != null &&
      (rateSource?.trim().isNotEmpty ?? false) &&
      !sourceKey.startsWith('TEAM-') &&
      !RegExp(
        '가짜|시험용|예시|추정|mock|fixture',
        caseSensitive: false,
      ).hasMatch(rateSource!);
}

class FeedbackNextStep {
  FeedbackNextStep.fromJson(Json j)
    : name = j['name'] as String,
      code = j['conceptCode'] as String,
      question = j['question'] == null
          ? null
          : RelatedQuestion.fromJson(object(j['question']));
  final String name, code;
  final RelatedQuestion? question;
}

class FeedbackVisual {
  FeedbackVisual.fromJson(Json j)
    : kind = j['kind'] as String,
      expr = j['expr'] as String? ?? '',
      derivative = j['derivative'] as String?,
      computedBy = j['computedBy'] as String?,
      intervals = objects(j['intervals']),
      criticalPoints = objects(j['criticalPoints']),
      points = (j['points'] as List? ?? [])
          .map((p) => (p as List).map((v) => (v as num).toDouble()).toList())
          .toList(),
      plotMarks = objects(j['marks']) {
    if (points.any((p) => p.length != 2 || p.any((x) => !x.isFinite))) {
      throw const FormatException('그래프 좌표가 올바르지 않아요.');
    }
  }
  final String kind, expr;
  final String? derivative, computedBy;
  final List<Json> intervals, criticalPoints, plotMarks;
  final List<List<double>> points;
}

/// Position metadata belongs to transcription, never inferred from feedback.
class FeedbackBlock {
  FeedbackBlock({
    required this.id,
    required this.page,
    required this.text,
    List<double>? bbox,
  }) : bbox = bbox == null ? null : List.unmodifiable(bbox) {
    if (page < 1 ||
        (bbox != null &&
            (bbox.length != 4 ||
                bbox.any((v) => !v.isFinite || v < 0 || v > 1) ||
                bbox[0] >= bbox[2] ||
                bbox[1] >= bbox[3]))) {
      throw const FormatException('풀이 표시 위치가 올바르지 않아요.');
    }
  }
  final String id, text;
  final int page;
  final List<double>? bbox;
}

class FeedbackSourcePage {
  FeedbackSourcePage({
    required this.number,
    required this.width,
    required this.height,
    Uint8List? bytes,
    this.isIllustration = false,
  }) : bytes = bytes?.asUnmodifiableView() {
    if (number < 1 ||
        !width.isFinite ||
        !height.isFinite ||
        width <= 0 ||
        height <= 0) {
      throw const FormatException('풀이 쪽 크기를 확인해주세요.');
    }
  }
  final int number;
  final double width, height;
  final Uint8List? bytes;
  // Keep the original read-only and provide a native array to the web codec.
  late final Uint8List? previewBytes = bytes == null
      ? null
      : Uint8List.fromList(bytes!);
  final bool isIllustration;
}

class FeedbackBundle {
  FeedbackBundle({
    required this.feedback,
    this.itemLabel,
    this.isExample = false,
    this.pages = const [],
    this.blocks = const [],
    this.evaluationDetails,
    this.sourceNotice,
    this.feedbackNotice,
    this.usesDetailedContract = false,
  }) {
    if (blocks.map((b) => b.id).toSet().length != blocks.length ||
        pages.map((p) => p.number).toSet().length != pages.length) {
      throw const FormatException('풀이 위치 정보가 중복됐어요.');
    }
  }
  final DetailedFeedback feedback;

  /// Original question label from transcription; itemIndex remains identity.
  final String? itemLabel;
  final bool isExample;
  final List<FeedbackSourcePage> pages;
  final List<FeedbackBlock> blocks;

  /// Present when rendering existing grading data, rather than the separate
  /// detailed-feedback contract. Unsupported sections must stay absent.
  final EvaluationFeedbackDetails? evaluationDetails;
  final String? sourceNotice;

  /// Availability/mode of the optional detailed response, independent of grading.
  final String? feedbackNotice;
  final bool usesDetailedContract;
}

class EvaluationFeedbackDetails {
  const EvaluationFeedbackDetails({
    required this.criteria,
    required this.concepts,
    this.conceptNotes = const [],
    this.nextQuestionDescriptions = const [],
  });
  final List<EvaluationFeedbackCriterion> criteria;
  final List<EvaluationFeedbackConcept> concepts;
  final List<String> conceptNotes, nextQuestionDescriptions;
}

class EvaluationFeedbackCriterion {
  const EvaluationFeedbackCriterion({
    required this.label,
    required this.level,
    required this.rationale,
    this.evidenceBlockIds = const [],
  });
  final String label, level, rationale;
  final List<String> evidenceBlockIds;
}

class EvaluationFeedbackConcept {
  const EvaluationFeedbackConcept({
    required this.code,
    required this.name,
    required this.reason,
  });
  final String code, name, reason;
}
