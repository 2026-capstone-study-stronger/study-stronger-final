# AI 전사·확인·문항별 평가 · 서버 0.9.0

서버 008 위에 009·010과 기존 011·012·013 이후 015를 적용하고 `worker.py`를 별도로 실행하면 Flutter가 요청한 제출을 AI 어댑터로 전사·평가한다. AI 기준은 `study-stronger-ai@69d8cc693aad77c92d0cf94d7d62a4e741c5fbb2`이다. [015 상세 첨삭 연결·설정·조회 계약](README_DETAILED_FEEDBACK.md)을 함께 확인한다. 실제 Anthropic 호출에는 AWS 크레딧과 별도의 AI 제공자 인증·과금 설정이 필요하다.

이 AI 버전에는 7과목 120개 개념의 평가 요소표·참고자료·연결 그래프와 오개념 195개가 포함된다. 전사 01의 제외 문항, 평가 02의 표현상 생략 안내, 첨삭 07의 검산된 다른 풀이를 선택 필드로 전달한다.

공식 출처는 교육부 고시 제2022-33호의 성취기준 코드·문구·PDF 쪽이다. 평가 요소·오개념·개념 연결 문장과 패키지의 대표오류·풀이확인과정·선수학습은 교사 검토 전 자체 작성 초안이며, `SERVICE_AUTHORED`·`packageDraftCommonError` 구분을 유지한다.

현재 프로토타입 범위와 키·이미지·EXP 상태는 [승준 담당 현황](README_SERVER_STATUS.md)을 우선한다. 실제 Flutter API 연결과 AWS 의존성 설치·배포는 앱·서버 수정 완료 후 진행한다.

## 구현 범위

| 항목 | 동작 |
|---|---|
| 접수 | `POST /api/v1/submissions/{id}/evaluate` → 202, DB에 전사 작업 접수 |
| 중복 요청 | 같은 `clientRequestId`는 중복 작업을 만들지 않음. body 생략 시 제출별 고정 ID 사용 |
| 전사 | PDF·이미지 파일을 읽고 AI 01 계약, role·roleEvidence·bbox·checkItems·finalSelection 저장 |
| 학생 확인 | 확인 필요 시 `WAITING_CONFIRM`; 실행 중인 lease를 유지하지 않음 |
| 확인 후 평가 | 학생 수정 버전 저장과 확정 버전을 고정한 EVALUATION 작업 생성을 한 트랜잭션에서 처리 |
| 문항별 결과 | 한 작업에 N개 문항, `(jobId,itemIndex,attemptNo)`로 저장. LEVEL_3 0~4점 |
| 문항별 병렬 처리 | 한 제출에서 최대 4문항, 같은 DB에서 최대 2개의 평가 작업을 동시에 처리. 평가가 끝난 문항부터 저장하고 첨삭을 시작 |
| 실패·재시도 | 실패·거부는 해당 문항의 결과로 보존. 일부 문항만 성공하면 NEEDS_REVIEW로 조회 |
| 워커 복구 | SKIP LOCKED로 claim, heartbeat로 lease 연장, 만료된 작업 회수, 이전 워커의 저장 거부 |
| 전체 전사 실패 | 문항 없는 실패/거부도 작업의 오류 코드로 저장하고 종료 |
| 조회 | `/status`, `/result`에서 최신 작업과 문항별 마지막 시도를 조회. 부분 결과도 보존 |
| 페이지 이미지 | 확인용 이미지 저장, 소유권을 검사하는 `/pages/{page}/image`, 비공개·캐시 금지 |
| 통계 | 최신 평가 작업의 문항별 마지막 시도만 집계. W4/LEVEL_3·루브릭·판정 상태별 그룹 유지 |
| 정답 입력 | 팀 결정에 따라 입력 모델·DB 테이블 제외. 운영 호출은 항상 `answer_keys=None` |

