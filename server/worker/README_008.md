# 008 프로토타입 저장 기반 — 2026-10-26

**0.8.1 접속 설정 추가:** Flutter와 Lightsail 통합 개발 설정은 README_FLUTTER.md를 먼저 확인한다. 아래 로컬 전용 안내는 기본 local 모드에 해당한다. DB 저장 구조는 동일하다.

과목·단원 선택, 타이머, 산출물 제출, **외부에서 받은 평가 결과·피드백의 저장**, 기록·캘린더·통계를 준비했다. AI 평가 실행/점수·등급 도출, EXP 환산·지급, Rating 산출은 구현 범위에서 제외한다.

기준은 10/23 백엔드 ZIP + 10/2 API 통합본 + 이번에 받은 W4 `JSON_Schema`다. 오래된 W3 A1/A2 예시는 참고용으로 별도 보존했다. 최신 W4 스키마와 10/2 문서의 충돌은 아래에 명시한다.

## 1. 적용 순서

1. 기존 프로젝트와 DB를 백업한다. 서버를 종료하고 ZIP의 `study_rpg_backend` 파일을 기존 프로젝트에 반영한다. 기존 `.env`, `.venv`, `storage`는 유지한다. ZIP에는 실제 비밀번호·사용자 업로드 원본이 없다.
2. pgAdmin에서 **postgres 관리자 연결 → study_rpg → Query Tool**을 연다. 앱 계정 `study_rpg_app`으로 마이그레이션을 실행하지 않는다.
3. `processing_jobs`와 `evaluation_results`가 없다면 기존 `sql/007_learning_features.sql`을 최초 1회 실행한다. 007이 이미 적용됐으면 건너뛴다.
4. `sql/008_prototype_storage.sql` 전체를 최초 1회 실행한다. 008이 이미 있거나 같은 이름의 다른 테이블이 있으면 중단한다. 실패 후에는 `ROLLBACK;`을 실행하고 원인을 확인한다. 기존 002~006을 다시 실행하지 않는다.
5. 아래 명령으로 의존성과 적용 상태를 확인한다.

```cmd
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe verify_prototype.py
.venv\Scripts\python.exe verify_local_study.py
.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

`.env`에는 기존 DB 연결값과 `LOCAL_STUDY_ENABLED=true`, `UPLOAD_MAX_PDF_PAGES=20`을 사용한다. PostgreSQL 시간대는 응답의 offset을 유지하고, 사용자 날짜는 users.timezone(개발 사용자 Asia/Seoul)으로 집계한다.

기본 API 주소: `http://127.0.0.1:8000/api/v1`
Swagger: `http://127.0.0.1:8000/docs`
원래 PDF·타이머 테스트 화면: `http://127.0.0.1:8000/dev/study`

**단일 개발 사용자용이다.** 기본 local 모드의 `/api/v1` 호출은 `X-Study-Local: 1`과 loopback 접속이 필요하다. 0.8.1의 integration 모드를 명시적으로 설정하면 허용한 Flutter Web·에뮬레이터·기기 또는 프록시에서 개발 키를 사용해 접속할 수 있다. 정식 로그인/다중 사용자 연결은 후속 단계다. 요청 body에 userId를 보내지 않는다.

## 2. 저장 구조

기본 경로(기반 7개 → 006 → 007 → 008)는 **41개 테이블 + 2개 조회 뷰**다. 005를 적용한 DB에는 과거 노트 3개가 남아 **44개 테이블**일 수 있다. 앱 계정에 과거 노트 조회 권한이 없으면 앱 검사에서는 41개만 보인다.

이번에 새로 추가한 15개 테이블:

