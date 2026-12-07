# 10/23 백엔드 추가 구현 · 007 적용 안내

기준은 첨부한 실제 백엔드 소스와 006까지의 DB 구조다. 10/16 교수 검토용 43개 테이블로 기존 DB를 교체하지 않는다.
평가 로직·Rating 계산을 제외하고 처리 상태, 사전 등록 문제은행, 학습 기록·캘린더와 AI 결과 연결용 저장 구조를 추가했다.

## 1. 기존 구현에서 확인한 내용

| 영역 | 실제 코드 상태 |
| --- | --- |
| Google/Kakao | ID 토큰 서명·클레임 검증 및 개발용 검증 API. 서비스 로그인/사용자 생성 API는 아직 없음 |
| 교육과정 | 2022 고등 수학 단원·개념 seed와 개발용 조회 API |
| 학습 | 단일 개발 사용자, 파일 세션 타이머 시작·일시정지·재개·종료 |
| 파일·제출 | PDF·이미지 저장과 PDF 전체 제출. 원본 재사용 및 제출 사본 불변 |
| AI | PDF 접수까지. 실제 전사·평가 어댑터는 미연결 |

## 2. 적용 순서

1. 서버를 종료하고, 기존 프로젝트에 이 ZIP의 소스 파일을 복사한다. 기존 `.env`, `.venv`, `storage`는 유지한다.
2. pgAdmin의 **postgres 관리자 연결 → study_rpg → Query Tool**에서 `sql/007_learning_features.sql` 전체를 최초 1회 실행한다.
   기존 002~006은 다시 실행하지 않는다. 007이 이미 있거나 다른 구현의 기능 테이블이 있으면 중단하며 기존 데이터는 변경하지 않는다.
   실행 오류 후에는 별도로 `ROLLBACK;`을 실행하고 원인을 확인한다.
3. 기존 `.env`의 `UPLOAD_MAX_PDF_PAGES`를 `20`으로 맞춘다. 새 제출은 환경 설정과 무관하게 최대 20쪽으로 제한한다.
4. 아래 명령으로 이관과 기존 저장 상태를 확인한다.

```cmd
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe verify_features.py
.venv\Scripts\python.exe verify_local_study.py
.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

`verify_features.py`는 조회만 하며 새 테이블 16개의 존재 여부와 건수를 확인한다. 새 AI/평가/EXP/Rating 결과를 생성하지 않는다.
기존 로컬 설정과 `X-Study-Local: 1` 헤더가 필요하다. 새 API는 `http://127.0.0.1:8000/docs`에서 실행할 수 있다.

## 3. 이번에 추가한 API

모든 경로는 기존 프로젝트와 동일한 로컬 개발용 `/dev` 경로다. 에러 상세는 기존 형식인 `detail: {errorCode, message}`를 유지한다.

| 메서드·경로 | 기능 |
| --- | --- |
| POST `/dev/submissions/{submissionId}/jobs` | 처리 요청 저장. AI 미연결 상태이므로 최초 상태는 WAITING_INTEGRATION |
| GET `/dev/jobs/{jobId}` | 처리 상태·시도 수·시각·오류 코드 조회 |
| POST `/dev/jobs/{jobId}/cancel` | 대기·진행 작업 취소. 늦은 결과 저장 차단 |
| GET `/dev/submissions/{submissionId}/status` | 실제 작업 상태와 최근 확정 평가 결과 조회 |
| GET `/dev/submissions/{submissionId}/result` | 실제 저장된 평가 결과 조회. 요청만 있으면 409, 요청도 없으면 기존 503 |
| GET `/dev/submissions/{submissionId}/transcription` | 최근 저장된 전사 버전/원본 응답 조회. 전사 없으면 409 |
| GET `/dev/questions?subjectId=&unitId=` | 사전 등록된 활성 문항 목록. 정답·해설은 미포함 |
| GET `/dev/questions/{questionId}` | 활성 문항의 최신 버전 조회 |
| POST `/dev/question-runs` | 지정한 문제로 풀이 회차 생성, 출제 버전 고정 |
| GET `/dev/question-runs` | 본인 풀이 기록 목록 |
| GET `/dev/question-runs/{runId}` | 실제 제시 문항·답안·결과 조회 |
| POST `/dev/question-runs/{runId}/answers` | 모든 답안을 한 번에 최종 제출하고 정답 비교 |
| GET `/dev/calendar?startDate=2026-10-01&endDate=2026-10-31` | 날짜별 시간·제출·정오답·평가·회상·복습 예정 건수 |
| GET `/dev/history?startDate=2026-10-01&endDate=2026-10-31` | 날짜 범위의 활동 사건 목록 |
| GET `/dev/recalls` 및 GET `/dev/recalls/{recallId}` | 서버에 등록된 회상 질문/답변 조회 |
| POST `/dev/recalls/{recallId}/answers` | 회상 답변 확정. 채점 전 정확도/정오답은 NULL |
| GET `/dev/reviews` | 등록된 복습 예정 목록 조회 |

