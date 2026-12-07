import '../models/study.dart';
import 'study_repository.dart';
import 'submission_store.dart';
import 'math_catalog.dart';
import 'submission_transfer.dart';
import 'in_memory_submission_transfer.dart';

/// Team curriculum catalog plus local fixtures, not a backend response.
/// Nothing survives a reload.
class InMemoryStudyRepository extends StudyRepository {
  InMemoryStudyRepository({
    bool withDemoRecords = false,
    SubmissionStore? submissionStore,
    this.transferDelay = const Duration(milliseconds: 450),
  }) : submissions = submissionStore ?? SubmissionStore() {
    if (withDemoRecords) {
      final now = DateTime.now();
      for (var i = 0; i < 3; i++) {
        // Keep fixture sessions within separate calendar days even just after
        // midnight; subtracting 25 minutes from 00:xx crossed into another day.
        final ended = DateTime(now.year, now.month, now.day - i - 1, 18);
        final subject = subjects[i == 1 ? 2 : 3];
        _sessions.add(
          StudySession(
            id: 'demo-session-$i',
            subject: subject,
            units: [subject.units[i == 1 ? 2 : 1]],
            startedAt: ended.subtract(const Duration(minutes: 25)),
            endedAt: ended,
            studyDuration: const Duration(minutes: 25),
            totalDuration: const Duration(minutes: 25),
          ),
        );
      }
      submissions.seed(_sessions);
      final studyOnlyDay = DateTime(now.year, now.month, now.day - 4, 17);
      _sessions.add(
        StudySession(
          id: 'demo-study-only',
          subject: subjects[6],
          units: [subjects[6].units.first],
          startedAt: studyOnlyDay,
          endedAt: studyOnlyDay.add(const Duration(minutes: 35)),
          studyDuration: const Duration(minutes: 35),
          totalDuration: const Duration(minutes: 35),
        ),
      );
    }
  }
  @override
  final SubmissionStore submissions;
  final Duration transferDelay;
  @override
  Duration get demoEvaluationDelay => submissions.service.delay;

  @override
  SubmissionTransfer createSubmissionTransfer() =>
      InMemorySubmissionTransfer(submissions, delay: transferDelay);
  final List<StudySession> _sessions = [];
  @override
  List<StudySession> get sessions => List.unmodifiable(_sessions);

  @override
  final List<StudySubject> subjects = List.unmodifiable(demoMathCourses);

  @override
  Future<void> saveSession(StudySession session) async {
    if (!_sessions.any((saved) => saved.id == session.id)) {
      _sessions.add(session);
      notifyListeners();
    }
  }

  @override
  void dispose() {
    subjectLoad.dispose();
    historyLoad.dispose();
    submissions.dispose();
    super.dispose();
  }
}