| 테이블 | 저장 내용 |
|---|---|
| session_activity_segments | 시작·재개~일시정지·종료 활동 구간 |
| submission_pages | 여러 이미지/PDF의 제출 전체 페이지 순서·원본 쪽 번호·MIME |
| transcription_versions | 안정된 transcriptionId 아래 버전별 전체 JSON·출처·품질 정보 |
| transcription_pages | 전사 버전과 실제 제출 페이지 연결 |
| transcription_blocks | p1-b3 형식의 블록·문항 묶음·인쇄/학생 영역·내용·신뢰도 |
| transcription_confirmations | 특정 전사 버전의 사용자 확인 시각 |
| evaluation_job_outcomes | 완료/거절/실패 응답 원본. 거절을 0점으로 만들지 않음 |
| evaluation_criteria | 항목별 score·level·grade·inOverall·근거 |
| evaluation_errors | 계산/개념/추론 오류·설명·관련 개념·근거 블록 목록 |
| evaluation_result_concepts | 보완 개념·우선순위·masteryScore·당시 개념명 |
| evaluation_evidence | 평가와 정확한 전사 버전의 실제 블록 연결 |
| evaluation_recommendations | 서버가 정한 기존 문제 ID·표시 순서 |
| recall_missing_concepts | 회상에서 빠진 개념 |
| review_task_runs | 복습 일정과 문제 풀이 회차 연결 |
| assessment_answer_batches | 답안 묶음·중복 방지 키·제출 원본 |

기존 테이블도 확장했다.

- `evaluation_results`: W4 계약 구분, 전체 API JSON, 사용한 전사 버전 FK, 1~5점, A/B/C, gradeCapped, normalizedScore, 한 줄 피드백, 4요소 상세 피드백, 다음 학습 방향, 평가자/루브릭 버전, uncertainty, 원본 모델 출력.
- `recall_attempts/recall_answers`: sessionId, setNo, 날짜, 전체 JSON·결과 JSON, 문항별 expectedPoints·답변 시간·판정·coveredPoints·missingPoints.
- `review_tasks`: origin, cycleNo, sourceRecallId, nextDueDate, 전체 복습 JSON.
- `assessment_runs/assessment_answer_revisions`: 수행 목적, 선택 번호, 풀이 시간, 답안 묶음 FK.
- `questions/question_versions`: 시험 출처, 외부 정답률 원자료. 정답률→Rating 계산은 없음.
- `learning_sessions`: title, memo. 이번에 UI 수정 API는 추가하지 않았다.
- `processing_jobs`: stage, error_message. 결과 가져오기와 기존 작업 실행 흐름을 구분한다.

기존 `policy_versions`, `exp_ledger`, `user_growth` 3개는 삭제하지 않았으며 새 정책 seed나 보상을 기록하지 않는다. Rating 테이블은 추가하지 않았다.

## 3. 실제 호출 가능한 핵심 경로

모든 경로 앞에 `/api/v1`을 붙인다. `{...}`에는 응답으로 받은 실제 UUID를 넣는다.

| 기능 | 메서드·경로 | 상태 |
|---|---|---|
| 과목 선택 | GET /subjects | DB 조회 |
| 단원 선택 | GET /subjects/{subject_id}/units | DB 조회 |
| 개념 | GET /units/{unit_id}/concepts | 외부 conceptId는 코드 문자열 |
| 파일 업로드 | POST /files | multipart: file, clientUploadId |
| 파일 목록·상세·내용 | GET /files, /files/{file_id}, /files/{file_id}/content | 기존 저장 기능 재사용 |
| 세션 생성·목록·상세 | POST /sessions, GET /sessions, GET /sessions/{session_id} | DB 저장·조회 |
| 타이머 | POST /sessions/{session_id}/start, /pause, /resume, /finish | 새 활동 구간 자동 기록 |
| 산출물 제출 | POST /submissions | 아래 JSON. 신규 201, 동일 재전송 200 |
| 제출 목록·상세 | GET /submissions, /submissions/{submission_id} | items/total/limit/offset |
| 전사 확인 화면 | GET /submissions/{submission_id}/transcription | 저장된 W4 전사 조회 |
| 평가 결과·피드백 | GET /submissions/{submission_id}/result | 저장된 W4 응답 조회 |
| 평가 결과 별칭 | GET /submissions/{submission_id}/evaluation | 최신 스키마의 경로명 호환; Swagger에서는 숨김 |
| 처리 상태 | GET /submissions/{submission_id}/status | 저장된 작업·결과 상태 조회 |
| 평가 실행 요청 | POST /submissions/{submission_id}/evaluate | **503 AI_NOT_CONFIGURED**, 실행하지 않음 |
| 세션 상세 기록 | GET /sessions/{session_id}/detail | 세션+제출+평가 결과 |
| 활동 기록 | GET /history?startDate=...&endDate=... | items/total/limit/offset |
| 캘린더 | GET /calendar?startDate=...&endDate=... | 빈 날짜도 0, 최대 93일 |
| 통계 | GET /statistics?startDate=...&endDate=... | 누적 시간·횟수·정답률·평가 그룹·보완 개념 |

