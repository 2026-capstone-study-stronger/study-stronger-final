import 'package:flutter/foundation.dart';

import '../../data/history_data.dart';
import '../../data/study_repository.dart';
import '../../models/history.dart';
import '../../models/submission.dart';

enum HistorySection { grading, calendar, statistics }

enum HistorySubjectFilter {
  all,
  algebra,
  calculus,
  geometryProbability,
  common1,
  common2,
  calculus2,
}

extension HistoryFilterLabel on HistorySubjectFilter {
  String get label => switch (this) {
    HistorySubjectFilter.all => '전체',
    HistorySubjectFilter.algebra => '대수',
    HistorySubjectFilter.calculus => '미적분Ⅰ',
    HistorySubjectFilter.geometryProbability => '기하 · 확통',
    HistorySubjectFilter.common1 => '공통수학1',
    HistorySubjectFilter.common2 => '공통수학2',
    HistorySubjectFilter.calculus2 => '미적분Ⅱ',
  };
  bool includes(String id) => switch (this) {
    HistorySubjectFilter.all => true,
    HistorySubjectFilter.algebra => id == 'algebra',
    HistorySubjectFilter.calculus => id == 'calculus1',
    HistorySubjectFilter.geometryProbability =>
      id == 'geometry' || id == 'probability',
    HistorySubjectFilter.common1 => id == 'common1',
    HistorySubjectFilter.common2 => id == 'common2',
    HistorySubjectFilter.calculus2 => id == 'calculus2',
  };
}

class HistoryController extends ChangeNotifier {
  HistoryController(this.repository, {DateTime? today})
    : today = calendarDate(today ?? DateTime.now()) {
    month = DateTime(this.today.year, this.today.month);
    selectedDate = this.today;
    repository.addListener(_refresh);
    repository.submissions.addListener(_refresh);
  }
  final StudyRepository repository;
  final DateTime today;
  HistorySection section = HistorySection.grading;
  HistorySubjectFilter subjectFilter = HistorySubjectFilter.all;
  late DateTime month, selectedDate;
  String? selectedSessionId;
  bool recentOnly = true;
  OutputType? outputType;
  List<HistoryEntry> get entries =>
      historyEntries(repository)
          .where((e) => subjectFilter.includes(e.session.subject.id))
          .toList();
  List<HistoryEntry> get statisticsEntries => historyEntries(repository).where((
    e,
  ) {
    final date = calendarDate(e.session.startedAt);
    final inPeriod =
        !recentOnly ||
        (!date.isBefore(today.subtract(const Duration(days: 27))) &&
            !date.isAfter(today));
    return inPeriod && (outputType == null || e.submission?.type == outputType);
  }).toList();
  HistoryStatistics get statistics => HistoryStatistics(statisticsEntries);
  List<ConceptEvidence> get improvementConcepts =>
      conceptEvidence(statisticsEntries);

  void _refresh() => notifyListeners();
  void selectSection(HistorySection value) {
    section = value;
    notifyListeners();
  }

  void filter(HistorySubjectFilter value) {
    subjectFilter = value;
    selectedSessionId = null;
    notifyListeners();
  }

  void selectEntry(String id) {
    selectedSessionId = id;
    notifyListeners();
  }

  void moveMonth(int offset) {
    month = DateTime(month.year, month.month + offset);
    notifyListeners();
  }

  void selectDate(DateTime date) {
    selectedDate = calendarDate(date);
    notifyListeners();
  }

  void setPeriod(bool recent) {
    recentOnly = recent;
    notifyListeners();
  }

  void setType(OutputType? type) {
    outputType = type;
    notifyListeners();
  }

  @override
  void dispose() {
    repository.removeListener(_refresh);
    repository.submissions.removeListener(_refresh);
    super.dispose();
  }
}
