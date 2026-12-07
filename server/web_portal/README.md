## 2026-11-16 · 테스트 서버 BKT 연결

사용자별 개념 숙달도 저장과 평가·회상·복습·문제은행 연결을 테스트 서버에 적용했다. [적용·복구 안내](docs/BKT_INTEGRATION.md), [서버 검증 기록](docs/BKT_TEST_RESULTS.txt), [실제 HTTPS 검증](docs/BKT_HTTPS_TEST_RESULTS.json)을 참고한다. 기존 0.9 운영 환경은 유지한다.

## 2026-11-16 · 단원별 문제은행과 학습별 복습

단원·난이도 추천, 추천 이유, 핵심 개념 문제집·개인 풀이 기록과 세션 기반 복습/능동회상을 통합했다. [구현·검증·DB 이관 안내](docs/QUESTION_LIBRARY_PUBLICATION_20261116.md)를 먼저 확인한다. BKT 개인화는 [후속 계획](docs/RECOMMENDATION_ROADMAP.md)으로 남긴다.

# 공부해야 강해짐 · 서버

[능동회상 480문항 · 출제·채점·피드백·Flutter API·BKT 관측 인계](docs/RECALL_BANK_INTEGRATION.md)

[능동회상 팀원 전달 ZIP · UI 예시·Flutter 화면·API 클라이언트](docs/RECALL_BANK_UI_API_HANDOFF_20261116.zip)

> **현재 팀 서버 접속 (2026-11-13):** 운영 0.9 `https://15-134-69-148.sslip.io/api/v1` · 테스트 0.10 `https://v010.15-134-69-148.sslip.io/api/v1`. [접속 방법·계정 분리 검증·DB 기준](docs/CURRENT_SERVER_ACCESS.md)을 확인한다.

중앙대학교 캡스톤디자인 06분반 08팀의 수학 학습 서비스 백엔드입니다. Flutter에서 학습 자료를 제출하고, 학습 시간과 외부 AI 모듈의 전사·평가 결과를 저장·조회하도록 FastAPI와 PostgreSQL을 사용합니다.

**소스 기준: 0.10.0 / 2026-11-11.**

[회원가입·서비스 세션·게스트·계정 분리 API와 Flutter 인계](docs/AUTH_ACCOUNT_ISOLATION_HANDOFF.md)

[서버·프로토타입 반영과 브랜치 통합](docs/SERVER_REPOSITORY_INTEGRATION.md)

[Flutter UI 담당자용 화면 설계·API 연동 자료](docs/FLUTTER_AUTH_UI_API_HANDOFF.md) · [최신 API 스키마](docs/api/STUDY_API_V1.openapi.json)

**2026-11-03 추가:** [상세 첨삭 연결·015 이관·앱 조회 계약](README_DETAILED_FEEDBACK.md). 새 결과 조회에는 013 이후 015를 적용해야 합니다.

[승준 담당 최신 현황 · S3~S16, 키·이미지·EXP 설명](README_SERVER_STATUS.md)

[기출 수집본·전범위 성취기준·문항 개념 매핑의 백업·적재·검증 안내](docs/CURRICULUM_DB_INTEGRATION.md)

[모의고사·내신 분리 저장과 UI/API 전달 자료](docs/MATH_GRADES_UI_API_HANDOFF.md) · [전달 ZIP](docs/MATH_GRADES_UI_API_HANDOFF_20261116.zip)

## 현재 구현 범위

| 기능 | 현재 상태 |
| --- | --- |
| 과목·단원·개념 선택 | 교육과정 DB 조회 |
| 학습 세션·타이머 | 생성, 시작, 일시정지, 재개, 종료 및 활동 구간 저장 |
| 학습 자료·산출물 제출 | 이미지/PDF 업로드, 여러 파일 제출, 총 20쪽 제한 |
| 전사·평가 결과 | W4 유지 + 새 AI LEVEL_3 계약 검증·저장·조회 |
| 평가 피드백 | 점수·등급·오류·보완 개념·근거 블록 저장 |
| 상세 첨삭 | 015 및 선택 설정 시 평가 후 07 첨삭 저장, 문항별 `detailedFeedback` 조회 |
| 기록·캘린더·통계 | 저장된 학습 활동 조회·집계 |
| 문제은행 | 등록된 문제 조회 및 기존 풀이 기능 |
| Flutter 연결 | local/integration 네트워크 모드, Bearer 인증·갱신·CORS, Dart 예시 |
| AI 문항별 결과 저장 | 한 작업의 여러 정상 완료 문항 저장. 실패 저장·자동 재시도는 후속 설계 |
| AI 평가 자동 실행 | 009·010 및 별도 워커 설정 시 202 접수 → 전사·학생 확인·평가. [실행 안내](README_AI_PIPELINE.md) |
| EXP·Level·Rating 계산 | 미구현 |
| 회원가입·로그인·독립 게스트 | 소셜 가입 티켓, 자체 세션·회전·폐기, 계정별 개인 데이터 분리 |