세션 생성 예:

```json
{"clientRequestId":"새 UUID","subjectId":"과목 UUID","unitId":"단원 UUID","sessionKind":"FILE_STUDY"}
```

`unitId`는 생략 가능. 타이머 `/finish`는 공부 시간 종료이며 평가·회상까지의 전체 workflow 완료를 뜻하지 않는다.

제출 예:

```json
{
  "clientRequestId":"새 UUID",
  "sessionId":"생성한 세션 UUID",
  "type":"PROBLEM_SOLVING",
  "inputMethod":"PDF",
  "fileIds":["업로드 결과의 파일 UUID"]
}
```

`inputMethod=CAMERA/GALLERY`는 이미지 파일만 받는다. PDF가 포함되면 `PDF`를 쓰며 이미지+PDF 혼합도 허용한다. 파일 순서와 각 파일 전체 쪽을 고정하여 총 20쪽까지만 제출한다. TEXT 입력과 PDF의 일부 페이지만 고르는 API는 제공하지 않는다. 부분 제출을 구현할 경우 실제 잘린 파일 또는 명시적 선택 페이지 계약이 추가로 필요하다.

검증 실패는 v1에서 HTTP 400, 오류는 최상위 `{errorCode,message}`. 기존 `/dev`의 기존 응답/오류 계약은 그대로 남아 있으므로 프론트에서는 v1 경로를 사용한다. 목록 중 파일·세션은 기존 `{items,hasMore}` 계약을 재사용하고, 제출·history만 통합본의 total 방식으로 제공한다.

## 4. 결과 저장과 조회는 평가 도출과 별개

`prototype_storage.py`의 함수는 서버 내부에서 호출한다. HTTP 요청으로 사용자가 점수·등급을 직접 확정하는 경로는 없다.

```python
from database import connect_db
from prototype_storage import save_transcription, save_evaluation

with connect_db() as connection:
    version_id = save_transcription(connection, owner_id, transcription_json)
    evaluation_id = save_evaluation(connection, owner_id, evaluation_json)
```

- 제출/파일/소유자·페이지·전사 버전·근거 블록·개념 코드를 검사하고 전체를 한 트랜잭션으로 저장한다.
- 같은 ID/버전의 동일 JSON은 기존 결과를 반환한다. 내용이 달라지면 충돌로 거부하며 이전 결과를 덮어쓰지 않는다.
- 제공된 score/grade/normalizedScore 등을 보존한다. 평균·등급·상한을 재계산하지 않는다.
- `COMPLETED` 결과만 점수 테이블에 저장한다. `REJECTED/FAILED`는 outcome에 별도 저장하며 점수는 만들지 않는다.
- 평가의 modelIdentifier는 DB 원본에는 보존하되 학습자 응답에서는 제외한다.
- 전사 원본의 imageUrl은 보존하나, 응답에서는 만료 URL을 재사용하지 않는다. 이미지에는 소유권 검사 콘텐츠 경로를 제공한다. PDF 각 쪽을 이미지로 렌더링하는 기능은 별도이며 PDF imageUrl은 생략한다.
- 가져오기 함수는 이미 외부에서 완성된 결과를 받은 상황을 기록한다. 기존 대기/실행 작업이 있으면 덮어쓰지 않고 거부한다. 실제 워커에는 기존 작업의 lease/취소 규칙과 W4 저장 함수를 연결하는 어댑터가 필요하다.
- `contracts/w4/llm_to_api.py`는 팀원이 제공한 참고 원본으로 보관했으며 앱에서 호출하지 않는다. 계산 기능이 활성화된 것으로 해석하지 않는다.

파일 검증만 하기:

```cmd
.venv\Scripts\python.exe import_prototype_json.py evaluation contracts\w4\examples\02_evaluation_result.example.json --validate-only
```

실제 결과 저장:

