# JSON Schema 5종 (W4, DB v5.1 기준 · 10/24 루브릭 v1.1 반영)

| 파일 | 무엇 | 누가 쓰나 | v5.1 테이블 |
|---|---|---|---|
| 01_transcription.schema.json | 전사 결과 API 응답 | 지환(확인 화면), 승준 | transcriptions, transcription_versions, transcription_blocks |
| 02_evaluation_result.schema.json | 평가 결과 API 응답 (결과 1쪽 + 피드백 2쪽) **v1.1** | 지환, 승준 | evaluation_jobs, evaluation_results, evaluation_result_concepts |
| 03_llm_eval_output.schema.json | 평가 모델 출력 (내부) **v0.4** | 서버 검증용 | (raw_output 저장 요청) |
| 06_llm_transcription_output.schema.json | 전사 모델 출력 (내부) **v0.1, 10/27** | 서버 검증용 | (transcription raw_output) |
| 04_recall.schema.json | 능동 회상, 문항형 최대 3문항 | 지환, 승준 | recall_attempts (+ 문항 구조 추가 요청) |
| 05_review.schema.json | 복습, 객관식 2~3문항 | 지환, 승준 | review_tasks, assessment_runs, assessment_items, assessment_answer_batches |

- API 응답(01·02·04·05)은 camelCase, 모델 출력(03)과 DB는 snake_case입니다.
- `examples/`의 예시를 `validate_all.py`로 검증합니다 (10/27 밤: 11/11 통과). v0.3 재채점 출력(1~5점)은 03 v0.4를 통과하지 않습니다(score 대신 level).
- `llm_to_api.py`: 모델 출력 → API 응답 변환 = **서버 등급 계산 참고 구현 (루브릭 v1.1)**. 충족 2·부분충족 1·미충족 0 → 합계(개념+풀이 0~4) → A(4)·B(2~3)·C(0~1) → 서버 규칙(ANSWER_ONLY, METHOD_SCOPE_CAP, FINAL_ANSWER_CAP, NEEDS_REVIEW) → normalizedScore = 합계÷4 (EXP용). 결정값은 `../12_코드/config/decisions.json`. 시험: `../12_코드/grading/test_llm_to_api.py` (12/12)

## 11/5 연동 계약 `AI_20261027` (10/27 밤)
- 네 스키마 `$id`를 `…ai_20261027`로 (01 transcription · 02 evaluation_result · 03 llm_eval_output · 06 llm_transcription_output). 서버 `contracts/ai_20261027/`로 복사해 쓰는 판.
- 01: `finalSelection[].decision`에 `CONFIRMED`(학생이 최종 답 질문에 답함) 추가.
- 02: `evaluation.itemLabel`(문항별 결과 1개) 추가. `transcriptionVersion`이 실제 평가한 전사 버전(확인 후 2)을 따름. 실패 결과는 `error.errorCode` 기존 목록 그대로 (REJECTED: UNREADABLE·NO_HANDWRITING / FAILED: LLM_OUTPUT_INVALID·PROVIDER_ERROR).
- 예시 추가: `01_transcription.ocr_v1` · `01_transcription.confirmed_v2` · `02_evaluation_result.completed` · `.needs_review` · `.failed` · `03_llm_eval_output.raw` (모두 `worker_adapter`가 실제로 만든 결과, 서버 검사 규칙 통과)
- **서버 W4 스키마(`contracts/w4`, SCORE_1_5)와는 호환되지 않음** → 서버 009 마이그레이션 + 계약 교체 필요 (study-stronger-integration §3)

## 10/27 바뀐 점
- 01 transcription: studentBlocks에 `role`·`roleEvidence`·`bbox`, qualityFlags에 `TOO_DARK`·`LOW_RES`, 응답에 `checkItems`(읽은 내용 확인, 최대 3)·`finalSelection` 추가
- 06 llm_transcription_output 새로 (전사 프롬프트 v0.1 출력 검증)

## 10/24 바뀐 점 (승준·지환 님 확인용)
| 스키마 | 바뀐 것 |
|---|---|
| 02 evaluation_result v1.1 | `scoreScale` "LEVEL_3"(이전 SCORE_1_5도 허용), `score` 0~4, `criteria[].score` 0~2 + `level`, `normalizedScore`(합계÷4, EXP), `appliedRules`, `reviewReasons`, `methodScope`, `mainConceptId`, `feedbackSummary {strength, improvement(null 가능), nextAction}`, 오류 유형 `NOTATION` |
| 03 llm_eval_output v0.4 | criteria에 score 없음(수준만), `main_concept_code`, `element_checks`, `method_scope`, `answer_only`, 필수 `feedback_summary`, 오류 유형 `NOTATION`. `feedback_text`·`next_direction`은 선택 |

실행:
```
pip install jsonschema
python3 validate_all.py
python3 llm_to_api.py examples/03_llm_eval_output.example.json ../04_개념사전/highschool_math_2022.csv
```

W3 예시(A1·A2)와 달라진 점
- 평가 criteria에 FINAL_ANSWER, level(충족/부분충족/미충족), inOverall 추가
- feedbackDetail(4요소), resultStatus(VALID/NEEDS_REVIEW), gradeCapped, uncertainty, recommendedQuestionIds 추가
- weakConcepts에 priority, masteryScore 추가 (evaluation_result_concepts 대응)
- 전사에 sourceKind, lowConfidenceCount, confirmed 추가
