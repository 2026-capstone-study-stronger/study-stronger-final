# 009 · 문항별 평가 결과 저장 구조

기준: 서버 008 / integration `68c686fc`의 009 v2 / AI `32753fa9`의 `AI_20261027` 계약. 009는 integration 초안을 기반으로 작업·문항·시도의 연결, 전사 버전 고정, 권한을 보완했다.

## 범위와 현재 상태

- 하나의 평가 작업에서 여러 정상 완료 문항의 결과를 저장한다. 실패 결과 저장·자동 재시도는 프로토타입에서 제외하고 [후속 설계](README_SERVER_STATUS.md)에만 남긴다.
- 기존 `LEGACY_007`, `W4_20261026`의 작업당 한 결과 제약과 기존 데이터를 보존한다.
- AI 3단계 전사/평가/LLM JSON은 계약 버전을 명시하여 검증한다. 정상 완료 결과만 워커 전용 함수로 저장한다.
- 워커·요청·전사·학생 확인·결과 API 연결은 후속 010과 함께 구현했다. [전체 실행 안내](README_AI_PIPELINE.md)를 따른다. 009 적용만으로 AI 평가가 자동 실행되지는 않는다.
- 10/28 팀 결정에 따라 정답 입력 테이블은 제외했다. 운영 평가는 `answer_keys=None`으로 호출한다.

## 문항과 시도 식별

| 값 | 의미 |
|---|---|
| `job_id` | 같은 전사 버전을 바탕으로 수행하는 평가 작업 |
| `transcription_version_id` | 작업 생성 시 고정한 실제 전사 버전. 수정된 전사로 재평가하면 새 작업을 만든다. |
| `item_index` / `itemIndex` | 고정된 전사 `items`의 0부터 시작하는 순서. 표시용 `itemLabel`이 비거나 중복돼도 구분된다. |
| `attempt_no` / `attemptNo` | 같은 작업·문항에서 저장된 평가 시도 번호. 프로토타입은 1. 후속 재시도 설계를 위해 칼럼을 보존한다. |
| `evaluationId` | AI 어댑터와 동일한 UUIDv5(`jobId:attemptNo:itemIndex`). 같은 시도는 항상 같은 ID다. |

결과와 outcome의 고유 키는 `(job_id, item_index, attempt_no)`다. 같은 키와 같은 payload·LLM 원본을 다시 저장하면 기존 결과를 반환한다. 내용이 다르면 `ATTEMPT_CONFLICT`다. 프로토타입에서는 실패 결과와 다음 시도를 저장하지 않는다. 새 평가가 필요하면 새 작업을 만든다. 호출 도중 결과가 저장되지 않았다면 같은 시도 번호로 다시 수행한다.

`processing_jobs.attempt_count`는 워커의 **lease 획득 횟수**이고, `attempt_no`는 **문항별로 저장된 결과 시도**다. 두 값을 혼용하지 않는다. 실패 문항의 다음 시도 호출·저장 방식은 후속 설계다.

`read_latest_item_attempts(connection, owner_id, job_id)`는 문항별 가장 큰 시도 번호의 결과를 반환한다. 최신 시도가 실패라면 예전 성공으로 대체하지 않는다. 이 함수의 결과는 010 파이프라인의 HTTP 결과 묶음에도 사용한다.

## 워커에서 사용할 함수

`worker_evaluation_storage.save_item_attempt`는 `EVALUATION` 작업의 소유자와 유효한 lease를 확인한다. 작업에 `transcription_id`와 `transcription_version_id`를 함께 고정해야 하며, 완료 결과의 전사 ID·버전, 문항 순서, 근거 블록, 개념 코드와 JSON 계약을 검사한다. 완료 결과와 평가 항목·오류·개념·outcome은 같은 트랜잭션에 저장한다. 항목별 결과 저장은 작업 자체를 완료하지 않는다.

```python
from worker_evaluation_storage import save_item_attempt, read_latest_item_attempts

# AI 어댑터의 run_evaluation()이 반환한 result 1건을 신뢰된 워커에서 처리한다.
saved = save_item_attempt(
    connection, owner_id, job_id, lease_token,
    item_index=result['itemIndex'], attempt_no=result['attemptNo'],
    payload=result['evaluation'], raw_output=result['rawOutput'],
)
latest = read_latest_item_attempts(connection, owner_id, job_id)
```

후속 실패 계약은 `rawOutput=None`, null `evaluation`, 오류를 포함하는 형식으로 문서에 보존한다. 현재 `save_item_attempt`는 FAILED/REJECTED를 거부한다. API 사용자가 임의 점수를 직접 저장할 HTTP 경로는 추가하지 않는다. 문항이 없는 전체 전사 실패는 010 워커가 processing_jobs의 오류 코드로 저장한다.

## 적용과 검증

1. 실제 008 적용 여부, 테이블 제약과 `study_rpg_owner`·`study_rpg_app` 권한을 확인한다. DB와 `storage/`를 별도로 백업한다.
2. DB와 같은 PostgreSQL 주요 버전의 **별도 빈 테스트 DB**에서 먼저 검증한다. 009는 기존 `job_id UNIQUE`가 예상과 다르면 중단하고 트랜잭션을 롤백한다. 정상 적용된 009를 반복 실행하지 않는다.
3. 테스트 성공 후 실제 적용은 008 안내와 같은 관리자 계정에서 수행한다. 적용 중 오류가 나면 `ROLLBACK;`을 실행하고 첫 오류를 확인한다. 실제 운영 환경에는 배포·적용하지 않은 변경이다.

일반 테스트:

```bash
python -m unittest discover -s tests -v
```

009 DB 테스트는 **빈 격리 DB**에서만 명시적으로 활성화한다. DB 이름은 `test_*` 또는 `*_test`여야 하며, 최소 001~006 스텁 위에 저장소의 실제 007·008 관련 DDL과 009를 적용한다. 테스트 계정에는 테스트 DB의 객체와 시험용 역할을 만들 권한이 필요하다.

```bash
RUN_EVAL_ATTEMPT_DB_TESTS=1 \
TEST_EVAL_ATTEMPTS_DSN='host=127.0.0.1 dbname=test_eval_attempts user=postgres' \
python -m unittest discover -s tests -p test_worker_evaluation_storage.py -v
```

AI 저장소와 의존성이 별도로 준비되면 `TEST_AI_REPO=/path/to/study-stronger-ai`를 추가해 `AI_MOCK=1` 어댑터의 실제 출력 저장도 검사한다. AWS DB나 실제 사용자 데이터에는 이 테스트를 실행하지 않는다.
