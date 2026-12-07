# 승준 담당 서버 현황 · 2026-10-28

2026-11-03 추가 작업: [문항별 상세 첨삭 연결](README_DETAILED_FEEDBACK.md). 아래 표는 기존 통합 단계 기록이며, 새 결과 조회에는 011 이관이 추가로 필요하다.

현재 목표는 정상 PDF 제출·전사·학생 확인·평가 결과 저장을 지원하는 프로토타입이다. 서버 엔드포인트는 코드와 격리 테스트로 확인하며, Flutter의 실제 HTTP 연결은 앱·서버 수정이 끝난 뒤 진행한다. AWS 배포·실제 키 호출·운영 DB 적용 완료를 뜻하지 않는다.

| 번호 | 현재 결과 | 남은 범위 |
|---|---|---|
| S1 | 009·010 SQL 및 최소 부모 스텁 위 관련 실제 DDL 검사 준비 | 운영과 같은 DB 복원본 검증, AWS 적용 |
| S2 | AI_20261027과 기존 W4 계약을 분리해 검증 | 실제 제공자 결과 확인 |
| S3 | save_transcription/read_transcription 확장. 01 전체 JSON, role·roleEvidence·bbox, checkItems·finalSelection, 수정 버전·확인 기록 보존 | 앱 표시 연결 |
| S4 | 유효한 lease를 가진 워커의 정상 완료 문항을 원자적으로 저장. 문항별 실패 저장·자동 재시도는 프로토타입에서 제외 | 아래 후속 실패 설계 |
| S5 | evaluate 요청 202·QUEUED 접수, 같은 요청의 중복 실행 방지 | 앱 호출 연결, 운영 실행 검증 |
| S6 | PDF 원본 읽기→전사→필요 시 확인 대기→문항별 정상 평가·저장. learning_units 조회 오류 수정 | 실패 처리 후속 설계, AWS 상시 워커 |
| S7 | stage TRANSCRIBING/WAITING_CONFIRM/EVALUATING/null 계산. 총 문항 수와 완료 수 구분 | 앱 polling 연결 |
| S8 | version·edits·answers 확인, 새 USER_EDIT 버전과 평가 작업을 함께 저장. 동일 확인 재전송 재사용, 오래된 버전 거부 | 앱 확인 화면 연결 |
| S9 | 정답 입력 기능 제외 | 없음 |
| S10 | .env/환경변수의 키·선택적 workspace ID를 AI 클라이언트에 명시적으로 전달 | 실제 키 설정·호출 검증 |
| S11 | requirements-worker.txt 준비 | 전체 수정 완료 후 AWS에서 설치 |
| S12 | policy_versions·exp_ledger·user_growth 저장 테이블만 있음 | 공식 확정 후 지급 함수·일일 상한·누적 갱신·보상 조회 연결 |
| S13 | /dev·localhost 가드 유지 | 없음 |
| S14 | 새 계약과 문항별 최신 결과 집계 | UNIT_NOT_SPECIFIED 별도 표시 |
| S15 | 소유권 조건은 있으나 현재 공통 개발 사용자 사용 | 정식 로그인 세션과 사용자별 기록 분리 |
| S16 | 확인용 JPEG/PNG 및 DB 참조 저장. 소유권을 검사하는 쪽 이미지 경로 제공 | AWS 공용 저장 경로·앱 이미지 표시·실제 PDF 확인 |

## S4 실패 처리 · 후속 설계만 유지

프로토타입의 save_item_attempt는 COMPLETED만 받는다. FAILED/REJECTED 문항 JSON을 결과 테이블에 넣거나 attempt+1로 자동 재호출하지 않는다. 이미 완료한 다른 문항은 보존한다. 모듈이 정상 완료 결과를 주지 않거나 예외가 나면 processing_jobs를 FAILED로 닫고 lease를 해제하는 최소 처리는 유지한다. 실패를 성공으로 표시하거나 RUNNING을 계속 남겨 두지 않기 위한 처리이며, 실패 복구 기능의 구현 완료를 뜻하지 않는다. 중단된 워커의 만료 lease 회수는 정상 처리의 복구 수단으로 유지한다.

후속 구현 시 다음을 결정한다.

- 문항별 FAILED/REJECTED와 전체 전사 실패를 evaluation_job_outcomes 또는 별도 전체 작업 실패 기록에 보존하는 계약
- FAILED만 재시도할지, 최대 횟수·지연·제공자 제한·사용자 재요청 정책
- (job_id,item_index,attempt_no)와 UUIDv5, 전사 버전 고정, 같은 시도 동일 내용 재사용
- REJECTED의 새 제출 안내, 부분 완료 표시, 실패 코드별 앱 문구

