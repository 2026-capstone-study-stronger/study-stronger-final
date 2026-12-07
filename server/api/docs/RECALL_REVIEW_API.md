# Flutter 연동: 학습 범위·능동회상·기출 복습

기준: 2026-11-12 / learning-link-v1. Flutter 화면 코드는 이번 범위에서 작성하지 않았다.
전체 요청 스키마는 [LEARNING_LINK_API.openapi.json](api/LEARNING_LINK_API.openapi.json),
로그인·갱신은 [기존 인증 인계](FLUTTER_AUTH_UI_API_HANDOFF.md)를 따른다.

## 공통 인증·요청 규칙

모든 아래 개인 API에 `Authorization: Bearer <서비스 accessToken>`을 붙인다.
Google/Kakao 원본 토큰, 개발 사용자 ID, `X-Study-Local`은 서비스 인증이 아니다.
게스트도 같은 API와 소유권 검사를 사용한다. 잘못된/만료된 인증은 401,
타인의 세션·분류·회상·회차·개인 이미지는 404다.

각 생성 요청의 `clientRequestId`는 UUID다. 네트워크 재시도는 같은 body와 UUID를 사용한다.
같은 UUID에 다른 조건이면 409다. 다른 사용자의 동일 UUID는 서로 독립이다.
API 오류는 `{errorCode, message, ...상태별 정보}`이고 잘못된 요청 형식은 400이다.

## 화면 흐름과 경로

| 순서 | API | 화면 처리 |
|---|---|---|
| 1 | 기존 파일 업로드 → `POST /submissions` → `/evaluate`·전사 확인 | 기존 산출물 처리 흐름 유지 |
| 2 | `GET /sessions/{sessionId}/learning-context` | 단원·개념·목표·분류 상태 표시 |
| 3 | `POST /recalls` | 회상 질문만 표시, 답변 입력 |
| 4 | `POST /recalls/{recallId}/answers` | 모든 문항 답변을 한 번에 확정 |
| 5 | `GET /recalls/{recallId}/result` | 평가 상태와 문항별 피드백 조회 |
| 6 | `GET /sessions/{sessionId}/review-candidates?difficulty=MEDIUM` | 난이도별 가능 수·부족 사유 표시 |
| 7 | 기존 `POST /question-runs`에 sessionId·난이도·개수 전달 | 복습 회차 시작 |
| 8 | 기존 `/question-runs/{runId}/answers`, `GET /question-runs/{runId}` | 기존 객관식/정수 답안 제출·결과 재사용 |

위 경로는 모두 `/api/v1` 기준이다. 기존 `GET /recalls`, `GET /recalls/{recallId}`,
`GET /reviews`, `GET /question-runs`도 같은 개인 기록을 조회한다. 별도 복제된 답안 API는 없다.

## 세션 학습 범위

```json
{
  "sessionId": "11111111-1111-4111-8111-111111111111",
  "status": "PARTIAL",
  "submissions": [
    {
      "submissionId": "22222222-2222-4222-8222-222222222222",
      "classificationId": "33333333-3333-4333-8333-333333333333",
      "version": 2,
      "status": "PARTIAL",
      "errors": [{"itemNo": 2, "code": "EVIDENCE_INVALID"}],
      "expertReviewed": false
    }
  ],
  "concepts": [
    {
      "conceptNamespace": "SERVICE",
      "conceptCode": "MATH-2022-CM1-POLY-001",
      "conceptId": "55555555-5555-4555-8555-555555555555",
      "conceptName": "다항식의 연산",
      "learningItemIds": ["66666666-6666-4666-8666-666666666666"],
      "classificationIds": ["33333333-3333-4333-8333-333333333333"]
    }
  ],
  "learningItems": [],
  "masteryInferred": false
}
```

위는 필드 설명용 축약 예시다. 실제 `learningItems`에는 subject/major/unit UUID·코드·이름,
선택적인 상세 CH/S 코드, 개념, `observation`, `importance`, `validationStatus`,
분류 버전·근거 블록·파일 내 페이지, FK가 연결된 학습목표/성취기준이 담긴다.
`concepts`는 현재 유효한 STUDENT_WORK·CORE의 중복 없는 집합이다.
분류된 사실을 숙달/성적 완료 표시로 사용하지 않는다.

| 세션 상태 | 화면 문구/동작 |
|---|---|
| NOT_CLASSIFIED | 전사·분류가 아직 없음 |
| PENDING | 분류 중, 같은 GET으로 확인 |
| READY | 유효 학습 범위 제공 가능 |
| PARTIAL | 검증된 일부 범위 제공, 보류 오류 함께 표시 |
| NEEDS_REVIEW | 채택 가능한 학생 핵심 개념이 없음 |
| UNAVAILABLE | 분류 AI 미설정, 재시도 버튼 무한 반복 금지 |

