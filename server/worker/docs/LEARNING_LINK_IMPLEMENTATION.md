# 학습 범위·능동회상·복습 연결 구현과 검증

2026-11-12 (Asia/Seoul). 브랜치 `codex/learning-context-recall-review`.
교육과정 통합 `1c2be4a`, 인증 `68a5282`, Flutter 인증 인계 `dc76a93`를 포함한다.
운영 DB 변경·AWS 배포·main 병합은 수행하지 않았다.

## 코드와 기존 기능 재사용

| 파일 | 역할 |
|---|---|
| learning_context.py | 분류 계약·FK/계층/근거 검증·버전 예약·현재 세션 범위 |
| learning_ai.py, worker.py | 실제 워커 접수·기존 AIClient 재사용·durable lease/heartbeat |
| recall_service.py, retention.py | 근거 기반 두 회상 유형·기준 고정·기존 조회/답변·의미 평가 |
| review_selection.py, review_difficulty.py | 전체 필수 범위·공개/검수/자산·난이도·개념 균형·최근 출제 |
| question_bank.py | 기존 회차/답안/결과/일정 완료 재사용·승인된 이미지 제공 |
| import_questions.py | 원본 correctRate의 JSON 숫자 0–1 엄격 검증, boolean/문자열 자동 변환 차단 |
| learning_link_api.py | 분류/복습 가능 수 조회·회상 생성/재평가 |
| question_review_admin.py | 관리자 필수 범위·이미지·수동 난이도 검수 |
| manage_learning_context.py | 신뢰된 서버 담당자의 원본 입력·재분류 예약 |
| inspect_learning_readiness.py, compare_review_difficulty.py | 실제 DB 읽기 전용 준비 상태·난이도 비교 |
| export_learning_link_contracts.py | 실제 서버 Schema/OpenAPI 내보내기·예제/참조/동기화 확인 |

`save_transcription`, `save_item_attempt`, processing_jobs, recall_attempts/answers,
assessment_runs/items/answer_revisions, review_tasks/review_task_runs를 사용한다.
별도 복제된 풀이/답안 API를 만들지 않았다. EXP·Rating 계산 경로는 추가하거나 수정하지 않았다.

## 014 스키마와 FK

새 테이블은 18개다. 기존 002–013 SQL은 수정하지 않았다.

| 테이블 | 관계·보존 내용 |
|---|---|
| learning_link_policies | 분류/회상/난이도/선택 버전별 설정, 종류별 활성 하나 |
| learning_catalog_chapters, learning_catalog_subunits, learning_catalog_subunit_knowledge | 기존 qm_knowledge의 실제 CH/S 코드·영역·지식 묶음 정규화 FK |
| learning_catalog_objectives | qm_knowledge·공식 standard_code 복합 FK, 실제 목표·L1–L3 |
| learning_submission_states | owner/session/submission 복합 FK, 신뢰된 관리자 무효화 |
| learning_classifications | owner/session/submission, 같은 owner/submission의 전사·선택 평가·작업 FK; 제출/분류/모델/프롬프트/교육과정 버전·원본·오류 |
| learning_classification_items | 같은 owner/session 분류 FK, 과목·부모/자식 단원 복합 FK, SERVICE UUID 또는 staging 코드의 별도 FK |
| learning_item_evidence | 같은 owner/classification/item 및 owner/submission/transcription FK, 실제 블록·파일·파일 내 페이지 복합 FK |
| learning_item_objectives | 같은 owner/classification/item과 실제 objective FK |
| question_mapping.review_scopes, review_scope_concepts | 문항 버전의 관리자 필수 범위 확인, PRIMARY/REQUIRED/SUPPORTING 개념 FK |
| question_mapping.review_difficulties | 문항 버전별 검수 난이도·근거 |
| question_mapping.asset_delivery_reviews | 문항 버전·보관 파일 FK, PROMPT/EXPLANATION 픽셀 내용 검수 |
| recall_question_contexts | 같은 owner/session 회상·학습 항목 FK, 실제 문항 버전/전사 블록 FK, 당시 출제 근거·rubric·결과 |
| session_review_runs | 같은 owner/session/assessment_run FK, 출제 당시 범위·정책·부족 사유 snapshot |
| review_item_contexts, review_item_learning_sources | 같은 owner/run/item FK, 검수 범위 FK, 같은 owner/session 학습 항목 FK, 난이도·선택 이유 snapshot |

