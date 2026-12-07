import 'package:flutter/foundation.dart';

import '../models/practice.dart';

/// Session-only examples for trying the proposed Rating flow.
class DemoPracticeStore extends ChangeNotifier {
  static const _problems = [
    PracticeProblem(
      id: 'remainder',
      course: PracticeCourse.commonMath,
      title: '나머지정리',
      prompt: '다항식 x² + 2x + 3을 x − 2로 나눈 나머지를 구하세요.',
      hint: '나누는 식 x − 2가 0이 되는 값을 다항식에 대입해 보세요.',
      explanation: '나머지정리에 따라 x = 2를 대입하면 4 + 4 + 3 = 11이에요.',
      answer: 11,
      difficulty: 1495,
    ),
    PracticeProblem(
      id: 'quadratic-minimum',
      course: PracticeCourse.commonMath,
      title: '이차함수의 최솟값',
      prompt: '이차함수 y = x² − 6x + 5의 최솟값을 구하세요.',
      hint: 'x² − 6x를 완전제곱식으로 바꿔 보세요.',
      explanation: 'y = (x − 3)² − 4이므로 x = 3일 때 최솟값은 −4예요.',
      answer: -4,
      difficulty: 1880,
    ),
    PracticeProblem(
      id: 'derivative',
      course: PracticeCourse.calculus,
      title: '접선의 기울기',
      prompt: '곡선 y = x³ − 2x 위에서 x = 2인 점의 접선 기울기를 구하세요.',
      hint: '도함수를 구한 뒤 x = 2를 대입해 보세요.',
      explanation: '도함수는 3x² − 2이고 x = 2에서 12 − 2 = 10이에요.',
      answer: 10,
      difficulty: 1880,
    ),
    PracticeProblem(
      id: 'definite-integral',
      course: PracticeCourse.calculus,
      title: '정적분 계산',
      prompt: '함수 f(x) = 3x² − 4x + 1의 0부터 2까지의 정적분 값을 구하세요.',
      hint: '각 항을 따로 적분해 보세요.',
      explanation: 'x³ − 2x² + x에 2와 0을 각각 대입해서 빼면 2예요.',
      answer: 2,
      difficulty: 2250,
      correctWeight: 1.094,
    ),
  ];

  final _ratings = <PracticeCourse, int>{};
  final _attempted = <String>{};
  final _hintsViewed = <String>{};

  Iterable<PracticeProblem> problems(PracticeCourse course) =>
      _problems.where((problem) => problem.course == course);

  int rating(PracticeCourse course) => _ratings[course] ?? 1000;

  PracticeEligibility eligibility(PracticeProblem problem) {
    if (_attempted.contains(problem.id)) {
      return PracticeEligibility.alreadyAttempted;
    }
    if (_hintsViewed.contains(problem.id)) {
      return PracticeEligibility.hintViewed;
    }
    return PracticeEligibility.rated;
  }

  void revealHint(PracticeProblem problem) {
    if (_hintsViewed.add(problem.id)) notifyListeners();
  }

  PracticeResult submit(PracticeProblem problem, int answer) {
    final mode = eligibility(problem);
    final correct = answer == problem.answer;
    final before = rating(problem.course);
    final after = mode == PracticeEligibility.rated
        ? (before + _draftChange(problem, before, correct)).clamp(1000, 4500)
        : before;
    _attempted.add(problem.id);
    _ratings[problem.course] = after;
    notifyListeners();
    return PracticeResult(
      correct: correct,
      before: before,
      after: after,
      eligibility: mode,
    );
  }

  static int _draftChange(PracticeProblem problem, int rating, bool correct) {
    final gap = problem.difficulty - rating;
    if (!correct) return -(4 - .004 * gap).round().clamp(1, 8);
    final minimum = problem.difficulty >= 3000 ? 1 : 0;
    return ((4 + .01 * gap) * problem.correctWeight).floor().clamp(minimum, 18);
  }

  List<PracticeRank> rankings(PracticeCourse course) {
    final entries = [
      (name: '별빛', rating: 1022, isMe: false),
      (name: '연필', rating: 1006, isMe: false),
      (name: '수학노트', rating: 1003, isMe: false),
      (name: '나', rating: rating(course), isMe: true),
    ]..sort((a, b) => b.rating.compareTo(a.rating));
    return [
      for (final entry in entries)
        PracticeRank(
          1 + entries.where((other) => other.rating > entry.rating).length,
          entry.name,
          entry.rating,
          isMe: entry.isMe,
        ),
    ];
  }
}
