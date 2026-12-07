# 서버의 전사·채점 대기 최적화 · 2026-11-23

## 2026-11-26 통합 실행

테스트 서버의 산출물 워커는 `--queue pipeline`, 분류·회상 워커는 `--queue background`로 실행한다.
각 페이지를 개별 요청으로 전사하며 `AI_TRANSCRIPTION_CONCURRENCY`로 동시 전사 수를 지정한다.
기본값은 2, 범위는 1~4다. 전사 결과는 원본 순서에 맞춰 한 제출로 저장한다.
문항별 채점과 첨삭은 최대 4개씩 병렬 처리하며 완료 문항부터 결과에 표시한다.
작업 점유에서 평가 용량을 계산할 때 PostgreSQL 트랜잭션 잠금으로 직렬화한 뒤 원자적으로 lease를 갱신한다.

## 2026-11-23 초안 검증 기록

기준 서버: main `a781286f2d5012afee03884956fba42b15c10ea5`.
AI 하위 모듈 및 `AI_REVISION`: main과 같은 `3afb98a898622dc9ee4eb43898c89cc976118a44`.

## 처리 방식

문항마다 **채점→DB 저장→개념 학습도 관찰→첨삭**을 끝내고 다음 문항으로 이동한다.
미리 호출하거나 별도 스레드에서 채점하지 않는다. 이전 `AI_ITEM_CONCURRENCY` 값이 남아 있어도 사용하지 않는다.
전사·평가 AI 소스, 프롬프트, 모델, 스키마, 출력 한도, 재시도 규칙, 이미지 전처리는 기존 상태를 사용한다.

## 서버 변경

| 경로 | 변경과 효과 |
|---|---|
| 작업 점유 | 후보 조회·재조회·DB 시간 조회·갱신의 4개 SQL을 원자적 CTE 갱신 1개로 축소. FIFO, SKIP LOCKED, owner 조건, 새 lease, 재점유 시 attempt 증가 유지 |
| DB 연결 | 워커 루프에서 정상 autocommit 연결을 재사용. 빈 큐 폴링과 작업 사이에 새 연결을 만들지 않음. job 트랜잭션은 AI 호출·sleep 전에 종료 |
| 빈 큐 폴링 | 기본 2초→250ms. 작업을 마치면 sleep 없이 다음 작업 확인 |
| 원본 읽기 | 해시 검증 후 다시 읽던 2회 I/O를 1회로 통합. 실제 AI에 전달할 바이트의 크기·SHA256 검증 |
| 확인 화면 쪽 이미지 | 동일 내용 주소 파일이 크기·해시까지 일치하면 재기록/fsync 생략. 없거나 손상되면 기존 원자적 저장으로 복구 |
| 저장 설정 | 쪽 이미지 배치마다 설정을 1회 읽음 |
| 작업 대기 | 산출물 전용 실행과 보조 분류·회상 실행을 분리할 수 있는 실행 옵션·systemd 예시 추가 |
| 시간 측정 | queue_claim, queue_wait, source_read, transcription_adapter, page_image_save, transcription_save, evaluation_adapter, evaluation_save, feedback_adapter, provider, job 유지·추가 |

해시 검증, 원본 경로 가드, 저장의 소유권·lease 검사, 전사 버전 고정, 완료 문항 재사용을 유지한다.
기존 `verified_path`는 다운로드용으로 유지하고 워커에서만 `read_verified_source`를 사용한다.
기존 API·DB 스키마·이관은 바꾸지 않는다.

## 산출물 대기와 보조 작업 분리

```sh
python worker.py --queue pipeline
python worker.py --queue background
```

첫 번째 프로세스는 산출물 전사·채점 작업만 가져온다. 각 문항은 순차 처리한다.
두 번째 프로세스는 기존 학습 내용 분류·능동회상/서술형 회상 작업만 가져온다.
각 큐의 기존 durable lease를 사용한다.
따라서 보조 작업의 Claude 응답이 길어도 산출물 전용 워커의 작업 획득을 막지 않는다.

두 실행은 다른 종류의 작업을 동시에 처리할 수 있다.
단일 산출물의 여러 문항을 동시에 채점하는 기능은 없다.
작업당 AI 요청 수를 늘리거나 추가적인 캐시 준비용 요청을 보내지 않는다.

옵션 없이 `python worker.py`를 실행하면 기존 `all` 모드를 유지한다.
이 모드는 큐가 비면 보조 작업을 처리하므로, 보조 작업 도중 들어온 산출물은 기다릴 수 있다.
분리 효과를 얻으려면 두 전용 실행을 함께 배치한다. pipeline만 실행하면 보조 큐는 소비되지 않는다.
여러 사용자의 산출물이 몰리면 하나의 산출물 워커 안에서의 순차 대기는 남는다.

예시 파일:

- `deploy/lightsail/study-stronger-worker.service.example`: `--queue pipeline`.
- `deploy/lightsail/study-stronger-background-worker.service.example`: `--queue background`.

실제 배포의 서비스 이름·경로·환경을 확인한 뒤 두 예시를 함께 설치한다.
기존 혼합 워커를 종료한 뒤 분리된 서비스를 시작한다. API 재시작이나 DB 이관은 필요하지 않다.
산출물 서비스의 Wants는 보조 서비스를 같이 시작한다.
환경 변경 시 두 서비스가 새 설정을 읽도록 실제 배포 방식에 맞춰 재시작한다.
분리를 되돌릴 때에는 보조 전용 서비스를 종료하고 산출물 서비스를 옵션 없는 all 모드로 실행한다.

