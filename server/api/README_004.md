# DB 권한 분리 — 로그인 회원 저장 전 준비

이 문서는 이전 SELECT 전용 단계 안내다. 현재 파일·학습 세션 단계에서는
README_STORAGE.md와 005_local_files_sessions.sql을 사용한다. 005 이후에는
004 또는 verify_db_roles.py를 다시 실행하지 않는다.

Flutter는 현재 Figma 와이어프레임 단계입니다. Google·Kakao 설정값 입력은 완료했지만,
실제 앱 로그인·ID 토큰 발급·회원 저장·로그인 상태 유지는 아직 연결되지 않았습니다.
프런트엔드를 기다리는 동안 DB를 관리하는 역할과 FastAPI가 사용하는 역할을 분리합니다.
최신 DB 명세 v5.1 5.3의 앱 역할 제한을 현재 7개 기반 테이블에 적용합니다.

| 역할 | 용도 | 이번 단계 권한 |
| --- | --- | --- |
| `postgres` | 로컬 관리·이관 실행 | 관리 작업용, FastAPI 접속에 사용하지 않음 |
| `study_rpg_owner` | DB·public 스키마·기반 테이블 소유 | 새 NOLOGIN 역할, 직접 로그인하지 않음 |
| `study_rpg_app` | 기존 FastAPI 접속 | DB 접속·public 사용·기반 7개 테이블 SELECT |

현재 서버는 조회 기능만 구현되어 있습니다. 회원 저장 기능의 이관에서 필요한
INSERT/UPDATE 권한을 추가합니다. 명세의 상태 테이블을 영구적으로 읽기 전용으로
고정하는 정책이 아닙니다. 향후 불변 이력과 수정 가능한 상태의 권한을 구분합니다.

## 1. 파일 복사

압축 안의 `study_rpg_backend` 폴더 내용을 기존 프로젝트 폴더로 복사합니다.

```text
C:\Users\dltmd\source\repos\study_rpg_backend
```

추가 파일은 `verify_db_roles.py`, `sql/004_separate_db_roles.sql`, 이 안내입니다.
기존 `main.py`, `database.py`, `.env`는 교체하지 않습니다. 추가 패키지 설치도 필요 없습니다.

## 2. 현재 권한 확인 — Windows CMD

기존 서버를 실행 중이면 `Ctrl+C`로 종료합니다. 프로젝트 폴더의 CMD에서 실행합니다.

```bat
.venv\Scripts\python.exe -X utf8 verify_db_roles.py
```

`status: needs_setup`은 권한 분리가 아직 적용되지 않았거나 조건이 맞지 않는다는 뜻입니다.
`checks`에서 어떤 조건이 `false`인지 확인할 수 있습니다. 비밀번호·사용자 행·토큰은 출력하지 않습니다.
이미 `status: ok`라면 다음 SQL은 생략하고 연결 확인으로 넘어갑니다.

## 3. 백업과 관리자 연결

pgAdmin에서 기존 `study_rpg` DB를 백업합니다. 예를 들어 백업 파일은 다음 경로에 저장합니다.

```text
C:\Users\dltmd\Downloads\study_rpg_before_roles.backup
```

이 SQL은 **study_rpg DB에 postgres 관리자 계정으로 접속한 쿼리 도구**에서 실행해야 합니다.
앱 계정 연결에서는 실행할 수 없습니다. 기존 앱 연결과 별도로 같은 로컬 서버에
Username이 `postgres`인 관리자 연결을 등록하거나 선택합니다. 해당 연결에서
Databases → study_rpg를 선택하고 Query Tool을 엽니다.

먼저 아래 SQL만 실행하여 DB와 현재 계정을 확인합니다.

```sql
SELECT current_database(), current_user;
```

기대 결과는 `study_rpg`, `postgres`입니다.
서버 접속에 입력하는 비밀번호는 본인이 PostgreSQL 설치 때 정한 관리자 비밀번호입니다.
FastAPI의 `.env`는 계속 `DB_USER=study_rpg_app`을 사용합니다.

## 4. 권한 SQL 실행

VS Code에서 `sql/004_separate_db_roles.sql`을 열고 내용 전체를 복사합니다.
위에서 DB·계정을 확인한 쿼리 도구의 편집창에 붙여 넣고 전체를 실행합니다.
다른 SQL과 혼합하지 않고 이 파일만 실행합니다.

SQL은 현재 기반 7개 테이블과 일반 로컬 앱 역할인지 검사합니다. 앱에 다른 역할의 멤버십이
있거나, 추가 테이블·뷰·시퀀스 등이 있거나, 예상과 다른 테이블 소유자/RLS 설정이면 중단합니다.
예외를 무시하거나 체크를 삭제해서 진행하지 말고 실제 상태를 확인합니다.