009의 상태·시도 칼럼은 기존 데이터 호환과 후속 설계를 위해 보존한다. 기존 W4 수동 결과 가져오기 함수는 후방 호환용이며 이 프로토타입 워커가 호출하지 않는다. AI_MAX_ITEM_ATTEMPTS 설정은 제거했으며 기존 .env에 남아 있어도 사용하지 않는다. 앱 취소·재촬영·네트워크 복구는 이번 연결 범위에 넣지 않는다.

## S10 AI 키 · AWS에 올릴 때 설정

지금은 실제 키를 설정하거나 AWS를 변경하지 않는다. 배포할 때 서버와 같은 디렉터리의 비공개 .env 또는 서비스 환경변수에 다음 이름을 설정한다. 실제 키는 GitHub·채팅·문서에 넣지 않는다. 환경변수가 .env보다 우선한다.

```dotenv
AI_WORKER_ENABLED=false
AI_REPO_PATH=ai_model
AI_MOCK=1
ANTHROPIC_API_KEY=
ANTHROPIC_WORKSPACE_ID=
UPLOAD_STORAGE_DIR=/home/ubuntu/study-stronger-server/storage
```

ANTHROPIC_WORKSPACE_ID는 사용하는 키에 필요할 때만 설정한다. make_worker_client가 키·mock·모델과 workspace ID를 고정된 AI 모듈의 클라이언트에 명시적으로 전달한다. .env가 자동으로 os.environ에 들어간다고 가정하지 않는다. 서버 Python/FastAPI 주소와 별도의 AI HTTP 서버 주소를 만들 필요는 없다.

배포 준비가 끝나면 git submodule update --init --recursive로 모델을 받고 requirements-worker.txt를 설치한다. 처음에는 AI_MOCK=1로 확인한다. 실제 호출 때 AI_WORKER_ENABLED=true, AI_MOCK=0과 키를 설정하고 API 서버와 별도로 python worker.py를 실행한다. 키의 유효성·권한·호출 비용은 실제 실행에서 확인해야 한다. 의존성 설치와 AWS 적용은 S11 후속 단계다.

## S16 쪽 이미지 · 별도 S3 설정은 필요하지 않음

현재 저장 구현은 UPLOAD_STORAGE_DIR 아래 비공개 파일 저장소를 사용한다. PDF 원본은 assets/에, AI 어댑터가 렌더링한 확인용 쪽 이미지는 ai-pages/에 둔다. 파일 자체는 PostgreSQL BLOB가 아니며 DB에 키·해시·MIME·크기·페이지 연결을 저장한다.

API와 워커는 반드시 같은 절대 UPLOAD_STORAGE_DIR과 읽기·쓰기 가능한 서비스 사용자 설정을 사용한다. 서버 서비스를 설정할 때 저장 디렉터리를 먼저 만든다. 현재 단계에 S3 버킷이나 별도 이미지 서버는 필수가 아니다.

GET /api/v1/submissions/{id}/transcription의 pages[].imageUrl은 GET /api/v1/submissions/{id}/pages/{page}/image를 가리킨다. 앱은 기존 개발 접속 헤더로 이미지를 받아 표시하고 0~1 비율 bbox를 적용한다. 공개 정적 폴더로 노출하지 않는다. 현재 인증은 공통 개발 사용자이므로 실제 사용자 간 분리는 S15가 완료되어야 한다.

## S12 EXP 지급 구조 확인

| 구성 | 현재 DB 구조 | 아직 없는 실행 기능 |
|---|---|---|
| policy_versions | EXP/LEVEL/REVIEW, 정책 버전·DRAFT/ACTIVE/RETIRED·parameters JSON | 지급 시 적용 정책 선택·검증 |
| exp_ledger | 평가 결과 참조, event_key, 계산/지급 EXP, 계산 입력, 보상 날짜 | 지급 함수·보상 상태 처리·일일 합계 제한 |
| 중복 방지 | UNIQUE(owner_id,event_key), granted_exp<=calculated_exp | 같은 이벤트에 같은 키를 만드는 서비스와 트랜잭션 연결 |
| user_growth | total_exp·level_no·level_policy_id | 원장 지급과 누적 EXP·레벨의 원자적 갱신 |

EXP 지급 구조는 테이블 기반만 준비된 상태다. 일일 100 EXP 상한은 아직 코드에 적용하지 않았고, 지급·누적 갱신 서비스나 지급 API도 없다. 공식과 제출 단위 합산 방식이 확정되기 전까지 reward는 NOT_APPLIED, totalExp=null을 유지한다. 이번 수정에서 공식을 임의로 넣거나 보상을 지급하지 않는다.