## 설정과 측정

```dotenv
AI_POLL_INTERVAL_MS=250
```

범위는 50~10000ms이며 환경변수가 .env보다 우선한다.
DB 연결이 끊어지면 기존처럼 프로세스가 종료되고 서비스 관리자가 재시작한다.

`event=ai_timing` 로그에는 작업 ID, 문항 인덱스, 호출 종류, 시간, 토큰·캐시 사용량, JSON 검증 시도 수만 기록한다.
학생 원문·프롬프트·응답 원문·키는 기록하지 않는다.
`queue_wait`는 작업 생성부터 이번 claim 시점까지의 대기이며, 재점유에서는 원래 생성 시점 기준이다.
`provider`는 기존 클라이언트의 호출·검증·재시도 대기를 포함한다.
`tries`는 JSON 검증 시도 수이며 HTTP 재시도 수가 아니다.
각 시간은 중첩되므로 합계를 사용자 대기 시간으로 해석하지 않는다.
전체 입력 토큰은 일반 입력 + 캐시 읽기 + 캐시 생성의 합으로 별도 집계한다.

서비스 이름을 실제 값으로 맞춘 뒤 확인한다:

```sh
journalctl -u study-stronger-worker --since '30 minutes ago' -o cat > /tmp/ai-worker.log
python tools/summarize_ai_latency.py /tmp/ai-worker.log
```

같은 파일·문항 수·첨삭 설정으로 queue_wait, source_read, 전사/평가 어댑터, provider, DB 저장의 p50/p95를 비교한다.
분류 작업이 실행 중일 때 산출물을 제출하는 경우도 포함한다.
Claude 응답 자체가 40~60초의 대부분을 차지하면 이번 서버 변경만으로 그 시간은 크게 줄지 않을 수 있다.
운영 로그 없이 전체 단축 비율을 주장하지 않는다.

## 검증

```sh
python -m unittest discover -s tests -p test_worker_latency.py -v
# 격리 PostgreSQL 관리자 연결을 TEST_WORKER_DB_DSN으로 지정한 시험 환경에서만:
python -m unittest discover -s tests -p test_worker_claim_db.py -v
```

단위 검증은 순차 채점/실패 후 후속 호출 금지, 완료 결과 재사용, 큐 분리, 연결 재사용,
원본 1회 읽기·손상 거부, 이미지 재사용·손상 복구, 관측 로그·토큰 집계를 검사한다.
PostgreSQL 검증은 별도 임시 DB에서 FIFO, 활성 lease 제외, 만료 lease 재점유,
잠긴 행 건너뛰기, 중복 점유 방지, 기존 SELECT/열별 UPDATE 권한 호환을 검사한다.
실제 SQL 검증은 PR의 PostgreSQL 18 CI에서 수행한다.

현재 환경에서 Lightsail SSH 연결은 차단되어 운영 배포·실제 Claude 전후 측정은 수행하지 않았다.
운영 반영 전에는 코드 변경과 배포 템플릿의 준비 상태다.

## 확인된 0.10 grading-fix 배포에 적용

대상은 study-v010-worker.service 및
/home/ubuntu/study-stronger-server/backups/deployments/grading-fix-20261118이다.
AI 경로는 /home/ubuntu/study-stronger-server/backups/deployments/pr-integration-20261116/ai_model이다.

tools/deploy_worker_latency.py는 사용자에게서 확인한 6개 서버 파일의 Git blob 지문과 서비스 실행 위치를 검사한다.
기존 worker.py를 통째로 덮어쓰지 않는다. 교체할 claim_next/run_once/main은 기준 버전과 구문 트리가 같은 경우만 교체한다.
실제 evaluate/feedback/transcribe 로직은 보존하고 시간 측정과 검증된 원본 1회 읽기만 삽입한다.
이 변환을 제외한 모든 기존 함수의 구문 트리가 보존됐는지 다시 검사한다.
worker_evaluation_storage.py, processing_storage.py, .env 및 외부 AI 소스는 교체 대상에서 제외한다.

실제 서비스 환경으로 import/DB 읽기 검증을 수행하며 평가 API를 호출하지 않는다.
진행 중인 산출물 작업이 있으면 교체하지 않는다.
적용 시 원본 파일을 백업하고 v010 워커만 중지/시작한다.
검증이나 시작이 실패하면 원본 서버 파일을 복구하고 기존 워커를 시작한다.
재시작 경계에서 새 작업이 잡히면 코드 교체 없이 원본 워커를 시작한다.

이 배포는 기존 all 모드와 현재 회상 전용 서비스를 유지한다.
pipeline/background 서비스 분리는 실제 대기 로그를 확인한 뒤 별도 적용할 수 있다.
서비스 정의, API 프로세스, DB 스키마, AI 체크아웃을 변경하지 않는다.
다른 경로나 다른 지문의 서버를 위한 범용 배포 도구가 아니다.

서버 저장소에서 작업 브랜치를 fetch하고 검토된 전체 커밋을 REV에 지정한다.
git show REV:tools/deploy_worker_latency.py로 임시 스크립트를 추출한 다음,
grading-fix-20261118/.venv/bin/python으로 해당 스크립트를 --revision REV --apply 옵션과 함께 실행한다.
--apply를 빼면 검사만 수행한다.
