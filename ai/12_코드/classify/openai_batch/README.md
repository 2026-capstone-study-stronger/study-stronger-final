# 기출 문항 교육과정 분류 · OpenAI 배치 (classify-openai-v0.2, 11/13~14)

기출 2,167문항(기존 902 + 추가 1,265)의 문제 이미지(PROMPT)를 보고 과목·단원·주개념·보조 개념·풀이 경로별 필수 개념·AI 난이도를 고른다.
결과는 모두 **후보(CANDIDATE)** 이며, 사람이 승인(CONFIRMED)한 것만 추천에 쓴다 (`feedback/link.py`의 `apply_confirmed`).
파이썬 표준 라이브러리만 쓴다. 키는 환경 변수 `OPENAI_API_KEY`에서만 읽는다 (파일·채팅·GitHub 금지).

| 파일 | 하는 일 |
|---|---|
| classify_openai.py | prepare · pilot · submit · auto · status · cancel · retry · report |
| catalog.json | 2022 개정 서비스 개념 120개 · 22개 단원 · 성취기준 코드 (`04_개념사전/highschool_math_2022.csv` + 평가 요소표) |
| run.sh | 키를 화면에 안 보이게 입력받아 실행 |
| mock_server.py | 가짜 OpenAI 서버 (시험용, `OPENAI_BASE_URL=http://127.0.0.1:8765/v1`) |

`question_bank_all_2167/classify/` 아래에 두고 실행한다 (문제 파일·이미지는 상위 폴더).

```bash
./run.sh prepare                 # API 호출 없음: 이미지·해시 확인, 예상 비용
./run.sh pilot --n 30            # 대표 30문항 실시간 → 실제 비용으로 전체 예상
caffeinate -i ./run.sh auto --cap 18   # 400문항씩 차례로 배치, 거절되면 크기 절반, 상한 $18
./run.sh cancel <batch_id>       # 마지막 몇 문항에서 오래 멈춘 배치 취소 (끝난 결과는 받아 옴)
./run.sh report                  # 결과 파일 만들기 (키 불필요)
```

## 검사 (코드)
주개념 코드가 목록에 있는지, 주개념과 단원·과목이 맞는지, 주개념이 보조 개념에 중복되지 않는지, 풀이 경로 1~3개·필수 개념이 비어 있지 않은지.
성취기준 코드는 AI가 쓰지 않고 개념 코드에서 채운다. 2022 개정에 없는 내용(원순열·자연수의 분할 등)은 OUT_OF_SCOPE.

## 결과 파일 (`out/`, GitHub에 올리지 않음)
classification_results.jsonl · mapping_proposals.jsonl(매퍼 제안 형식) · review_queue.csv · classification_summary.json · results.jsonl(원자료) · state.json

## 11/14 실행 결과 (gpt-6.1-sol, reasoning low)
- 2,167문항: 검수 대기 2,144 · 범위 밖 18 · 이미지 문제 5 · 실패 0. 검수 목록 290 (단원 다름 164 · 개념 다름 101 · 과목 다름 102, 겹침 있음)
- 비용 $8.85 (시험 30문항 $0.26 + 배치 $8.58, 문항당 약 $0.004)
- AI 난이도 vs 실제 정답률(902문항): EASY 0.785 (557) · MEDIUM 0.442 (209) · HARD 0.183 (136)
- 겪은 문제: 1,568문항 한 배치는 통째로 거절(대기열 한도 추정) → 400문항씩 차례로. 두 창 동시 실행 시 진행 기록 덮어씀 → 저장 전 합치기. 마지막 3문항에서 6시간 멈춘 배치 → cancel 추가
- 한계: 필수 개념 완결성(COMPLETE)이 거의 전부라 믿지 않음. 정확도는 사람이 확정한 라벨과 비교해야 측정 가능(미측정). 원문 전사·정답 검수는 범위 밖
