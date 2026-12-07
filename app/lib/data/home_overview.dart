import '../models/study.dart';
import 'history_data.dart';

({Duration studyTime, int sessionCount, StudySession? latest}) homeOverview(
  Iterable<StudySession> sessions,
  DateTime today,
) {
  var studyTime = Duration.zero;
  var sessionCount = 0;
  StudySession? latest;
  for (final session in sessions) {
    if (latest == null || session.startedAt.isAfter(latest.startedAt)) {
      latest = session;
    }
    if (sameCalendarDate(session.startedAt, today)) {
      studyTime += session.studyDuration;
      sessionCount++;
    }
  }
  return (studyTime: studyTime, sessionCount: sessionCount, latest: latest);
}