현재 학습 API는 기존 local/integration **공통 개발 사용자** 방식을 유지한다. DB 접근은 전달된 사용자 ID로 소유권을 검사하지만, Google/Kakao 로그인 세션을 학습 API에 연결하는 작업은 별도다. EXP 지급 공식도 미확정이어서 `reward.status=NOT_APPLIED`, `totalExp=null`을 반환한다. 실제 AWS DB 이관·배포·실제 AI 인증 성공은 이 코드 커밋만으로 완료되지 않는다.

## 준비와 실행

현재 학습 조회·통계·상세 첨삭 조회는 새 스키마를 사용하므로 AI 실행 여부와 관계없이 009·010·011 이관을 먼저 적용해야 한다.

1. 기존 DB의 008 적용 상태와 역할 권한을 확인한다. 운영과 같은 PostgreSQL 버전의 별도 테스트 DB에서 먼저 검증한다. 009·010은 적용한 뒤 반복 실행하지 않는다.
2. 변경 대상 DB와 원본 저장소를 백업한 뒤 미적용된 `sql/009_ai_level3_contract.sql`, `sql/010_ai_pipeline.sql`, `sql/015_detailed_feedback.sql`을 순서대로 관리자/소유자 역할로 적용한다. 앱 계정으로 DDL을 실행하지 않는다. 009는 아직 미적용을 전제로 정답 테이블을 제거한 버전이므로 과거 초안 009를 이미 수동 적용한 DB에는 그대로 실행하지 말고 스키마 차이를 먼저 확인한다.
3. 서버의 `ai_model/` Git submodule이 AI 저장소의 기준 커밋을 고정한다. 아래 명령으로 초기화하면 코드·프롬프트·개념사전·mock·스키마를 함께 받는다. 이미 별도로 checkout한 AI 저장소를 쓰려면 `AI_REPO_PATH`를 그 경로로 지정할 수 있다.
4. 서버 환경에 `python -m pip install -r requirements-worker.txt`로 설치한다.
5. `.env` 또는 프로세스 환경에 아래 설정을 추가한다. 환경변수가 `.env`보다 우선한다. API와 워커가 동일한 DB 및 절대 `UPLOAD_STORAGE_DIR`을 사용해야 한다.

```dotenv
AI_WORKER_ENABLED=true
AI_REPO_PATH=ai_model
AI_MOCK=1
ANTHROPIC_API_KEY=
ANTHROPIC_WORKSPACE_ID=
AI_LEASE_SECONDS=300
AI_MAX_JOB_CLAIMS=3
```

처음에는 `AI_MOCK=1`로 연결을 확인한다. 실제 AI를 쓸 때는 `AI_MOCK=0`과 발급한 `ANTHROPIC_API_KEY`를 설정한다. 서버 설정 로더는 키를 클라이언트에 명시적으로 전달하므로 `.env` 값이 자동으로 `os.environ`에 들어간다고 가정하지 않는다. 키를 Git에 저장하지 않는다.

처음 받는 환경에서는 `git clone --recurse-submodules https://github.com/2026-capstone-study-stronger/study-stronger-server.git`을 사용한다. 이미 서버를 받은 환경에서는 서버 디렉터리에서 다음 명령을 실행한다. 조직의 비공개 저장소인 경우 AI 저장소를 읽을 GitHub 권한도 필요하다.

```bash
git pull --ff-only
git submodule update --init --recursive
```

모델은 AI main을 자동 추적하지 않고 서버가 검증한 커밋에 고정된다. AI 담당자의 후속 변경은 별도 검증 후 submodule 커밋을 올린다. 상대 `AI_REPO_PATH`는 실행 터미널 위치가 아니라 서버 설정 파일 디렉터리를 기준으로 해석한다.

```bash
python run_server.py
# 별도 터미널, 같은 가상환경과 설정
python worker.py
# 대기 작업 1개만 처리할 때
python worker.py --once
```

