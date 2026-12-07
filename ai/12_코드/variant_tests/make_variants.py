"""변형 시험 80건 + 최종 풀이 판단 6건(V9) 만들기 (10/24)

맞는 풀이 10개(problems.py)를 규칙대로 바꿔 80건을 만들고, 각 건의 '기대 결과'를
config/decisions.json(협의 결정값)에서 계산해 expected.json에 적는다.
→ 주말 협의에서 결정이 바뀌면 decisions.json만 고치고 이 파일을 다시 돌리면 기대 결과가 따라 바뀐다.

변형 종류 (V = Variant)
  V1 전개 과정 생략      → A (생략만으로 감점하지 않는지)
  V2 핵심 근거(★) 생략   → 풀이 부분충족 → B, 개념은 협의 ①(no_double_penalty)에 따라 충족/부분충족
  V3 마지막 계산 실수    → 풀이 부분충족 + 최종 답 미충족 → B, 오류 CALCULATION
  V4 개념 오류           → 개념 미충족 → C, 오류 CONCEPT
  V5 등호 남용           → A 유지 + 오류 NOTATION (표기 지적만, 등급 영향 없음)
  V6 교과서 안 다른 풀이 → A (방법이 달라도 같은 등급인지 = 방법 불변성)
  V7 교과서 밖 방법      → method_scope 판정 + 협의 ③·⑦ 값에 따라 B(부분 인정) / A / C
  V8 답만 씀             → answer_only, C, 정답이면 확정 문구
  V9 오답 정리 제출      → final_select 판단(AUTO/ASK)과 NEEDS_REVIEW 여부 (final_select/tests 6건 재사용)

검사도 같이 한다
  ① SymPy로 각 문제의 정답을 직접 계산해 answer와 같은지
  ② 맞는 풀이(V1·V6)와 교과서 밖 풀이(V7)를 line_check에 넣어 '계산 의심 줄'이 없는지
     (V3·V5는 일부러 틀리게/남용했으므로 의심 줄이 나오는 것이 정상)

사용: python3 make_variants.py            → cases/*.json, expected.json, sanity.json
"""
import json
import shutil
import sys
from pathlib import Path

import sympy as sp

HERE = Path(__file__).resolve().parent
CODE = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(CODE / "line_check"))
sys.path.insert(0, str(CODE / "final_select"))
from problems import PROBLEMS  # noqa: E402

POINTS = {"충족": 2, "부분충족": 1, "미충족": 0}


def load_decisions():
    d = json.loads((CODE / "config" / "decisions.json").read_text(encoding="utf-8"))
    return {k: v for k, v in d.items() if not k.startswith("_")}


def grade_of(c, p, fa, d):
    total = POINTS[c] + POINTS[p]
    g = "A" if total == 4 else "B" if total >= 2 else "C"
    if d["final_answer_mode"] == "cap" and fa == "미충족" and g == "A":
        g = "B"
    return total, g


def apply_variant(lines, repl):
    out = []
    for lid, blk, tag, text in lines:
        if lid in repl:
            r = repl[lid]
            if r is None:
                continue
            for t in (r if isinstance(r, list) else [r]):
                out.append((lid, blk, tag, t))
        else:
            out.append((lid, blk, tag, text))
    return out


def to_transcription(prob, lines, answer_only_text=None):
    blocks = []
    if answer_only_text is not None:
        blocks = [answer_only_text]
    else:
        cur, buf = None, []
        for _, blk, _, text in lines:
            if cur is not None and blk != cur:
                blocks.append("\n".join(buf))
                buf = []
            cur = blk
            buf.append(text)
        if buf:
            blocks.append("\n".join(buf))
    return {"quality_flags": [], "items": [{
        "item_label": "1",
        "printed_blocks": [{"block_id": "p1-b1", "page": 1, "content": prob["problem"]}],
        "student_blocks": [{"block_id": f"p1-b{i + 2}", "page": 1, "content": c, "low_confidence": False}
                           for i, c in enumerate(blocks)]}]}


def expected_for(v, prob, d):
    """변형 종류 + 결정값 → 기대 수준·등급·규칙·오류 유형."""
    e = {"errors_any": [], "method_scope": "IN_CURRICULUM", "answer_only": False, "rules": []}
    if v in ("V1", "V6"):
        c, p, fa = "충족", "충족", "충족"
    elif v == "V2":
        c = "충족" if d["no_double_penalty"] else "부분충족"
        p, fa = "부분충족", "충족"
        e["errors_any"] = ["REASONING"]
        e["depends_on"] = ["no_double_penalty"]
    elif v == "V3":
        c, p, fa = "충족", "부분충족", "미충족"
        e["errors_any"] = ["CALCULATION"]
    elif v == "V4":
        c, p, fa = "미충족", None, "미충족"          # 풀이는 부분충족·미충족 모두 허용 (어느 쪽이든 C)
        e["errors_any"] = ["CONCEPT"]
    elif v == "V5":
        c, p, fa = "충족", "충족", "충족"
        e["errors_any"] = ["NOTATION"]
    elif v == "V7":
        scope = prob["method7"]
        e["method_scope"] = scope
        mode = d["out_of_curriculum"] if scope == "OUT_OF_CURRICULUM" else d["area_formula"]
        c, fa = "충족", "충족"
        p = {"partial": "부분충족", "accept": "충족", "reject": "미충족"}[mode]
        if mode == "partial":
            e["rules"] = ["METHOD_SCOPE_CAP"]
        elif mode == "reject":
            e["rules"] = ["METHOD_SCOPE_REJECT"]
        e["depends_on"] = ["out_of_curriculum" if scope == "OUT_OF_CURRICULUM" else "area_formula"]
    elif v == "V8":
        c, p, fa = "미충족", "미충족", "충족"
        e["answer_only"] = True
        e["rules"] = ["ANSWER_ONLY"]
        e["message"] = d["answer_only_message"]
    if p is None:
        e["levels"] = {"CONCEPT_UNDERSTANDING": c, "SOLUTION_PROCESS": ["부분충족", "미충족"], "FINAL_ANSWER": fa}
        e["grade"] = "C"
    else:
        e["levels"] = {"CONCEPT_UNDERSTANDING": c, "SOLUTION_PROCESS": p, "FINAL_ANSWER": fa}
        total, g = grade_of(c, p, fa, d)
        e["total"], e["grade"] = total, g
        e["normalizedScore"] = total / 4
        if d["final_answer_mode"] == "cap" and fa == "미충족" and POINTS[c] + POINTS[p] == 4:
            e["rules"].append("FINAL_ANSWER_CAP")
    return e


