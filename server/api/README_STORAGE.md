# PDF 저장·재사용·제출과 학습 세션

2026-10-09 변경: 태블릿 전용 앱 및 앱 안의 필기 도구를 만들지 않는다.
외부에서 작성한 PDF를 보관하고 학습 세션에 제출해 AI 채점을 받는 흐름으로 진행한다.
이번 백엔드 구현 범위는 **원본 저장·재사용, 세션 타이머, 불변 PDF 제출 기록**이다.
**실제 AI 채점 서버는 아직 연결되지 않았다. 점수·피드백은 나오지 않는다.**

기존 FastAPI/DB 연결, v5.1 기반 7개 테이블, 2022 고등학교 수학 등록이 완료된 프로젝트에 적용한다.
회원가입을 미뤘으므로 명시적으로 켜는 단일 사용자 로컬 개발 모드로 제공한다.
프런트가 완성되기 전에 `http://127.0.0.1:8000/dev/study`에서 확인할 수 있다.

## 1. 코드 복사와 패키지 설치

서버가 실행 중이면 CMD에서 `Ctrl+C`로 종료한다.
ZIP을 별도 폴더에 풀고 `study_rpg_backend` 안의 **내용**을 다음 기존 프로젝트 폴더에 복사한다.

```text
C:\Users\dltmd\source\repos\study_rpg_backend
```

코드 파일을 덮어쓴다. 기존 `.env`, `.venv`, `storage`의 실제 원본은 유지한다.
ZIP에는 실제 비밀번호·토큰·`.env`·`.venv`·사용자 파일이 없다.
프로젝트 폴더가 두 겹이 되지 않도록 한다.
기존 프로젝트의 CMD에서 다음을 실행한다.

```cmd
.venv\Scripts\python.exe -m pip install -r requirements-storage.txt
```

Python 3.10 이상. 기존 DB·Google/Kakao 설정은 그대로 사용한다.

## 2. 006 SQL 한 번 실행

pgAdmin의 **postgres 관리자 연결**에서 기존 `study_rpg` DB의 Query Tool을 연다.
먼저 아래 쿼리만 실행해서 DB가 `study_rpg`, 사용자가 `postgres`인지 확인한다.

```sql
SELECT current_database(), current_user;
```

VS Code에서 `sql/006_pdf_submissions.sql`을 열고 내용을 전부 복사한다.
Query Tool의 편집창을 교체해서 **006 전체를 한 번 실행**한다.
성공하면 `status: ok`, `scope: PDF_SUBMISSIONS_LOCAL`, `grading: AI_NOT_CONNECTED`가 나온다.

| 현재 DB 상태 | 실행할 파일 | 실행 후 테이블 수 |
| --- | --- | --- |
| 기존 7개 기반 테이블, 004 미적용 | 006만 실행 | 10개 |
| 기존 7개 기반 테이블, 004 적용 완료 | 006만 실행 | 10개 |
| 앞서 005까지 적용한 11개 테이블 | 006만 실행 | 13개 |

005를 아직 적용하지 않았다면 거치지 않는다. 005를 이미 적용했다면 기존 노트·페이지·세션·원본 데이터는 보존한다.
이번 API는 해당 노트 테이블에 접근하지 않으며 기존 NOTEBOOK_STUDY 기록도 변경하지 않는다.
004의 소유권 분리는 006에 포함되어 있다. 이미 적용한 001/002/003/004/005를 다시 실행하지 않는다.
006도 한 번만 실행한다. 재실행하면 추가 변경 없이 `SUBMISSIONS_ALREADY_PRESENT`로 중단한다.
이미 적용했다면 다음 설치 검사로 진행한다.

오류가 나면 별도로 아래 쿼리를 실행하고 **처음 발생한 오류**를 확인한다.

```sql
ROLLBACK;
```

예상 밖 테이블/뷰, 역할 멤버십, 소유권, 바뀐 초기 trigger 함수가 있으면 이관은 중단된다.
기존 구조를 임의로 삭제하거나 검사를 제거하지 않는다. 다른 Work에서 변경한 DB라면 해당 실제 구조에 맞춰 이관을 조정한다.
006은 한 트랜잭션이며 실패 시 데이터·테이블·소유권·권한 변경이 모두 취소된다.

