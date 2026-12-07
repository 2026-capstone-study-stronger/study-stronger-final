import 'package:flutter/foundation.dart';

import '../../api/api_failure.dart';
import '../../data/api_question_repository.dart';
import '../../models/subject_rating.dart';

class LeaderboardController extends ChangeNotifier {
  LeaderboardController(this.repository);
  final ApiQuestionRepository repository;
  List<CourseRating> courses = [];
  List<RankedMember> rows = [];
  String? courseCode, error;
  int? myRank, myRating;
  bool loading = false, hasMore = false;
  int _request = 0;

  void _resetPage() {
    rows = [];
    myRank = myRating = null;
    hasMore = false;
    error = null;
    loading = true;
    notifyListeners();
  }

  Future<void> refresh() async {
    final request = ++_request;
    courses = [];
    _resetPage();
    try {
      final list = await repository.ratings();
      if (_request != request) return;
      courses = list;
      if (list.isNotEmpty) {
        await select(
          list.any((c) => c.courseCode == courseCode)
              ? courseCode!
              : list.first.courseCode,
        );
      } else {
        courseCode = null;
        loading = false;
        notifyListeners();
      }
    } on ApiFailure catch (failure) {
      _fail(request, failure);
    }
  }

  Future<void> select(String code) {
    courseCode = code;
    final request = ++_request;
    _resetPage();
    return _load(code, request);
  }

  Future<void> more() async {
    if (loading || !hasMore || courseCode == null) return;
    loading = true;
    error = null;
    notifyListeners();
    await _load(courseCode!, ++_request);
  }

  Future<void> _load(String code, int request) async {
    try {
      final page = await repository.leaderboard(code, offset: rows.length);
      if (_request != request) return;
      rows = [...rows, ...page.items];
      myRank = page.myRank;
      myRating = page.myRating;
      hasMore = page.hasMore;
      loading = false;
      notifyListeners();
    } on ApiFailure catch (failure) {
      _fail(request, failure);
    }
  }

  void _fail(int request, ApiFailure failure) {
    if (_request != request) return;
    error = failure.code == 'MEMBER_REQUIRED'
        ? '회원 계정으로 로그인하면 랭킹을 볼 수 있어요.'
        : failure.message;
    loading = false;
    notifyListeners();
  }

  void retry() {
    if (courses.isEmpty) {
      refresh();
    } else if (hasMore) {
      more();
    } else {
      select(courseCode!);
    }
  }

  @override
  void dispose() {
    _request++;
    super.dispose();
  }
}
