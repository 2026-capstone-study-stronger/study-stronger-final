# BKT 서버 통합 · 2026-11-16

현재 서버 `study-stronger-server`에 prototype의 BKT 커밋 `02c8664d41770d0216b00fd90055b766ea9b0e2d`를 필요한 파일별로 이식했다. 전체 prototype 브랜치를 병합하지 않았다. 서버 main `21c3c3b` 위에 실제 `question-library-20261116` 배포의 로그인·계정 분리·선택 성적·학습 범위·능동회상·문제은행·복습 변경을 보존했다. 원래 작업 폴더의 미커밋 변경은 그대로다.

## 계산과 서버의 책임

사용자 추가 지시에 따라 이미지의 “형께 부탁”을 구현한다. 난이도 추정·유형별 계수는 팀원 코드의 책임이다. 서버는 별도 BKT 수식을 만들지 않고 AI main `fc885d70560caf425a22f3c0158d11f68e1916d4`의 `learner-v0.3` / `bkt.observe()`를 사용한다. 유형·난이도에 따른 guess/slip도 그 함수에서 결정된다. 서버는 저장된 파라미터, 확정된 관찰값, 출제 시점 형식·선택지 수·난이도 근거를 전달한다.

서버 파라미터를 첨삭에도 넘기기 위해 AI 어댑터에 선택 인자 `learner_params`를 추가한 호환 커밋만 별도 저장했다. AI 코어 계산·계수는 변경하지 않았다.

- AI 브랜치: `codex/bkt-server-params-20261116`
- 고정 AI 커밋: `5f6d1ee29bfd189c7998e5eeb071b2b9f16c795a` (`ai_model` submodule 및 `worker_config.AI_REVISION`)
- 원래 55개 검사를 확장한 팀원 최신 엔진의 65개 검사 통과.
- 난이도/정답률이 없어도 관찰한다. 실제 정답률은 `REAL`, 모델의 난이도 추정은 `AI_ESTIMATE`로 구별한다. AI가 스스로 `REAL`을 주장한 값은 실측 근거로 받지 않는다.
- 반복 문항의 별도 감쇠나 새 활동별 배수는 추가하지 않았다. 같은 답안 재전송은 제외하며 새 회차의 새 답안은 새로운 관찰이다. EXP·Rating은 변경하지 않았다.

## DB 적용과 번호 충돌

대상은 `127.0.0.1:5433 / study_rpg_v010`이다. 5432의 0.9 DB·서비스는 변경하지 않았다.

서버 main에는 과거 첨삭 파일 `015_detailed_feedback.sql`이 있지만, 현재 테스트 DB는 014 학습 연결·015 선택 성적·016 첨삭 구조다. 번호만 보고 판단하지 않고 격리 기준 DB와 21개 관련 테이블의 컬럼·타입·NULL/기본값·FK/UNIQUE/CHECK·테이블 및 컬럼 권한을 대조했다. PostgreSQL의 동등한 text/varchar enum 캐스트 표기만 정규화하며 논리 괄호는 보존한다. 결과는 `BKT_SCHEMA_AUDIT.json`, 기준은 `BKT_EXPECTED_SCHEMA.json`이다. 014·015·016을 실서버에 재실행하지 않았다.

추가 적용:

1. `sql/017_learner_model.sql`: 상태·초기값·관찰·오개념·고정 문항 문맥 등 8개 표 및 120개 개념 파라미터.
2. `sql/018_learner_observation_context.sql`: 팀원 v0.3 모델 버전과 출처·난이도 근거·선택지 수·고정 난이도 기록.

비공개 백업: `/home/ubuntu/study-stronger-server/backups/bkt-integration-20261116/private/`. `v010-before.dump`, 정지 직전 최종 `v010-predeploy.dump`, `schema-before.sql`, `runtime-before.tar.gz`를 보관한다. 복원 DB `bkt_upgrade_20261116`에서 먼저 017·018을 적용하고 기존 public/question_mapping 81개 표의 전체 행 해시·개수를 비교했다. 실제 적용 전후에도 같은 81개 표의 행 내용 보존을 확인했다. 기존 업로드는 같은 파일 저장소를 사용한다.

## 저장·반영 규칙

| 경로 | 확정 근거 및 처리 |
| --- | --- |
| 가입·성적 수정 | 원래 `mathGrade/mathGradeScale/mathExamType/mathExamDate`로 7과목 초기값. 내신 5/9, 모의고사·수능 9. 관찰 있는 개념은 수정·삭제로 덮어쓰지 않음. 초기값은 관찰 0 |
| 산출물 | 저장된 `COMPLETED + VALID` 평가. 개념 이해 충족/부분/미충족=1/0.5/0, 확인된 개념 오류=0. 계산 실수는 slips. 확인 필요·실패 제외 |
| 능동회상 | 소유권·lease 검증을 통과해 저장한 확정 verdict. 정답=1, 부분=고정 rubric.partialCredit, 오답=0. BLANK·미채점·needsReview·bktEligible=false 제외 |
| 문제은행·복습 | 서버 정답 비교 결과와 출제 시 고정한 주 개념·확인된 필수 개념. 정답은 주+필수, 오답은 주 개념. 실제 선택지 수·정답률도 출제 시 고정 |
| 첨삭 오개념 | 검증된 확정 첨삭과 같은 트랜잭션에서 진단·설명 전략을 저장. 확인 필요 첨삭 제외. 다음 관찰에서 결과 연결 |