개념을 임의 type/id 문자열 쌍으로 대체하지 않는다. 학생이 owner나 분류 결과를 등록하는 HTTP 경로는 없다.
관리자 검수·정책·카탈로그는 앱 DB 역할에 SELECT만 허용한다. 분류 저장은 신뢰된 서버 내부 함수다.

분류 요청 순서는 모델 호출 전에 예약한다. 최신 전사의 최신 현재 후보만 세션 범위에 들어간다.
외부 번들 결과가 작업 시작 이후의 명시적 재분류보다 늦게 도착하면
`can_be_current=false/SUPERSEDED`로 원본만 보존한다. 다음 평가가 같은 전사의 정상 분류를
UNAVAILABLE로 다시 덮어쓰지 않는다. 교체·무효화 뒤에도 이미 출제한 FK는 보존한다.

## 마이그레이션과 격리 검증

[014 SQL](../sql/014_learning_context_recall_review.sql)을 기존 012 교육과정 bootstrap·013 인증 적용 후
관리자 연결에서 한 번 적용한다. 선행 인증/교육과정이 없거나 이미 적용됐으면 전체 트랜잭션을 거부한다.
저장소에 빈 DB용 최초 001 SQL은 없다. 운영 DB에 002부터 일괄 실행하지 않는다.
이번에는 실제 연결 DB의 013/014 미적용 상태만 읽기 전용으로 확인했으며 적용하지 않았다.

```bash
# 별도 복원/격리 DB의 승인된 관리자 연결에서 실행할 예시
psql "$LEARNING_MIGRATION_ADMIN_DSN" -v ON_ERROR_STOP=1 -f sql/014_learning_context_recall_review.sql
```

아래 실행기는 `.env`의 실제 DB를 사용하지 않는다. `/tmp/study-auth-tests-*`에 새 PostgreSQL
클러스터·Unix socket·파일 저장소를 만들고, 실제 003·006–014 SQL과 교육과정 bootstrap을 적용한다.
API는 일반 study_rpg_app 권한을 사용하며 끝나면 테스트 서버와 클러스터를 종료한다.

```bash
.venv/bin/python tests/run_learning_link.py
.venv/bin/python tests/run_learning_link.py --learning-only
.venv/bin/python export_learning_link_contracts.py --check
```

PostgreSQL initdb/pg_ctl/pg_config, requirements-dev.txt·requirements-worker.txt 의존성,
초기화된 ai_model submodule이 필요하다. 현재 .venv에서 실행 검증했다.
최종 결과는 [테스트 원문](LEARNING_LINK_TEST_RESULTS.txt)과 [진행 기록](GOAL_LEARNING_LINK_PROGRESS.md)에 남긴다.

검증에는 기존 데이터/파일/보상 보존 업그레이드, 재적용 rollback, 실제 Uvicorn/TCP 기동,
분류·회상·복습·네 계정 소유권·이미지 경계·난이도 경계·기존 회귀가 포함된다.
실제 EXP ledger/growth fixture를 넣고 회상/복습 이후 값이 유지되는지도 확인한다.
기존 AI 축약 테스트 DB에 빠져 있던 006의 previous_submission_id 컬럼만 fixture에 보완했다.
런타임 인증 우회나 고정 개발 사용자 fallback은 추가하지 않았다.

## 새 기출 적재 → 매핑 검수 → 추천

