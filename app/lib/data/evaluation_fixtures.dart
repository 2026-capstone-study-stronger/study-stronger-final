import '../models/submission.dart';

const secondQuestionEvaluation = ExampleEvaluation(
  summary: '두 번째 문항의 고정 예시입니다.',
  strength: '조건에 맞는 식을 세워 풀이했어요.',
  nextAction: '사용한 조건을 다른 문제에도 적용해보세요.',
  items: [
    FeedbackItem('식 세우기 · 예시', '문제의 조건을 식에 반영했어요.', '조건과 식의 관계를 한 번 더 확인해보세요.'),
  ],
);

const firstQuestionEvaluation = ExampleEvaluation(
  summary: '첫 번째 문항의 고정 예시입니다.',
  strength: '개념과 절차를 연결해 설명하는 구성의 예시입니다.',
  improvement: '조건과 중간 근거를 보완하는 안내의 예시입니다.',
  nextAction: '사용한 성질 하나를 골라 그 이유를 한 문장으로 설명해보세요.',
  items: [
    FeedbackItem(
      '개념 이해 · 예시',
      '정의와 의미를 연결해 설명하는 구성을 확인해보세요.',
      '선택한 단원의 핵심 개념을 자신의 말로 한 문장 더 적어보세요.',
    ),
    FeedbackItem(
      '풀이 과정 · 예시',
      '중간 단계와 식을 사용하는 이유를 점검해보세요.',
      '각 식 사이에 어떤 성질을 적용했는지 적어보세요.',
    ),
    FeedbackItem(
      '정확성 · 예시',
      '조건·부호·단위가 빠지지 않았는지 확인해보세요.',
      '원래 조건에 결과를 대입하고 계산을 다시 확인해보세요.',
    ),
  ],
);

/// Fixed screen examples. Never inferred from a user's text or files.
const generalEvaluation = ExampleEvaluation(
  summary: '선택한 정상 결과 예시입니다. 제출 내용을 분석한 결과가 아닙니다.',
  strength: '개념과 절차를 연결해 설명하는 구성의 예시입니다.',
  improvement: '조건과 중간 근거를 보완하는 안내의 예시입니다.',
  nextAction: '사용한 성질 하나를 골라 그 이유를 한 문장으로 설명해보세요.',
  questions: [
    QuestionEvaluation(
      itemIndex: 0,
      itemLabel: '1',
      status: QuestionEvaluationStatus.completed,
      grade: 'B',
      levels: {'개념 이해': '충족', '핵심 풀이 근거': '부분충족', '최종 답': '충족'},
      feedback: firstQuestionEvaluation,
    ),
    QuestionEvaluation(
      itemIndex: 1,
      itemLabel: '2',
      status: QuestionEvaluationStatus.completed,
      grade: 'A',
      levels: {'개념 이해': '충족', '핵심 풀이 근거': '충족', '최종 답': '충족'},
      feedback: secondQuestionEvaluation,
    ),
  ],
  items: [
    FeedbackItem(
      '개념 이해 · 예시',
      '정의와 의미를 연결해 설명하는 구성을 확인해보세요.',
      '선택한 단원의 핵심 개념을 자신의 말로 한 문장 더 적어보세요.',
    ),
    FeedbackItem(
      '풀이 과정 · 예시',
      '중간 단계와 식을 사용하는 이유를 점검해보세요.',
      '각 식 사이에 어떤 성질을 적용했는지 적어보세요.',
    ),
    FeedbackItem(
      '정확성 · 예시',
      '조건·부호·단위가 빠지지 않았는지 확인해보세요.',
      '원래 조건에 결과를 대입하고 계산을 다시 확인해보세요.',
    ),
  ],
);

const conceptEvaluation = ExampleEvaluation(
  summary: '미분계수 개념 정리의 고정 예시입니다.',
  strength: '미분계수를 순간변화율과 연결해 설명했어요.',
  improvement: '평균변화율과 순간변화율의 차이를 설명한 근거가 부족해요.',
  nextAction: '두 점의 기울기가 한 점의 접선 기울기로 이어지는 그림을 덧붙여보세요.',
  items: [
    FeedbackItem(
      '미분계수의 의미',
      '평균변화율과 순간변화율을 구분하는 설명이 빠져 있어요.',
      '두 점 사이의 간격을 줄였을 때 기울기가 어떻게 변하는지 적어보세요.',
      location: '개념 정리 예시 · 첫 번째 설명 문단',
      conceptCode: 'MATH-2022-CAL1-DIFF-001',
      conceptName: '미분계수',
    ),
    FeedbackItem(
      '설명에 사용한 기호',
      '변화량을 나타내는 기호의 의미가 생략되어 있어요.',
      '각 기호가 무엇의 변화량인지 한 문장으로 정의해보세요.',
      location: '개념 정리 예시 · 마지막 식',
    ),
  ],
);

const solutionEvaluation = ExampleEvaluation(
  summary: '등비수열 문제 풀이의 고정 예시입니다.',
  strength: '공비와 항 사이의 관계를 이용해 풀이를 구성했어요.',
  improvement: '등비수열의 합 공식을 사용할 때 공비 조건을 확인한 설명이 빠져 있어요.',
  nextAction: '공비가 1인 경우와 아닌 경우의 합을 나누어 확인해보세요.',
  items: [
    FeedbackItem(
      '등비수열의 합 적용 조건',
      '합 공식을 쓰기 전에 공비가 1인지 확인한 근거가 없어요.',
      '공비가 1일 때의 합과 그 외의 합 공식을 각각 적어보세요.',
      location: '문제 풀이 예시 · 합 공식을 적용한 줄',
      conceptCode: 'MATH-2022-ALG-SEQ-002',
      conceptName: '등비수열과 합',
    ),
    FeedbackItem(
      '등호와 기호 표기',
      '공비를 나타내는 기호의 뜻을 확인할 필요가 있어요.',
      '사용한 기호와 주어진 조건을 같은 의미로 맞춰보세요.',
      location: '문제 풀이 예시 · 첫 번째 식',
    ),
  ],
);