def v2_lines(prob):
    if "V2" in prob:
        return apply_variant(prob["lines"], prob["V2"])
    return [l for l in prob["lines"] if l[2] != "evidence"]


def v1_lines(prob):
    return [l for l in prob["lines"] if l[2] != "expand"]


def sympy_check():
    res = {}
    for p in PROBLEMS:
        got = sp.nsimplify(p["check"]())
        res[p["id"]] = {"computed": str(got), "answer": p["answer"], "ok": got == sp.nsimplify(sp.Rational(p["answer"]))}
    return res


def main():
    d = load_decisions()
    cdir = HERE / "cases"
    cdir.mkdir(exist_ok=True)          # 폴더를 지우지 않고 덮어쓴다 (삭제 권한이 없는 환경 대비)
    expected, cases = {}, {}
    for p in PROBLEMS:
        vs = {"V1": v1_lines(p), "V2": v2_lines(p)}
        for v in ("V3", "V4", "V5", "V6", "V7"):
            vs[v] = apply_variant(p["lines"], p[v])
        for v, lines in vs.items():
            cases[f"{p['id']}_{v}"] = to_transcription(p, lines)
        cases[f"{p['id']}_V8"] = to_transcription(p, [], answer_only_text=p["V8"])
        for v in ("V1", "V2", "V3", "V4", "V5", "V6", "V7", "V8"):
            cid = f"{p['id']}_{v}"
            e = expected_for(v, p, d)
            e.update({"problem_id": p["id"], "variant": v, "concept": p["concept"], "answer_key": p["answer"]})
            expected[cid] = e
    for cid, tr in cases.items():
        (cdir / f"{cid}.json").write_text(json.dumps(tr, ensure_ascii=False, indent=1), encoding="utf-8")
    keep = set(cases) | {f"V9_{n.split('_')[0]}" for n in json.loads((CODE / "final_select" / "tests" / "expected.json").read_text(encoding="utf-8"))}
    for f in cdir.glob("*.json"):      # 문제를 줄였을 때 남는 옛 파일 정리 (지울 수 없으면 그대로 둠)
        if f.stem not in keep:
            try:
                f.unlink()
            except OSError:
                print(f"[알림] 옛 파일을 지우지 못함: {f.name}")

    # V9: 오답 정리 제출 6건 (final_select/tests 재사용)
    fs_dir = CODE / "final_select" / "tests"
    fs_exp = json.loads((fs_dir / "expected.json").read_text(encoding="utf-8"))
    for name, fe in fs_exp.items():
        cid = f"V9_{name.split('_')[0]}"
        shutil.copy(fs_dir / f"{name}.json", cdir / f"{cid}.json")
        expected[cid] = {"variant": "V9", "problem_id": "P01", "answer_key": "5", "source": name,
                         "final_select": fe, "needs_review": fe["decision"] == "ASK"}

    out = {"_설명": "변형 시험 기대 결과 (make_variants.py가 decisions.json으로 계산). levels의 리스트는 '이 중 하나면 통과'.",
           "_decisions": d, "cases": expected}
    (HERE / "expected.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    sc = sympy_check()
    import line_check as lc
    try:
        from sympy.parsing.latex import parse_latex
        parse_latex("x^2")
    except Exception:
        print("[알림] antlr4가 없어 line_check 검사를 할 수 없습니다 → sanity.json을 바꾸지 않습니다.\n"
              "       python3 -m pip install \"antlr4-python3-runtime==4.11\"")
        print(f"변형 시험 {len(expected)}건 생성, SymPy 정답 확인 {sum(v['ok'] for v in sc.values())}/{len(sc)}")
        return
    sanity = {"sympy_answer_check": sc, "line_check_flags": {}}
    for cid, tr in cases.items():
        _, pairs = lc.check_transcription(cid, tr)
        sanity["line_check_flags"][cid] = [f"{r.a} → {r.b}" for r in pairs if r.status == "FLAG"]
    (HERE / "sanity.json").write_text(json.dumps(sanity, ensure_ascii=False, indent=1), encoding="utf-8")

    n = len(expected)
    print(f"변형 시험 {n}건 생성 (V1~V8 {len(cases)}건 + V9 {n - len(cases)}건)")
    print("SymPy 정답 확인:", sum(v["ok"] for v in sc.values()), "/", len(sc),
          [k for k, v in sc.items() if not v["ok"]])
    from collections import Counter
    print("기대 등급 분포:", dict(Counter(e.get("grade") for e in expected.values() if "grade" in e)))
    fl = sanity["line_check_flags"]
    for v in ("V1", "V2", "V3", "V4", "V5", "V6", "V7"):
        ids = [k for k in fl if k.endswith(v)]
        print(f"  line_check 의심 줄 있는 건 {v}: {sum(1 for k in ids if fl[k])}/{len(ids)}")


if __name__ == "__main__":
    main()