## 3. 로컬 모드와 설치 확인

CMD에서 실행한다.

```cmd
.venv\Scripts\python.exe -X utf8 enable_local_study.py
.venv\Scripts\python.exe -X utf8 verify_local_study.py
```

첫 명령은 기존 `.env`의 DB·로그인 값을 유지하고 `LOCAL_STUDY_ENABLED=true`만 설정한다.
두 번째는 006 테이블, 개발 사용자, 권한, 저장한 원본의 실제 크기/hash를 읽어서 검사한다.
`status: ok`, `localStudyEnabled: true`, `gradingAvailable: false`가 정상 결과다.
기존 `inspect_schema.py`/`verify_db_roles.py`는 이전 기반/조회 단계용이다. 이번 단계는 `verify_local_study.py`로 확인한다.

## 4. 실행과 확인

```cmd
.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

브라우저에서 `http://127.0.0.1:8000/dev/study`를 연다.

1. PDF를 골라 **저장하기**를 누른다.
2. **수학 단원**을 고른다. 모르면 **단원 미확인**으로 둔다.
3. **새 학습 세션 만들기**를 누른다. 타이머 시작/일시정지/재개/종료를 확인한다.
4. 보관함에서 제출할 PDF를 체크한다. **선택한 PDF 제출하기**를 누른다.
5. 제출 기록에 **제출 저장 완료 · AI 채점 연결 대기**와 제출 원본이 표시된다.
6. 새로고침 후 저장된 세션을 열어 같은 원본·세션·제출을 조회한다.
7. 같은 PDF를 다시 선택해 다른 세션에 제출한다. 원본 파일은 복사하거나 재업로드하지 않는다.

현재 PDF는 **전체 문서**를 제출한다. 선택 페이지/부분 영역/필기 캔버스 UI는 없다.
PDF가 여러 개면 화면 목록 순서로 연결한다. 로컬 기본 한도는 제출당 PDF 10개, 총 200페이지다.
PNG/JPEG는 보관·미리보기·다운로드만 제공하며 채점 제출은 PDF만 받는다.
타이머를 시작하거나 종료해야만 제출할 수 있는 제한은 없다. 제출과 타이머는 별도 동작이다.
타이머 종료·PDF 접수만으로 전체 workflow 완료나 보상을 만들지 않는다.

공부를 멈출 때 일시정지 또는 종료를 누른다. 창/서버를 닫아도 진행 중 구간의 경과 시간은 계속 늘어난다.
활동 시간은 서버 시각과 행 잠금으로 계산하며 구간별 초 미만은 절삭한다. 집중도/실력/EXP 근거로 사용하지 않는다.

## 보존과 재시도

- 원본 바이트는 프로젝트의 `storage` 폴더에 저장한다. DB에는 위치·MIME·크기·SHA-256·페이지 수만 저장한다.
- 계속 재사용하려면 DB와 원본 폴더를 함께 보존/백업한다. 실행 터미널 경로와 관계없이 같은 프로젝트 저장소를 사용한다.
- 제출은 READY 본인 PDF를 검증하고 `submission_files`로 참조한다. 페이지 목록은 접수 때 `[1,2,...]`로 고정한다.
- 제출 내용을 덮어쓰지 않는다. 수정본은 새 PDF 업로드 및 새 제출로 남긴다. API의 previousSubmissionId는 같은 세션/학습 유형의 이전 제출과 연결한다.
- 같은 clientUploadId/clientRequestId와 같은 내용의 재시도는 기존 파일/세션/제출을 반환한다. 같은 UUID에 다른 내용은 409다.
- HTTP 응답 유실 시 같은 UUID로 재시도한다. 새 UUID로 같은 PDF를 업로드하면 별도 자산이 생긴다. 일반 재사용은 기존 fileId를 선택한다.
- 화면은 요청 실패 뒤 입력이 그대로이면 같은 UUID로 재시도한다. 브라우저 새로고침을 넘는 미확인 요청 ID 복구는 아직 없으므로 새로고침 후 먼저 저장된 목록을 확인한다.
- 원본 게시 후 DB rollback 또는 commit 응답 유실이 생겨도 최종 원본을 자동 삭제하지 않는다. 같은 업로드 요청으로 남은 원본을 회수할 수 있다.
- READY 원본 삭제, 중단된 임시/고아 파일 정리, 회원 데이터 이전은 후속 기능이다.