아래는 담당자가 별도 관리자 연결에서 실행할 절차이며 이번 작업 중 실제 DB에는 실행하지 않았다.

1. 기존 `import_questions.py --with-mapping` 또는 outbox로 새 버전을 적재한다.
   sourceKey/version, 원본 정답률 0–1·출처·시험 정보·보기·이미지 hash를 보존한다.
   같은 버전의 내용 수정은 거부되므로 수정은 새 버전으로 등록한다.
2. `python -m curriculum_mapper --help`의 PostgreSQL 관리자 연결로 문항 개념을 승인/거절한다.
   실제 `review-question --help` 인자를 확인한다. 기존 CONFIRMED를 새 후보로 대체하지 않는다.
   새 문항 버전은 이전 승인을 상속하지 않는다.
3. import review의 prompt/answer/explanation/classification 네 항목과 검수자를 확인한다.
   CANDIDATE가 남으면 필수 범위 완료로 등록할 수 없다.
4. 풀기 위해 꼭 필요한 개념을 모두 검토하고, 이미 CONFIRMED인 코드로 완전성을 명시한다.

```bash
.venv/bin/python question_review_admin.py scope QUESTION_VERSION_UUID \
  --complete --required-concepts REQUIRED_CONCEPT_CODE \
  --reviewer ACTUAL_REVIEWER --note '확인한 필수 개념과 범위 근거'
```

`--required-concepts`를 생략하면 PRIMARY가 전체 필수 범위라는 명시적인 관리자 판단이다.
단일 태그라는 이유로 자동 완전성을 가정하지 않는다. 보조 태그는 자동 REQUIRED가 아니다.

5. PROMPT 픽셀에 정답/해설/정답표가 없는지 직접 검수한다. 원본 PDF는 제공하지 않는다.
   파일은 보관 전용 owner의 PRIVATE QUESTION_ASSET이어야 한다. 개인 업로드 공개로 해결하지 않는다.

```bash
.venv/bin/python question_review_admin.py asset QUESTION_VERSION_UUID \
  --asset-id FILE_UUID --role PROMPT --reviewer ACTUAL_REVIEWER --note '정답·해설 없는 문제 이미지 확인'
.venv/bin/python question_review_admin.py asset QUESTION_VERSION_UUID \
  --asset-id EXPLANATION_FILE_UUID --role EXPLANATION --reviewer ACTUAL_REVIEWER --note '제출 후 해설 확인'
```

6. 기존 수집 검수 절차에서 전사 대기 해소·ACTIVE·delivery_ready를 확인한다.
   [기존 수집 안내](CURRICULUM_DB_INTEGRATION.md)를 따른다. 위 명령은 공개 상태를 자동으로 켜지 않는다.
   파일이 없거나 hash가 다르면 추천에서 제외한다.
7. 다음 조회부터 현재 학습 범위 S에 맞는 문항이 후보에 포함된다. 추천 코드나 고정 ID 목록은 수정하지 않는다.
   매핑/필수 범위가 바뀌면 새 문항 버전과 재검수를 사용한다.

SERVICE→참고자료 bridge도 별도 관리자 검수가 필요하다. staging의 CATALOG_EDGE를 서비스 승인으로
복사하지 않는다. 제출 분류의 자동 채택과 문제은행 관리자 승인은 독립이다.

## 정책 변경과 난이도

원본 `correctRate`는 0–1이며 기존 `source_correct_rate`로 저장한다. 70 같은 백분율 입력은 거부한다.
원본·출처·시험·보기·AI 추정은 유지하고 출제별 난이도 snapshot을 별도로 저장한다.

```text
c = 1/k
p_chance = clamp((p-c)/(1-c), 0, 1)
p_effective = (1-λ)*p + λ*p_chance
```