```cmd
.venv\Scripts\python.exe import_prototype_json.py transcription 실제_전사.json
.venv\Scripts\python.exe import_prototype_json.py evaluation 실제_평가.json
```

예시 JSON의 고정 UUID를 그대로 가져오면 실제 제출·파일이 없어 거부된다. 원본을 실제 API에서 업로드/제출한 뒤, 그 식별자를 사용하는 담당 모듈의 결과를 가져와야 한다. 예시 점수·피드백을 운영 값으로 자동 생성하지 않는다.

회상·복습은 `save_recall(..., activity_date)` / `save_review(...)`로 문항·답안·외부 결과를 저장할 기반을 포함한다. 복습 문항은 먼저 관리자 도구로 등록되어 있어야 하며 버전·본문·보기·개념·출처를 대조한다. 새 W4 회상/복습 UI용 생성·채점 HTTP API는 이번 필수 프로토타입 화면 범위에 포함하지 않았다.

## 5. 캘린더·통계 기준

- 새 타이머 구간은 시작/끝을 저장하며 사용자 현지 날짜 경계에서 시간을 분리한다. 자정 전후 1분씩 공부하면 각 날짜에 60초씩 기록한다.
- 008 이전 누적 시간은 구간을 복원할 수 없어 세션 시작일에 귀속한다. 응답 `legacyFallbackSeconds`로 구분한다.
- 제출 건수와 시간은 각각 원본에서 집계하여 여러 제출 때문에 시간이 중복되지 않는다.
- 정답률은 판정이 있는 문항만 분모에 넣으며 0문항이면 null이다.
- 재평가가 있으면 제출별 최신 결과만 평가 통계에 사용한다. 서로 다른 scoreScale/rubricVersion/resultStatus/isProvisional을 별도 그룹으로 반환한다. INVALID는 점수 평균에서 제외한다.
- `NEEDS_REVIEW` 결과는 별도 그룹이며 자동으로 VALID와 평균내지 않는다. 기존 LEGACY_007 결과는 W4 평균에 섞지 않는다.
- 기록은 사건 이력, 캘린더와 통계는 조회 시점 집계다. 날짜별 집계 테이블에 같은 사실을 중복 쓰지 않는다.
- 통계의 평균은 이미 저장된 점수를 요약하는 조회 연산이다. 산출물 채점/점수 생성과는 별개다.

## 6. 계약 차이와 남은 연결

| 항목 | 이번 처리 |
|---|---|
| 평가 점수·등급 | 최신 W4의 SCORE_1_5·A/B/C·충족 수준을 함께 저장; 007 결과 보존 |
| 평가 진행 상태 | 10/2 /status는 PROCESSING; W4 결과 원본의 RUNNING은 스키마에 보존. 이번 importer는 완료/거절/실패만 수신 |
| 평가 결과 경로 | /result 기본, /evaluation 별칭 |
| 회상 방식 | 최신 W4 문항형 최대 3문항 저장 구조 적용 |
| 모델 이름 노출 | 최신 JSON의 선택 필드를 DB에만 보존; 앱 응답에서 제외 |
| sourceKind·confirmed | 버전과 별도 확인 이력 저장. 확인 HTTP 버튼은 추후 연결 |
| EXP·Rating | 계산/지급/랭킹 없음. EXP=0으로 성공한 것처럼 만들지 않음 |
| AI 자동 실행 | 없음. POST /evaluate는 503, 제출만으로 작업·평가 완료를 생성하지 않음 |
| 배포/Flutter 실기기 | 실제 환경 미검증. 0.8.1 접속 설정은 README_FLUTTER.md 참조 |

## 7. 검증 자료

- `VALIDATION_008.md`: 이번 검증과 한계.
- `PROTOTYPE_DB_API_008.md`: 전체 테이블/Attribute·제약·API 목록.
- `API_008_openapi.json`: 현재 소스에서 생성한 OpenAPI.
- `SCHEMA_008_verified.json`, `CONSTRAINTS_008_verified.json`: 격리 SQL 테스트 DB 구조의 기계 판독 자료. 사용자 DB 덤프가 아니다.
- `tests/test_prototype_storage.py`: 계약 및 저장 통합 테스트. 실제 사용자 DB 대신 별도 테스트 DB에서 실행한다.
