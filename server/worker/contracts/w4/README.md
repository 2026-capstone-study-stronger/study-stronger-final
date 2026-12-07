# JSON Schema 5종 (W4, DB v5.1 기준)

| 파일 | 무엇 | 누가 쓰나 | v5.1 테이블 |
|---|---|---|---|
| 01_transcription.schema.json | 전사 결과 API 응답 | 지환(확인 화면), 승준 | transcriptions, transcription_versions, transcription_blocks |
| 02_evaluation_result.schema.json | 평가 결과 API 응답 (결과 1쪽 + 피드백 2쪽) | 지환, 승준 | evaluation_jobs, evaluation_results, evaluation_result_concepts |
| 03_llm_eval_output.schema.json | 평가 모델 출력 (내부) | 서버 검증용 | (raw_output 저장 요청) |
| 04_recall.schema.json | 능동 회상, 문항형 최대 3문항 | 지환, 승준 | recall_attempts (+ 문항 구조 추가 요청) |
| 05_review.schema.json | 복습, 객관식 2~3문항 | 지환, 승준 | review_tasks, assessment_runs, assessment_items, assessment_answer_batches |

- API 응답(01·02·04·05)은 camelCase, 모델 출력(03)과 DB는 snake_case입니다.
- `examples/`의 예시 4개와 재채점 출력 16개를 `validate_all.py`로 검증했습니다 (예시 4/4, 모델 출력 14/16 통과 → 프롬프트 수정).
- `llm_to_api.py`: 모델 출력 → API 응답 변환 참고 구현. 수준·평균·등급·상한·NEEDS_REVIEW 계산 규칙이 들어 있습니다.

실행:
```
pip install jsonschema
python3 validate_all.py ../재채점_v1/outputs
python3 llm_to_api.py ../재채점_v1/outputs/S05_r2.json highschool_math_2022.csv
```

W3 예시(A1·A2)와 달라진 점
- 평가 criteria에 FINAL_ANSWER, level(충족/부분충족/미충족), inOverall 추가
- feedbackDetail(4요소), resultStatus(VALID/NEEDS_REVIEW), gradeCapped, uncertainty, recommendedQuestionIds 추가
- weakConcepts에 priority, masteryScore 추가 (evaluation_result_concepts 대응)
- 전사에 sourceKind, lowConfidenceCount, confirmed 추가
