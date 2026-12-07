import 'study.dart';
import 'submission.dart';

/// Read-only fixtures for screens that do not yet have an API. Grades and
/// rewards are display values, never calculated from a user's submission.
class HistoryPreview {
  const HistoryPreview({
    this.grades = const {},
    this.exp,
    this.recall,
    this.review,
    this.ratingBefore,
    this.ratingAfter,
  });
  final Map<String, String> grades;
  final int? exp;
  final RecallPreview? recall;
  final ReviewPreview? review;
  final int? ratingBefore;
  final int? ratingAfter;
  String get gradeSummary =>
      grades.entries.map((e) => '${e.key} ${e.value}').join(' / ');
}

class RecallPreview {
  const RecallPreview({
    required this.remembered,
    required this.total,
    required this.known,
    required this.revisit,
  });
  final int remembered;
  final int total;
  final List<String> known;
  final String revisit;
  int get percent => (remembered / total * 100).round();
}

class ReviewPreview {
  const ReviewPreview({
    required this.correct,
    required this.total,
    required this.note,
    required this.exp,
  });
  final int correct;
  final int total;
  final String note;
  final int exp;
}

class HistoryEntry {
  const HistoryEntry({
    required this.session,
    required this.submission,
    required this.preview,
  });
  final StudySession session;
  final StudySubmission? submission;
  final HistoryPreview preview;
}

/// One observed improvement, tied to the exact submitted record and feedback.
class ConceptEvidence {
  const ConceptEvidence({
    required this.submission,
    required this.feedbackIndex,
  });
  final StudySubmission submission;
  final int feedbackIndex;
  FeedbackItem get feedback => submission.evaluation!.items[feedbackIndex];
}

class HistoryStatistics {
  HistoryStatistics(List<HistoryEntry> entries) {
    sessionCount = entries.length;
    studyTime = entries.fold(
      Duration.zero,
      (time, entry) => time + entry.session.studyDuration,
    );
    completed = entries
        .where((e) => e.submission?.status == SubmissionStatus.completed)
        .length;
    pending = entries
        .where(
          (e) =>
              e.submission != null &&
              e.submission!.status != SubmissionStatus.completed &&
              e.submission!.status != SubmissionStatus.cancelled,
        )
        .length;
    unsubmitted = entries.where((e) => e.submission == null).length;
    for (final entry in entries) {
      for (final grade in entry.preview.grades.values) {
        gradeCounts[grade] = (gradeCounts[grade] ?? 0) + 1;
      }
    }
    final recalls = entries
        .map((e) => e.preview.recall)
        .whereType<RecallPreview>()
        .toList();
    final recalled = recalls.fold(0, (count, r) => count + r.remembered);
    final total = recalls.fold(0, (count, r) => count + r.total);
    recallPercent = total == 0 ? null : (recalled / total * 100).round();
  }
  late final int sessionCount, completed, pending, unsubmitted;
  late final Duration studyTime;
  late final int? recallPercent;
  final Map<String, int> gradeCounts = {'A': 0, 'B': 0, 'C': 0};
  int get gradeItemCount =>
      gradeCounts.values.fold(0, (count, value) => count + value);
}