`AI_WORKER_ENABLED=false` 또는 live 키 미설정이면 요청 API는 `503 AI_NOT_CONFIGURED`로 거부한다. enabled는 워커 프로세스의 실시간 건강 확인이 아니다. 워커를 실행하지 않으면 접수된 작업은 QUEUED에 머문다. 기존 개발 작업(`pipeline_version=NULL`)은 새 워커가 가져가지 않는다.

Linux 서비스 예시는 `deploy/lightsail/study-stronger-worker.service.example`다. 기존 API 서비스 예시와 같은 ubuntu 사용자·프로젝트 경로를 사용한다. 실제 서비스 사용자·가상환경·ReadWritePaths를 서버 환경과 맞추고 저장 디렉터리를 미리 만든다. API와 워커는 같은 `.env` 및 저장 디렉터리를 사용한다.

서비스 예시는 실제 호출용 설정(`AI_WORKER_ENABLED=true`, `AI_MOCK=0`, 비어 있지 않은 `ANTHROPIC_API_KEY`)일 때만 시작한다. 키가 없으면 실패 반복 없이 시작을 건너뛴다. `study-stronger-worker.path.example`을 함께 설치하면 비공개 `.env` 저장 시 워커 시작을 다시 시도한다. 두 예시를 `/etc/systemd/system/`에 `.example` 확장자를 빼고 설치한 뒤 `sudo systemctl daemon-reload`, `sudo systemctl enable --now study-stronger-worker.path study-stronger-worker.service`로 적용한다. 파일 감시는 중지된 워커를 시작하며, 이미 실행 중인 워커의 키를 교체할 때는 `sudo systemctl restart study-stronger-worker.service`가 필요하다. 모의 응답은 별도 테스트 DB에서 검증한다.

## Flutter 요청과 응답

개인 API는 `Authorization: Bearer <서비스 accessToken>`을 사용한다. 공유 개발 헤더로 인증하지 않는다. 계정별 가입·로그인은 `docs/AUTH_ACCOUNT_ISOLATION_HANDOFF.md`를 따른다.

```http
POST /api/v1/submissions/{submissionId}/evaluate
Content-Type: application/json

{"clientRequestId":"클라이언트에서 생성한 UUID"}
```

`GET .../status`의 stage는 `TRANSCRIBING`, `WAITING_CONFIRM`, `EVALUATING`, 종료 후 null이다. 작업 상태와 문항 판정은 구분한다. 처리 중에도 `completedItemCount`와 `/result`에서 저장된 문항을 읽을 수 있다. 일부 성공·일부 실패이거나 확인이 필요한 판정이 있으면 최종 status는 NEEDS_REVIEW다. 응답의 문항은 `itemIndex` 순서다.

WAITING_CONFIRM이면 `GET .../transcription`으로 표시한 뒤 다음처럼 보낸다. `answers`는 학생이 의도한 최종 답을 확인하는 용도이며 **채점 정답 입력이 아니다**.

```json
{
  "version": 1,
  "edits": [{"blockId":"p1-b4","lineIndex":0,"content":"$7+k=10$"}],
  "answers": [{"itemIndex":0,"finalAnswer":"3"}]
}
```

`POST .../transcription/confirm`은 202를 반환한다. 확인 질문이 없는 문항은 answers를 생략할 수 있다. 블록 전체를 고칠 때 lineIndex는 null이다. 같은 확인 body 재전송은 이미 만든 버전·작업을 재사용하며, 다른 내용으로 이전 버전을 덮어쓰려 하면 409다. ASK가 해결되지 않은 채로는 평가를 시작하지 않는다.

새 AI 작업의 `GET .../result` 응답은 다음 묶음 구조다. 이전 W4 수동 저장 결과는 기존 단일 결과 구조를 유지하므로 `contractVersion`을 보고 구분한다.

```json
{
  "submissionId":"...",
  "jobId":"...",
  "contractVersion":"AI_20261027",
  "status":"COMPLETED",
  "stage":null,
  "items":[{"itemIndex":0,"attemptNo":1,"status":"COMPLETED","result":{"evaluationId":"...","evaluation":{"scoreScale":"LEVEL_3","score":3,"grade":"B"}}}],
  "reward":{"status":"NOT_APPLIED","totalExp":null}
}
```