선택 단원 하나를 실제 학습 범위 대신 쓰지 않는다. 상세 분류 이력 메타데이터는
`GET /learning-classifications/{classificationId}`로 조회한다.
제출 교체는 기존 `POST /submissions`의 선택 필드 `previousSubmissionId`로 지원한다.
같은 본인 세션·유형만 허용하고 교체된 제출은 현재 범위에서 빠진다.

## 회상 생성·질문 조회·답변·결과

```json
{
  "clientRequestId": "77777777-7777-4777-8777-777777777777",
  "sessionId": "11111111-1111-4111-8111-111111111111",
  "countsByType": {
    "CONCEPT_EXPLANATION": 1,
    "SOLUTION_STRATEGY": 1
  }
}
```

`countsByType` 생략 시 당시 활성 정책의 기본 개수를 쓴다. 초기값은 유형당 1개,
전체 최대 20개이며 변경 가능한 서버 정책이다. 타입별 후보는 세션의 검증된 개념에서
선택하고 이전 회상과 이번 세트의 개념 분포도 고려한다.

생성은 201이며 기존 동일 요청을 재사용해도 `reused=true`를 확인한다. 응답은
`recallId, sessionId, status=READY, evaluationStatus=NOT_REQUESTED, policyId, questions`다.
문항은 `questionNo, question, questionType, conceptCode, source, answer, result` 등을 포함한다.
초기 조회에서 rubric·expectedPoints·정의 자료·모범답안·내부 채점 기준은 제공하지 않는다.
풀이 전략형에는 실제 제출 문항 또는 조건을 읽을 수 있는 DB 문항이 제시된다.
최종 계산값만 쓰는 문제로 표시하지 않는다.

```json
{
  "answers": [
    {"questionNo": 1, "answer": "정의와 적용 조건을 제 말로 설명합니다."},
    {"questionNo": 2, "answer": "조건을 확인한 뒤 사용할 개념과 첫 단계, 풀이 순서를 설명합니다."}
  ]
}
```

답변 제출은 기존 경로에 위 body를 보낸다. 모든 문항을 제출해야 하며 동일 답변 재시도는
재사용한다. 확정한 답변을 바꾸면 409다. AI가 준비되면 QUEUED → RUNNING → COMPLETED,
기존 회상 status는 SUBMITTED → EVALUATED다. 결과의 CORRECT/PARTIAL/INCORRECT/BLANK,
문항별 충족/누락 기준 ID·피드백을 표시할 수 있다. 초기 부분 점수는 0.5이며 EXP가 아니다.
의미 동치와 다른 올바른 풀이 순서를 인정하도록 AI 기준을 저장한다. 키워드 채점은 없다.

AI 미설정 시 답변은 저장되며 `evaluationStatus=NOT_CONFIGURED`, `accuracy=null`이다.
성공 평가로 표시하지 않는다. 설정 후 `POST /recalls/{recallId}/evaluate`를 호출하면 202로
재접수할 수 있다. 미설정 상태의 이 호출은 503 `AI_NOT_CONFIGURED`다.
FAILED이면 안전한 errorCode를 표시하고 운영 상태 확인 후 같은 evaluate 경로로 재접수한다.

분류가 준비되지 않으면 409 `LEARNING_CONTEXT_NOT_READY`와 classificationStatus,
정의/목표나 실제 문제 근거가 부족하면 409 `RECALL_SOURCE_UNAVAILABLE`와 shortageReasons다.
없는 근거로 임의 질문을 만들어 성공 응답하지 않는다.

## 복습 가능 수·난이도·회차

난이도는 `EASY / MEDIUM / HARD / UNKNOWN / ALL`이다. ALL은 자격 조건을 통과한 UNKNOWN도
포함한다. 명시한 난이도는 그대로 적용한다. `conceptKeys=SERVICE:코드`처럼 선택적 반복
쿼리를 보낼 수 있지만 세션 범위 밖 값은 400 `CONCEPT_OUTSIDE_SESSION`이다.

가능 수 응답은 `counts`, `availableCount`, `recentlySeenCount`, `excludedReasons`,
정책 ID, 최대 50개 미리보기 문항을 제공한다. 미리보기에는 정답·해설이 없다.
핵심 개념과 겹치고 모든 주요/필수 개념이 S에 포함돼야 한다. 보조 태그 겹침만으로는 후보가 아니다.

기존 `POST /question-runs`를 다음처럼 확장했다. 직접 문제를 고르는 기존 `questionIds` 방식과
`sessionId` 방식 중 하나를 선택한다. 두 가지를 함께 보내면 400이다.

```json
{
  "clientRequestId": "88888888-8888-4888-8888-888888888888",
  "sessionId": "11111111-1111-4111-8111-111111111111",
  "difficulty": "MEDIUM",
  "count": 5,
  "conceptKeys": ["SERVICE:MATH-2022-CM1-POLY-001"]
}
```

