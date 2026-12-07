# FastAPI와 PostgreSQL 연결 확인

현재 설치한 PostgreSQL의 `study_rpg`에 `study_rpg_app`으로 접속한다.
기존 테이블을 조회하며 테이블 생성·수정·데이터 삽입은 하지 않는다.
`node_kind`와 새 API/DB 명세 확정은 별도로 진행한다.

## 1. 파일 준비

ZIP을 압축 해제하고 `main.py`, `database.py`, `requirements.txt`가 있는
`study_rpg_backend` 폴더를 VS Code에서 연다. 기존 백엔드가 있다면 이 폴더는
별도 연결 확인용으로 사용하며 기존 코드를 덮어쓰지 않는다.

Python 3.10 이상과 실행 중인 PostgreSQL이 필요하다.
VS Code의 Terminal → New Terminal로 PowerShell을 연다.

## 2. 가상환경과 패키지 설치

아래는 PowerShell 명령이다. pgAdmin Query Tool이나 SQL Shell에서 실행하지 않는다.

```powershell
py -3 --version
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Python이 3.10 미만이면 설치된 3.10 이상 버전을 지정해 가상환경을 생성한다.
`py`가 인식되지 않으면 `python --version`을 확인한 다음
`python -m venv .venv`를 사용할 수 있다.

가상환경 Python을 직접 호출하므로 PowerShell 활성화 스크립트 실행 정책을 변경할 필요가 없다.

## 3. DB 비밀번호 설정

최초 한 번만 다음 명령을 실행한다.

```powershell
Copy-Item .env.example .env
```

`.env`를 VS Code에서 열고 `YOUR_DB_PASSWORD`를 실제 `study_rpg_app` 비밀번호로 바꾼다.
`postgres` 관리자 비밀번호가 아니다. 실제 비밀번호는 이 문서나 ZIP에 포함되어 있지 않다.

```dotenv
DB_HOST=localhost
DB_PORT=5432
DB_NAME=study_rpg
DB_USER=study_rpg_app
DB_PASSWORD="YOUR_DB_PASSWORD"
```

비밀번호의 `#`, 공백 등이 주석으로 해석되지 않도록 따옴표 안에 입력한다.
큰따옴표 안에서는 `"` 자체를 `\"`, 역슬래시 자체를 `\\`로 표현한다.
URL을 사용하지 않으므로 `@`, `:`, `#` 등을 URL 인코딩할 필요는 없다.
`.env`는 `.gitignore`에 제외되어 있으며 비밀번호를 대화에 보내지 않는다.
같은 이름의 운영체제 환경변수가 있으면 `.env`보다 우선한다.

## 4. DB 연결 확인

```powershell
.\.venv\Scripts\python.exe check_db.py
```

첫 번째 출력은 다음과 같아야 한다.

```json
{
  "status": "ok",
  "database": "study_rpg",
  "username": "study_rpg_app"
}
```

두 번째 출력의 `items`에 `code: MATH`, `name: 수학`이 있어야 한다.
`id`는 실제 subjects 행의 UUID라서 컴퓨터마다 다를 수 있다.

## 5. FastAPI 실행

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

터미널을 열어둔 채 브라우저에서 다음 주소를 확인한다.

| 주소 | 확인 대상 |
| --- | --- |
| http://127.0.0.1:8000/health | FastAPI 실행 여부 |
| http://127.0.0.1:8000/health/db | PostgreSQL 실제 접속 여부 |
| http://127.0.0.1:8000/dev/subjects | 저장된 MATH / 수학 조회 |
| http://127.0.0.1:8000/docs | Swagger API 테스트 화면 |

`/health`가 성공해도 DB 설정이 맞다는 뜻은 아니다. `/health/db`와 `/dev/subjects`까지 확인한다.
`/dev/subjects`는 로컬 연결 확인용이며 팀의 `/api/v1/subjects` 계약을 확정한 API가 아니다.
서버 종료는 해당 터미널에서 Ctrl+C를 누른다.

## 문제 해결

| 증상 | 확인할 것 |
| --- | --- |
| `requirements.txt` 또는 `check_db.py`를 찾지 못함 | 터미널이 main.py가 있는 폴더인지 확인 |
| `No module named ...` | 위 가상환경 Python으로 패키지 설치와 실행을 했는지 확인 |
| `DATABASE_CONFIG_INVALID` | `.env` 파일과 DB_PASSWORD/DB_PORT 확인. `.env.txt`가 아닌지 확인 |
| `DATABASE_UNAVAILABLE` | PostgreSQL 서비스, localhost:5432, DB 이름과 프로젝트 계정 비밀번호 확인 |
| `subjects` 테이블이 없음 | study_rpg의 public 스키마에 기존 6개 테이블이 있는지 확인 |
| 8000 포트 사용 중 | 기존 서버를 종료하거나 `--port 8001`로 실행하고 브라우저 주소도 변경 |

## 이번 단계의 범위

FastAPI 프로세스 실행 → Python PostgreSQL 드라이버 연결 → SELECT 실행 → HTTP JSON 반환을 확인한다.
Python 드라이버는 Psycopg 3이며 호출은 동기식 `def` 라우트에서 수행한다.
처음 연결을 확인하기 쉽게 요청마다 연결을 열고 닫는다.
쓰기 기능을 추가할 때는 여러 INSERT/UPDATE를 묶는 트랜잭션, 연결 풀, 역할 분리를 함께 구성한다.
현재 접속 계정과 기존 테이블 구조를 그대로 사용하며 스키마 변경·권한 변경은 포함하지 않는다.

참고: https://fastapi.tiangolo.com/ · https://www.psycopg.org/psycopg3/docs/basic/usage.html
