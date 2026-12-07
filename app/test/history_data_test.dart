import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/history_data.dart';
import 'package:study_stronger/data/study_repository.dart';
import 'package:study_stronger/features/history/history_controller.dart';
import 'package:study_stronger/models/submission.dart';

void main() {
  test('calendar has Sunday offset, leap day and full weeks', () {
    final cells = calendarCells(DateTime(2024, 2));
    expect(cells.take(4).every((d) => d == null), isTrue);
    expect(cells[4], DateTime(2024, 2, 1));
    expect(cells.whereType<DateTime>().last, DateTime(2024, 2, 29));
    expect(cells.length % 7, 0);
  });
  test('month rollover and selected date survive section changes', () {
    final repo = InMemoryStudyRepository();
    final controller = HistoryController(repo, today: DateTime(2026, 12, 24));
    addTearDown(controller.dispose);
    addTearDown(repo.dispose);
    controller.moveMonth(1);
    expect(controller.month, DateTime(2027, 1));
    controller.selectDate(DateTime(2027, 1, 5, 19));
    controller.selectSection(HistorySection.statistics);
    controller.selectSection(HistorySection.calendar);
    expect(controller.selectedDate, DateTime(2027, 1, 5));
    expect(controller.month, DateTime(2027, 1));
  });
  test('statistics use shared data, count item grades and do not grade user records', () async {
    final repo = InMemoryStudyRepository(withDemoRecords: true);
    final controller = HistoryController(repo);
    addTearDown(controller.dispose);
    addTearDown(repo.dispose);
    expect(controller.statistics.sessionCount, 4);
    expect(controller.statistics.completed, 2);
    expect(controller.statistics.unsubmitted, 1);
    expect(controller.statistics.gradeCounts, {'A': 3, 'B': 2, 'C': 1});
    expect(controller.statistics.recallPercent, 75);
    expect(historyPreview('new-user-session').grades, isEmpty);
    expect(historyPreview('new-user-session').exp, isNull);
    controller.setType(OutputType.concept);
    expect(controller.statistics.completed, 1);
    expect(controller.statistics.gradeCounts, {'A': 1, 'B': 1, 'C': 1});
    controller.filter(HistorySubjectFilter.geometryProbability);
    expect(controller.entries.single.session.subject.id, 'geometry');
  });
  test(
    'day join does not attach another sessions results to study-only days',
    () {
      final repo = InMemoryStudyRepository(withDemoRecords: true);
      addTearDown(repo.dispose);
      final studyOnly = repo.sessions.firstWhere(
        (s) => s.id == 'demo-study-only',
      );
      final entries = entriesOnDate(repo, studyOnly.startedAt);
      final entry = entries.firstWhere((e) => e.session.id == studyOnly.id);
      expect(entry.submission, isNull);
      expect(entry.preview.recall, isNull);
      expect(entry.preview.review, isNull);
      expect(entry.preview.ratingBefore, isNull);
    },
  );
}
