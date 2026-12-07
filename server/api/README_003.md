# 고등수학 2022 초기 사전 등록

기존에 합의한 7개 과정 전체를 등록한다. 현재 MVP v5.1 기반 테이블과 개발용 조회 API를 그대로 사용한다.

| 과정 | 대단원 | 초기 개념 |
| --- | ---: | ---: |
| 공통수학1 | 4 | 24 |
| 공통수학2 | 3 | 18 |
| 대수 | 3 | 20 |
| 미적분Ⅰ | 3 | 17 |
| 확률과 통계 | 3 | 15 |
| 미적분Ⅱ | 3 | 15 |
| 기하 | 3 | 11 |
| 합계 | 22 | 120 |

`learning_units`에는 과정 7개 + 대단원 22개 = 29개가 들어간다.
`concepts`에는 대단원별 초기 핵심 개념 120개가 들어간다.

## 등록 구조

- 과목: 기존 `subjects`의 `MATH` 행을 사용한다.
- 과정: `learning_units`의 루트 행으로 저장한다. 예: 공통수학1.
- 대단원: 과정의 자식으로 저장한다. 예: 다항식.
- 개념: 해당 대단원의 `concepts`에 저장한다. 예: 나머지정리.

관계는 기존 `parent_unit_id`로 표현한다. `node_kind` 또는 새 테이블/칼럼은 추가하지 않는다.
이 계층은 교과 사전 구조다. 과정별 전투력 집계/평가 대상/종합 전투력 노드의 정책은 이번 등록으로 결정되지 않는다.

과정 코드는 `MATH-2022-CM1`, 대단원 코드는 `MATH-2022-CM1-POLY`,
개념 코드는 `MATH-2022-CM1-POLY-001`처럼 교육과정 연도를 포함한다.
현재 명세에 없는 `curriculum_version` 칼럼을 추가하지 않고 코드로 구분한다.
`conceptId`는 서비스 고정 코드이며, 공식 성취기준 번호와 별개다.
향후 다른 교육과정을 등록할 때는 다른 연도의 코드를 사용한다.

개념 이름과 분할은 서비스 운영을 위한 초기 분류다. 교과서별 중단원명이나 모든 풀이 유형을 확정한 목록은 아니다.
교과서 중단원은 확인 후 확장하며, 등록된 개념 코드는 문제·기록에서 사용하기 시작한 뒤 다른 의미로 재사용하지 않는다.
같은 이름의 개념도 과정에 따라 범위가 다를 수 있어 과정별로 코드가 다르다.

이 파일은 공통수학1·2, 대수, 미적분Ⅰ·Ⅱ, 확률과 통계, 기하를 포함한다.
경제 수학·인공지능 수학·직무 수학 등은 기존 합의의 MVP 범위 밖이다.
PDF 원본·페이지·문제·사용자 학습 기록은 이 파일에서 등록하지 않는다.

## 1. 파일 복사

압축을 풀고 압축 안 `study_rpg_backend` 폴더의 **내용**을 아래 기존 프로젝트 폴더로 복사한다.

```text
C:\Users\dltmd\source\repos\study_rpg_backend
```

최종 파일 위치는 다음과 같아야 한다.

```text
study_rpg_backend\sql\003_highschool_math_2022.sql
study_rpg_backend\data\highschool_math_2022.json
study_rpg_backend\data\highschool_math_2022.csv
study_rpg_backend\verify_curriculum.py
study_rpg_backend\README_003.md
```

폴더 안에 같은 이름의 `study_rpg_backend` 폴더를 한 번 더 만들지 않는다.
이번 압축에는 `.env`, `.venv`, 기존 `main.py`와 `database.py`가 없으므로 기존 설치에 추가한다.
새 패키지 설치는 필요 없다. 이전 `002_foundation_v5_1.sql` 적용 완료 상태가 전제다.

## 2. pgAdmin에서 등록

1. 왼쪽 트리에서 `study_rpg` 데이터베이스를 선택하고 Query Tool을 연다.
2. VS Code에서 `sql/003_highschool_math_2022.sql`을 연다.
3. SQL 파일 내용 전체를 `Ctrl+A`, `Ctrl+C`로 복사한다.
4. Query Tool의 SQL 입력 영역에 `Ctrl+V`로 붙여 넣는다.
5. Query Tool에서 `Ctrl+A` 후 `F5`로 **파일 전체를 한 번에 실행**한다.