목록은 `limit`, `offset`, `hasMore`를 제공한다. 캘린더는 시작·종료일을 포함해 최대 93일이다.
`/dev/study`는 기존 PDF·타이머 테스트 화면이며 새 기능 화면은 프론트에서 연결해야 한다.

### 처리 요청 예시

```json
{"clientRequestId":"새 UUID","jobKind":"TRANSCRIPTION"}
```

EVALUATION 요청은 `rubricVersionId`, `transcriptionId`를 선택적으로 고정할 수 있다.
루브릭 미정인 요청은 연동 대기로 보관하며 실제 실행은 활성 루브릭이 정해진 새 요청으로 진행한다.
작업은 `WAITING_INTEGRATION → QUEUED → RUNNING → SUCCEEDED / FAILED` 순서다. 대기·진행 중 취소하면 CANCELLED다.
클라이언트가 작업을 RUNNING/SUCCEEDED로 바꾸거나 평가 결과를 직접 등록하는 HTTP API는 없다.
제출 목록/상세/상태의 `processingStatus`는 최근 처리 작업 상태이고 `gradingStatus`는 평가 작업의 상태다.
전사만 완료된 경우 processingStatus는 SUCCEEDED일 수 있지만 gradingStatus는 NOT_CONFIGURED이며 평가 결과는 없다.

### 문제은행 연동 예시

```json
{"clientRequestId":"새 UUID","questionIds":["문제 UUID"]}
```

반환된 `runId`와 `items[].itemId`를 사용해 답안을 최종 제출한다.

```json
{"answers":[{"itemId":"출제 문항 UUID","answer":"5"}]}
```

지원 형식은 INTEGER와 CHOICE다. INTEGER는 부호·선행 0을 정규화하여 `+005`와 `5`를 같게 본다.
분수·소수·수식의 수학적 동치 판정은 아직 구현하지 않는다. CHOICE는 등록된 보기 ID를 비교한다.
완료 전 정오답은 NULL이고 정답/해설은 최종 제출 후 공개한다. 제출 후 답안 변경은 409다.
같은 생성 요청의 재전송은 기존 회차를 반환하고, 같은 확정 답안 재전송도 중복 기록하지 않는다.
문항이 수정되어도 진행 중 회차는 처음 제시한 문제 버전의 정답으로 판정한다. Rating·풀이 과정 점수는 계산하지 않는다.

### 문항 등록

문항은 관리자 도구 `import_questions.py`로 JSON 배열을 등록한다. 앱 계정에는 문항/정답 수정 권한이 없다.
별도 관리자용 터미널의 `DB_USER`/`DB_PASSWORD` 환경변수를 PostgreSQL 관리자 연결로 지정한 후 실행한다.
기존 서버용 `.env`의 앱 계정 설정을 바꾸지 않는다.

```cmd
.venv\Scripts\python.exe import_questions.py data/questions_sample.json
```

예시는 **직접 만든 연동 테스트용 문항 2개**이며 기출 데이터가 아니다. 자동 seed하지 않는다.
실제 문항은 출처와 과목·단원·개념, 본문, 보기, 정답, 해설을 검수한 JSON으로 등록한다.
동일 `sourceKey/version`의 다른 내용은 거부하므로 수정 시 version을 올린다.

## 4. 3단계 평가 저장 계약

DB `evaluation_results.score_breakdown`은 아래 배열을 저장한다. 새 DB에는 기존 1~5점 결과 데이터가 없으므로 새 저장 구조를 생성한다.
API는 `scoreBreakdown`으로 반환한다. 항목별 단계와 EXP 환산값을 분리하며 과거 `(score-1)/4` 계산은 사용하지 않는다.

```json
[
  {"criterionCode":"CONCEPT","level":"MET","rationale":"판정 근거","evidenceBlockIds":[]},
  {"criterionCode":"REASONING","level":"PARTIALLY_MET","rationale":"일부 근거 누락","evidenceBlockIds":[]}
]
```

| 저장 코드 | 표시 |
| --- | --- |
| MET | 충족 |
| PARTIALLY_MET | 부분충족 |
| NOT_MET | 미충족 |

