import '../models/history.dart';
import '../models/study.dart';
import '../models/submission.dart';
import 'study_repository.dart';

HistoryPreview historyPreview(String sessionId) => switch (sessionId) {
  'demo-session-0' => const HistoryPreview(
    grades: {'개념 이해': 'A', '풀이 과정': 'B', '정확성': 'C'},
    exp: 40,
    recall: RecallPreview(
      remembered: 3,
      total: 4,
      known: ['평균변화율', '극한', '접선의 기울기'],
      revisit: '순간변화율의 의미',
    ),
    review: ReviewPreview(
      correct: 2,
      total: 3,
      note: '미분계수가 한 점에서의 순간변화율임을 다시 확인해보세요.',
      exp: 20,
    ),
    ratingBefore: 1240,
    ratingAfter: 1250,
  ),
  'demo-session-1' => const HistoryPreview(
    grades: {'개념 이해': 'A', '풀이 과정': 'A', '정확성': 'B'},
    exp: 40,
  ),
  _ => const HistoryPreview(),
};

List<HistoryEntry> historyEntries(StudyRepository repository) => [
  for (final session in repository.sessions)
    HistoryEntry(
      session: session,
      submission: repository.submissions.forSession(session.id),
      preview: repository.isDemo
          ? historyPreview(session.id)
          : HistoryPreview(
              grades: {
                for (final q
                    in repository.submissions
                            .forSession(session.id)
                            ?.evaluation
                            ?.questions ??
                        <QuestionEvaluation>[])
                  if (q.status == QuestionEvaluationStatus.completed &&
                      q.grade != null)
                    '${q.itemIndex}': q.grade!,
              },
            ),
    ),
]..sort((a, b) => b.session.startedAt.compareTo(a.session.startedAt));

DateTime calendarDate(DateTime value) =>
    DateTime(value.year, value.month, value.day);

List<ConceptEvidence> conceptEvidence(List<HistoryEntry> entries) => [
  for (final entry in entries)
    if (entry.submission?.status == SubmissionStatus.completed &&
        entry.submission?.evaluation != null)
      for (var i = 0; i < entry.submission!.evaluation!.items.length; i++)
        if (entry.submission!.evaluation!.items[i].conceptCode != null &&
            entry.submission!.evaluation!.items[i].conceptName != null &&
            entry.session.units.any(
              (unit) => unit.concepts.any(
                (concept) =>
                    concept.code ==
                    entry.submission!.evaluation!.items[i].conceptCode,
              ),
            ))
          ConceptEvidence(submission: entry.submission!, feedbackIndex: i),
];
bool sameCalendarDate(DateTime a, DateTime b) =>
    calendarDate(a) == calendarDate(b);

List<DateTime?> calendarCells(DateTime month) {
  final first = DateTime(month.year, month.month);
  final leading = first.weekday % 7;
  final days = DateTime(month.year, month.month + 1, 0).day;
  final cells = <DateTime?>[
    ...List<DateTime?>.filled(leading, null),
    for (var day = 1; day <= days; day++)
      DateTime(month.year, month.month, day),
  ];
  while (cells.length % 7 != 0) {
    cells.add(null);
  }
  return cells;
}

List<HistoryEntry> entriesOnDate(StudyRepository repository, DateTime date) =>
    historyEntries(repository)
        .where((e) => sameCalendarDate(e.session.startedAt, date))
        .toList();

String historyTopic(StudySession session) => [
  session.subject.name,
  ...session.units.map((unit) => unit.name),
].join(' · ');
