"""v0.4 평가 실행 결과 분석 (루브릭 v1.1 3단계, 10/24)

무엇을 재나
  A. 기준 세트 14건 (reference_set/reference_14.json, 사람이 정한 답이 있는 사례)
     - 항목별 3단계 일치율: 개념 이해 / 핵심 풀이 근거 / 최종 답 (/ 설명 정확성)
     - 등급(A·B·C) 일치율, 가중 카파(QWK: 순서가 있는 등급에서 '얼마나 멀리 틀렸나'까지 반영)
  B. 변형 시험 80건 (variant_tests/expected.json)
     - 변형 종류(V1~V8)별 규칙 준수율: 등급·수준·오류 유형·method_scope·answer_only가 기대대로인지
     - 방법 불변성: 교과서 안 다른 풀이(V6)의 등급 = 기본 풀이(V1)의 등급
     - 오류 탐지율: V2 REASONING · V3 CALCULATION · V4 CONCEPT · V5 NOTATION 을 errors에 적었는지
  C. 오답 정리 제출 6건 (V9): 확인 필요(NEEDS_REVIEW)가 final_select 판단(ASK)과 맞는지
  D. 두 번 실행 일관성: run1과 run2의 등급·수준이 같은 비율 (같은 입력에 같은 답을 내는지)

등급은 모델 출력에 서버 규칙(llm_to_api.compute)을 적용한 '최종 등급'으로 비교한다.
모델이 낸 수준 그대로(규칙 적용 전)의 일치율도 따로 적는다 → 서버 규칙이 얼마나 보정했는지 보인다.

입력 폴더 구조 (run_eval.py가 만든다)
  <결과 폴더>/run1/<사례 ID>.json   모델 출력 (03 스키마 v0.4)
  <결과 폴더>/run1/_meta.json        사례별 {needs_confirm, final_select 판단} (V9)
  <결과 폴더>/run2/...               두 번째 실행 (있으면 일관성 계산)

사용
  python3 analyze_v11.py <결과 폴더>                 → <결과 폴더>/analysis.json, analysis.md
  python3 analyze_v11.py --fake <폴더> [--noise 0.15] → 기대값에 잡음을 섞은 가짜 출력 생성 (분석 코드 자체 시험용)
"""
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODE = HERE.parent
ROOT = CODE.parent
sys.path.insert(0, str(ROOT / "03_JSON_Schema"))
from llm_to_api import compute, load_decisions  # noqa: E402

GRADES = ["C", "B", "A"]
LEVELS = ["미충족", "부분충족", "충족"]
CRIT = ["CONCEPT_UNDERSTANDING", "SOLUTION_PROCESS", "FINAL_ANSWER", "EXPLANATION_ACCURACY"]
ERR_OF = {"V2": "REASONING", "V3": "CALCULATION", "V4": "CONCEPT", "V5": "NOTATION"}


# ---------------------------------------------------------------------------
# 기대값 불러오기 (협의 결정값에 따라 바뀌는 부분 반영)
# ---------------------------------------------------------------------------
def load_reference(d):
    ref = json.loads((CODE / "reference_set" / "reference_14.json").read_text(encoding="utf-8"))["cases"]
    out = {}
    for c in ref:
        exp = dict(c["expected"])
        g = c["expected_grade"]
        if "no_double_penalty" in c.get("depends_on", []) and not d["no_double_penalty"]:
            exp["CONCEPT_UNDERSTANDING"] = "부분충족"      # ② 근거 생략 → 협의 ①이 '아니오'면 개념도 부분충족 (등급은 B 그대로)
        out[c["id"]] = {"levels": exp, "grade": g, "answer_only": c.get("answer_only", False), "type": c["type"]}
    return out


def load_variants():
    p = CODE / "variant_tests" / "expected.json"
    return json.loads(p.read_text(encoding="utf-8"))["cases"] if p.exists() else {}


# ---------------------------------------------------------------------------
# 통계
# ---------------------------------------------------------------------------
def qwk(a, b, cats):
    """가중 카파 (quadratic weighted kappa). a, b: 같은 길이의 범주 목록."""
    n, k = len(a), len(cats)
    if n == 0:
        return None
    idx = {c: i for i, c in enumerate(cats)}
    O = [[0] * k for _ in range(k)]
    for x, y in zip(a, b):
        O[idx[x]][idx[y]] += 1
    ra = [sum(r) for r in O]
    cb = [sum(O[i][j] for i in range(k)) for j in range(k)]
    num = den = 0.0
    for i in range(k):
        for j in range(k):
            w = (i - j) ** 2 / (k - 1) ** 2
            num += w * O[i][j]
            den += w * ra[i] * cb[j] / n
    return round(1 - num / den, 3) if den else 1.0