성공하면 마지막 결과의 `status`가 `ok`입니다. 이미 적용한 뒤 같은 상태에서 다시 실행해도 됩니다.

오류가 나서 트랜잭션 중지 메시지가 이어지면 별도로 다음 SQL을 실행합니다.

```sql
ROLLBACK;
```

처음 발생한 오류를 확인한 뒤 수정합니다. 실패한 이관의 부분 변경은 커밋하지 않습니다.

이번 SQL은 데이터 행·테이블 컬럼·UUID·비밀번호를 바꾸지 않습니다. DB/public/7개 테이블의
소유자를 변경하고 현재 단계에 필요한 조회 권한만 부여합니다. 앱 계정이나 PUBLIC의
기존 컬럼 단위 쓰기 권한도 정리합니다. DB의 CREATE·TEMPORARY, public의 CREATE를
앱과 PUBLIC에 허용하지 않습니다. 다른 DB의 소유권을 일괄 변경하지 않습니다.

**이후 테이블 생성·교육과정 seed 등 관리 SQL은 postgres 관리자 연결에서 실행합니다.**
FastAPI는 계속 앱 계정으로 조회합니다. 새 테이블의 앱 권한은 각 이관에서 명시적으로 추가합니다.

## 5. 앱 연결로 결과 확인

CMD에서 실행합니다.

```bat
.venv\Scripts\python.exe -X utf8 verify_db_roles.py
.venv\Scripts\python.exe check_db.py
.venv\Scripts\python.exe -X utf8 verify_curriculum.py
```

기대 결과:

- 권한 확인: `status: ok`, `checks`가 모두 `true`.
- DB 연결: `study_rpg`, `study_rpg_app`, 수학 과목 조회 정상.
- 교육과정 확인: `courses: 7`, `majorUnits: 22`, `learningUnits: 29`, `concepts: 120` seed 범위 일치.

권한 확인 스크립트는 시스템 카탈로그와 유효 권한만 읽습니다.
금지된 ALTER/DROP/TRUNCATE를 사용자의 DB에 시험 실행하지 않습니다.

## 다음 단계

권한 확인이 통과하면 검증된 `(provider, provider_subject)`와 `auth_identities`·`users`를
연결하는 회원 기능을 구현합니다. 신규 사용자는 PENDING으로 시작하고, 필수 동의·연령
처리 계약에 따라 ACTIVE로 전환합니다. 자체 refresh-token 발급 여부는 이전 API 확장안을
확정된 계약으로 간주하지 않고 최신 DB 범위와 맞춥니다.

프런트엔드에는 같은 Google 웹 클라이언트 ID와 Kakao 네이티브 앱 키, Android/iOS 프로젝트의
실제 플랫폼 설정이 필요합니다. Google의 Android 패키지명·서명 SHA-1과 Kakao의 패키지명·키 해시
등은 실제 Flutter 프로젝트와 빌드 환경의 값으로 등록합니다. 임의의 샘플 값을 등록하지 않습니다.

## 참고

격리된 PostgreSQL 18.3 엔진(PGlite 0.5.8)에서 다음을 확인했습니다.

- 현재 스키마와 교육과정 fixture의 모든 행 보존, 반복 적용.
- 앱의 7개 테이블 조회 성공과 9가지 DDL·쓰기·임시 테이블 생성 차단.
- 기존 컬럼 단위/PUBLIC 쓰기 권한 정리, UPDATE 권한 재부여 실패.
- 잘못된 DB·앱 계정 실행·추가 객체·기존 역할 멤버십 감지.
- 이관 중간 오류 시 DB 소유권·ACL·새 역할까지 전체 롤백.
- 확인 도구의 실제 SQL을 실행한 결과로 적용 전 `needs_setup`, 적용 후 모든 검사 `true` 확인.

PGlite는 단일 백엔드 환경이므로 네이티브 접속 인증과 실제 SET ROLE 명령의 차단은
이 환경에서 검증하지 않았습니다. 앱의 소유자 역할 SET 멤버십 부재는 `pg_has_role`로 확인했습니다.
사용자 PC의 PostgreSQL 18.6 적용 결과는 위 확인 명령으로 따로 검사해야 합니다.

- [PostgreSQL 18 권한과 소유권](https://www.postgresql.org/docs/18/ddl-priv.html)
- [PostgreSQL 18 역할 멤버십](https://www.postgresql.org/docs/18/role-membership.html)