응답은 기존 `runId, status=IN_PROGRESS, items`에 `review`를 추가한다.
`review`에는 요청/제공 수, 난이도, 분류 근거, 정책 ID, 문항별 일치 개념·선택 이유가 있다.
예를 들어 5개 요청에 후보가 2개면 2개만 제공하고 다음 정보를 준다.

```json
{
  "requestedCount": 5,
  "providedCount": 2,
  "shortageReasons": [
    {
      "code": "INSUFFICIENT_ELIGIBLE_QUESTIONS",
      "requestedCount": 5,
      "providedCount": 2,
      "difficulty": "MEDIUM",
      "excludedReasons": {"UNSTUDIED_REQUIRED_CONCEPT": 3},
      "availableByDifficulty": {"EASY": 1, "MEDIUM": 2, "HARD": 0, "UNKNOWN": 1}
    }
  ]
}
```

위는 review 일부 필드 예시다. 후보 0개는 빈 회차를 만들지 않고 409를 반환한다.

```json
{
  "errorCode": "REVIEW_QUESTIONS_UNAVAILABLE",
  "message": "현재 학습 범위와 난이도에 제공할 문제가 없습니다.",
  "classificationStatus": "READY",
  "requestedCount": 5,
  "providedCount": 0,
  "shortageReasons": []
}
```

실제 shortageReasons에는 난이도별 가능 수와 제외 사유가 담긴다. 다른 난이도·미학습 개념으로
자동 확장하거나 같은 문제를 반복해서 수를 채우지 않는다. 최근 14일 출제는 우선순위를 낮춘다.
후보가 적으면 최근 문제를 다시 낼 수 있으며 `recentlySeen`으로 표시한다. 한 회차 내 중복은 없다.

답안은 기존 body `{answers:[{itemId,answer}]}`로 제출한다. CHOICE는 보기 ID, INTEGER는 정수다.
제출 전에는 정답·해설·무제한 원본 출처 메타데이터를 숨긴다. 완료 후에만 정답·해설을 제공한다.
이미 시작한 회차는 재분류/정책 변경/새 문항 버전 추가 후에도 당시 정답·출제 근거로 채점한다.

기존 일정에서 시작할 때는 선택 필드 `reviewTaskId`를 추가한다. 본인 일정이고 그 개념이 S에
있어야 한다. 연결된 회차를 완료하면 기존 review_tasks를 COMPLETED로 변경한다.
새 간격 복습 일정·다음 간격·EXP·Rating 계산은 만들지 않는다.

## 문항 이미지

### 평가에서 연결한 즉시 복습 (0.10, 022 이후)

`022_evaluation_immediate_review.sql`을 테스트 DB에 한 번 적용한 뒤 서버, Flutter 순서로 갱신한다.
기존 `evaluation_job_outcomes`의 완료 INSERT 시 같은 트랜잭션에서 `evaluation_recommendations`에
문제은행 ID를 저장한다. 기존 명시 추천은 보존하고 취약 개념(없으면 주 개념)별 실측 정답률
0.6에 가까운 공개 문항 최대 3개를 연결한다. 기존 완료 결과도 이관 시 한 번 매칭한다.
새 사용자 테이블이나 `review_tasks` 행은 만들지 않는다.

- `GET /api/v1/submissions/{id}/review-questions[?itemIndex=…]`: 최근 평가 작업에서 각 문항의 마지막 시도가 완료된 경우 등록된 추천을 순위화한다. 제출 전체를 먼저 배정한 뒤 지정된 문항의 결과만 반환한다. 풀이 후에도 결과 화면에서는 다시 볼 수 있다. 기존 비기본 `targetCorrectRate`는 임시 난이도 탐색이며 등록 목록을 바꾸지 않는다.
- `GET /api/v1/reviews/immediate-questions?limit=20&offset=0`: 본인의 미풀이 추천만 `{items,hasMore}`로 반환한다. 각 항목은 공개 문항과 `sourceSubmissionId`를 포함한다. 같은 제출의 여러 항목이 같은 문제를 추천하면 목록에는 한 번만 나온다. 현재 비공개 문항은 제외된다.
- `POST /api/v1/question-runs`: `questionIds`, `sourceSubmissionId`, `clientRequestId`를 보낸다. `reviewId`는 보내지 않는다. 출제 시 버전을 고정하고 기존 `/answers`로 채점한다. 평가 이후 해당 제출에서 시작한 풀이를 완료하면 즉시 목록에서 빠지지만 1·3·7일 일정은 바뀌지 않는다.
- 기존 정책대로 BKT 대상 문항은 `REVIEW` 관찰에 반영된다. 재전송은 관찰을 중복 생성하지 않는다. 즉시 복습은 `PRACTICE`로 독립 평가 Rating이나 EXP를 별도 지급하지 않는다.

