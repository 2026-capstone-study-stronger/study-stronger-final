"""스키마 5종으로 예시와 재채점 출력 16개를 검증한다. pip install jsonschema"""
import json, glob, sys, os
from jsonschema import Draft202012Validator, FormatChecker
H = os.path.dirname(os.path.abspath(__file__))
def v(schema, inst, name):
    errs = list(Draft202012Validator(json.load(open(schema)), format_checker=FormatChecker()).iter_errors(inst))
    print(("OK  " if not errs else "FAIL"), name, *[f"\n    - {list(e.path)}: {e.message[:120]}" for e in errs[:5]])
    return not errs
ok = True
for n in ["01_transcription", "02_evaluation_result", "04_recall", "05_review"]:
    ok &= v(f"{H}/{n}.schema.json", json.load(open(f"{H}/examples/{n}.example.json")), f"examples/{n}")
for f in sorted(glob.glob(sys.argv[1] + "/*.json")) if len(sys.argv) > 1 else []:
    ok &= v(f"{H}/03_llm_eval_output.schema.json", json.load(open(f)), os.path.basename(f))
sys.exit(0 if ok else 1)