평가 상태는 ASSESSED / NEEDS_REVIEW / UNASSESSABLE이다. 평가 불가는 빈 항목 배열이며 미충족·0점으로 바꾸지 않는다.
`normalizedScore`는 NULL, `expStatus`는 NOT_CONFIGURED다. 확정한 환산표/가중치/집계 규칙은 추후 버전으로 추가한다.
종합 A/B/C 변환 규칙은 이번에 새로 확정하지 않았다.

`rubric_versions`에는 실제 합의한 항목 목록을 등록한다. 검증용 루브릭을 운영 값으로 자동 등록하지 않는다.
실제 AI 모듈은 `processing_storage.py`의 서버 내부 함수로 연결할 수 있다.

1. 요청에 고정된 입력·루브릭·전사 버전을 확인하고 `activate_job`으로 실제 실행을 허용한다.
2. `claim_job`으로 실행 권한을 확보하고 **트랜잭션을 종료한 뒤** 외부 AI를 호출한다.
3. 응답을 검증하고 `store_transcription` 또는 `store_evaluation`을 호출한다. 결과 저장과 작업 완료는 한 트랜잭션이다.
4. 실패는 `fail_job`에 정해진 오류 코드로 기록한다. 토큰·네트워크 오류 전문을 저장하지 않는다.

실행 토큰과 만료 시각이 맞는 결과만 저장한다. 만료된 작업은 새 토큰으로 점유하며 이전 토큰의 응답은 거부한다.
동일 결과 재전송은 저장된 결과를 반환한다. 다른 결과로 덮어쓰기는 거부한다.
전사 응답은 아직 세부 계약이 미정이므로 schemaVersion·원본 JSON·버전만 보존한다. 블록 ID의 실제 유효성 검증과 화면 변환은 팀원 계약 확정 후 붙여야 한다.

## 5. 회상·복습·EXP 저장 범위

회상에는 원본 제출/전사, 질문 원문, 사용자 답변과 수행 상태를 저장한다. 답변 제출만으로 정오답/정착률을 생성하지 않는다.
복습은 개념·근거 평가 결과·정책 버전 문자열·회차·예정일·완료 상태를 저장한다.
질문 생성, 자동 일정 생성(1·3·7일 등), 자동 채점, 복습 완료 후 다음 회차 생성은 담당 모듈/정책 확정 후 연결한다.
현재는 서버 내부 저장/조회 기반이며 학습 흐름 전체가 자동으로 실행되는 상태는 아니다.

EXP는 `policy_versions`, `exp_ledger`, `user_growth`의 저장 구조만 추가했다.
미확정 환산표·레벨 곡선·일일 상한은 seed하지 않으며, 앱 계정의 EXP 지급/성장 갱신 권한도 아직 열지 않았다.
Rating 관련 테이블/산식/랭킹은 이번 구현에 포함하지 않았다.

## 6. 캘린더 집계 기준

사용자 timezone(기존 개발 사용자는 Asia/Seoul)의 날짜를 기준으로 한다. 빈 날짜도 0으로 반환한다.
학습 시간은 기존 타이머가 저장한 활동 시간과 진행 중 구간을 합산하여 **세션 시작일**에 귀속한다.
응답의 `timeAttribution=SESSION_START_DATE`가 이 기준을 표시한다. 자정 양쪽으로 시간을 정확히 나누는 기능은 활동 구간 이력이 추가로 필요하다.
제출은 제출일, 문제 수행은 최종 제출일, 평가는 완료일, 회상은 답변 제출일에 집계한다.
복습 예정 건수는 현재 SCHEDULED인 일정이다. 각 원본을 따로 집계하므로 여러 제출 때문에 학습 시간/문항 수가 중복 증가하지 않는다.

## 7. 11/5 연동 마감까지 남은 작업

1. 프론트와 위 요청·응답 및 문제 답안 형식 합의 후 화면 연결.
2. AI 담당자의 실제 전사·평가 계약을 어댑터로 연결하고 실제 작업자를 실행.
3. Google/Kakao 검증 결과를 내부 사용자와 연결하는 정식 로그인·인증 API 및 서비스 경로 구현.
4. 배포 환경·파일 전달 방식·접속 주소를 정하고 실제 기기에서 테스트.
5. 확정한 EXP 정책·회상/복습 생성·평가 흐름을 연결.

현재 `/dev`의 localhost 제한을 제거하는 것만으로 다중 사용자/외부 연동을 완료했다고 볼 수 없다.
이번 산출물은 **로컬에서 실행·검증할 수 있는 백엔드 추가 구현**이며 사용자 테스트용 서버 배포 완료를 의미하지 않는다.

검증 결과와 남은 검사는 [VALIDATION_007.md](VALIDATION_007.md)에 기록한다.
