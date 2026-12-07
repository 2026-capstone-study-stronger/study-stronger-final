enum PracticeCourse {
  commonMath('공통수학1'),
  calculus('미적분Ⅰ');

  const PracticeCourse(this.label);
  final String label;
}

class PracticeProblem {
  const PracticeProblem({
    required this.id,
    required this.course,
    required this.title,
    required this.prompt,
    required this.hint,
    required this.explanation,
    required this.answer,
    required this.difficulty,
    this.correctWeight = 1,
  });

  final String id, title, prompt, hint, explanation;
  final PracticeCourse course;
  final int answer, difficulty;
  final double correctWeight;
}

enum PracticeEligibility { rated, hintViewed, alreadyAttempted }

class PracticeResult {
  const PracticeResult({
    required this.correct,
    required this.before,
    required this.after,
    required this.eligibility,
  });

  final bool correct;
  final int before, after;
  final PracticeEligibility eligibility;
  int get delta => after - before;
}

class PracticeRank {
  const PracticeRank(this.place, this.name, this.rating, {this.isMe = false});

  final int place, rating;
  final String name;
  final bool isMe;
}
