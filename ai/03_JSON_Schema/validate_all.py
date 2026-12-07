"""스키마 5종으로 예시 5개와 (선택) 모델 출력 폴더를 검증한다. pip install jsonschema
10/24: 02·03을 루브릭 v1.1(3단계)로 바꿈. v0.3 재채점 출력(1~5점)은 이제 03 스키마를 통과하지 않는다(score 대신 level)."""
import json, glob, sys, os
from jsonschema import Draft202012Validator, FormatChecker
H = os.path.dirname(os.path.abspath(__file__))
def v(schema, inst, name):
    errs = list(Draft202012Validator(json.load(open(schema)), format_checker=FormatChecker()).iter_errors(inst))
    print(("OK  " if not errs else "FAIL"), name, *[f"\n    - {list(e.path)}: {e.message[:120]}" for e in errs[:5]])
    return not errs
ok = True
for n in ["01_transcription", "02_evaluation_result", "03_llm_eval_output", "04_recall", "05_review"]:
    # 11/5 연동 예시(…ocr_v1, …confirmed_v2, …completed, …needs_review, …failed, …raw)도 같은 스키마로 검사
    for f in sorted(glob.glob(f"{H}/examples/{n}*.example.json")):
        ok &= v(f"{H}/{n}.schema.json", json.load(open(f)), "examples/" + os.path.basename(f))
for f in sorted(glob.glob(sys.argv[1] + "/*.json")) if len(sys.argv) > 1 else []:
    ok &= v(f"{H}/03_llm_eval_output.schema.json", json.load(open(f)), os.path.basename(f))
sys.exit(0 if ok else 1)
