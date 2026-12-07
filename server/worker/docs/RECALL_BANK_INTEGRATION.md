# 능동회상 480문항 서버·Flutter 연동

[실제 반영 및 자동/실제 AI 검증 결과](RECALL_BANK_LIVE_20261116.md)

[팀원용 UI·API 전달 ZIP](RECALL_BANK_UI_API_HANDOFF_20261116.zip) ·
[연동 안내](handoff/recall-bank/README.md) · [브라우저 UI 예시](handoff/recall-bank/UI_PREVIEW.html)

AI 검수본: study-stronger-ai PR #1, 브랜치 review/recall-math-and-essay-ai-20261116,
고정 커밋 `6bfc1c6403ee54857dfb490ec4b07bcd6d9d9bde`.
서버 기준: main `21c3c3b`. 기존 학습 연결 014 및 별도 BKT 구현에 의존하지 않는다.

## 데이터와 공개

공통수학1 96, 공통수학2 72, 대수 80, 미적분Ⅰ 68, 확률과 통계 60, 미적분Ⅱ 60, 기하 44.
총 120개 SERVICE 개념, 480문항. OX/CHOICE/SHORT/ESSAY 각각 120개.
AI 원본 유형 TRUE_FALSE/MULTIPLE_CHOICE/SHORT_ANSWER/ESSAY를 이 네 유형으로 연결한다.

원본 `data/recall_bank/`의 문항 ID, 허용 답안, 모범답안, 해설, expectedPoints,
provenance, 성취기준, mathAudit를 JSONB에 그대로 저장한다. 출처는 Study Stronger 자체 제작이다.
NCIC·EBSMath·KICE는 교육 참고처이며 개별 문항의 제작자나 직접 출처가 아니다.
원본 DRAFT_NOT_APPROVED/published=false는 원본 이력으로 보존하고 서버 제공 상태와 분리한다.
사용자 승인에 따라 최초 임포트 상태는 ACTIVE, 교사 검수는 SELF_REVIEWED_TEACHER_PENDING,
production_public=false, 난이도와 난이도 근거는 NULL이다.

환경변수는 기본적으로 RECALL_BANK_ENABLED=false, RECALL_BANK_AUDIENCE=production이다.
테스트에서만 enabled=true와 audience=test로 ACTIVE 초안을 제공한다.
production은 production_public=true와 TEACHER_APPROVED를 모두 요구한다.
원본 상태 변경이나 재임포트로 운영 공개를 자동 승인하지 않는다.

## 이관·임포트

`sql/20261116_recall_bank.sql`은 013 이후 관리자 연결에서 한 번 적용한다.
기존 테이블/행을 변경하지 않는 추가 이관이며 이미 설치한 DB에서는 재적용을 거부한다.
014 및 기존 번호 015와 충돌하지 않는 날짜 파일명이다.
테이블 6개: recall_bank_questions, recall_bank_versions, recall_bank_attempts,
recall_bank_items, recall_bank_grades, recall_bank_observations.
관리자 전용 뷰 v_recall_bank_observation_events는 앱 계정에 권한을 주지 않는다.
정답·공개 상태 변경은 관리자만 가능하며 앱은 개인 기록만 API의 owner 조건으로 접근한다.

`python recall_bank_import.py --validate-only`는 DB 없이 480개를 검사한다.
관리자 DB 환경을 명시한 프로세스에서 `python recall_bank_import.py --status ACTIVE`로 임포트한다.
동일 ID·동일 해시를 재사용하며 내용 변경은 새 버전으로 추가한다.
진행 중인 출제는 question_version_id를 고정하므로 새 임포트에 영향을 받지 않는다.
서비스 실행 시 자동 이관/임포트는 없다. 운영 DB에는 별도 적용 결정을 하기 전 실행하지 않는다.

## 앱 API

기존 서비스 Bearer 인증을 그대로 사용하며 회원·게스트 모두 지원한다.
기존 `/recalls`, `/reviews`, `/questions` 계약을 유지하고 새 `/recall-bank` 경로를 추가한다.

