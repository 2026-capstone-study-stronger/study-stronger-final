# 12_코드 (10/24 갱신)

`run_eval`의 실제 호출만 API 키가 필요하다. 나머지는 모두 API 없이 돌아간다.
**`00_최신` 폴더로 이동한 뒤** 실행한다. 설치: `python3 -m pip install sympy "antlr4-python3-runtime==4.11" opencv-python-headless jsonschema`

## 10/27 프로토타입: `pipeline/` (사진 → 등급·피드백 한 흐름)

| 파일 | 하는 일 | 시험 |
|---|---|---|
| `pipeline/ai_client.py` | API 호출 공통 (재시도·검증·사진·캐시·가짜 모드) | 가짜 서버로 재시도 경로 확인 |
| `pipeline/transcribe.py` | 사진 1~5장 → 전사 (prompt_transcription_v0.1, 06 스키마) | 가짜 서버로 사진 2장 전송·bbox 변환 확인 |
| `pipeline/pipeline.py` | 전사 단계 · 학생 수정 반영 · 평가 단계 · 한 번에 + 명령줄 데모 | `test_pipeline.py` 5/5 |
| `pipeline/api_router.py` | 서버용 FastAPI 라우터 `/ai/*` | TestClient로 확인 |

연동 안내: `../17_프로토타입_채점연동(10.27).md`

## 10/24에 새로 만든 것 (채점 v1.1 개발)

| 폴더 | 파일 | 하는 일 | 시험 결과 |
|---|---|---|---|
| `config/` | `decisions.json` | 주말 협의 결정값 5개(①②③⑥⑦)와 답만 씀 확정 문구. 등급 계산과 변형 시험 기대값이 **이 파일 하나**를 읽는다 | — |
| `grading/` | `test_llm_to_api.py` | 3단계 등급 계산(`../03_JSON_Schema/llm_to_api.py`) 시험: 교사 사례 ①~⑥ + 서버 규칙 6건 | **12/12 통과** |
| `reference_set/` | `build_reference.py` → `reference_14.json`, `inputs/R01~R14.json` | 사람이 판단한 답이 있는 14건(교사 사례 6 + 사전검증 8)의 정답표 | 기대 등급 A 5 · B 4 · C 5 |
| `variant_tests/` | `problems.py` | 맞는 풀이 10문제(미적분Ⅰ 개념 6개)와 문제별 변형 규칙 | SymPy 정답 확인 **10/10** |
| | `make_variants.py` → `cases/*.json`, `expected.json`, `sanity.json` | 변형 80건(V1~V8) + 오답 정리 6건(V9)과 기대 결과. 기대값은 `decisions.json`으로 계산 | 기대 등급 A 30 · B 30 · C 20 |
| `analysis/` | `analyze_v11.py` | 실행 결과 분석: 항목별 3단계 일치율, 등급 일치·QWK, 변형별 규칙 준수, 방법 불변성, 오류 탐지율, V9 확인 필요, 두 번 실행 일관성 | 가짜 출력으로 시험 (잡음 0 → 100%, 잡음 15% → 수치가 그만큼 떨어짐) |
| `run_eval/` | `run_eval.py` | API 키만 있으면 100건 × 2회 실행 → 스키마 검증(실패 시 1회 재시도) → API 응답 변환 → 분석까지 | `--dry-run` 100건 프롬프트 생성, 가짜 서버로 재시도·저장·분석 경로 확인 |

## 10/23에 만든 것

| 폴더 | 파일 | 하는 일 |
|---|---|---|
| `line_check/` | `line_check.py` | 전사 JSON의 수식 줄을 SymPy로 바꿔 앞뒤 줄이 같은 내용인지 비교 → 의심 줄(FLAG) |
| | `evaluate.py` | 사전검증 8건 실측 + 인공 오독 509건 주입 시험. 결과는 `out/`. 50건마다 진행 표시, `--quick`은 주입 시험 생략 |
| `preprocess/` | `preprocess.py`, `calibrate.py`, `holdout.py` | 품질 검사와 여백 자르기, 임계값 확인(64장), 재확인(48장) |
| `final_select/` | `final_select.py`, `run_tests.py` | 오답 정리 제출의 최종 풀이 판단 (AUTO / 학생에게 묻기), eval_role 표시 |
| `table/` | `build_table.py`, `to_md.py` | 평가 요소표 생성·검증 |

## 실행 순서 (10/27 API 받은 날)

```bash
cd "…/03_AI채점(황대경)/00_최신"
python3 12_코드/grading/test_llm_to_api.py                 # 1. 등급 계산 12/12 확인
python3 12_코드/variant_tests/make_variants.py              # 2. 변형 86건 + 기대값 (결정값 바뀌면 다시)
python3 12_코드/run_eval/run_eval.py --dry-run              # 3. 프롬프트 100건 확인 (API 호출 없음)
export ANTHROPIC_API_KEY=...                                # 4. 키는 환경 변수로만 (파일에 쓰지 않기)
python3 12_코드/run_eval/run_eval.py --limit 3 --runs 1     # 5. 3건만 먼저
python3 12_코드/run_eval/run_eval.py                        # 6. 전체 (중간에 끊겨도 같은 --out으로 다시 실행하면 이어서)
```
결과: `12_코드/run_eval/results/<날짜_시각>/analysis.md`

## line_check 10/24 수정 (변형 시험에서 찾은 오경보)

변형 시험의 **맞는 풀이**를 line_check에 넣어 보니 10문제 중 7~8문제에서 의심 줄이 나왔다(오경보). 원인과 수정:

| 원인 (예) | 수정 |
|---|---|
| 같은 줄의 근 나열 `$x=-1$, $x=3$`을 '같아야 하는 식'으로 비교 | 같은 줄의 '이름 = 값' 나열은 비교하지 않음 |
| 글 속 수식 `$k$는 $-2$보다 크고 $2$보다 작음` | 한 줄에 글+수식 2개 이상이면 설명 문장으로 보고 앞뒤 줄과 비교하지 않음 |
| 블록 중간의 `[증감표: …]` 줄 | `[`로 시작하는 줄은 건너뜀 |
| `거리 $=\frac43+\frac43$`처럼 글 뒤의 '= …'를 앞 줄에 이음 | 수식 앞에 글이 있거나 앞 줄이 글로 끝나면 잇지 않음 |
| `\lim`, `f'(1)`, `g(2)`, `x(1)` | 극한 기호·함수 기호의 값은 정의가 필요하므로 비교하지 않음 |
| 부등식 `<`, `\le` | 비교하지 않음 |

결과: 맞는 풀이 오경보 **23/30 → 0/30**(V1·V6·V7), 계산 실수(V3) 탐지 9/10, 등호 남용(V5) 7/10.
사전검증 8건 실측: 의심 줄 7개 그대로, 인공 오독 탐지(검사 범위 안) 229/256(89.5%) → **228/256(89.1%)**, 변환 성공 72/93 → 71/92(`[`줄 1개 제외).
