# 공부해야 강해짐 · DB 명세 MVP v5.1 · 구현 1단계

기준: 사용자가 2026-10-06 첨부한 **DB 스키마, 테이블 명세.docx — MVP v5.1**.
문서의 43개 테이블 중 4.1~4.7의 기본 7개부터 맞춘다.
연결 확인을 마친 기존 study_rpg / study_rpg_app 계정과 기존 행/UUID를 사용한다.

## 변경 내용

| 대상 | 이전 001 | 이번 구현 |
| --- | --- | --- |
| users | status 공백 검사만 존재 | v5.1의 4가지 허용 상태 CHECK |
| auth_identities | password_hash 있음 | 값이 전부 NULL일 때만 제거. 제공자 매핑 방식 유지 |
| subjects | (id, code) 보조 UNIQUE | 불필요한 보조 UNIQUE 제거. MATH 행과 UUID 보존 |
| learning_units | subject_id + subject_code | subject_id만 사용, UNIQUE(subject_id, code) |
| concepts | UNIQUE(code) + UNIQUE(unit_id, code) | UNIQUE(code)만 유지, 단원 조회용 인덱스 추가 |
| file_assets | 용도/상태 공백 검사 | v5.1의 asset_kind/status 허용 값 CHECK |
| user_consents | 없음 | 목적·고지 버전·SELF/GUARDIAN·상태·확인/철회 이력 테이블 추가 |

v5.1에는 node_kind가 없다. 종합 전투력용 SUBJECT_ROOT를 만들지 않는다.
단원·개념·동의·문항·정책을 임의로생성하거나 활성화하지 않는다.

## 1. 기존 작업 폴더에 파일 추가

서버가 종료된 상태에서 이 ZIP의 study_rpg_backend 안 파일들을
기존 `C:\Users\dltmd\source\repos\study_rpg_backend`에 복사한다.
기존 main.py / database.py / README.md 등의 교체를 허용한다.
**기존 .env와 .venv는 유지한다. ZIP에는 실제 .env나 .venv가 없다.**
새 폴더에서 실행하려면 기존 .env를 그 폴더로 복사하고 가상환경을 새로 만든다.
Python 3.10 이상이 필요하다. 아래 명령은 사용자 현재 터미널인 CMD 기준이다.

## 2. 실제 DB 구조를 먼저 확인

main.py가 있는 폴더에서 다음 명령을 실행한다.

```cmd
.venv\Scripts\python.exe -X utf8 inspect_schema.py > schema_before.json
```

schema_before.json을 VS Code에서 연다. 이 명령은 조회만 수행한다.
컬럼·제약·인덱스·행 수·접속 계정을 출력하며 사용자 행의 본문이나 비밀번호는 출력하지 않는다.
기존 001 상태라면 차이는 아래와 같다.

- auth_identities의 extra: password_hash
- learning_units의 extra: subject_code
- user_consents: 전체 컬럼 missing
- 나머지 4개 테이블의 컬럼 차이 없음

이외의 컬럼 차이, node_kind, 이미 존재하는 user_consents가 있으면 SQL 적용 전에 실제 구조를 검토한다.
이 스크립트의 match 필드는 **컬럼 이름 집합만** 비교한다.
데이터 유형·제약·권한까지 모두 일치한다는 뜻이 아니다. 나머지 정의도 보고서에 포함된다.

## 3. 기존 DB 변경 SQL 적용

pgAdmin의 study_rpg DB에서 먼저 Backup을 실행해 백업 파일을 보관한다.
Query Tool의 접속 DB가 study_rpg인지 확인한 뒤
`sql/002_foundation_v5_1.sql`을 열어 **파일 전체를 한 번** 실행한다.
테이블 소유자인 현재 study_rpg_app 계정으로 적용할 수 있다.
이 ZIP에 이전 001은 포함되어 있지 않으며 기존 DB에서 001을 재실행하지 않는다.

SQL은 트랜잭션 안에서 모든 변경을 수행한다. 성공하면 기본 테이블 7개와 기존 MATH 행이 표시된다.
과목 코드 불일치·단원 부모 과목 불일치·순환·허용하지 않는 상태/용도·기존 암호 해시·예상 밖 참조가 있으면 중단한다.
CASCADE나 사용자 행 DELETE를 사용하지 않는다. 암호 해시에 데이터가 있으면 별도 인증 이관을 설계한다.

오류가 나면 Query Tool에서 다음 명령을 **별도로** 실행한다. 트랜잭션의 변경분은 모두 취소된다.

```sql
ROLLBACK;
```