위 응답은 필드 설명을 위한 축약 예시다. 실제 result는 02 계약 전체를 포함하며 modelIdentifier는 공개하지 않는다. 실패 문항 JSON 저장은 후속 설계이며 현재 프로토타입의 items에는 저장된 정상 완료 문항만 들어간다. 미완료 작업은 FAILED와 작업 error로 닫는다. 전체 전사 실패도 items가 빈 배열이고 작업 error만 있다. 재평가는 새로운 clientRequestId로 요청한다. 완료된 전사는 재사용하고 새 평가 작업을 만든다. 전사 내용 자체를 바꾸려면 새 제출을 만든다.

쪽 이미지 URL은 인증이 필요한 GET 경로다. Flutter Web 이미지 로더가 Bearer 인증 헤더를 보낼 수 없다면 HTTP 클라이언트로 바이트를 받아 표시한다. 공개 URL로 바꾸지 않는다. DB에 참조되기 전 파일 쓰기가 끝나므로 중단된 전사 시 참조 없는 이미지가 남을 수 있다. 이 파일들은 자동 삭제하지 않으며 보관 정책 적용 시 DB 참조와 함께 정리해야 한다.

## 검증

일반 검사: `python -m unittest discover -s tests -v`.

문항 저장 DB 검사와 전체 파이프라인 검사는 **각각 새 빈 테스트 DB**에서 실행한다. `test_*`/`*_test` 이름만 허용하며, 테스트 계정은 역할·객체를 만들 수 있어야 한다. 최소 001~006 부모 스텁 위에 저장소의 실제 007·008 관련 DDL과 009·010을 적용한다. 운영 DB에 실행하지 않는다.

```bash
RUN_AI_PIPELINE_DB_TESTS=1 \
TEST_EVAL_ATTEMPTS_DSN='host=127.0.0.1 dbname=test_ai_pipeline user=postgres' \
TEST_AI_REPO=/absolute/path/to/study-stronger-ai \
python -m unittest discover -s tests -p test_ai_pipeline.py -v
```

HTTP 접수·재전송·확인·결과·비공개 이미지, 실제 AI mock 출력, 한 작업의 두 문항 성공, 실패 문항 저장·자동 재시도 제외, lease 회수와 성공 문항 건너뛰기, 전체 전사 거부와 오류 메시지 비공개를 확인한다.

2쪽 PDF를 실제 HTTP 파일 업로드와 산출물 제출 API로 접수한 뒤 PDF 렌더링 → 전사 v1 → 학생 확인 v2 → 문항별 평가 → DB 저장·조회까지 검사한다. 단원 조회에는 실제 스키마의 `learning_units`를 사용하며, 확인한 전사 버전·점수·등급·피드백·항목별 점수·오류·개념·근거 블록·outcome의 연결을 대조한다. PDF 바이트와 DB 처리는 실제 구현을 사용하고 AI 응답만 mock이다.

PDF 원본 바이트는 PostgreSQL BLOB가 아니라 비공개 파일 저장소에 보관한다. DB의 `file_assets`는 저장 키·SHA-256·크기·MIME·쪽 수·소유자를, `submission_files`와 `submission_pages`는 제출과 원본 파일·쪽 번호의 연결을 기록한다. 검사는 원본 다운로드 바이트 및 해시 일치, 다른 사용자의 접근 거부, AI 01·02 JSON과 03 원본의 DB 보존, 공개 조회 응답과의 일치도 확인한다.

개발 환경에서는 PGlite PostgreSQL 18.6 엔진으로 검증했다. 최소 부모 스텁이 포함된 이 검사는 운영 PostgreSQL 주요 버전의 동시성·장애 복구 및 실서비스 AI 호출 시험을 대체하지 않는다.