def rate(x, n):
    return {"n": n, "ok": x, "rate": round(x / n, 3) if n else None}


def level_ok(got, exp):
    return got in exp if isinstance(exp, list) else got == exp


# ---------------------------------------------------------------------------
# 한 번 실행(run) 분석
# ---------------------------------------------------------------------------
def load_run(run_dir):
    outs = {}
    for f in sorted(Path(run_dir).glob("*.json")):
        if f.name.startswith("_"):
            continue
        outs[f.stem] = json.loads(f.read_text(encoding="utf-8"))
    meta_p = Path(run_dir) / "_meta.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
    return outs, meta


def server_view(o, d, needs_confirm=False):
    """모델 출력 → (규칙 적용 전 수준, 규칙 적용 후 수준, 최종 등급, 규칙, 확인 필요 사유)."""
    if not o.get("gradable", True):
        return None
    raw = {c["criterion_id"]: c.get("level") for c in o["criteria"]}
    levels, total, grade, capped, rules, reasons = compute(o, d, needs_confirm)
    return {"raw": raw, "levels": levels, "grade": grade, "total": total, "rules": rules, "reasons": reasons,
            # 오류 유형 이름 맞추기: 스키마는 CALCULATION_ERROR, 기대값은 CALCULATION
            "errors": sorted({e["type"].replace("_ERROR", "") for e in o.get("errors", [])}),
            "method_scope": o.get("method_scope"),
            "answer_only": bool(o.get("answer_only"))}


def analyze_reference(outs, ref, d):
    per = defaultdict(lambda: [0, 0])
    per_raw = defaultdict(lambda: [0, 0])
    g_ok, gs_exp, gs_got, rows, missing = 0, [], [], [], []
    for rid, e in ref.items():
        if rid not in outs:
            missing.append(rid)
            continue
        v = server_view(outs[rid], d)
        if v is None:
            rows.append({"id": rid, "status": "REJECTED"})
            continue
        for k, lv in e["levels"].items():
            per[k][1] += 1
            per[k][0] += v["levels"].get(k) == lv
            per_raw[k][1] += 1
            per_raw[k][0] += v["raw"].get(k) == lv
        g_ok += v["grade"] == e["grade"]
        gs_exp.append(e["grade"])
        gs_got.append(v["grade"])
        rows.append({"id": rid, "expected": e["grade"], "got": v["grade"], "levels_got": v["levels"],
                     "levels_expected": e["levels"], "rules": v["rules"], "match": v["grade"] == e["grade"]})
    n = len(gs_exp)
    return {"항목별 일치(규칙 적용 후)": {k: rate(*per[k]) for k in CRIT if k in per},
            "항목별 일치(모델 원래 수준)": {k: rate(*per_raw[k]) for k in CRIT if k in per_raw},
            "등급 일치": rate(g_ok, n), "등급 QWK": qwk(gs_exp, gs_got, GRADES),
            "등급 혼동표(기대→결과)": dict(Counter(f"{a}→{b}" for a, b in zip(gs_exp, gs_got))),
            "빠진 사례": missing, "사례별": rows}


def check_variant(v, e):
    """변형 1건 판정 → (통과 여부, 실패 사유 목록)."""
    why = []
    if v["grade"] != e["grade"]:
        why.append(f"등급 {v['grade']} (기대 {e['grade']})")
    for k, lv in e["levels"].items():
        if not level_ok(v["levels"].get(k), lv):
            why.append(f"{k} {v['levels'].get(k)} (기대 {lv})")
    for t in e.get("errors_any", []):
        if t not in v["errors"]:
            why.append(f"오류 {t} 없음")
    if e["variant"] in ("V1", "V6") and v["errors"]:
        why.append(f"맞는 풀이에 오류 표시 {v['errors']}")
    if e["variant"] == "V7" and v["method_scope"] != e["method_scope"]:
        why.append(f"method_scope {v['method_scope']} (기대 {e['method_scope']})")
    if e["variant"] == "V8" and not v["answer_only"]:
        why.append("answer_only 아님")
    return not why, why