| 메서드 | /api/v1 이후 경로 | 용도 |
|---|---|---|
| GET | /recall-bank/config | 기능 활성화, 유형, 최대 문항 수 |
| GET | /recall-bank/questions | conceptCode, questionType, limit, offset으로 조회 |
| GET | /recall-bank/questions/{questionId}/provenance | 원문 출처와 제작 주체 |
| GET | /recall-bank/sessions/{sessionId}/concepts | 본인 세션에서 평가로 확인한 개념·취약 개념 |
| POST | /recall-bank/attempts | 세션 개념으로 실제 문항 출제 |
| GET | /recall-bank/attempts | 본인 학습 기록, sessionId 필터 |
| GET | /recall-bank/attempts/{recallAttemptId} | 고정 문항과 채점 상태·피드백 |
| POST | /recall-bank/attempts/{recallAttemptId}/answers | 모든 문항 답안 한 번 제출 |
| GET | /recall-bank/observations | 본인 개념별 관측 이벤트와 평가 버전 |

출제 요청:

```json
{
  "clientRequestId": "새 UUID",
  "sessionId": "본인 학습 세션 UUID",
  "countsByType": {"OX": 1, "CHOICE": 1, "SHORT": 1, "ESSAY": 1},
  "prioritizeWeak": true
}
```

기본 3문항, 최소 1·최대 10문항이다. 기존 AI 회상 세트의 최대 3문항 계약은 변경하지 않는다.
VALID 산출물 평가의 대표·취약·오류 개념을 사용하고, 선택적 014 분류 모듈이 있으면
검증된 SERVICE 학습 범위도 재사용한다. 교체·무효화된 제출은 제외한다.
학습 개념이 없으면 409 LEARNING_CONTEXT_NOT_READY, 필요한 유형이 부족하면 409 RECALL_SOURCE_UNAVAILABLE.
같은 세션에 이미 나온 문항을 뒤로 보내고 취약 개념·사용자 출제 이력을 우선순위에 반영한다.
priorUserCount/priorSessionCount로 반복을 표시하며 같은 요청 ID의 재전송은 같은 출제를 반환한다.

문항 조회·미제출 출제 응답에는 정답·허용답안·해설·모범답안·채점 기준을 넣지 않는다.
보기는 서버의 id를 그대로 보내며 답안은 아래 형식이다. 빈 답안은 빈 문자열로 보낸다.

```json
{"answers":[{"questionNo":1,"answer":"O"},{"questionNo":2,"answer":"2"},{"questionNo":3,"answer":"0.5"},{"questionNo":4,"answer":"학생의 설명"}]}
```

전체 답안을 원자적으로 확정한다. 동일 답안 재전송은 reused=true, 다른 답안은 409이다.
다른 계정의 세션·출제·답안 경로는 404, 미인증·만료 인증은 401이다.
서술형이 대기 중이면 status=GRADING이며 GET attempt를 2~3초 간격으로 조회한다.
완료 시 COMPLETED, 하나라도 판정 보류이면 NEEDS_REVIEW이다.
Dart 호출 예시는 `flutter_example/recall_bank_api.dart`를 참고한다.
기존 APK의 화면에 이 API를 자동 추가하지 않으므로 Flutter 화면 연결은 별도 앱 변경이 필요하다.

## 채점·피드백

O/X·객관식은 기존 canonical_answer의 CHOICE ID 비교를 재사용한다.
단답형은 유니코드·공백·정수 표기를 정규화하고, 숫자·분수·소수·다항식 동치는
제한된 AST 문법으로 SymPy 객체를 구성한다. eval/parse_expr를 학생 문자열에 적용하지 않는다.
별도 프로세스에 시간·메모리·복잡도 제한을 적용하고, 일반 함수·정의역·기호 표현을
확정할 수 없으면 NEEDS_REVIEW, score=null로 보존한다.
1/2=0.5, 2(x+1)=2x+2, 다항식 전개, +C를 유지한 적분상수 차이를 지원한다.
적분상수 누락, 변수 분모, 미지원 수학 표현은 문자열 불일치만으로 오답 확정하지 않는다.