명세에 원본 파일명 필드가 없어 UUID 이름으로 저장·다운로드한다. 미리보기, 저장 시각, 짧은 UUID로 구별한다.
클라이언트 파일명은 서버 경로로 쓰지 않는다. 손상/암호화 PDF, 빈 파일, 허위 MIME/확장자는 거부한다.
저장 원본이 사라지거나 크기/hash가 바뀌면 다운로드와 새 제출을 거부한다.

`.env` 선택 설정 예:

```dotenv
LOCAL_STUDY_ENABLED=true
UPLOAD_STORAGE_DIR=storage
UPLOAD_MAX_BYTES=20971520
UPLOAD_MAX_PDF_PAGES=200
UPLOAD_MAX_IMAGE_PIXELS=40000000
```

파일당 20 MiB, PDF 200페이지, 이미지 4천만 픽셀은 로컬 개발용 기본값이다. 팀의 정식 서비스 정책 확정값이 아니다.
UPLOAD_MAX_PDF_PAGES는 파일 및 한 제출의 총 PDF 페이지 한도에 함께 적용된다.

## DB와 개발 사용자

006은 `study_rpg_owner` NOLOGIN 역할로 객체 소유권을 분리한다.
앱 계정에는 파일 생성/상태 변경, 세션 생성/타이머, 제출 사본 INSERT에 필요한 컬럼 권한만 부여한다.
파일 원본 메타데이터와 제출 사본은 앱 계정으로 UPDATE/DELETE할 수 없다. 인증/교육과정 DML, DDL, TEMP도 허용하지 않는다.
node_kind와 기존 교육과정 행은 바꾸지 않는다.

| 활성 테이블 | 역할 |
| --- | --- |
| file_assets (기존) | 원본 PDF/이미지 보관 |
| learning_sessions | FILE_STUDY 과목·선택적 실제 단원·타이머 |
| artifact_submissions | 제출 요청 UUID·서버 제출 시각·내용 hash·이전 제출 연결 |
| submission_files | 제출에 사용한 PDF·순서·전체 페이지 목록 |

새 DB에서는 노트/페이지/스트로크 테이블을 만들지 않는다. 005를 적용한 DB에서는 기존 객체/데이터를 보존하고 앱 접근을 해제한다.
v5.1의 파일 직접 제출 경로를 단계적으로 구현했다. 새 테이블은 현재 필요한 필드/FK만 있으며,
learning_target/assessment/transcription/accepted_result/policy/question_version 및 회상 FK는 해당 기능 단계에서 함께 추가한다.
`evaluation_context`는 비어 있다. 검증된 문제/정답/루브릭을 임의로 생성하지 않는다.

예약된 개발 사용자는 PENDING/LEARNER/UNKNOWN이다. Google/Kakao 계정 연결, 동의 승인, ACTIVE 전환을 하지 않는다.
서버가 owner_id를 고정한다. 요청의 userId/ownerId/이메일을 권한 근거로 사용하지 않는다.
기능은 기본 OFF, loopback 접속·로컬 Host·같은 Origin과 `X-Study-Local: 1`을 검사한다. 헤더는 로그인 토큰이 아니다.
정식 여러 사용자 배포 전에 실제 회원/인증 의존성과 동의 계약을 연결해야 한다.

## 개발 API

`/dev`는 현재 로컬 개발 계약이며 `/api/v1` 확정/배포를 뜻하지 않는다. Swagger `/docs`에서도 확인할 수 있다.
요청에 `X-Study-Local: 1`을 사용한다.