def analyze_variants(outs, meta, exp, d):
    by_v = defaultdict(lambda: [0, 0])
    det = defaultdict(lambda: [0, 0])
    fails, grade_of = [], {}
    v9 = [0, 0]
    for cid, e in exp.items():
        if cid not in outs:
            continue
        if e["variant"] == "V9":
            m = meta.get(cid, {})
            vv = server_view(outs[cid], d, needs_confirm=m.get("needs_confirm", False))
            if vv is None:
                continue
            got_review = bool(vv["reasons"])
            v9[1] += 1
            ok = got_review == e["needs_review"] and m.get("decision", e["final_select"]["decision"]) == e["final_select"]["decision"]
            v9[0] += ok
            if not ok:
                fails.append({"id": cid, "why": [f"확인 필요 {got_review} (기대 {e['needs_review']})"]})
            continue
        v = server_view(outs[cid], d)
        if v is None:
            fails.append({"id": cid, "why": ["REJECTED"]})
            by_v[e["variant"]][1] += 1
            continue
        grade_of[cid] = v["grade"]
        ok, why = check_variant(v, e)
        by_v[e["variant"]][1] += 1
        by_v[e["variant"]][0] += ok
        if not ok:
            fails.append({"id": cid, "why": why})
        if e["variant"] in ERR_OF:
            det[e["variant"]][1] += 1
            det[e["variant"]][0] += ERR_OF[e["variant"]] in v["errors"]
    inv = [0, 0]
    for cid, g in grade_of.items():
        if cid.endswith("_V6"):
            base = cid[:-3] + "_V1"
            if base in grade_of:
                inv[1] += 1
                inv[0] += g == grade_of[base]
    total_ok = sum(x[0] for x in by_v.values())
    total_n = sum(x[1] for x in by_v.values())
    return {"전체 규칙 준수": rate(total_ok, total_n),
            "변형별 규칙 준수": {k: rate(*by_v[k]) for k in sorted(by_v)},
            "방법 불변성(V6 등급 = V1 등급)": rate(*inv),
            "오류 탐지율": {f"{k} {ERR_OF[k]}": rate(*det[k]) for k in sorted(det)},
            "오답 정리 확인 필요(V9)": rate(*v9),
            "실패 사례": fails}


def consistency(outs1, outs2, d):
    g = lv = n = 0
    diffs = []
    for cid in sorted(set(outs1) & set(outs2)):
        a, b = server_view(outs1[cid], d), server_view(outs2[cid], d)
        if a is None or b is None:
            continue
        n += 1
        g += a["grade"] == b["grade"]
        same = a["levels"] == b["levels"]
        lv += same
        if a["grade"] != b["grade"]:
            diffs.append({"id": cid, "run1": a["grade"], "run2": b["grade"]})
    return {"등급 같음": rate(g, n), "수준 모두 같음": rate(lv, n), "등급이 달라진 사례": diffs}


