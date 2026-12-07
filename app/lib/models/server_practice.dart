import '../api/api_failure.dart';
import '../api/study_api.dart' show serverId;
import 'question_bank.dart' show BankQuestion;
import 'subject_rating.dart';

Never invalidPracticeResponse() => throw const ApiFailure(
  ApiFailureKind.invalidResponse,
  '문제·복습 응답 형식을 확인해주세요.',
);

String practiceString(Map<String, dynamic> json, String key) {
  final value = json[key];
  if (value is! String || value.isEmpty) invalidPracticeResponse();
  return value;
}

List<Map<String, dynamic>> practiceObjects(dynamic value) {
  if (value is! List || value.any((e) => e is! Map<String, dynamic>)) {
    invalidPracticeResponse();
  }
  return value.cast<Map<String, dynamic>>();
}

class ServerChoice {
  const ServerChoice(this.id, this.text);
  final String id, text;
}

class ServerQuestion {
  const ServerQuestion({
    required this.id,
    required this.versionId,
    required this.prompt,
    required this.format,
    required this.choices,
    this.snapshot = const {},
    this.title = '기출 문제',
    this.correctRate,
    this.questionRating,
    this.rateSource,
    this.rateUrl,
    this.promptImages = const [],
  });
  final Map<String, dynamic> snapshot;
  final String title;
  final double? correctRate;
  final int? questionRating;
  final String? rateSource, rateUrl;
  final List<String> promptImages;
  final String id, versionId, prompt, format;
  final List<ServerChoice> choices;
  factory ServerQuestion.fromJson(Map<String, dynamic> json) {
    final bank = BankQuestion(json);
    final format = practiceString(json, 'format');
    if (!['CHOICE', 'INTEGER'].contains(format)) invalidPracticeResponse();
    final choices = <ServerChoice>[
      for (final choice in practiceObjects(json['choices'] ?? []))
        ServerChoice(
          practiceString(choice, 'id'),
          practiceString(choice, 'text'),
        ),
    ];
    if (choices.map((c) => c.id).toSet().length != choices.length ||
        (format == 'CHOICE' && choices.isEmpty)) {
      invalidPracticeResponse();
    }
    return ServerQuestion(
      id: serverId(practiceString(json, 'questionId')),
      versionId: serverId(practiceString(json, 'questionVersionId')),
      prompt: json['prompt'] as String? ?? '',
      snapshot: Map<String, dynamic>.unmodifiable(json),
      title: bank.title,
      correctRate: bank.correctRate,
      questionRating: questionRatingValue(json),
      rateSource: bank.rateSource,
      rateUrl: bank.rateUrl,
      promptImages: List.unmodifiable(bank.promptImages),
      format: format,
      choices: List.unmodifiable(choices),
    );
  }
}

class ImmediateReviewQuestion {
  const ImmediateReviewQuestion(this.question, this.sourceSubmissionId);
  final ServerQuestion question;
  final String sourceSubmissionId;

  factory ImmediateReviewQuestion.fromJson(Map<String, dynamic> json) =>
      ImmediateReviewQuestion(
        ServerQuestion.fromJson(json),
        serverId(practiceString(json, 'sourceSubmissionId')),
      );
}

class ServerRunItem {
  const ServerRunItem({
    required this.id,
    required this.question,
    this.answer,
    this.isCorrect,
    this.ratingResult,
    this.correctAnswer,
    this.explanation,
    this.explanationImages = const [],
  });
  final List<String> explanationImages;
  final String id;
  final ServerQuestion question;
  final String? answer, correctAnswer, explanation;
  final bool? isCorrect;
  final ItemRatingResult? ratingResult;
  factory ServerRunItem.fromJson(Map<String, dynamic> json) {
    if ([
          'answer',
          'correctAnswer',
          'explanation',
        ].any((key) => json[key] != null && json[key] is! String) ||
        (json['isCorrect'] != null && json['isCorrect'] is! bool)) {
      invalidPracticeResponse();
    }
    return ServerRunItem(
      id: serverId(practiceString(json, 'itemId')),
      question: ServerQuestion.fromJson(json),
      answer: json['answer'] as String?,
      isCorrect: json['isCorrect'] as bool?,
      ratingResult: json['ratingResult'] == null
          ? null
          : ItemRatingResult.fromJson(json['ratingResult']),
      correctAnswer: json['correctAnswer'] as String?,
      explanation: json['explanation'] as String?,
      explanationImages: List.unmodifiable(
        BankQuestion(json).explanationImages,
      ),
    );
  }
}

