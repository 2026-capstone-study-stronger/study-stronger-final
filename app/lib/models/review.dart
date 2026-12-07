class ReviewConcept {
  const ReviewConcept({
    required this.code,
    required this.title,
    required this.description,
    required this.subject,
    required this.unit,
    this.question,
    this.sourceSubmissionId,
  });
  final String code, title, description, subject, unit;
  final ReviewQuestion? question;
  final String? sourceSubmissionId;
}

class ReviewQuestion {
  const ReviewQuestion({
    required this.prompt,
    required this.choices,
    required this.correct,
    required this.hint,
    required this.explanation,
    this.formula,
    this.signTable = const [],
  });
  final String prompt, hint, explanation;
  final List<String> choices;
  final int correct;
  final String? formula;
  final List<(String, String)> signTable;
}
