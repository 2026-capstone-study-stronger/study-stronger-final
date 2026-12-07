# 기출·성취기준·개념 연결의 서버 통합

서버 브랜치: `codex/curriculum-question-import`. 기존 실행 커밋 `c4ceaab` 위에 통합한다.
원본 통합은 [prototype PR #1](https://github.com/2026-capstone-study-stronger/study-stronger-prototype/pull/1)의
`feat/curriculum-question-integration@4a783f5`이며, 이 서버에는 필요한 적재·매핑·조회 코드만 가져왔다.
기존 001~010을 다시 실행하거나 빈 DB로 초기화하지 않는다.

## 첨부물과 기존 서버의 차이

| 첨부물 | 비교 결과 및 처리 |
| --- | --- |
| 인지환 기출 수집본 | v0.3의 23개 입력 필드, 수집·검수 근거, 이미지 순서, 공유 해설, 원본 PDF를 보존한다. 기존 입력기에서 누락되던 필드는 011로 추가한다. |
| 전범위 학습자료 | 20과목·70대단원·359성취기준·963개 참고 개념·70개 가이드. 기존 120개 서비스 개념의 코드·UUID를 유지하고 별도 스키마에 저장한다. |
| 문항개념 자동연결 v1 | 기존 프로토타입의 PostgreSQL 통합 코드를 재사용한다. 출처의 ACTIVE/DRAFT와 문항·참고자료 매핑의 CANDIDATE/CONFIRMED 상태를 구분한다. |
| 902문항 SQLite 검증본 | 운영 DB 대신 사용할 파일이 아니라 대조 기준이다. 문항·검수·수집 근거·자산 manifest·자산 순서·개념 후보를 PostgreSQL 결과와 비교한다. |
| AI파트 | 피드백 예시 42개는 AI `6d3cea1`의 `07_feedback_result` 계약을 모두 통과했다. 실제 서버 제출·작업 식별자가 없어 학생 평가 기록에 삽입하지 않는다. 현재 AI submodule은 `32753fa`이며 상세 피드백 실행 연결은 별도 작업이다. |

학습자료의 `curriculum.json`과 `seed_postgresql.sql`은 원본 프로토타입 브랜치와 Git blob 해시가 일치한다.
첨부 문서에 적힌 작업 지시·과거 배포 상태는 참고자료로만 사용했다.

## 데이터와 권한

- 011: 원본 입력·검수·정답률 출처·유형·오개념·전사/제공 상태, 자산 다대다 관계, 입력 묶음의 근거.
- 012: `question_mapping` 스키마, 신규 버전 outbox, 검수 이력, 확정 연결 조회 뷰.
- `math_knowledge_2022`: 공식 성취기준과 자체 학습목표·가이드. 원본 seed는 신규 스키마에서만 실행한다. 설치 후 체크섬이 달라지면 중단한다.
- `public.collection_schema_migrations`: 적용 파일의 SHA-256. 기존 설치를 생략하고 변경된 SQL의 재사용을 거절한다.
- 기출 자산은 `PRIVATE`이고, 로그인 연결이 없는 `DISABLED` 보관 전용 사용자(`02ebe03c-5ea9-59a7-b4fb-394133e6c2f7`)가 소유한다. 기존 PRIVATE 파일의 소유권 제약은 변경하지 않는다.
- 앱 계정은 학습자료·매핑을 읽기만 한다. 관리자 입력·매핑 승인 HTTP 경로는 장착하지 않는다.
- 기존 `/dev/*` 접근 제한에 `/dev/curriculum`을 포함한다. 기출 목록·단일 조회·문제풀이 생성은 최신·ACTIVE·`delivery_ready` 문항만 사용한다.

현재 902문항은 원본 ACTIVE 66개·DRAFT 836개다. 문항 개념 후보는 1,283개, 서비스 개념→학습자료 제안은 40개다.
문항 897개는 전사 대기이고 5개는 TEXT_WITH_IMAGE다. 이미지 입력만으로 제공 준비를 확정하지 않으므로
이번 수집본은 학생용 문제은행에 자동 공개되지 않는다. 2015 문항과 2022 학습자료의 연결은 내용 대응이다.
공식 A~E·자체 목표 L1~L3·산출물 A/B/C를 자동 환산하지 않는다.

## 백업과 복원본 시험

`manage_question_collection.py`는 서버 시작 시 자동 실행되지 않는 관리자 도구다.
로컬 Linux에서는 sudo의 PostgreSQL peer 인증을 사용하고, 파일은 원래 실행한 서버 사용자 권한으로 만든다.
다른 환경에서는 비공개 `COLLECTION_ADMIN_DSN` 환경변수를 사용한다. 비밀번호는 명령 인자·로그에 넣지 않는다.

```bash
TASK_STORAGE=/home/ubuntu/study-stronger-server/storage
TASK_BACKUP=/home/ubuntu/study-stronger-server/backups/collection_before_apply

sudo -n .venv/bin/python manage_question_collection.py --local-admin backup \
  --directory "$TASK_BACKUP" --storage "$TASK_STORAGE"

sudo -n .venv/bin/python manage_question_collection.py --local-admin restore-rehearsal \
  --backup "$TASK_BACKUP" --target collection_rehearsal_review
```

백업 폴더는 새 경로여야 한다. DB custom dump와 행 지문은 동일한 PostgreSQL snapshot을 사용한다.
역할 정의는 비밀번호를 제외해 저장하고, 기존 파일은 별도 tar로 보관한다. 파일 SHA-256·tar 내용·복원 목록을 검사한다.
복원 도구는 `collection_rehearsal_`로 시작하는 새 DB만 만들며 기존 DB를 덮어쓰지 않는다.
파일 저장소도 백업에서 별도 경로로 복원하거나 복사해 시험한다. 운영 파일 경로를 시험 적재에 사용하지 않는다.

## 검증·적재

비공개 수집본의 JSON·문제 이미지·해설 이미지·원본 PDF를 하나의 폴더로 합친다.
`questions_v03_all_902.json`과 이전 ACTIVE/DRAFT 분할 파일을 함께 적재하지 않는다.

```bash
TASK_PRIVATE=/absolute/path/to/private_collection

.venv/bin/python import_questions.py "$TASK_PRIVATE/questions_v03_all_902.json" \
  --inventory "$TASK_PRIVATE/questions_inventory_902.json" \
  --assets-root "$TASK_PRIVATE" --manifest "$TASK_PRIVATE/assets_manifest.json" --check-only

sudo -n .venv/bin/python manage_question_collection.py \
  --database collection_rehearsal_review --local-admin apply \
  --file "$TASK_PRIVATE/questions_v03_all_902.json" \
  --inventory "$TASK_PRIVATE/questions_inventory_902.json" \
  --assets-root "$TASK_PRIVATE" --manifest "$TASK_PRIVATE/assets_manifest.json" \
  --storage /absolute/path/to/rehearsal_storage --backup "$TASK_BACKUP" \
  --sqlite /absolute/path/to/question_collection_902.sqlite \
  --report /absolute/path/to/rehearsal_report.json
```

복원본에서 같은 명령을 별도 프로세스로 두 번 실행해 버전·자산·후보가 재사용되는지 확인한다.
운영 적용 직전에 새 백업을 만들고, 위 명령의 DB·storage·backup·report를 운영 대상으로 바꿔 실행한다.
`apply`는 미적용 이관·학습자료 초기화·문항·자산 메타데이터·매핑·검증을 한 DB 트랜잭션에서 처리한다.
DB 오류는 전체 롤백한다. 파일은 불변 해시 주소로 먼저 복사하므로 실패 시 참조 없는 파일이 남을 수 있으며 재시도에서 재사용한다.
기존 파일·행이 변경되거나 같은 출처/버전에 다른 내용·근거가 들어오면 중단한다.
별도 검증은 같은 인자에서 `apply`를 `verify`로 바꾼다. 적용 성공 후 API 서비스를 재시작한다.

## 이번 검증 범위

PostgreSQL 18.6의 실제 서버 백업 복원본에서 다음을 확인했다.

- 기존 43개 테이블의 155개 행과 기존 파일 3개 보존.
- 전체 902문항 적재·별도 프로세스 재적재, SQLite 대조 일치.
- 자산 경로 1,295개·문항 자산 연결 3,876개·서비스 개념 연결 1,283개 일치.
- 20과목·70대단원·359성취기준·963개 참고 개념·70개 가이드 저장.
- 기존 검사와 실제 PostgreSQL 적재 검사 148개 중 91개 통과, 다른 단계 전용 DB 검사 57개 제외.
- 검수 미완료 이미지 문항의 학생용 조회 차단, 보관 전용 소유자, 기존 PRIVATE 업로드 제약 보존.

실제 실행 보고서와 백업은 Git에서 제외한 `backups/`에 보관한다. 운영 적용 후 결과는
`docs/CURRICULUM_DB_VALIDATION.json`에 민감한 원문 없이 기록한다.
기출 원문·이미지·PDF·입력 JSON·SQLite DB·AI 실행 결과·접속 키는 Git에 포함하지 않는다.

새 AI 호출, 상세 피드백 실행·저장, 개념 후보의 전문가 승인, 이미지/보기 전사와 제공 준비 검수는 이번 DB 적재 검증에 포함하지 않는다.
운영 복구가 필요하면 서비스의 추가 쓰기를 멈추고 백업을 별도 DB·파일 경로에 복원해 검증한 뒤 전환한다.

## 운영 적용 결과

2026-11-04 18:15 KST에 `study_rpg` 적재와 독립 재검증을 완료했다. API를 재시작하고 학습자료 70단원 조회,
기출의 제공 준비 조건, 비공개 자산 소유권, 기존 과목 API를 실제 HTTP 요청으로 확인했다.
백업: `/home/ubuntu/study-stronger-server/backups/collection_live_20261104T091423Z`. 검증 상세는 `CURRICULUM_DB_VALIDATION.json`을 따른다.
