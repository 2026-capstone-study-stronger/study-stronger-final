import '../api/api_failure.dart';

Never _invalidRating() => throw const ApiFailure(
  ApiFailureKind.invalidResponse,
  'Rating 응답 형식을 확인해주세요.',
);

class CourseRating {
  const CourseRating(this.courseCode, this.courseName, this.rating);
  final String courseCode, courseName;
  final int rating;

  static List<CourseRating> listFromJson(Map<String, dynamic> json) {
    final items = json['items'];
    if (items is! List) _invalidRating();
    return [
      for (final row in items)
        switch (row) {
          {
            'courseCode': final String code,
            'courseName': final String name,
            'rating': final int rating,
          } =>
            CourseRating(code, name, rating),
          _ => _invalidRating(),
        },
    ];
  }
}

int? questionRatingValue(Map<String, dynamic> question) =>
    switch (question['questionRating']) {
      {'value': final int value} => value,
      final Map rating when rating['value'] == null => null,
      null => null,
      _ => _invalidRating(),
    };

class RankedMember {
  const RankedMember(this.rank, this.nickname, this.rating, this.isMe);
  final int rank, rating;
  final String nickname;
  final bool isMe;

  factory RankedMember.fromJson(dynamic row) => switch (row) {
    {
      'rank': final int rank,
      'nickname': final String nickname,
      'rating': final int rating,
      'isMe': final bool isMe,
    } =>
      RankedMember(rank, nickname, rating, isMe),
    _ => _invalidRating(),
  };
}

class CourseLeaderboard {
  const CourseLeaderboard(this.items, this.myRank, this.myRating, this.hasMore);
  final List<RankedMember> items;
  final int? myRank;
  final int myRating;
  final bool hasMore;

  factory CourseLeaderboard.fromJson(
    Map<String, dynamic> json,
    String courseCode,
  ) {
    if (json
        case {
          'courseCode': final String code,
          'items': final List items,
          'me': {'rank': final int? rank, 'rating': final int rating},
          'hasMore': final bool more,
        }
        when code == courseCode) {
      return CourseLeaderboard(
        items.map(RankedMember.fromJson).toList(),
        rank,
        rating,
        more,
      );
    }
    return _invalidRating();
  }
}

String questionRatingLabel(int? value) =>
    '문항 Rating ${value == null ? '미산정' : '$value점'}';

class ItemRatingResult {
  const ItemRatingResult._(
    this.status, {
    this.reason,
    this.before,
    this.after,
    this.delta,
  });
  final String status;
  final String? reason;
  final int? before, after, delta;

  factory ItemRatingResult.fromJson(dynamic json) => switch (json) {
    {'status': 'PENDING'} => const ItemRatingResult._('PENDING'),
    {'status': 'EXCLUDED', 'reason': final String reason} => ItemRatingResult._(
      'EXCLUDED',
      reason: reason,
    ),
    {
      'status': 'APPLIED',
      'before': final int before,
      'after': final int after,
      'delta': final int delta,
    } =>
      ItemRatingResult._('APPLIED', before: before, after: after, delta: delta),
    _ => _invalidRating(),
  };

  String get label => switch (status) {
    'PENDING' => 'Rating 반영 예정',
    'APPLIED' =>
      'Rating 반영 완료 · $before → $after점 '
          '(${delta == 0 ? '0점 · 점수 변동 없음' : '${delta! > 0 ? '+' : ''}$delta점'})',
    _ => switch (reason) {
      'ALREADY_ATTEMPTED' => 'Rating 미반영 · 이전 풀이 또는 이미 시작한 평가가 있어요.',
      'RATING_NOT_ESTIMATED' => 'Rating 미반영 · 문항 Rating이 미산정이에요.',
      'UNSUPPORTED_FORMAT' => 'Rating 미반영 · 평가를 지원하지 않는 문항 형식이에요.',
      'NO_COURSE' => 'Rating 미반영 · 연결된 과목이 없어요.',
      _ => 'Rating 미반영 · $reason',
    },
  };
}
