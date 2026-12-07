class StudyConcept {
  const StudyConcept({required this.code, required this.name});
  final String code;
  final String name;
}

class StudyUnit {
  const StudyUnit({
    required this.id,
    required this.name,
    this.code,
    this.serverId,
    this.concepts = const [],
  });
  final String id;
  final String name;
  final String? code;
  final String? serverId;
  final List<StudyConcept> concepts;
}

/// A course shown as a subject in the UI, under the DB's MATH subject.
/// Local id, curriculum code and future server UUID remain separate.
class StudySubject {
  StudySubject({
    required this.id,
    required this.name,
    this.subjectCode = 'MATH',
    this.courseCode,
    this.serverSubjectId,
    this.serverCourseId,
    required List<StudyUnit> units,
  }) : units = List.unmodifiable(units);
  final String id;
  final String name;
  final String subjectCode;
  final String? courseCode;
  final String? serverSubjectId;
  final String? serverCourseId;
  final List<StudyUnit> units;
}

/// Frontend model; not an agreed server contract. Keep this identity when
/// submissions, evaluation results and history are added.
class StudySession {
  StudySession({
    required this.id,
    required this.subject,
    required List<StudyUnit> units,
    required this.startedAt,
    required this.endedAt,
    required this.studyDuration,
    required this.totalDuration,
    this.goalMinutes,
    this.timeMeasured = true,
  }) : units = List.unmodifiable(units);

  final String id;
  final StudySubject subject;
  final List<StudyUnit> units;
  final DateTime startedAt;
  final DateTime endedAt;
  final Duration studyDuration;
  final Duration totalDuration;
  final int? goalMinutes;
  final bool timeMeasured;
  Duration get pausedDuration => totalDuration - studyDuration;
}
