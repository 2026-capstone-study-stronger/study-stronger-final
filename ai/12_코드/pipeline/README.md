# pipeline — AI 채점 모듈 (10/27 프로토타입)

사진 → 품질 검사·여백 자르기 → AI 전사 → 수식 연결 검사 → 최종 풀이 판단 → AI 평가 → 서버 등급 계산.
화면 연결·API 모양·DB 칸은 `../../17_프로토타입_채점연동(10.27).md`에 정리했다.

| 파일 | 하는 일 |
|---|---|
| `ai_client.py` | Messages API 호출 공통 (재시도, JSON 꺼내기, 스키마 검증 + 1회 재요청, 사진 보내기, 시스템 프롬프트 캐시, 가짜 모드) |
| `transcribe.py` | 사진(쪽) 1~20장 → 5장씩 나눠 전사 → 합친 전사 JSON (06 스키마). 블록 ID·쪽을 실제 쪽으로, bbox를 원본 사진 기준으로 되돌림 |
| `pipeline.py` | `transcribe_stage` · `apply_student_edits` · `evaluate_stage`(단원 코드·실패 결과) · `from_api_transcription` · `grade_submission` + 명령줄 데모(`--pdf`, `--unit`) |
| `worker_adapter.py` | **서버 워커용** `make_client(key)` · `load_pages` · `run_transcription`(+쪽 이미지) · `apply_confirmation`(itemIndex) · `run_evaluation`(문항별·시도별, `only_items`) · `check_contract`(009 v2 규칙) |
| `api_router.py` | 시연·시험용 FastAPI 라우터 (`/ai/...`). 운영 연동에는 `worker_adapter` |
| `test_pipeline.py` | 키 없이 전체 시험 (5/5) |
| `test_worker_adapter.py` | 연동 계약 시험 (30/30, `SERVER_REPO` 주면 서버 검사 규칙까지 31/31) |
| `mock/` | 가짜 모드 응답 (극댓값 문제, `7+k` 오독 포함) |

```bash
python3 12_코드/pipeline/test_pipeline.py                         # 키 없이 시험
python3 12_코드/pipeline/test_worker_adapter.py                   # 서버 연동 계약 시험
python3 12_코드/pipeline/pipeline.py 사진.jpg --answer 5 --mock    # 가짜 모드 데모
python3 12_코드/pipeline/pipeline.py --pdf 풀이.pdf --unit MATH-2022-CAL1-DIFF --mock   # PDF·단원
export ANTHROPIC_API_KEY=... && python3 12_코드/pipeline/pipeline.py 사진.jpg --answer 5   # 실제
```
설정: `ANTHROPIC_API_KEY`, `AI_MOCK=1`, `AI_MODEL`(기본 claude-sonnet-5-5), `AI_API_VERSION`(기본 2023-06-01), `AI_EVAL_PROMPT`(기본 0.5, 이전판 0.4)
