/// Counts reported by the server, independent of the UI's elapsed-time ticker.
class EvaluationCounts {
  const EvaluationCounts({this.total, this.processed = 0, this.completed = 0});
  factory EvaluationCounts.fromJson(Map<String, dynamic> json) {
    int count(String key) {
      final value = json[key];
      if (value == null) return 0;
      if (value is! int || value < 0) {
        throw const FormatException('문항 수가 올바르지 않아요.');
      }
      return value;
    }

    final total = json['itemCount'];
    final processed = count('processedItemCount');
    final completed = count('completedItemCount');
    if ((total != null && (total is! int || total < 0)) ||
        completed > processed ||
        (total is int && processed > total)) {
      throw const FormatException('채점 진행 정보를 확인해주세요.');
    }
    return EvaluationCounts(
      total: total as int?,
      processed: processed,
      completed: completed,
    );
  }
  final int? total;
  final int processed, completed;
}

class ExcludedEvaluationItem {
  ExcludedEvaluationItem.fromJson(Map<String, dynamic> json)
    : label = json['itemLabel'] as String?,
      reason = json['reason'] as String,
      note = json['note'] as String? ?? '',
      pages = List<int>.unmodifiable(
        (json['pages'] as List? ?? []).cast<int>(),
      ) {
    if (pages.any((page) => page < 1)) {
      throw const FormatException('제외 문항의 쪽을 확인해주세요.');
    }
  }
  final String? label;
  final String reason, note;
  final List<int> pages;
  String get explanation => switch (reason) {
    'CUT_OFF' => '사진 경계에 걸려 채점하지 않았어요',
    'NO_STUDENT_WORK' => '풀이가 없어 채점하지 않았어요',
    _ => '이 문항은 채점하지 않았어요',
  };
}
