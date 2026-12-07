class BankQuestion {
  BankQuestion(this.json);
  final Map<String, dynamic> json;
  String get id => json['questionId'] as String;
  String get prompt => json['prompt'] as String? ?? '';
  String get format => json['format'] as String? ?? 'INTEGER';
  double? get correctRate => (json['correctRate'] as num?)?.toDouble();
  String? get rateSource => json['correctRateSource'] as String?;
  String? get rateUrl => json['correctRateSourceUrl'] as String?;
  List<String> get promptImages => images('PROMPT', 'promptImages');
  List<String> get explanationImages =>
      images('EXPLANATION', 'explanationImages');
  List<String> images(String role, String legacyKey) {
    // A pinned run can expose the same image through both routes. Prefer its
    // authenticated assets; legacy URLs are a fallback, not extra pages.
    final assets = <String>{
      for (final x in json['assets'] as List? ?? [])
        if ((x as Map)['role'] == role) x['contentUrl'] as String,
    };
    if (assets.isNotEmpty) return assets.toList(growable: false);
    return {
      for (final x in json[legacyKey] as List? ?? [])
        (x as Map)['url'] as String,
    }.toList(growable: false);
  }

  List<Map<String, dynamic>> get choices => [
    for (final x in json['choices'] as List? ?? [])
      Map<String, dynamic>.from(x as Map),
  ];
  String get title {
    final title = json['title'];
    if (title is String && title.trim().isNotEmpty) return title;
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