학습 분류나 파일 제출은 숙달 관찰이 아니다. 명확한 주 개념 또는 검증된 필수 범위가 없으면 임의 추정하지 않는다. 배포 전에 생성해 출제 시점 문맥이 없는 진행 중 회차는 채점은 유지하되 사후 분류로 BKT에 넣지 않는다. 기존 결과 전체를 일괄 재생하지 않았다.

`learner_observation_events`는 계정·개념·출처(SUBMISSION/BANK/REVIEW/RECALL)·원본 FK·문항 방식·선택지 수·난이도와 근거·관찰값·시각·변경 전후 상태·실제 적용 파라미터를 보존한다. `parameters.record`는 팀원 `bkt.replay()`가 받는 관찰 형태다. 원장은 `(owner_id,source_kind,source_id,concept_code)`로 무기한 중복 방지한다. 숙달 상태는 현재 값을 위한 캐시다. 교사 정정·관리자 재생 공개 API는 추가하지 않았다.

사용자별 `learner_accounts` 행을 짧게 잠가 동시 갱신을 직렬화한다. 채점 결과와 BKT는 같은 트랜잭션이며 의도적 실패 주입으로 둘 다 롤백됨을 검증했다. AI 호출에는 잠금을 가져가지 않는다. 첨삭은 상태 복사본만 읽고 save는 DB를 덮어쓰지 않는다. 확정 첨삭 저장 후 최신 상태를 다시 잠가 오개념 사건만 추가한다.

## 조회

- `GET /api/v1/me/mastery?courseCode=...&unitCode=...`: 본인의 개념·단원 숙달도. `estimatedOnly=true`가 관찰 없는 추정값이며 `observations=0`, `lastObservedAt=null`이다. 읽을 때 망각을 계산해도 저장 시각을 바꾸지 않는다.
- `GET /api/v1/me/mastery/events?limit=50&offset=0`: 본인의 원장과 근거·파라미터만 조회. 기본 50, 최대 100.

두 경로 모두 Bearer 인증과 `Cache-Control: no-store`를 사용한다. 공개 숙달도 쓰기 API는 없다. `difficultyAdjusted/answerFormatAdjusted=true`는 팀원 v0.3 규칙 사용을 뜻하며 실제 시험 점수나 예측 정답률을 뜻하지 않는다.

## 배포와 복구

- API: `https://v010.15-134-69-148.sslip.io/api/v1`
- 실행 경로: `/home/ubuntu/study-stronger-server/backups/deployments/bkt-learning-20261116`
- 재시작: `study-v010-api.service`, `study-v010-worker.service`
- 추가 override: 각 서비스의 `50-bkt-learning.conf`. 저장본은 `deploy/lightsail/bkt-20261116/`.
- DB/원본 저장소/인증 설정을 유지하고 AI 소스 경로만 새 배포본에 맞췄다.

코드 복구는 두 `50-bkt-learning.conf`를 제거하고 daemon-reload/restart하면 이전 `40-question-library.conf`로 돌아간다. BKT 표는 이전 코드에 영향을 주지 않으므로 코드만 복구할 때 DB를 지우지 않는다. 전체 DB 복원이 필요한 경우 백업 이후 신규 쓰기가 유실될 수 있으므로 별도 판단이 필요하다.

## 추가 회상 브랜치 확인

AI main의 480문항 사전과 `review/recall-math-and-essay-ai-20261116`의 서술형 평가 모듈을 확인했다. 사전은 `DRAFT_NOT_APPROVED/published=false`, 별도 평가기는 `bktEligible=false`인 시범 코드다. 이를 임의 승인하거나 현 앱의 문항 생성기로 배포하지 않았다. 현 서버의 AI 의미 채점이 확정한 결과는 실제로 연결했다. 네 형식의 결과 저장 연결은 실제 PostgreSQL에서 lease 검증·부분점수·BLANK 제외와 함께 검증했다. 네 형식 사전의 앱 공개는 문항 검수·승인과 그 채점 모듈의 확정 결과 계약 연결이 남아 있다.

## 추가 전달 파일 대조 (11/16)

[첨부 대조 결과](BKT_ATTACHMENT_AUDIT_20261116.md)에 11/14 문서·분류 묶음과 11/16 정답 확인 묶음의 적용 여부를 기록했다. 정답 불일치 후보 15개·이미지 확인 대상 7개를 `data/bkt_evidence_holds_20261116.json`에 버전·원본 해시와 함께 기록했다. 출제 문맥에 `bktEligible=false`와 사유를 고정하고, 이미 출제된 회차도 현재 보류 목록을 확인해 BKT에 넣지 않는다. 정답표와 문항 승인 상태는 바꾸지 않는다. 확인 후에는 보류 목록을 명시적으로 갱신해야 하며, 기존 보류 문맥의 답안을 자동 재생하지 않는다. 추가 DB 마이그레이션은 없다.

## 시험 종류별 성적 통합

`mathGrades`의 SCHOOL·MOCK·CSAT는 독립 저장한다. 기존 단일 성적 필드는 호환 응답이며 최근 수정한 유효 성적(같은 요청의 여러 종류는 기존 고정 순서)을 투영한다. BKT 초기값은 이 호환 성적의 원래 등급 체계와 시험 종류를 기존 엔진에 전달하며 여러 성적을 평균·환산하지 않는다. 시험별 저장과 초기값 동기화는 같은 트랜잭션이며 실제 관찰이 있는 개념의 상태는 덮어쓰지 않는다. 새 480문항 회상은 계속 `bkt_status=NOT_APPLIED`이며 기존 회상의 BKT 연결과 구분한다.