### 이미지 접근

서버가 반환한 `items[].assets[].contentUrl`에 Bearer 인증을 붙여 읽는다.

- 현재 공개 문항: `/questions/{questionId}/assets/{fileId}`. 승인된 PROMPT 이미지 전용.
- 고정 회차: `/question-runs/{runId}/items/{itemId}/assets/{fileId}`. 본인 회차·고정 버전 전용.
- EXPLANATION은 해당 회차 답안을 모두 제출해 COMPLETED가 된 뒤에만 제공한다.
- 원본 문제/해설 PDF는 이 경로로 제공하지 않는다. 답이 섞인 PROMPT도 차단한다.
- 공용 기출은 보관 전용 owner의 QUESTION_ASSET만 허용한다. 학생 개인 업로드를 공개하지 않는다.
- 모든 개인/문항 이미지 응답은 private, no-store다. 일반 개인 `/files/{id}/content` 소유권은 유지한다.

## 현재 실제 데이터 상태와 미검증 범위

[읽기 전용 점검 결과](LEARNING_LINK_DATA_READINESS.json): 총 902문항, ACTIVE 66문항,
ACTIVE·최신·delivery_ready 충족 0문항. PRIMARY 902개와 SUPPORTING 381개 매핑이 모두 CANDIDATE다.
현재 운영 연결 DB에는 013/014도 미적용이다. 따라서 실제 기출 복습을 사용할 준비가 완료됐다고
안내하면 안 된다. 이번 변경은 로컬 코드·격리 DB 검증 상태다.

실제 Claude 호출, Flutter/Dart 빌드·화면 연결, 운영 마이그레이션·배포는 이번 검증에서 실행하지 않았다.
AI 테스트는 명시적으로 주입한 응답이고 파일·DB·HTTP·워커 실행은 실제 구현을 사용했다.

## 평가·복습·문제은행 추천 정책 (`bkt-difficulty-v1`)

세 화면은 `recommendations.py`의 같은 정책을 쓴다. 근거가 있는 신호만 점수에 넣고, 없으면 해당 항목을 건너뛴다(숙련도 낮음으로 간주하지 않음).

- 개념: 평가 주개념 10, 보완 개념 2(최대 2개). 평가에서 확인된 개념은 세션 복습 범위에 합쳐지며(`evaluationLinks`, `source: EVALUATION`) 후보 조회와 `POST /dev/question-runs`가 같은 범위를 쓴다.
- BKT: 관측 수 2 미만이면 무시. 숙련도 <0.4는 EASY, ≥0.7은 HARD, 그 사이는 MEDIUM을 선호.
- 원문 난이도: 최신 유효 평가의 `difficulty.value`에 가까운 문항을 선호.
- 다양성: 적합도 차이 1.0 이내에서는 다른 문항에 배정되지 않은 문제 → 미풀이 문제 → 점수 → 고정 해시 순. 후보가 부족하면 중복을 허용하고 `shortageReasons`(`NO_CONCEPT_MATCH`, `INSUFFICIENT_CANDIDATES`, `DUPLICATES_ALLOWED`)를 반환한다.

호출 예시:
- `GET /dev/submissions/{id}/review-questions?itemIndex=1&perItemLimit=3` → `evaluationItems[].items[].recommendation`
- `GET /api/v1/sessions/{id}/review-candidates?difficulty=MEDIUM&limit=5` → `evaluationLinks`, `items[].recommendation`
- `POST /dev/question-runs` `{clientRequestId(새 값), sessionId, conceptKeys, count}`
- `GET /api/v1/questions/explore?unitId=..&difficulty=..&limit=20&offset=0` → `recommendationPolicyId`, `recommendation`

같은 `clientRequestId`를 다른 필터·출처로 재사용하면 기존대로 409 `RUN_REQUEST_CONFLICT`이다.

### 문항별 순위와 즉시 복습 연결

평가 추천의 기본 조회는 022가 등록한 문항 ID만 사용한다. 제출 전체의 문항을 한 번에 배정하므로 동일한 조건에서 `itemIndex`로 따로 조회해도 전체 조회의 문항별 배열과 일치한다. 기본은 문항당 3개이며 `perItemLimit`으로 조정할 수 있다. 최근 평가 작업이나 문항의 마지막 시도가 실패하면 이전 성공 결과에서 추천을 가져오지 않는다.

배포 시 022 다음에 `023_practice_recommendation_pool.sql`을 적용한다. 023은 기존 등록을 보존하며 주개념과 보완 개념에서 난이도별로 추가 후보를 확보한다. 문항당 자동 등록 후보 한도는 20개다. 평가 화면에는 순위 상위의 일부를 표시하고, 즉시 복습에서는 이미 등록된 미풀이 문제를 이어서 풀 수 있다.
