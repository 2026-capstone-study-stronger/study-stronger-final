# 기출 개념 분류 AI (classify-v0.1, 11/02)

승준 [문항–개념 자동연결 시스템](../../../) (`curriculum_question_system`, 설명서 4쪽)의 `predictor(stage, request, images)` 구현.
문제 이미지와 텍스트 근거를 AI에 보내 **허용 목록 안에서만** 단원·개념을 고르고, 코드가 다시 검사한다.

| 파일 | 하는 일 |
|---|---|
| predictor.py | `make_predictor()` → `run_model_job(mapper, job_id, predictor, asset_root)`에 넘길 함수 |
| run_classify.py | 문항 여러 개에 실행 (기본: DB 복사본), `--audit`: 분류 점검 (DB 기록 없음) |
| test_classify.py | 8개 시험 (키 없이) |
| ../../02_프롬프트/prompt_classify_v0.1.md | 프롬프트 |

검사: 허용 목록 밖 코드·받지 않은 이미지·원문에 없는 인용·'원본 이미지 참조' 안내문 인용은 버림. 이미지 sha256은 코드가 채움.
남은 후보가 없거나 AI가 자료 부족이라고 하면 작업을 바꾸지 않는다. AI 결과는 항상 검수 대기 후보(CANDIDATE)다.

```bash
cd 12_코드/classify
python test_classify.py
export ANTHROPIC_API_KEY=...
python run_classify.py --package ~/curriculum_question_system --assets <기출 ZIP 4개를 합쳐 푼 폴더> \
    --keys KICE-2027-06-COMMON-17 --out ~/cls.json
python run_classify.py --package … --assets … --audit --unit MATH-2022-CAL1-INT --limit 50 --out ~/audit_int.json
```

## 알려진 한계 (승준 시스템 쪽)
수집 태그가 있는 문항은 `model_request`의 허용 목록이 그 태그(+텍스트 검색 후보)뿐이라, 태그가 틀려도 AI가 고칠 수 없다.
예: KICE-2027-06-COMMON-17(부정적분)의 허용 목록은 INT-002 하나. 그래서 `--audit`는 같은 단원의 서비스 개념 전체를
허용 목록으로 주고 태그와 다른 문항만 보고한다(DB에 쓰지 않음). 시스템에서 이미지 문항(imageDeliveryRequired)은
단원 전체 개념을 허용하도록 바꾸는 것을 제안했다.