| 메서드 / 경로 | 기능 |
| --- | --- |
| POST /dev/files | multipart file + clientUploadId(UUID) |
| GET /dev/files | READY 파일 목록; limit 1~100, offset |
| GET /dev/files/{fileId} | 원본 메타데이터 |
| GET /dev/files/{fileId}/content | 실제 크기/hash 검사 후 원본 다운로드 |
| POST /dev/sessions | subjectId, 선택적 unitId, clientRequestId(UUID); FILE_STUDY |
| GET /dev/sessions | FILE_STUDY 목록; limit/offset |
| GET /dev/sessions/{sessionId} | 타이머와 서버 계산 activeSeconds |
| POST /dev/sessions/{sessionId}/start,pause,resume,finish | 각 별도 경로로 타이머 조작 |
| POST /dev/submissions | sessionId, files, artifactType, clientRequestId; 고정 PDF 제출 |
| GET /dev/submissions | sessionId 선택 필터; limit/offset |
| GET /dev/submissions/{submissionId} | 제출과 PDF/페이지 목록 |
| GET /dev/submissions/{submissionId}/status | SUBMITTED / NOT_CONFIGURED |
| GET /dev/submissions/{submissionId}/result | 현재 503 AI_GRADING_NOT_CONNECTED |

세션 생성:

```json
{"subjectId":"실제 수학 과목 UUID","unitId":null,"clientRequestId":"새 UUID"}
```

PDF 제출:

```json
{
  "sessionId": "실제 세션 UUID",
  "clientRequestId": "새 UUID",
  "artifactType": "PROBLEM_SOLVING",
  "files": [{"fileId": "저장한 PDF UUID"}]
}
```

artifactType은 PROBLEM_SOLVING/CONCEPT_NOTE/MIXED. files는 중복 없는 PDF 1~10개다.
PDF 전체 페이지를 서버가 고정하므로 요청의 pageNumbers/selectedPages/임의 입력 필드는 받지 않는다.
순서는 요청 배열 순서다. 접수 실패 시 제출 헤더와 파일 연결을 모두 rollback한다.
재시도 충돌 비교에는 세션·파일 ID/순서·학습 유형·이전 제출 ID를 포함한다.
contentSha256은 PDF_FULL_DOCUMENT_V1 기준으로 실제 파일 hash·페이지·순서에서 계산한다. UUID와 점수는 포함하지 않는다.
동일 원본 제출을 기록 차원에서 금지하지 않는다. 중복 보상 판단은 보상 정책 단계의 별도 문제다.

타이머는 시작/재개 시 현재 구간을 저장하고 일시정지/종료 시 초를 합산한다. 같은 상태의 재요청은 구간을 리셋하거나 중복 합산하지 않는다.
상태가 다른 동작을 거친 뒤 도착하는 오래된 요청까지 사건 UUID로 구분하는 기능은 아직 없다.

주요 오류: 404 꺼진 기능/없는 본인 대상, 403 로컬 범위/헤더, 409 재시도 내용 충돌/타이머 전이,
413 한도, 415 손상/형식 불일치, 422 잘못된 UUID/유형/과목/단원/이미지 제출, 503 DB/원본 저장소/AI 미연결.
HTTPException은 detail.errorCode/message, guard/DB 오류는 최상위 errorCode/message를 쓴다.

## 다음 단계: 실제 AI 채점

[AI_GRADING_HANDOFF.md](AI_GRADING_HANDOFF.md)에 연결에 필요한 입력/응답 합의 사항을 정리했다.
실제 OCR/AI 요청, 작업 큐, 재시도/임대, 전사 버전, 공식 결과 채택 및 점수/보상은 아직 구현하지 않았다.
SUBMITTED는 PDF 접수 성공만 의미한다. NOT_CONFIGURED는 채점 기능의 연결 상태이며 평가 작업 상태가 아니다.

## 검증

```cmd
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

기본 테스트는 DB 통합 검사를 건너뛴다. RUN_STUDY_DB_TESTS=1은 **006을 적용한 별도 격리 DB**에서만 사용한다.
통합 테스트는 행을 남기며 임시 원본은 종료 때 정리된다. 실제 사용 DB에서 실행하지 않는다.
검증 결과와 네이티브 PostgreSQL/Windows 환경의 한계는 [VALIDATION_STORAGE.md](VALIDATION_STORAGE.md)에 기록한다.

공식 참고: [FastAPI 업로드](https://fastapi.tiangolo.com/tutorial/request-files/),
[PostgreSQL 18 권한](https://www.postgresql.org/docs/18/ddl-priv.html),
[PostgreSQL 18 잠금](https://www.postgresql.org/docs/18/explicit-locking.html).