Google/Kakao OIDC 인증을 서비스 가입과 자체 세션에 연결합니다. 개인 API는 서비스 access token을 요구합니다. 게스트 생성은 기본 비활성이고, 실제 승인된 동의 정책을 설정하지 않으면 가입은 차단됩니다. 실제 제공자 앱과 Flutter 본앱 연결·운영 반영은 별도로 진행합니다.

## 기술 구성

- Python 3.10 이상, FastAPI, Uvicorn
- PostgreSQL, psycopg 3
- JSON Schema 기반 W4 전사·평가·회상·복습 계약
- Flutter 연동 예시 및 Lightsail 배포 설정 예시

DB 접근은 `database.py`의 psycopg 연결을 사용합니다. SQLAlchemy/Alembic을 사용하지 않으며, DB 변경은 `sql/`의 버전별 SQL로 관리합니다.

## 주요 파일

| 경로 | 역할 |
| --- | --- |
| `main.py`, `run_server.py` | FastAPI 앱과 접속 설정 검사 후 실행 |
| `database.py` | 환경변수 기반 PostgreSQL 접속 |
| `auth_api.py`, `service_auth.py` | 소셜 가입·서비스 세션·현재 사용자·게스트 한도 |
| `manage_auth_sessions.py` | 만료 세션 조회·폐기 및 명시적 인증 이력 정리 |
| `prototype_api.py`, `prototype_storage.py` | 프로토타입 API와 W4 결과 저장 |
| `prototype_reporting.py` | 기록·캘린더·통계 집계 |
| `local_study.py`, `pdf_submissions.py` | 파일·타이머·제출 |
| `integration_access.py`, `configure_flutter_dev.py` | 접속 허용 목록·CORS·Flutter API 주소 설정 |
| `sql/` | 기존 DB에 적용하는 버전별 변경 SQL |
| `data/` | 2022 고등 수학 교육과정 및 샘플 문제 |
| `contracts/w4/` | 현재 사용하는 JSON Schema와 예시 |
| `contracts/w3_examples/` | 과거 계약 참고 자료 |
| `flutter_example/study_api.dart` | Flutter HTTP 클라이언트 예시 |
| `deploy/lightsail/` | Caddy·systemd 설정 예시 |
| `ai_model/` | AI 평가 모델 저장소의 고정 커밋을 연결한 Git submodule. `git submodule update --init --recursive`로 받기 |
| `tests/` | HTTP·계약·DB 통합 테스트 |

## 실행 전 DB 준비

이 소스는 **기존 `study_rpg` DB와 기반 스키마를 전제로 합니다.** `sql/002_foundation_v5_1.sql`은 빈 DB 초기 생성용이 아니며, 이 패키지에는 최초 001 SQL이 없습니다. 빈 PostgreSQL에 모든 SQL을 번호순으로 실행하는 방식으로 설치하지 마세요.

- 새 PC/서버: 기존 DB를 별도 백업에서 복원하고 역할·소유권·권한을 확인합니다. 사용자 업로드 원본은 DB 백업과 별도로 `storage/`에서 옮겨야 합니다.
- 기존 006 DB: [007 안내](README_007.md)에 따라 007 적용 상태를 확인합니다.
- 기존 007 DB: [008 안내](README_008.md)에 따라 `sql/008_prototype_storage.sql`을 최초 1회 적용합니다.
- 0.9.0 학습 API로 업그레이드할 때는 [009·010 적용 안내](README_AI_PIPELINE.md)에 따라 두 이관을 먼저 적용합니다. AI 실행을 꺼도 새 조회·통계는 이 스키마가 필요합니다. 기존 SQL은 재실행하지 않습니다.
- 계정 분리 버전은 011·012 적용 이후 `sql/013_auth_account_isolation.sql`을 최초 한 번 적용합니다. [적용·검증 순서](docs/AUTH_ACCOUNT_ISOLATION_HANDOFF.md)를 확인합니다. 런타임에서는 자동 이관하지 않습니다.

