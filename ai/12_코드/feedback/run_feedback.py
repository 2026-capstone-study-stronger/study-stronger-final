"""첨삭 시험 실행: 팀이 만든 변형 사례(variant_tests/cases)에 첨삭을 붙여 검사 결과를 모은다.

    AI_MOCK=1 python run_feedback.py                 # 키 없이 (가짜 응답, 연결·검사 시험용)
    python run_feedback.py --out 결과폴더             # 실제 AI (ANTHROPIC_API_KEY 환경 변수 필요)
    python run_feedback.py --cases P01_V4 P04_V4     # 일부만

채점 결과는 expected.json의 기대 채점으로 만든다 (채점이 맞았다고 가정하고 첨삭만 시험).
기본 사례: P01~P10 × V2(근거 생략)·V3(계산 실수)·V4(개념 오류)·V7(교과서 밖) + V1(맞는 풀이) 2개 = 42개.
"""
import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
VT = HERE.parent / "variant_tests"
sys.path.insert(0, str(HERE))
import feedback  # noqa: E402

ETYPE = {"CALCULATION": "CALCULATION_ERROR", "CONCEPT": "CONCEPT_ERROR", "REASONING": "REASONING_ERROR"}
SCORE = {"충족": 2, "부분충족": 1, "미충족": 0}


def evaluation_from_expected(exp, item_tr, changed_block):
    lv = {k: (v[0] if isinstance(v, list) else v) for k, v in exp["levels"].items()}
    total = SCORE[lv["CONCEPT_UNDERSTANDING"]] + SCORE[lv["SOLUTION_PROCESS"]]
    grade = exp.get("grade") or ("A" if total == 4 else "B" if total >= 2 else "C")
    ev_block = [changed_block] if changed_block else []
    return {"itemIndex": 0, "grade": grade, "score": total, "methodScope": exp["method_scope"],
            "mainConceptId": exp["concept"], "appliedRules": exp.get("rules", []),
            "criteria": [{"criterionId": k, "level": v, "rationale": "", "evidenceBlockIds": ev_block} for k, v in lv.items()],
            "errors": [{"type": ETYPE[t], "description": "", "conceptId": exp["concept"], "evidenceBlockIds": ev_block}
                       for t in exp["errors_any"] if t in ETYPE],
            "weakConcepts": []}


def changed_block(case_id):
    """V1(원래 풀이)과 비교해 내용이 바뀐 첫 블록 = 오류 근거 블록 (V2는 지워진 줄 바로 다음 블록)."""
    base = json.loads((VT / "cases" / (case_id.split("_")[0] + "_V1.json")).read_text(encoding="utf-8"))["items"][0]["student_blocks"]
    cur = json.loads((VT / "cases" / f"{case_id}.json").read_text(encoding="utf-8"))["items"][0]["student_blocks"]
    bmap = {b["block_id"]: b["content"] for b in base}
    for b in cur:
        if bmap.get(b["block_id"]) != b["content"]:
            return b["block_id"]
    return cur[-1]["block_id"] if cur else None


def default_cases():
    ids = [f"P{n:02d}_{v}" for n in range(1, 11) for v in ("V2", "V3", "V4", "V7")] + ["P01_V1", "P05_V1"]
    return [c for c in ids if (VT / "cases" / f"{c}.json").exists()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", nargs="*")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    expected = json.loads((VT / "expected.json").read_text(encoding="utf-8"))["cases"]
    out_dir = Path(a.out) if a.out else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
    fails, rows = Counter(), []
    ids = a.cases or default_cases()
    for i, cid in enumerate(ids, 1):
        print(f"[{i}/{len(ids)}] {cid} …", end=" ", flush=True)
        item = json.loads((VT / "cases" / f"{cid}.json").read_text(encoding="utf-8"))["items"][0]
        exp = expected[cid]
        ev = evaluation_from_expected(exp, item, changed_block(cid) if not cid.endswith("V1") else None)
        res, info = feedback.build_feedback(item, ev, answer_key=exp["answer_key"])
        bad = [c["id"] for c in res["checks"] if not c["passed"]]
        print(("검토 " + ",".join(bad)) if res["needsReview"] else "통과", f"({info.get('mode')}, 시도 {info.get('tries', '-')})", flush=True)
        fails.update(bad)
        rows.append((cid, ev["grade"], len(res["diagnoses"]), (res["diagnoses"][0]["misconception"] or {}).get("id") if res["diagnoses"] else "-",
                     len(res["similarQuestions"]), len(res["visuals"]), "검토" if res["needsReview"] else "통과", ",".join(bad)))
        if out_dir:
            (out_dir / f"{cid}.feedback.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"모드 {info['mode']} · {feedback.VERSION}")
    print("사례       등급 진단 오개념       유사기출 그림 검사 실패")
    for r in rows:
        print(f"{r[0]:<10} {r[1]:<4} {r[2]:<4} {str(r[3]):<12} {r[4]:<7} {r[5]:<4} {r[6]:<4} {r[7]}")
    n = len(rows)
    print(f"\n{n}건 · 검사 전부 통과 {sum(r[6] == '통과' for r in rows)}건 · 실패 검사별 {dict(fails)}")


if __name__ == "__main__":
    if not os.environ.get("ANTHROPIC_API_KEY"):
        os.environ.setdefault("AI_MOCK", "1")
    main()