결과 표에 7개 과정이 나오고, Messages 탭에 `검증 완료`가 보여야 한다.
기존 다른 데이터가 없는 지금 상태에서는 총 단원 29개, 개념 120개가 된다.

SQL은 한 트랜잭션에서 등록과 검증을 처리한다. 기존 UUID를 변경하거나 기존 행을 삭제/갱신하지 않는다.
같은 SQL을 재실행해도 같은 코드가 중복 등록되지 않고 UUID가 유지된다.
같은 코드의 이름·부모·순서·활성 상태 또는 개념 내용이 이미 달라졌다면, 덮어쓰지 않고 중단한다.
다른 교육과정/새 코드의 추가 데이터는 허용한다.

오류가 났다면 우선 Query Tool에서 다음 한 줄만 실행해서 중지된 트랜잭션을 끝낸다.

```sql
ROLLBACK;
```

그다음 Messages의 **처음 발생한 오류**를 확인한다. `25P02`는 앞선 오류의 결과다.
기존 내용과 충돌했다는 오류는 UUID를 보존하기 위한 검사이므로 행을 지우지 말고 해당 메시지를 전달한다.

## 3. CMD에서 DB 확인

기존 프로젝트 터미널에서 실행한다.

```bat
.venv\Scripts\python.exe -X utf8 verify_curriculum.py
```

이 스크립트는 읽기 전용이며 DB를 변경하지 않는다.
JSON 사전과 DB의 코드·이름·부모·순서·활성 상태·개념 내용을 비교한다.
성공 시 `status: ok`, `learningUnits: 29`, `concepts: 120`과 실제 다항식 단원의 UUID,
그리고 개념 조회용 `conceptsUrl`을 출력한다. 다른 교육과정의 추가 행은 허용한다.

## 4. API에서 확인

서버가 꺼져 있다면 다음 명령을 실행한다.

```bat
.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

기존 과목 UUID로 단원 목록을 확인한다.

```text
http://127.0.0.1:8000/dev/catalog/subjects/07cdbb44-09c1-48c1-828e-90ea1584f6b9/units
```

현재 API는 과정과 대단원을 포함한 평면 목록 29개를 반환한다.
`parentUnitId: null`인 행은 과정이며, 대단원의 `parentUnitId`는 과정 UUID다.
개념은 대단원에 직접 연결한다. 과정 UUID로 개념을 조회하면 빈 목록이 나오는 것이 정상이다.

`verify_curriculum.py`가 출력한 `conceptsUrl`을 브라우저에서 열면 다항식의 개념 5개가 보여야 한다.
개념 응답의 `conceptId`는 `MATH-2022-CM1-POLY-001` 같은 문자열이다.
`/dev/catalog/...`는 지금의 개발용 조회 경로이며, 정식 API 계약은 이후 단계에서 구현한다.

## 자료와 검증 범위

- [교육부 2022-33호 공표 안내](https://www.moe.go.kr/boardCnts/viewRenew.do?boardID=141&boardSeq=93458&lev=0&m=040401&opType=N)
- [경기도교육청 2022 과목 선택 안내자료](https://www.goe.go.kr/resource/old/BBSMSTR_000000030136/BBS_202404250409254370.pdf): 공통수학1·2, 대수, 미적분Ⅰ·Ⅱ, 확률과 통계, 기하의 내용 체계 대조.
- [경기도교육청 과목 안내](https://more.goe.go.kr/hagjeomje/subList/30300002205)
- 교육부 원저작의 수학과 교육과정 [별책8] 공개 재게시본 및 EBS 2022 강의 목록: 개념 범위 대조. 구체적인 링크는 JSON의 `sources`에 포함했다.

2022 기하의 벡터 영역은 평면과 공간을 포함하며, 공간도형과 공간좌표 다음에 벡터 영역을 배치했다.
확률과 통계에는 모비율과 추정 항목을 포함했다.
자료의 설명문·문제·해설 전문은 복사하지 않았다.

생성 과정에서 코드 중복, 길이, 부모 참조, 과정·대단원 관계, 대단원별 개념 존재, JSON/CSV/SQL 데이터 일치를 정적으로 검사했다.
이 작업 환경에는 PostgreSQL 및 psycopg가 없어 SQL의 실제 실행과 DB/API 통합 검증은 수행하지 못했다.
실제 적용 결과는 위 CMD 확인과 API 조회로 검증한다.