007/008 변경은 `study_rpg`의 PostgreSQL 관리자 연결에서 수행합니다. 앱 실행에는 `study_rpg_app`을 사용합니다. 정상 적용된 변경 SQL을 반복 실행하지 마세요.

기본 경로는 41개 테이블과 2개 조회 뷰입니다. 과거 005 노트 테이블이 남아 있는 DB는 테이블 수가 다를 수 있습니다. DB 복원·비밀번호·역할 설정은 GitHub 업로드와 별도로 수행해야 합니다.

009는 별도 검증 후 적용합니다. 문항별 평가 시도 저장과 제한 사항은 [009 안내](README_009.md)를 참고합니다. 009에는 학생 입력 정답용 테이블 1개도 포함되므로 적용 후 테이블 수가 달라집니다.

## 로컬 실행

### Windows · PowerShell 또는 CMD

`main.py`가 있는 저장소 루트에서 실행합니다.

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

`.env`가 없는 신규 작업 폴더에서만 `.env.example`을 `.env`로 복사합니다. 기존 `.env`는 유지합니다. 다음 항목을 실제 환경에 맞게 설정합니다.

```dotenv
DB_HOST=localhost
DB_PORT=5432
DB_NAME=study_rpg
DB_USER=study_rpg_app
DB_PASSWORD=YOUR_DB_PASSWORD
LOCAL_STUDY_ENABLED=true
STUDY_ACCESS_MODE=local
```

`YOUR_DB_PASSWORD`는 실제 앱 계정 비밀번호로 교체해야 합니다. 나머지 업로드·접속 옵션은 `.env.example`을 참고합니다.

```powershell
.venv\Scripts\python.exe check_db.py
.venv\Scripts\python.exe verify_local_study.py
.venv\Scripts\python.exe verify_prototype.py
.venv\Scripts\python.exe run_server.py --host 127.0.0.1 --port 8000 --reload
```

### Linux · Lightsail

Python과 DB 복원 환경을 준비한 뒤 저장소 루트에서 실행합니다. 서버 `.env`를 별도로 작성하고, Windows 가상환경은 복사하지 않습니다.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python check_db.py
.venv/bin/python verify_prototype.py
.venv/bin/python run_server.py --host 127.0.0.1 --port 8000
```

## API 접속과 Flutter 연결

| 용도 | 로컬 주소 |
| --- | --- |
| Swagger | `http://127.0.0.1:8000/docs` |
| 프로세스 확인 | `http://127.0.0.1:8000/health` |
| DB 접속 확인 | `http://127.0.0.1:8000/health/db` |
| Flutter API 기준 주소 | `http://127.0.0.1:8000/api/v1` |
| PDF·타이머 개발 화면 | `http://127.0.0.1:8000/dev/study` |

`/api/v1` 개인 데이터는 `Authorization: Bearer <서비스 accessToken>`을 요구합니다. `X-Study-*` 공유 개발 헤더는 사용자 인증에 사용하지 않습니다. 에뮬레이터·기기 연결에는 [Flutter 연결 안내](README_FLUTTER.md)를 따라 주소·Host/IP/Origin을 설정합니다. `/dev/*` 진단은 별도로 활성화한 localhost에서만 사용합니다.

Android 에뮬레이터에서 같은 PC의 백엔드에 연결하는 예시입니다.

```powershell
.venv\Scripts\python.exe configure_flutter_dev.py
.venv\Scripts\python.exe run_server.py --host 0.0.0.0 --port 8000
```

설정 도구는 기존 DB/OAuth 설정을 보존하고, API 주소만 포함한 `flutter_dev.json`을 만듭니다. 사용자별 로그인 토큰은 앱의 보안 저장소에 별도로 보관합니다.

```bash
flutter run --dart-define-from-file=flutter_dev.json
```

먼저 공개 `GET /api/v1/connection`으로 접속을 확인한 뒤 소셜 가입·로그인 또는 게스트로 서비스 토큰을 받습니다. 이후 `/me`, 세션·업로드·제출·전사·확인·평가·다운로드에 Bearer를 보냅니다. 공유 개발 키만으로는 개인 API에 접근할 수 없습니다.

인증과 최신 Flutter 계약은 [계정 분리 인계](docs/AUTH_ACCOUNT_ISOLATION_HANDOFF.md), 현재 경로는 실행 중인 `/docs`를 기준으로 합니다. `PROTOTYPE_DB_API_008.md`와 `API_008_openapi.json`은 과거 계약 참고 자료입니다.

## AI 담당자 연결