class ServerQuestionRun {
  const ServerQuestionRun({
    required this.id,
    required this.status,
    required this.items,
    required this.ratingStatus,
    this.rated = false,
    this.correctCount,
  });
  final String id, status, ratingStatus;
  final bool rated;
  final List<ServerRunItem> items;
  final int? correctCount;
  bool get completed => status == 'COMPLETED';
  factory ServerQuestionRun.fromJson(Map<String, dynamic> json) {
    final items = practiceObjects(json['items'])
        .map(ServerRunItem.fromJson)
        .toList();
    final count = json['correctCount'];
    final rated = json['ratingMode'] == 'RATED';
    if (items.isEmpty ||
        (rated && items.any((item) => item.ratingResult == null)) ||
        items.map((i) => i.id).toSet().length != items.length ||
        (count != null &&
            (count is! int || count < 0 || count > items.length))) {
      invalidPracticeResponse();
    }
    return ServerQuestionRun(
      id: serverId(practiceString(json, 'runId')),
      status: practiceString(json, 'status'),
      items: List.unmodifiable(items),
      ratingStatus: practiceString(json, 'ratingStatus'),
      rated: rated,
      correctCount: count as int?,
    );
  }
}

class ServerReviewTask {
  const ServerReviewTask({
    required this.id,
    required this.conceptCode,
    required this.conceptName,
    required this.dueAt,
    required this.stageIndex,
  });
  final String id, conceptCode, conceptName;
  final DateTime dueAt;
  final int stageIndex;
  factory ServerReviewTask.fromJson(Map<String, dynamic> json) {
    final due = DateTime.tryParse(practiceString(json, 'dueAt'));
    if (due == null ||
        json['stageIndex'] is! int ||
        json['status'] != 'SCHEDULED') {
      invalidPracticeResponse();
    }
    return ServerReviewTask(
      id: serverId(practiceString(json, 'reviewId')),
      conceptCode: practiceString(json, 'conceptId'),
      conceptName: practiceString(json, 'conceptName'),
      dueAt: due,
      stageIndex: json['stageIndex'] as int,
    );
  }
}

class ServerRecallQuestion {
  const ServerRecallQuestion({
    required this.number,
    required this.question,
    this.answer,
    this.isCorrect,
    this.feedback,
    this.questionType,
    this.verdict,
  });
  final int number;
  final String question;
  final String? answer, feedback, questionType, verdict;
  final bool? isCorrect;
  factory ServerRecallQuestion.fromJson(Map<String, dynamic> json) {
    if (json['questionNo'] is! int ||
        (json['questionNo'] as int) < 1 ||
        (json['isCorrect'] != null && json['isCorrect'] is! bool) ||
        [
          'answer',
          'feedback',
        ].any((key) => json[key] != null && json[key] is! String)) {
      invalidPracticeResponse();
    }
    return ServerRecallQuestion(
      number: json['questionNo'] as int,
      question: practiceString(json, 'question'),
      answer: json['answer'] as String?,
      isCorrect: json['isCorrect'] as bool?,
      feedback: json['feedback'] as String?,
      questionType: json['questionType'] as String?,
      verdict: json['result'] is Map
          ? (json['result'] as Map)['verdict'] as String?
          : json['verdict'] as String?,
    );
  }
}

class ServerRecall {
  const ServerRecall({
    required this.id,
    required this.status,
    required this.questions,
    this.evaluationStatus = 'NOT_REQUESTED',
  });
  final String id, status, evaluationStatus;
  final List<ServerRecallQuestion> questions;
  factory ServerRecall.fromJson(Map<String, dynamic> json) => ServerRecall(
    id: serverId(practiceString(json, 'recallId')),
    status: practiceString(json, 'status'),
    evaluationStatus: json['evaluationStatus'] as String? ?? 'NOT_REQUESTED',
    questions: List.unmodifiable(
      practiceObjects(json['questions']).map(ServerRecallQuestion.fromJson),
    ),
  );
}

class ServerPage<T> {
  const ServerPage(this.items, this.hasMore);
  final List<T> items;
  final bool hasMore;
}
