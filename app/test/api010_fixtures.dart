// Synthetic contracts only. No development credentials or personal records.
const serverBase = 'https://example.test/api/v1';
const userId = '11111111-1111-4111-8111-111111111111';
const questionId = '22222222-2222-4222-8222-222222222222';
const versionId = '33333333-3333-4333-8333-333333333333';
const runId = '44444444-4444-4444-8444-444444444444';
const itemId = '55555555-5555-4555-8555-555555555555';
const unitId = '66666666-6666-4666-8666-666666666666';

Map<String, dynamic> userJson({bool guest = true}) => {
  'userId': userId,
  'nickname': '테스트 게스트',
  'timezone': 'Asia/Seoul',
  'status': 'ACTIVE',
  'role': 'LEARNER',
  'isGuest': guest,
  'signupCompleted': !guest,
  'guestExpiresAt': guest ? '2035-01-08T00:00:00Z' : null,
};
Map<String, dynamic> sessionJson([String suffix = 'one']) => {
  'needsSignup': false,
  'accessToken': 'access-$suffix',
  'refreshToken': 'refresh-$suffix',
  'tokenType': 'Bearer',
  'expiresIn': 900,
  'accessExpiresAt': '2035-01-01T00:15:00Z',
  'refreshExpiresIn': 2592000,
  'refreshExpiresAt': '2035-02-01T00:00:00Z',
  'user': userJson(),
};
Map<String, dynamic> questionJson({bool integer = false}) => {
  'questionId': questionId,
  'questionVersionId': versionId,
  'version': 1,
  'subjectId': userId,
  'unitId': unitId,
  'format': integer ? 'INTEGER' : 'CHOICE',
  'prompt': r'$2+3$의 값은?',
  'choices': integer
      ? []
      : [
          {'id': 'option-five', 'text': '5'},
          {'id': 'option-six', 'text': '6'},
        ],
  'sourceType': 'OTHER_PAST',
};
Map<String, dynamic> runJson({bool completed = false, bool integer = false}) =>
    {
      'runId': runId,
      'status': completed ? 'COMPLETED' : 'IN_PROGRESS',
      'startedAt': '2035-01-01T00:00:00Z',
      'submittedAt': completed ? '2035-01-01T00:01:00Z' : null,
      'items': [
        {
          ...questionJson(integer: integer),
          'itemId': itemId,
          'position': 1,
          'answer': completed ? (integer ? '5' : 'option-five') : null,
          'isCorrect': completed ? true : null,
          'gradedAt': null,
          if (completed) 'correctAnswer': integer ? '5' : 'option-five',
          if (completed) 'explanation': '2와 3을 더하면 5입니다.',
        },
      ],
      'questionCount': 1,
      'correctCount': completed ? 1 : null,
      'ratingStatus': 'NOT_CONFIGURED',
    };

const otherQuestionId = '88888888-8888-4888-8888-888888888888';
const otherItemId = '99999999-9999-4999-8999-999999999999';

Map<String, dynamic> ratedRunJson({
  bool completed = false,
  int delta = 18,
  String secondExclusion = 'ALREADY_ATTEMPTED',
}) {
  final run = runJson(integer: true, completed: completed);
  final first = (run['items'] as List).single as Map<String, dynamic>;
  return {
    ...run,
    'ratingMode': 'RATED',
    'ratingStatus': completed ? 'APPLIED' : 'PENDING',
    'questionCount': 2,
    'items': [
      {
        ...first,
        'questionRating': {'value': 3105},
        'ratingResult': completed
            ? {
                'status': 'APPLIED',
                'before': 1000,
                'after': 1000 + delta,
                'delta': delta,
              }
            : {'status': 'PENDING'},
      },
      {
        ...first,
        'questionId': otherQuestionId,
        'itemId': otherItemId,
        'questionRating': secondExclusion == 'RATING_NOT_ESTIMATED'
            ? null
            : {'value': 2010},
        'ratingResult': {'status': 'EXCLUDED', 'reason': secondExclusion},
      },
    ],
  };
}