자동 워커의 계약은 `contracts/ai_20261027/`이며 기존 `contracts/w4/` 저장 계약도 유지합니다. 실제 제출의 `submissionId`, `fileId`, 전사 버전 및 개념 코드를 사용해야 합니다.

```bash
python import_prototype_json.py transcription REAL_TRANSCRIPTION.json --validate-only
python import_prototype_json.py evaluation REAL_EVALUATION.json --validate-only
```

저장할 때는 `--owner-id <실제 사용자 UUID>`를 반드시 지정합니다. 예시 JSON의 고정 UUID를 실제 데이터로 가져오면 참조 검증에서 거부됩니다. AI 자동 실행은 `worker.py`와 [워커 안내](README_AI_PIPELINE.md)를 따릅니다. 공개 HTTP 결과 입력 경로는 제공하지 않습니다.

## Lightsail 배포

배포 목표는 `Flutter → HTTPS 프록시 → FastAPI → PostgreSQL`입니다. 실제 서버 주소와 도메인은 배포 후 확정하며, 이 저장소에는 운영 접속 정보가 없습니다.

- 고정 IP·도메인·HTTPS 설정은 [배포 안내](README_FLUTTER.md)를 따릅니다.
- `deploy/lightsail/Caddyfile.example`과 `study-rpg.service.example`의 도메인·경로·사용자를 실제 환경에 맞춥니다.
- HTTPS 프록시 뒤에서는 FastAPI를 `127.0.0.1:8000`에 바인딩합니다.
- PostgreSQL 5432와 FastAPI 8000 포트는 외부에 공개하지 않습니다.
- DB와 `storage/`를 별도로 백업합니다. 서버 `.env`와 SSH 개인키는 Git에 넣지 않습니다.

## 검증

의존성 설치 후 저장소 루트에서 실행합니다.

```bash
python -m unittest discover -s tests -v
```

위 기본 명령은 DB 통합 검사를 별도 활성화하지 않습니다. 계정 분리와 기존 회귀 전체는 다음 runner로 새 임시 PostgreSQL·파일 저장소에서 검증합니다. 기존 `.env`의 DB를 테스트 대상으로 사용하지 않습니다.

```bash
.venv/bin/python -m pip install -r requirements-dev.txt -r requirements-worker.txt
.venv/bin/python tests/run_account_isolation.py
```

로컬 PostgreSQL 바이너리가 필요하며 `PG_BINDIR`로 경로를 지정할 수 있습니다. [실제 실행 결과](docs/AUTH_ACCOUNT_ISOLATION_TEST_RESULTS.txt)와 [세부 인계](docs/AUTH_ACCOUNT_ISOLATION_HANDOFF.md)를 참고합니다.

기존 버전 검증 결과는 [008 검증 기록](VALIDATION_008.md), [Flutter 검증 기록](VALIDATION_FLUTTER.md)에 있습니다. 해당 기록은 당시 실행 결과이며, 새 환경의 배포·실기기·AI 통합 검증 결과를 의미하지 않습니다.

## 팀 협업

- 실행 확인한 통합 코드는 `main`에서 관리하고, 작업은 `feat/session-api`, `feat/ai-adapter`처럼 목적별 브랜치에서 진행합니다.
- API 필드·W4 계약·DB 구조를 변경할 때 문서와 관련 테스트를 함께 수정합니다.
- 이미 공유·적용한 SQL 변경 파일은 수정하는 대신 다음 버전의 SQL을 추가합니다.
- PR에는 변경 기능, 실행 확인 결과, 프론트/AI에 필요한 변경 사항을 적습니다.
- `.env`, 개발 키, `flutter_dev.json`, DB 백업, 사용자 제출 원본, 가상환경·캐시는 커밋하지 않습니다.

## 상세 안내

- [008 저장 구조·이관·제약](README_008.md)
- [009 문항별 결과와 재시도 저장](README_009.md)
- [Flutter·Lightsail 연결](README_FLUTTER.md)
- [전체 DB·API 명세](PROTOTYPE_DB_API_008.md)
- [W4 JSON 계약](contracts/w4/README.md)
- [AI 평가 인계 자료](AI_GRADING_HANDOFF.md)
- [인증 검증 안내](README_AUTH.md)

`README_FOUNDATION.md`, `README_003.md`, `README_004.md`, `README_007.md`, `README_STORAGE.md`는 이전 단계의 적용·설계 기록입니다. 최신 실행·접속 기준은 이 문서와 `README_008.md`, `README_FLUTTER.md`를 우선합니다.
