import 'dart:typed_data';

import '../models/subject_rating.dart';

abstract interface class QuestionBankProvider {
  QuestionRepository get questionBank;
}

abstract interface class QuestionDiscoveryRepository {
  Future<Map<String, dynamic>> catalog();
  Future<Map<String, dynamic>> collections({String? courseId, String? unitId});
  Future<QuestionPage> explore({
    String? courseId,
    String? unitId,
    String difficulty = 'ALL',
    String? collectionKey,
    int offset = 0,
  });
}

abstract interface class QuestionRepository {
  Future<QuestionPage> list({int offset = 0});
  Future<QuestionPage> forSubmission(String submissionId);
  Future<QuestionPage> forReview(String reviewId);
  Future<Map<String, dynamic>> start(
    String questionId,
    String requestId, {
    String? reviewId,
    String? sourceSubmissionId,
  });
  Future<Map<String, dynamic>> answer(
    String runId,
    String itemId,
    String answer,
  );
  Future<Uint8List> image(String path);
}

class BankQuestion {
  BankQuestion(this.json);
  final Map<String, dynamic> json;
  String get id => json['questionId'] as String;
  String get prompt => json['prompt'] as String? ?? '';
  String get format => json['format'] as String? ?? 'INTEGER';
  int? get questionRating => questionRatingValue(json);
  double? get correctRate => (json['correctRate'] as num?)?.toDouble();
  String? get rateSource => json['correctRateSource'] as String?;
  String? get rateUrl => json['correctRateSourceUrl'] as String?;
  List<String> get promptImages => [
    for (final x in json['promptImages'] as List? ?? [])
      (x as Map)['url'] as String,
  ];
  List<Map<String, dynamic>> get choices => [
    for (final x in json['choices'] as List? ?? [])
      Map<String, dynamic>.from(x as Map),
  ];
  String get title {
    if (json['title'] is String && (json['title'] as String).isNotEmpty) {
      return json['title'] as String;
    }
    final source = json['sourceMetadata'] as Map? ?? {};
    final year = source['schoolYear'];
    final number = source['number'];
    if (year != null && number != null) {
      return '$year학년도 ${source['exam'] ?? ''} ${source['section'] ?? ''} $number번'
          .trim();
    }
    return json['sourceKey'] as String? ?? '기출 문제';
  }
}

class QuestionPage {
  QuestionPage(
    this.items, {
    this.hasMore = false,
    this.reviewId,
    this.coverage,
  });
  final List<BankQuestion> items;
  final bool hasMore;
  final String? reviewId;
  final Map<String, dynamic>? coverage;
  factory QuestionPage.fromJson(Map<String, dynamic> data) => QuestionPage(
    [
      for (final x in data['items'] as List? ?? [])
        BankQuestion(Map<String, dynamic>.from(x as Map)),
    ],
    hasMore: data['hasMore'] == true,
    reviewId: data['reviewId'] as String?,
    coverage: data['coverage'] is Map
        ? Map<String, dynamic>.from(data['coverage'] as Map)
        : null,
  );
}