자동으로 데이터를 고치거나 기존 제약을 임의 삭제하지 않고 첫 오류 내용을 확인한다.
SQL 성공 후에는 재실행하지 않는다. 중복 실행은 user_consents 검사에서 중단된다.

## 4. 적용 후 실제 DB 확인

```cmd
.venv\Scripts\python.exe -X utf8 inspect_schema.py > schema_after.json
.venv\Scripts\python.exe check_db.py
```

schema_after.json에서 v5_1_foundation_columns_match가 true인지 확인한다.
before/after의 기존 6개 테이블 row_counts가 동일해야 한다. user_consents는 새 테이블이므로 0이다.
check_db.py에는 기존 study_rpg / study_rpg_app과 같은 MATH UUID / 수학이 표시돼야 한다.

## 5. FastAPI 실행 및 개발용 조회

기존 requirements.txt로 이미 설치한 환경을 그대로 사용한다. 필요하면 다음 명령으로 설치한다.

```cmd
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

http://127.0.0.1:8000/docs 에서 개발용 사전 조회 3개를 테스트한다.

| GET 경로 | 응답 |
| --- | --- |
| /dev/catalog/subjects | items에 subjectId UUID / code / name |
| /dev/catalog/subjects/{subject_id}/units | items에 unitId / subjectId / code / name / parentUnitId / sortOrder |
| /dev/catalog/units/{unit_id}/concepts | items에 conceptId **코드 문자열** / unitId / name / description |

첫 조회에서 얻은 subjectId를 두 번째 조회에 넣는다. 단원 미등록이면 items: []가 정상이다.
실제 단원 등록 후 나온 unitId를 세 번째 조회에 넣는다. 과목 code인 MATH를 subject_id에 넣지 않는다.
잘못된 UUID는 422, 없는/비활성 과목·단원은 404다. SQL 값은 매개변수로 전달한다.
단원 목록은 평면 구조다. 계층은 parentUnitId로 표현하고 순서는 sortOrder / code 순이다.
단원 등록 기능을 만들 때 부모 과목 일치·순환·활성 부모를 검증해야 한다.

기존 /health, /health/db, /dev/subjects도 유지한다. /health는 DB 접속 검사 대신 쓸 수 없다.
이번 /dev/catalog 응답과 오류 형식은 **개발용**이다. 미정인 본 서비스 API 계약을 대신 확정하지 않는다.
공용 사전만 조회하며 로그인/사용자 파일/필기/평가 데이터는 노출하지 않는다.

## 6. 선택: HTTP 계약 테스트

실제 FastAPI와 TestClient를 사용하는 경계 테스트다. DB는 테스트용 연결 대역으로 대체한다.
UUID 422, 존재하지 않는 부모 404, 빈 목록, 외부 conceptId 코드, DB 없이 health 응답을 검사한다.

```cmd
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

이 테스트는 실제 PostgreSQL의 DDL/FK/권한/동시성 검증을 대체하지 않는다.

## 구현 범위와 다음 단계

현재 작업은 **기본 7개 테이블 이관 + 공용 사전 조회**다. 첨부 문서 전체 구현 완료가 아니다.
평가 전체/부분의 시점·범위, 인증 제공자, 정식 API 계약을 별도로 결정한다.
EXP/LEVEL/RATING 정책·임의 계산식·실제 해금·스테이지·독립 전투 스탯·실시간 AI 문항 생성은 구현하지 않는다.
복습 문항은 합의된 기출 또는 미리 생성·검수·등록한 AI 문항 경로로 구현한다.

다음 단계는 실제 대상 단원·개념 등록 → 인증 제공자/동의 흐름 결정 → DB 소유자와 앱 역할 분리 →
노트·페이지·필기 버전 및 파일 저장/재개다. 사용자 데이터 쓰기 전 역할/권한 분리를 적용한다.
현재 study_rpg_app이 기반 테이블 소유자인 상태는 로컬 최초 설정에 한정되며
v5.1 5.3의 최종 운영 역할 분리는 아직 충족하지 않는다. 이번 SQL은 접속 계정/역할을 변경하지 않는다.

검증 기록: 작성 환경에서 Python 문법과 명세 컬럼 대조 및 ZIP 검증을 수행했다.
작성 환경에 FastAPI/Psycopg/PostgreSQL이 없고 패키지 설치가 되지 않아 HTTP/SQL 실행 테스트는 수행하지 못했다.
사용자의 Windows/PostgreSQL에서 2~6단계를 실행해 검증해야 한다.

참고: https://www.postgresql.org/docs/16/sql-altertable.html · https://fastapi.tiangolo.com/tutorial/extra-data-types/