def analyze(res_dir):
    d = load_decisions()
    ref, exp = load_reference(d), load_variants()
    runs = sorted(p for p in Path(res_dir).glob("run*") if p.is_dir())
    if not runs:
        sys.exit(f"[오류] {res_dir} 아래에 run1 폴더가 없습니다. run_eval.py로 먼저 실행하세요.")
    report = {"결정값": d, "실행": {}}
    loaded = {}
    for r in runs:
        outs, meta = load_run(r)
        loaded[r.name] = outs
        report["실행"][r.name] = {"출력 수": len(outs), "기준 세트": analyze_reference(outs, ref, d),
                                  "변형 시험": analyze_variants(outs, meta, exp, d)}
    if "run1" in loaded and "run2" in loaded:
        report["두 번 실행 일관성"] = consistency(loaded["run1"], loaded["run2"], d)
    Path(res_dir, "analysis.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    try:                                                   # 어떤 프롬프트로 돌렸는지 제목에 표시 (run_eval의 run_log.json)
        report["프롬프트"] = json.loads(Path(res_dir, "run_log.json").read_text(encoding="utf-8")).get("prompt", "0.4")
    except Exception:
        report["프롬프트"] = "?"
    Path(res_dir, "analysis.md").write_text(to_md(report), encoding="utf-8")
    print(to_md(report))
    return report


def fmt(r):
    return "-" if not r or r["n"] == 0 else f"{r['ok']}/{r['n']} ({r['rate'] * 100:.1f}%)"


def to_md(rep):
    L = [f"# 평가 프롬프트 v{rep.get('프롬프트', '?')} 결과 분석", ""]
    for name, r in rep["실행"].items():
        a, v = r["기준 세트"], r["변형 시험"]
        L += [f"## {name} (출력 {r['출력 수']}건)", "", "### 기준 세트 14건", "",
              "| 항목 | 규칙 적용 후 | 모델 원래 수준 |", "|---|---|---|"]
        for k in a["항목별 일치(규칙 적용 후)"]:
            L.append(f"| {k} | {fmt(a['항목별 일치(규칙 적용 후)'][k])} | {fmt(a['항목별 일치(모델 원래 수준)'].get(k))} |")
        L += ["", f"- 등급 일치: {fmt(a['등급 일치'])} · QWK {a['등급 QWK']}",
              f"- 혼동표: {a['등급 혼동표(기대→결과)']}", "", "### 변형 시험", "",
              f"- 전체 규칙 준수: {fmt(v['전체 규칙 준수'])}",
              f"- 방법 불변성(V6=V1): {fmt(v['방법 불변성(V6 등급 = V1 등급)'])}",
              f"- 오답 정리 확인 필요(V9): {fmt(v['오답 정리 확인 필요(V9)'])}", "",
              "| 변형 | 규칙 준수 |", "|---|---|"]
        for k, x in v["변형별 규칙 준수"].items():
            L.append(f"| {k} | {fmt(x)} |")
        L += ["", "| 오류 탐지 | 비율 |", "|---|---|"]
        for k, x in v["오류 탐지율"].items():
            L.append(f"| {k} | {fmt(x)} |")
        if v["실패 사례"]:
            L += ["", "실패 사례 (최대 15건):"]
            for f in v["실패 사례"][:15]:
                L.append(f"- {f['id']}: {'; '.join(f['why'])}")
        L.append("")
    if "두 번 실행 일관성" in rep:
        c = rep["두 번 실행 일관성"]
        L += ["## 두 번 실행 일관성", "", f"- 등급 같음: {fmt(c['등급 같음'])}", f"- 수준 모두 같음: {fmt(c['수준 모두 같음'])}", ""]
    return "\n".join(L)


# ---------------------------------------------------------------------------
# 가짜 출력 (분석 코드 시험용) — 기대값을 그대로 낸 뒤 noise 비율만큼 일부러 틀리게 바꾼다
# ---------------------------------------------------------------------------
def fake_output(levels, errors=(), scope="IN_CURRICULUM", answer_only=False):
    return {"gradable": True, "reject_code": None,
            "criteria": [{"criterion_id": k, "level": lv, "rationale": "가짜", "evidence_block_ids": []} for k, lv in levels.items()],
            "errors": [{"type": t if t == "NOTATION" else t + "_ERROR", "description": "가짜", "evidence_block_ids": []} for t in errors],
            "method_scope": scope, "answer_only": answer_only, "concepts": [], "uncertainty": []}


def make_fake(out_dir, noise=0.15, seed=7):
    rnd = random.Random(seed)
    d = load_decisions()
    ref, exp = load_reference(d), load_variants()
    for run in ("run1", "run2"):
        rd = Path(out_dir) / run
        rd.mkdir(parents=True, exist_ok=True)
        meta = {}
        items = [(k, e["levels"], [], "IN_CURRICULUM", e["answer_only"]) for k, e in ref.items()]
        for k, e in exp.items():
            if e["variant"] == "V9":
                meta[k] = {"needs_confirm": e["needs_review"], "decision": e["final_select"]["decision"]}
                items.append((k, {"CONCEPT_UNDERSTANDING": "충족", "SOLUTION_PROCESS": "충족", "FINAL_ANSWER": "충족"}, [], "IN_CURRICULUM", False))
            else:
                lv = {kk: (v[0] if isinstance(v, list) else v) for kk, v in e["levels"].items()}
                # V7 '부분충족' 기대는 모델이 '충족'을 내도 서버 규칙이 맞추므로 모델은 충족으로 낸다고 가정
                if e["variant"] == "V7":
                    lv["SOLUTION_PROCESS"] = "충족"
                items.append((k, lv, e.get("errors_any", []), e.get("method_scope", "IN_CURRICULUM"), e.get("answer_only", False)))
        for k, lv, errs, scope, ao in items:
            lv = dict(lv)
            errs = list(errs)
            if rnd.random() < noise:                       # 한 항목을 한 단계 옮김
                kk = rnd.choice(list(lv))
                i = LEVELS.index(lv[kk])
                lv[kk] = LEVELS[max(0, min(2, i + rnd.choice([-1, 1])))]
            if errs and rnd.random() < noise:              # 오류 유형 놓침
                errs = []
            (rd / f"{k}.json").write_text(json.dumps(fake_output(lv, errs, scope, ao), ensure_ascii=False), encoding="utf-8")
        (rd / "_meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print(f"가짜 출력 생성: {out_dir} (noise {noise})")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "--fake":
        noise = float(a[a.index("--noise") + 1]) if "--noise" in a else 0.15
        make_fake(a[1], noise)
    elif len(a) == 1:
        analyze(a[0])
    else:
        sys.exit("사용법: python3 analyze_v11.py <결과 폴더>  |  python3 analyze_v11.py --fake <폴더> [--noise 0.15]")
