# 로컬 백엔드 실행

가장 간단한 체험은 루트 README의 앱 → 실제 팀 0.10 서버 연결입니다. 아래는 서버 담당자가 DB와 키를 별도로 준비할 때의 소스 실행 경로입니다. 실제 Lightsail 서비스나 운영 DB 설정을 자동으로 변경하지 않습니다.

## 전제

- 실제 배포 백엔드는 Linux 기준입니다. Python 3.12를 권장합니다. 이번 Windows 검증 환경과 정확한 패키지 버전은 VERIFICATION 문서를 확인합니다.
- PostgreSQL의 기존 프로젝트 스키마와 필요한 교육과정/문항 데이터가 있어야 합니다. 운영 사용자 데이터는 포함하지 않습니다.
- `server/api/sql/002_...`는 빈 DB 생성용 SQL이 아니라 기존 001 스키마를 갱신하는 이관입니다. 파일을 정렬해서 무조건 전부 실행하면 안 됩니다.
- 인계서의 API는 021 이후 **022_evaluation_immediate_review → 023_practice_recommendation_pool → 024_adaptive_recommendations**를 전제합니다. 회상/성적 등 날짜가 붙은 별도 SQL과 역할 권한도 원본 문서를 대조해야 합니다.
- 이 제출본은 빈 DB 자동 설치/운영 DB 복구를 검증했다고 주장하지 않습니다. 검증한 기본 스키마와 이관 이력은 서버 담당자 기준으로 준비합니다. `tests/fixtures`는 격리 테스트 전용입니다.

## 환경

제출 저장소 루트에서 운영체제에 맞는 명령을 실행합니다.

**Windows PowerShell**

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r server/api/requirements-dev.txt -r server/worker/requirements-worker.txt -r server/web_portal/requirements-web-beta.txt
Copy-Item config/local.env.example config/local.env
```

**Linux·macOS**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r server/api/requirements-dev.txt -r server/worker/requirements-worker.txt -r server/web_portal/requirements-web-beta.txt
cp -n config/local.env.example config/local.env
```

`config/local.env`에 새 로컬 DB 접속 정보를 넣습니다. API와 워커는 **같은 DB·파일 저장소**를 사용해야 합니다. 별도 AI 저장소 설치나 서브모듈 받기는 필요 없습니다. 실행 보조 스크립트가 `AI_REPO_PATH`를 이 저장소의 `ai/`로, 공유 파일 저장소를 `runtime/uploads/`로 지정합니다. `AI_REPO_PATH`를 직접 설정하면 그 값을 사용합니다.

실제 채점은 `AI_MOCK=0`과 본인에게 허용된 서버용 `ANTHROPIC_API_KEY` 설정이 필요합니다. 키는 앱이나 GitHub에 넣지 않습니다. `AI_MOCK=1`은 고정 예시 전사·평가이므로 실제 AI 결과와 구분합니다. 상세 첨삭·회상 등의 기능 플래그는 DB/데이터 준비와 함께 설정합니다. 활성화 여부를 제출 스크립트가 임의로 바꾸지 않습니다.

## 별도 터미널에서 실행

각 명령은 저장소 루트에 있는 별도 터미널에서 실행합니다.

**Windows PowerShell**

```powershell
.venv\Scripts\python scripts/run_component.py api
.venv\Scripts\python scripts/run_component.py worker
```

**Linux·macOS**

```bash
.venv/bin/python scripts/run_component.py api
.venv/bin/python scripts/run_component.py worker
```

API 문서는 `http://127.0.0.1:8000/docs`에 있습니다. 워커는 pipeline 큐를 처리합니다. 백그라운드 분류나 회상 작업이 필요하면 별도 터미널에서 같은 가상환경의 Python으로 `scripts/run_component.py background`를 실행합니다. 앱 실행 인수의 `API_BASE_URL`에는 `http://127.0.0.1:8000/api/v1`을 지정합니다.

### 연결 확인

| 로컬 경로 | 확인 범위 |
|---|---|
| `http://127.0.0.1:8000/health` | API 프로세스 응답 |
| `http://127.0.0.1:8000/health/db` | `config/local.env`에 지정한 PostgreSQL 연결 |

`/health`가 성공해도 앱의 데이터 조회에는 DB 연결과 필요한 스키마가 모두 있어야 합니다. `/health/db`가 `503`을 반환하면 `config/local.env`의 접속 정보와 PostgreSQL 실행 상태를 확인합니다.

초대형 웹 포털은 선택 사항입니다. `config/portal.env.example`을 참고해 HTTPS origin과 세션 키 파일, 초대/동의 데이터 및 `server/web_portal/sql/020_web_beta.sql` 준비가 필요합니다. 준비 후 `python scripts/run_component.py portal --env config/portal.env`를 실행합니다. 포털은 8013, API는 8000을 사용하며 외부 HTTPS 프록시 설정은 담당자가 구성합니다. Flutter beta 웹 빌드의 `/app/` 경로와 인증 프록시는 `server/web_portal/deploy/lightsail/web-beta` 원본 설정을 참고합니다.

인계 워커 옵션: AI_TRANSCRIBE_PROMPT=0.2, AI_TRANSCRIPTION_JOBS=1, AI_TRANSCRIPTION_CONCURRENCY=2, AI_GLOBAL_API_CONCURRENCY=4, AI_GRADING_VOTES_ENABLED=true. 이 값은 `config/local.env.example`에 기록했으며, 실제 배포 비밀 값은 포함하지 않습니다.
