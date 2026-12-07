# study-stronger AI 채점 (공부해야 강해짐 · 2026 캡스톤디자인)

학생이 올린 수학 풀이 사진을 읽고(전사), 루브릭 v1.1(3단계)로 평가해 등급·피드백을 만드는 모듈입니다.
서버(`study-stronger-server`)의 워커가 `worker_adapter.py` 함수를 불러 결과를 DB에 저장하고, 앱(`study-stronger-app`)은 서버 API 응답을 화면에 씁니다.
세 저장소 연동에 필요한 수정 사항 전체: [`study-stronger-integration`](https://github.com/2026-capstone-study-stronger/study-stronger-integration)
담당: 황대경 (AI 채점)

```
사진 ─▶ 품질 검사·여백 자르기 ─▶ AI 전사 ─▶ 수식 연결 검사(SymPy) ─▶ 최종 풀이 판단
     ─▶ [학생 확인·수정] ─▶ AI 평가(항목별 수준) ─▶ 서버 등급 계산 ─▶ 등급·피드백·EXP용 점수
```

## 빠른 시작 (키 없이)

```bash
python3 -m pip install -r requirements.txt
AI_MOCK=1 python3 12_코드/pipeline/test_pipeline.py        # 전체 흐름 시험 5/5
python3 12_코드/pipeline/pipeline.py 사진.jpg --answer 5 --mock
```
실제 실행: `.env.example`을 참고해 `ANTHROPIC_API_KEY`를 **환경 변수**로 넣는다 (`.env`는 커밋하지 않음).

## 전사 전후 비교: 300건 벤치마크

전사 엔진과 모델 출력 스키마는 `69d8cc6` 기준이며 기본 전사 프롬프트는 v0.2입니다. 아래 벤치마크는 철회된 `77d013fe` 개선안과 비교하는 별도 도구입니다.

이 벤치마크는 서버나 DB를 시작하지 않고 기존·개선 `worker_adapter.run_transcription`을 **같은 파일, 모델, 페이지 동시성**으로 각각 실행한다. 기존 서버의 1쪽/요청 설정을 재현한다. 문서별 별도 결과를 저장하며, 채점은 기본 실행에서 제외한다. 기본 전송은 **Mock**이다. `.env`나 서비스용 키로 유료 실행이 켜지지 않는다.

### 로컬 실행 (Linux, Python 3.10+, Bash)

```bash
umask 077
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
git worktree add --detach ../reader-before 69d8cc693aad77c92d0cf94d7d62a4e741c5fbb2
git worktree add --detach ../reader-after  77d013fe9285b4e64efe5f5d7c4a7b0f4a3f2190
B=benchmarks/transcription300/bench.py
D="$HOME/private-transcription-bench"  # Git 체크아웃 밖, 전용 사용자 소유의 로컬 파일시스템
mkdir -pm 700 "$D"
python "$B" import-zip /path/to/sample_300.zip "$D/input"
M="$D/input/documents.json"
python "$B" inventory "$M"
OPTS=(--before ../reader-before --after ../reader-after --doc-workers 3 --page-workers 2 --api-slots 3)
python "$B" run "$M" "$D/mock" "${OPTS[@]}" --stage pilot
python "$B" run "$M" "$D/mock" "${OPTS[@]}" --stage pilot       # 성공 건은 추가 호출 없음
python "$B" run "$M" "$D/mock" "${OPTS[@]}" --stage performance
python "$B" run "$M" "$D/mock" "${OPTS[@]}" --stage grade       # 선택: 같은 평가기, 첫 3건의 저장 전사 비교
python "$B" report "$M" "$D/mock"
BENCH_TEST_BEFORE=../reader-before BENCH_TEST_AFTER=../reader-after \
  python -m unittest discover -s benchmarks/transcription300 -v
```

|단계|서로 다른 문서|실행 방법|
|---|---:|---|
|`pilot`|10|기존·개선 한 쌍씩. 출력 확인 후 자동 정지|
|`performance`|다음 30|**같은 30건**을 문서 동시성 1, 3, 5로 각각 비교|
|`full`|나머지 260|300건 설계 충족 및 앞 단계 성공 후 `--full-workers 1/3/5` 중 한 값으로 실행|
|`grade`|파일럿 중 3|양쪽 전사본을 같은 개선판 채점기에 순차 전달. EXP·Rating·BKT 미기록|

총 **300개 입력, 360쌍(720회 문서 전사)**이며 페이지 수·재시도에 따라 API 호출 수가 달라진다. 이전 합성 벤치마크 결과는 재사용하지 않는다. 파일 해시·정렬된 모집단·두 코드 SHA·프롬프트가 포함된 소스·하네스·모델·설정·모드가 일치하는 이 캠페인의 완료 작업만 재사용한다. 같은 코드/명령/출력 디렉터리로 재시작한다. 실패 문서를 다시 돌리려면 원인을 확인한 후 `--retry-failed`를 명시한다. 이미 과금된 시도도 장부에 남는다.

### 데이터와 정확도

ZIP에서 `manifest.csv`가 가리키는 **손글씨만** 가져온다. 문제·정답 이미지 및 O/X 라벨은 전사 입력이나 정답 전사본이 아니다. 자체 자료는 `documents.json` 배열의 각 행에 `id`, `file`(상대경로), `sha256`, `subject`, `category`, `approved_for_claude`를 기록한다. JPEG/PNG/PDF, 파일당 10 MiB 이하, 1~20쪽. 검수 및 외부 처리 권한이 확인된 비민감 테스트 자료만 `approved_for_claude: true`로 지정한다.

7개 과목(공통수학1·2, 대수, 미적분Ⅰ·Ⅱ, 확률과 통계, 기하)에 42~43건씩, 상호 배타적인 주 분류 `handwriting/formula/notes/multipage_pdf/graph/corrections/degraded`에 80/60/50/40/30/20/20건을 배정한다. `multipage_pdf`는 실제 2쪽 이상 PDF여야 한다. 검증되지 않은 분류는 `null`로 둔다. 과목·분류·챕터를 교차하며 결정적으로 표본을 고르므로 **유료 캠페인 전 최종 모집단을 확정**한다. `sub_type`은 선택(`PROBLEM_SOLVING` 기본, 개념 정리 채점은 `CONCEPT_NOTE`).

사람이 원본과 대조한 **학생 필기만** 페이지 순으로 `truth: {"human_reviewed":true,"pages":["학생이 쓴 $x=0$"]}` 형태로 추가한다. CER은 페이지별 문자 편집거리 합/기준 문자 수, 수식 정확도는 수식열 편집거리 기반이다. LaTeX 구분자(`$…$`, `$$…$$`, `\(…\)`, `\[…\]`), 공백 및 분수 표기 차이를 허용하지만 대수적으로 답을 고치지 않는다. 수학적 의미 일치율은 검수자가 후보의 `review_hash`에 대해 `truth.semantic_reviews[해시] = {"matches": 4, "reviewed": 5}`를 작성한 뒤 `report`를 다시 실행해야 나온다. 미검수·Mock은 N/A다. `source_order_error`는 **원본 페이지 매니페스트**의 오류이며 OCR 내용의 정확성은 입증하지 않는다. `pages_without_blocks`와 검수본 기준 `missing_written_pages`를 별도로 본다.

### 0.10에서 유료 파일럿을 실행하기 위한 조건

0.9와 공유하는 서비스 계정·DB·키를 사용하지 않는다. 운영자가 0.10 전용 비루트 `bench-…` OS 계정, 전용 Claude workspace 키(비밀 관리에서 `BENCH_ANTHROPIC_API_KEY`로 주입), 단일 캠페인 디렉터리를 준비한다. 입력·결과·SQLite는 Git 밖 `0700` 디렉터리에 둔다. 호스트 및 해당 사용자만 확인하지 운영 서버로 요청하지 않는다. 서비스 배포나 AI 기능 플래그 변경은 필요 없다. 매핑 워커와 자원 경쟁이 생길 수 있으므로 시간대를 분리하고 호스트 여유 메모리와 CPU를 확인한 뒤 동시성을 올린다.

운영자 소유 `/etc/study-stronger/transcription-bench-v010.json`(root 소유, 그룹/기타 쓰기 금지)에 `environment` = `lightsail-0.10`, 실제 `hostname`, `user`, 절대 `campaign_dir`, 고정 `model`, 해당 모델의 **검증한 최대** `context_tokens`, `tariff_verified_on`, `max_budget_usd`(초기 100), `rates`를 설정한다. `rates`는 `input_tokens`, `output_tokens`, `cache_creation_input_tokens`, `cache_read_input_tokens`의 **백만 토큰당 USD**다. 실제 workspace의 모델·context·최대 적용 단가(긴 문맥·캐시 TTL 포함)·한도를 확인해야 한다. 확인되지 않은 모델 단가는 제공하지 않는다. 보고된 $155.26은 이 도구가 조회한 잔액이 아니다.

```bash
# 위 OPTS와 같은 설정. 아래 디렉터리는 운영자 설정의 campaign_dir과 정확히 같아야 한다.
python "$B" run "$M" "$D/live" "${OPTS[@]}" --stage pilot --live --budget 100
# 사전 점검 후 표시된 pilot:<fingerprint>를 검토한 뒤 그 값으로만 10건 실행
python "$B" run "$M" "$D/live" "${OPTS[@]}" --stage pilot --live --budget 100 --approve 'pilot:<fingerprint>'
python "$B" report "$M" "$D/live"
```

`performance`, `full`, `grade`에는 **각각 별도 승인값**이 필요하다. 파일럿 실측 보고·사용자 승인 전에는 실행하지 않는다. 파일럿 10쌍의 과금 추정 평균 × 360이 기본 예측이며 선택 채점은 제외한다. 표본에 다쪽 PDF가 없다면 전체 비용의 대표성이 없다. 실제 비용은 응답 usage × 단가로 계산한 추정치이지 청구서가 아니다.

`--api-slots`는 이 캠페인의 모든 페이지·문서 프로세스가 공유한다(다른 서비스의 조직 전체 쿼터까지 제어하지 않음). `--retries` 기본 2는 **물리적 요청** 재시도 상한이며, `Retry-After` 및 지수 백오프·지터를 적용한다. 페이지 품질 재검사는 기존 어댑터의 별도 제한을 따른다. `--timeout` 기본 300초. 매 전송 전 SQLite 트랜잭션으로 `최대 문맥 × 가장 비싼 입력 단가 + 최대 출력 × 출력 단가`를 예약하고, 확정 비용 및 미결 예약을 포함해 `--budget`을 넘으면 중단한다. 5xx·전송 단절·사용량 불명은 무료로 간주하지 않는다. 중단 시 `pending` 예약이 남으면 **자동 재전송하지 않는다**. 공급자 사용량 및 남은 워커를 대조하고 운영자가 미결 건을 정산해야 한다. 장부 삭제/새 캠페인 생성으로 한도를 초기화하지 않는다.

`results.json`은 전후 전사 원문·문서 및 페이지 지표·집계, `results.csv`는 문서별 지표, `report.md`는 요약 비교다. `queue_s`는 배치 시작부터 문서 실행까지, `api_wait_s`는 전역 슬롯 대기 합, `seconds`는 문서 처리 시간이다. RSS는 해당 워커의 누적 최고치, 호스트 CPU·가용 메모리는 다른 프로세스도 포함한다. P95/P99는 성공 문서 기준 nearest-rank. 불완전하게 재개한 배치는 처리량 추천에 사용하지 않는다. **입력, 전사 원문, 장부, 결과 파일은 GitHub에 올리지 않는다.**

**최초 오프라인 검증:** 제공 자료의 SHA-256 중복 없는 손글씨 JPEG 300건을 확인했다. 다쪽 PDF, 사람 검수 전사본, 확인된 과목·분류 및 외부 전송 승인 표시는 없었다. 파일럿 전후 각 10/10 성공, 재실행 추가 호출 0회. 별도 30건은 동시성 1·3·5에서 전후 각각 30/30 성공했다(설정당 1회). 개선판 처리량은 각각 5.79·9.01·7.19건/초였다. 이는 로컬에서 12ms 지연과 고정 응답을 사용한 **Mock 처리량**으로 Claude 속도·정확도·권장 동시성의 근거가 아니다. 세 쌍의 저장 전사본으로 별도 평가 경로도 검증했다. 유료 요청 0회, 실제 비용 예측 및 정확도 비교는 미측정이다.

## 서버에 붙이기 (11/5 연동 — 워커 어댑터)

서버 워커(작업 큐)가 아래 함수를 직접 부릅니다. HTTP로 AI를 따로 띄우지 않습니다. 계약 버전 `AI_20261027` (스키마 `$id …ai_20261027`).

```python
import sys; sys.path.insert(0, "<이 저장소>/12_코드/pipeline")
import worker_adapter as ai
client = ai.make_client(key=settings.anthropic_api_key)      # 워커가 설정에서 읽은 키를 직접 넘김 (.env 자동 전달 가정 X)

# ① 전사 작업 (job_kind=TRANSCRIPTION)
t = ai.run_transcription(files, {"submissionId": sid, "transcriptionId": tid}, client)   # files: 원본 바이트(PDF·사진) + 고른 쪽
if not t["ok"]:   save_failure(t["failure"])                                     # REJECTED UNREADABLE / NO_HANDWRITING, FAILED …
else:
    save_transcription(t["transcription"]); save_page_images(t["pageImages"])     # 01 v1 + 확인 화면용 쪽 이미지
    # needsStudentCheck면 전사 작업은 여기서 끝(SUCCEEDED) → 학생 확인 후 평가 작업을 새로 만든다 (lease 만료 방지)
    #   v2 = ai.apply_confirmation(저장된 01, edits, answers=[{"itemIndex": 0, "finalAnswer": "5"}]); save_transcription(v2)

# ② 평가 작업 (job_kind=EVALUATION)
ev = ai.run_evaluation(확정 01, None, "PROBLEM_SOLVING", unit_code, {"jobId": job_id, "attempt": n}, client)   # 정답 입력 없음 (10/28 팀 결정, D4)
for r in ev["results"]:          # 문항마다 1개. 저장 키 = (jobId, itemIndex, attemptNo)
    if r["status"] == "COMPLETED": save_result(r["evaluation"], raw_output=r["rawOutput"])
    else:                          save_failure(r["evaluation"])
# 실패 문항만 다시: ai.run_evaluation(…, {"jobId": job_id, "attempt": n + 1}, client, only_items=[실패한 itemIndex])
```
- 사진(JPEG/PNG)·PDF 섞어서 최대 20쪽. 라이브러리 기본 묶음은 5쪽이며, `69d8cc6` 서버 설정은 요청당 1쪽·기본 동시 요청 2개로 원본 순서대로 합칩니다. 단원 코드(`MATH-2022-CAL1-DIFF` 등)로 그 과정의 개념 목록을 씁니다. 단원이 없으면 미적분Ⅰ로 가정하지 않고 전체 개념 목록으로 평가하며 `appliedRules`에 `UNIT_NOT_SPECIFIED`를 붙입니다.
- 문항은 `itemIndex`(전사 items 안 순서, 0부터 = 서버 `transcription_blocks.item_index`)로 구분합니다. `itemLabel`은 표시용입니다.
- `save_*`는 서버의 **워커용 저장 함수**를 뜻합니다. 지금 `prototype_storage`의 함수는 외부 결과 가져오기용이라 실행 중 작업과 충돌합니다 (integration §3 S4).
- 결과는 돌려주기 전에 `check_contract()`로 서버와 같은 규칙(스키마 + 쪽·블록·점수 규칙)을 검사합니다. 예시: `03_JSON_Schema/examples/*.example.json`
- **지금 서버의 W4 스키마(1~5점)로는 저장되지 않습니다.** 서버 009 마이그레이션·계약 교체가 필요합니다 (integration 저장소 §3 S1~S4).
- `api_router.py`(`/ai/...`)는 시연·시험용으로만 남깁니다. 화면 ↔ 필드 설명: [`docs/17_프로토타입_채점연동(10.27).md`](docs/17_프로토타입_채점연동(10.27).md)

## 폴더

| 폴더 | 내용 |
|---|---|
| `01_루브릭/` | 루브릭 v1.1 (3단계: 충족 2 · 부분충족 1 · 미충족 0, 합계 4 A · 2~3 B · 0~1 C) |
| `02_프롬프트/` | 전사 기본 v0.2, 평가 **v0.5(10/27 밤 비교에서 채택)** · v0.4(이전판, `AI_EVAL_PROMPT=0.4`) |
| `03_JSON_Schema/` | 01 전사 응답 · 02 평가 결과 · 03 평가 모델 출력 · 04·05 · 06 전사 모델 출력, `llm_to_api.py`(서버 등급 계산) |
| `04_개념사전/` | 2022 개정 고등 수학 개념 코드 120개(DB와 동일), 미적분Ⅰ 평가요소표 |
| `12_코드/pipeline/` | **채점 모듈** (API 호출, 전사, 흐름, **서버 워커 어댑터**, 시연용 FastAPI 라우터, 가짜 모드) |
| `12_코드/line_check/` | 수식 연결 검사 (앞뒤 줄을 SymPy로 비교 → 의심 줄) |
| `12_코드/final_select/` | 오답 정리 제출의 최종 풀이 판단 |
| `12_코드/preprocess/` | 사진 품질 검사·여백 자르기 |
| `12_코드/config/decisions.json` | 팀 협의 결정값 (등급 규칙 스위치) |
| `12_코드/grading/`, `variant_tests/`, `reference_set/`, `analysis/`, `run_eval/` | 등급 계산 시험, 변형 시험 86건, 기준 세트, 분석, 평가 일괄 실행기 |
| `docs/` | 개발 설명(16), 연동 안내(17), 첫 실제 실행 결과(18) |


## 시험 (GitHub Actions, 키 없이 PR마다)
스키마 예시 11/11 · 등급 계산 12/12 · 최종 풀이 판단 6/6 · 변형 시험 SymPy 정답 10/10 · 채점 흐름 5/5 · 서버 연동 어댑터 30/30
(`SERVER_REPO=../study-stronger-server`를 주면 서버 `prototype_contracts.validate` 규칙으로도 검사 → 31/31)

## 실제 실행 결과 (claude-sonnet-5-5, 100건 × 2회)

| 지표 | v0.4 (10/27 오전) | **v0.5 (10/27 밤, 기본값)** |
|---|---|---|
| 기준 사례 14건 등급 일치 | 12/14 · 12/14 (QWK 0.90 · 0.89) | **13/14 · 13/14 (QWK 0.95 · 0.95)** |
| 변형 시험 규칙 준수 (80건) | 81% · 76% | **84% · 83%** |
| 근거 생략(V2)을 잡음 | 30% · 30% | **60% · 70%** |
| 맞는 풀이에 표기 오류 오탐 | 1건 · 3건 | **0건 · 1건** |
| 별해 같은 등급 (V6=V1) | 10/10 · 10/10 | 10/10 · 10/10 |
| 두 번 채점 등급 일치 | 97% | 95% |

자세한 분석과 남은 약점: [`docs/18_평가실행결과(10.27).md`](docs/18_평가실행결과(10.27).md) §5
