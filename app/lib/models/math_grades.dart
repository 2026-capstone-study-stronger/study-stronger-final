enum MathExamType {
  school('SCHOOL', '내신'),
  mock('MOCK', '모의고사'),
  csat('CSAT', '수능');

  const MathExamType(this.code, this.label);
  final String code, label;
  static const editable = [school, mock];
}

/// Original reported grade and scale. No conversion to mastery, XP or Rating.
class MathGrade {
  MathGrade({required this.grade, required this.scale, this.examDate}) {
    if (![5, 9].contains(scale) ||
        grade < 1 ||
        grade > scale ||
        (examDate != null && !validMathExamDate(examDate!))) {
      throw const FormatException('등급과 시험일을 확인해주세요.');
    }
  }
  final int grade, scale;
  final String? examDate;
  factory MathGrade.fromJson(Object value, MathExamType type) {
    if (value is! Map ||
        value['grade'] is! int ||
        value['gradeScale'] is! int ||
        (value['examDate'] != null && value['examDate'] is! String)) {
      throw const FormatException('성적 응답을 확인해주세요.');
    }
    final result = MathGrade(
      grade: value['grade'] as int,
      scale: value['gradeScale'] as int,
      examDate: value['examDate'] as String?,
    );
    result.validateType(type);
    return result;
  }
  void validateType(MathExamType type) {
    if (type != MathExamType.school && scale != 9) {
      throw const FormatException('모의고사·수능은 9등급제예요.');
    }
  }

  Map<String, dynamic> toJson() => {
    'grade': grade,
    'gradeScale': scale,
    'examDate': examDate,
  };
  @override
  bool operator ==(Object other) =>
      other is MathGrade &&
      grade == other.grade &&
      scale == other.scale &&
      examDate == other.examDate;
  @override
  int get hashCode => Object.hash(grade, scale, examDate);
}

bool validMathExamDate(String text) {
  if (!RegExp(r'^\d{4}-\d{2}-\d{2}$').hasMatch(text)) return false;
  final parsed = DateTime.tryParse(text);
  return parsed != null &&
      parsed.year > 0 &&
      parsed.toIso8601String().substring(0, 10) == text;
}

/// A null ServiceUser.mathGrades means the new API is unavailable. This empty
/// value, in contrast, means all three keys were received with null values.
class MathGrades {
  const MathGrades({this.school, this.mock, this.csat});
  final MathGrade? school, mock, csat;
  MathGrade? operator [](MathExamType type) => switch (type) {
    MathExamType.school => school,
    MathExamType.mock => mock,
    MathExamType.csat => csat,
  };
  bool get hasEditableGrades => school != null || mock != null;
  factory MathGrades.fromJson(Object? value) {
    if (value is! Map ||
        MathExamType.values.any((t) => !value.containsKey(t.code))) {
      throw const FormatException('분리 성적 응답을 확인해주세요.');
    }
    MathGrade? read(MathExamType type) => value[type.code] == null
        ? null
        : MathGrade.fromJson(value[type.code] as Object, type);
    return MathGrades(
      school: read(MathExamType.school),
      mock: read(MathExamType.mock),
      csat: read(MathExamType.csat),
    );
  }
  MathGrades apply(MathGradesPatch patch) => MathGrades(
    school: patch.changes.containsKey(MathExamType.school)
        ? patch.changes[MathExamType.school]
        : school,
    mock: patch.changes.containsKey(MathExamType.mock)
        ? patch.changes[MathExamType.mock]
        : mock,
    csat: csat,
  );
}

/// Omitted types are preserved. Explicit null deletes only that saved type.
class MathGradesPatch {
  MathGradesPatch(Map<MathExamType, MathGrade?> changes)
    : changes = Map.unmodifiable(changes) {
    for (final entry in changes.entries) {
      if (!MathExamType.editable.contains(entry.key)) {
        throw const FormatException('이 화면에서는 내신·모의고사만 수정해요.');
      }
      entry.value?.validateType(entry.key);
    }
  }
  final Map<MathExamType, MathGrade?> changes;
  bool get isEmpty => changes.isEmpty;
  bool matches(MathGrades grades) =>
      changes.entries.every((e) => grades[e.key] == e.value);
  Map<String, dynamic> toJson() => {
    for (final e in changes.entries) e.key.code: e.value?.toJson(),
  };
}