초기 λ=0.5와 EASY≥0.70 / MEDIUM≥0.30 / 그 미만 HARD는 임시 휴리스틱이다.
5지선다 p=.70이면 p_effective=.6625다. 낮을수록 어렵다. 객관식은 실제 유효 보기 수를 쓰고,
INTEGER 주관식은 원본 p를 유지한다. 값·출처·보기 수가 없거나 잘못됐으면 UNKNOWN이다.
p≤c와 미검증 출처에는 경고를 남긴다. 실력/IRT/응시 집단·출처 차이를 보정했다고 주장하지 않는다.

검수 수동 난이도는 아래처럼 버전별 근거를 기록하며 초기 정책에서 우선한다.
AI 추정만으로 확정 난이도를 만들지 않는다.

```bash
.venv/bin/python question_review_admin.py difficulty QUESTION_VERSION_UUID \
  --difficulty HARD --reviewer ACTUAL_REVIEWER --note '실제 검수 근거'
```

추천은 PRIMARY 겹침과 모든 PRIMARY+REQUIRED⊆S를 요구한다. 전체 매핑 검수·완전성 snapshot과
현재 매핑도 같아야 한다. 최근 14일 문제의 우선순위를 낮추고 개념 출제 수를 균형 있게 고른다.
난이도/학습 범위를 몰래 늘리거나 같은 문제로 개수를 채우지 않는다.

정책 변경은 learning_link_policies에 새 ID/설정을 INSERT하고 같은 종류의 활성 버전을 트랜잭션으로
교체한다. 이전 행은 수정하지 않는다. 회상 개수·타입별 template·partialCredit, 난이도 λ/경계,
선택 기간은 데이터로 관리한다. 잘못된 범위·템플릿은 `LEARNING_POLICY_INVALID`다.
새 회상 유형에는 sourceKind와 criteria:[{id,description}]를 설정할 수 있다.
현재 출제는 TEMPLATE 어댑터이며 AI 생성 정책은 연결 전 503을 반환한다. 의미 평가는 별도 AI 경계다.

[비교 자료](REVIEW_DIFFICULTY_COMPARISON.md)는 실제 최신 902문항 집계와 테스트용 예시를 구분한다.
실제 원본(λ=0)의 EASY/MEDIUM/HARD 분포는 447/308/147, λ=.5는 414/308/180이다.
이 숫자는 공개 가능 수가 아니라 난이도 계산 비교다. EXP·Rating 입력으로 사용하지 않는다.

```bash
# 실제 DB를 읽기 전용으로 조회하는 명령
.venv/bin/python inspect_learning_readiness.py --output docs/LEARNING_LINK_DATA_READINESS.json
.venv/bin/python compare_review_difficulty.py --database
```

## 실제 준비 상태·팀 전달

[읽기 전용 결과](LEARNING_LINK_DATA_READINESS.json): 총 902문항 중 ACTIVE 66, DRAFT 836이다.
최신 ACTIVE 66개도 IMAGE_PRIMARY·전사 대기·delivery_ready=false이며 제공 가능 수는 0개다.
문항 매핑 1,283개(PRIMARY 902, SUPPORTING 381)와 SERVICE bridge 40개는 모두 CANDIDATE다.
이를 자동 승인하지 않았다. 현재 실제 DB에는 013/014도 미적용이다.

실제 문항의 전사·내용·이미지·매핑·필수 범위 검수, 별도 운영 이관이 남아 있다.
테스트 fixture의 성공을 실제 문제은행 사용 준비 완료로 보고하지 않는다.
실제 Claude 호출과 Flutter/Dart 빌드는 실행하지 않았다. AI 응답은 명시적 테스트 fixture이며
DB·파일·렌더링·HTTP·워커는 실제 실행했다. 추가 AI 기능 플래그는 기본 false다.

AI 담당자: [분류 계약](AI_LEARNING_CONTEXT_CONTRACT.md), contracts/learning_link.
UI 담당자: [API 흐름](RECALL_REVIEW_API.md), [OpenAPI](api/LEARNING_LINK_API.openapi.json).