서술형은 검수 커밋의 evaluator.py·프롬프트·JSON Schema를 `vendor/recall_ai/`에
원형 보존하고 기존 AIClient.ask_json을 주입한다.
RECALL_ESSAY_AI_V0_1은 실험 전 임시 가중치 CONCEPT .3 / REASON .5 / MISCONCEPTION .2,
MET=1 / PARTIAL=.5 / NOT_MET=0을 4점으로 환산한다.
유사도는 진단값이고 점수 계산에 사용하지 않는다. 중대한 모순은 최대 1.5점이며,
모순이 남은 응답은 정답·만점이 될 수 없다. 부분 점수에는 실제 답안 인용이 필요하다.
서버가 JSON Schema·루브릭 키·학생 답안의 실제 부분 문자열인지 다시 검증한다.
가짜 인용, 검증 실패, 불확실 응답, AI 미설정·실패·시간초과는 NEEDS_REVIEW와 score=null이다.
가짜 AI 모드의 결과도 확정하지 않는다.

feedback은 wellUnderstood, missing, misunderstood, correctConcept, nextLearningQuestion을 제공한다.
학생이 작성한 내용이라는 표시는 검증된 studentQuote로만 구성하고,
올바른 설명은 저장된 모범답안·해설을 사용한다. 임의 AI 피드백을 학생 인용으로 노출하지 않는다.
평가 모델명·방법·루브릭 버전·needs_review를 이력에 보존한다.

기존 `worker.py`는 기존 작업이 없을 때 회상 대기를 처리한다.
동시 개발·테스트 배포에서는 `python recall_bank_worker.py`를 전용 프로세스로 실행할 수 있다.
행 단위 lease·heartbeat·재획득·최대 재시도로 중복 실행을 처리하며 이전 lease 결과는 저장하지 않는다.
외부 AI 호출 중 DB 트랜잭션을 유지하지 않는다.

## BKT 인계

이번 구현은 숙련도·BKT 계수·활동 가중치·EXP·Rating을 계산하거나 갱신하지 않는다.
모든 관측은 bkt_status=NOT_APPLIED, bktEligible=false로 저장한다.
논리 이벤트 키는 recall:{item UUID}:{conceptCode}이다.
동일 답안 재전송은 새 평가·이벤트를 만들지 않는다.
재채점은 recall_bank_grades에 평가 버전을 추가하고 같은 observation의 revision만 갱신한다.
향후 소비자는 (user_id,event_key)를 하나의 관측으로 처리하고 revision이 바뀌면
기존 관측을 대체/재계산해야 한다. 새 학습 관측처럼 누적하면 안 된다.
NEEDS_REVIEW는 observation_value=null이며 검증 전에는 사용하지 않는다.
확정 답안의 score/maxScore는 원 관측값일 뿐 활동별 가중치나 난이도 보정이 아니다.
서술형 관측 신뢰도는 보정 전이므로 별도 BKT 정책 승인이 필요하다.

관리자 전용 뷰에는 사용자/세션/출제/문항 버전/개념/유형/답안/정답 참조/판정/점수/
의미 유사도/피드백/방법/모델/루브릭/난이도·근거/needs_review/시각/event_key/revision을 제공한다.
앱은 본인만 조회하는 observations API를 사용한다.

## 검증 명령

`python tests/run_account_isolation.py`는 임시 PostgreSQL·합성 계정·임시 저장소만 사용한다.
기존 question review links 이관까지 적용한 뒤 새 능동회상 이관과 480개를 임포트한다.
사용 중인 AI 실행 사본을 지정하려면 TEST_AI_REPO를 절대 경로로 설정한다.
실제 AI 품질/편향 검증, 교사 최종 검수, Flutter 실기기 화면 검증은 별도다.
