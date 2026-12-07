/// The four-type recall bank is a separate contract from legacy /recalls.
enum RecallBankType {
  ox('OX', 'O/X'),
  choice('CHOICE', '객관식'),
  short('SHORT', '단답형'),
  essay('ESSAY', '서술형');

  const RecallBankType(this.code, this.label);
  final String code, label;
  static RecallBankType parse(Object? code) =>
      values.singleWhere((t) => t.code == code);
}

class RecallBankConfig {
  RecallBankConfig.fromJson(Map<String, dynamic> j)
    : available = j['available'] == true,
      maxQuestions = j['maxQuestions'] as int,
      types = List.unmodifiable(
        (j['questionTypes'] as List).map(RecallBankType.parse),
      );
  final bool available;
  final int maxQuestions;
  final List<RecallBankType> types;
}

class RecallBankChoice {
  RecallBankChoice.fromJson(Map<String, dynamic> j)
    : id = j['id'] as String,
      text = j['text'] as String;
  final String id, text;
}

class RecallFeedbackEntry {
  RecallFeedbackEntry.fromJson(Map<String, dynamic> j)
    : criterion = j['criterion'] as String? ?? '',
      quote = j['studentQuote'] as String?,
      explanation =
          j['explanation'] as String? ??
          j['description'] as String? ??
          j['reason'] as String? ??
          '';
  final String criterion, explanation;
  final String? quote;
}

class RecallBankFeedback {
  RecallBankFeedback.fromJson(Map<String, dynamic> j)
    : wellUnderstood = _entries(j['wellUnderstood']),
      missing = _entries(j['missing']),
      misunderstood = _entries(j['misunderstood']),
      modelAnswer =
          (j['correctConcept'] as Map)['modelAnswer'] as String? ?? '',
      explanation =
          (j['correctConcept'] as Map)['explanation'] as String? ?? '',
      nextQuestion = j['nextLearningQuestion'] as String? ?? '',
      notice = j['notice'] as String?;
  final List<RecallFeedbackEntry> wellUnderstood, missing, misunderstood;
  final String modelAnswer, explanation, nextQuestion;
  final String? notice;
  static List<RecallFeedbackEntry> _entries(Object? value) => List.unmodifiable(
    (value as List? ?? []).map(
      (e) => RecallFeedbackEntry.fromJson(Map<String, dynamic>.from(e as Map)),
    ),
  );
}

class RecallBankResult {
  RecallBankResult.fromJson(Map<String, dynamic> j)
    : verdict = j['verdict'] as String,
      score = j['score'] as num?,
      maxScore = j['maxScore'] as num?,
      needsReview = j['needsReview'] == true,
      feedback = j['feedback'] is Map
          ? RecallBankFeedback.fromJson(
              Map<String, dynamic>.from(j['feedback'] as Map),
            )
          : null;
  final String verdict;
  final num? score, maxScore;
  final bool needsReview;
  final RecallBankFeedback? feedback;
  String get label => needsReview
      ? '검토 대기 · 점수 미확정'
      : switch (verdict) {
          'CORRECT' => '정답',
          'PARTIAL' => '부분 이해',
          'INCORRECT' => '다시 생각해봐요',
          'BLANK' => '미응답',
          _ => '검토 대기 · 점수 미확정',
        };
}

class RecallBankQuestion {
  RecallBankQuestion.fromJson(Map<String, dynamic> j)
    : number = j['questionNo'] as int,
      id = j['questionId'] as String,
      type = RecallBankType.parse(j['questionType']),
      conceptCode = j['conceptCode'] as String,
      prompt = j['prompt'] as String,
      teacherReviewed = j['teacherReviewed'] == true,
      answer = j['answer'] as String?,
      choices = List.unmodifiable(
        (j['choices'] as List? ?? []).map(
          (v) => RecallBankChoice.fromJson(Map<String, dynamic>.from(v as Map)),
        ),
      ),
      result = j['result'] is Map
          ? RecallBankResult.fromJson(
              Map<String, dynamic>.from(j['result'] as Map),
            )
          : null;
  final int number;
  final String id, conceptCode, prompt;
  final RecallBankType type;
  final bool teacherReviewed;
  final String? answer;
  final List<RecallBankChoice> choices;
  final RecallBankResult? result;
  bool get hasChoices =>
      type == RecallBankType.ox || type == RecallBankType.choice;
  String displayAnswer(String? value) => value == null || value.trim().isEmpty
      ? '빈 답안'
      : choices.where((c) => c.id == value).firstOrNull?.text ?? value;
}

class RecallBankAttempt {
  RecallBankAttempt.fromJson(Map<String, dynamic> j)
    : id = j['recallAttemptId'] as String,
      sessionId = j['sessionId'] as String,
      status = j['status'] as String,
      createdAt = DateTime.parse(j['createdAt'] as String),
      questions = List.unmodifiable(
        (j['questions'] as List).map(
          (q) =>
              RecallBankQuestion.fromJson(Map<String, dynamic>.from(q as Map)),
        ),
      ) {
    if (!['READY', 'GRADING', 'COMPLETED', 'NEEDS_REVIEW'].contains(status) ||
        questions.isEmpty ||
        questions.map((q) => q.number).toSet().length != questions.length) {
      throw const FormatException('회상 응답을 확인해주세요.');
    }
  }
  final String id, sessionId, status;
  final DateTime createdAt;
  final List<RecallBankQuestion> questions;
  bool get saved => status != 'READY';
  String get label => switch (status) {
    'READY' => '작성 중',
    'GRADING' => '채점 중',
    'COMPLETED' => '채점 완료',
    _ => '검토 대기',
  };
}

class RecallBankHistory {
  RecallBankHistory.fromJson(Map<String, dynamic> j)
    : items = List.unmodifiable(
        (j['items'] as List).map(
          (v) =>
              RecallBankAttempt.fromJson(Map<String, dynamic>.from(v as Map)),
        ),
      ),
      hasMore = j['hasMore'] == true;
  final List<RecallBankAttempt> items;
  final bool hasMore;
}
