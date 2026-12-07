import 'dart:typed_data';

class ReadingCheck {
  ReadingCheck({
    required this.blockId,
    this.lineIndex,
    required this.originalReading,
    String? reading,
    this.confirmed = false,
    this.page = 1,
    List<double>? bbox,
    Uint8List? imageBytes,
  }) : reading = reading ?? originalReading,
       bbox = bbox == null ? null : List.unmodifiable(bbox),
       imageBytes = imageBytes?.asUnmodifiableView() {
    if (bbox != null &&
        (bbox.length != 4 ||
            bbox.any((v) => !v.isFinite || v < 0 || v > 1) ||
            bbox[0] >= bbox[2] ||
            bbox[1] >= bbox[3])) {
      throw const FormatException('잘못된 확인 영역입니다.');
    }
  }
  final String blockId, originalReading, reading;
  final int? lineIndex;
  final bool confirmed;
  final int page;
  final List<double>? bbox;
  final Uint8List? imageBytes;
  String get key => '$blockId:${lineIndex ?? "block"}';
  bool get edited => reading != originalReading;
  ReadingCheck copyWith({String? reading, bool? confirmed}) => ReadingCheck(
    blockId: blockId,
    lineIndex: lineIndex,
    originalReading: originalReading,
    reading: reading ?? this.reading,
    confirmed: confirmed ?? this.confirmed,
    page: page,
    bbox: bbox,
    imageBytes: imageBytes,
  );
}

class FinalAnswerCheck {
  FinalAnswerCheck({
    required this.itemIndex,
    this.itemLabel,
    required this.question,
    required List<String> choices,
    this.answer,
  }) : choices = List.unmodifiable(choices);
  final int itemIndex;
  final String? itemLabel;
  final String question;
  final List<String> choices;
  final String? answer;
  String get label => itemLabel ?? '${itemIndex + 1}';
  FinalAnswerCheck withAnswer(String value) => FinalAnswerCheck(
    itemIndex: itemIndex,
    itemLabel: itemLabel,
    question: question,
    choices: choices,
    answer: value,
  );
}

/// Local editable state. Version remains unchanged until acknowledged by a
/// repository; the confirmation payload uses the version originally fetched.
class TranscriptionDraft {
  TranscriptionDraft({
    required List<ReadingCheck> checks,
    required List<FinalAnswerCheck> questions,
    this.version = 1,
    this.confirmed = false,
    this.isExample = false,
  }) : checks = List.unmodifiable(checks),
       questions = List.unmodifiable(questions) {
    if (checks.length > 3 ||
        checks.map((c) => c.key).toSet().length != checks.length ||
        questions.map((q) => q.itemIndex).toSet().length != questions.length ||
        version < 1) {
      throw const FormatException('확인 항목을 다시 불러와주세요.');
    }
  }
  factory TranscriptionDraft.example() => TranscriptionDraft(
    isExample: true,
    checks: [ReadingCheck(blockId: 'p1-b1', originalReading: '5 + k = 10')],
    questions: [
      FinalAnswerCheck(
        itemIndex: 0,
        question: '1번 문항의 최종 답은 무엇인가요?',
        choices: ['5', '37'],
      ),
    ],
  );
  factory TranscriptionDraft.multipleExample() => TranscriptionDraft(
    isExample: true,
    checks: [
      for (var i = 0; i < 3; i++)
        ReadingCheck(
          blockId: 'p${i + 1}-b1',
          page: i + 1,
          originalReading: ['5 + k = 10', 'x² = 9', 'x > 0'][i],
        ),
    ],
    questions: [
      FinalAnswerCheck(
        itemIndex: 0,
        question: '첫 번째 풀이의 최종 답을 확인해주세요.',
        choices: ['5', '37'],
      ),
      FinalAnswerCheck(
        itemIndex: 1,
        question: '두 번째 풀이의 최종 답을 확인해주세요.',
        choices: ['3', '-3'],
      ),
    ],
  );
  final List<ReadingCheck> checks;

  /// Only ASK questions belong here. No answer is required when this is empty.
  final List<FinalAnswerCheck> questions;
  final int version;
  final bool confirmed, isExample;
  bool get isComplete =>
      checks.every(
        (c) =>
            c.confirmed &&
            c.reading.trim().isNotEmpty &&
            c.reading.length <= 20000,
      ) &&
      questions.every(
        (q) => q.answer?.trim().isNotEmpty == true && q.answer!.length <= 256,
      );
  TranscriptionDraft _with(
    List<ReadingCheck> c,
    List<FinalAnswerCheck> q, {
    int? version,
    bool? confirmed,
  }) => TranscriptionDraft(
    checks: c,
    questions: q,
    version: version ?? this.version,
    confirmed: confirmed ?? this.confirmed,
    isExample: isExample,
  );
  TranscriptionDraft updateReading(
    String key, {
    String? reading,
    bool? confirmed,
  }) => _with([
    for (final c in checks)
      c.key == key ? c.copyWith(reading: reading, confirmed: confirmed) : c,
  ], questions);
  TranscriptionDraft answerQuestion(int itemIndex, String answer) =>
      _with(checks, [
        for (final q in questions)
          q.itemIndex == itemIndex ? q.withAnswer(answer) : q,
      ]);
  Map<String, dynamic> toConfirmationJson() {
    if (!isComplete) throw StateError('모든 확인 항목을 마쳐주세요.');
    return {
      'version': version,
      'edits': [
        for (final c in checks)
          if (c.edited)
            {
              'blockId': c.blockId,
              if (c.lineIndex != null) 'lineIndex': c.lineIndex,
              'content': c.reading.trim(),
            },
      ],
      'answers': [
        for (final q in questions)
          {'itemIndex': q.itemIndex, 'finalAnswer': q.answer!.trim()},
      ],
    };
  }

  TranscriptionDraft confirm() =>
      _with(checks, questions, version: version + 1, confirmed: true);

  // Compatibility for the original single-item preview and its callers.
  String get reading => checks.first.reading;
  bool get readingConfirmed => checks.first.confirmed;
  String? get finalAnswer => questions.firstOrNull?.answer;
  TranscriptionDraft copyWith({
    String? reading,
    bool? readingConfirmed,
    String? finalAnswer,
  }) {
    var next = updateReading(
      checks.first.key,
      reading: reading,
      confirmed: readingConfirmed,
    );
    if (finalAnswer != null && questions.isNotEmpty) {
      next = next.answerQuestion(questions.first.itemIndex, finalAnswer);
    }
    return next;
  }
}
