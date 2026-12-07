"""세부 채점 일치도 (11/02, 대경). 교수님 중간 피드백 대응:
'A/B/C 일치도는 높게 나오는 게 당연하다 → 내부는 훨씬 세부 기준으로 채점하고 그 일치도를 재라.'

층(layer)별로 두 채점자(사람 A·B, AI run1·run2, AI·정답)를 비교한다.
  L1 등급        A/B/C                      일치율, QWK
  L2 기준 수준    개념·풀이·최종답 3단계        기준별 일치율, QWK
  L3 평가 요소    평가요소표의 요소별 확인/부분/없음  일치율, Cohen κ (요소 이름으로 짝지음)
  L4 오류         (유형) / (유형+근거 블록)      문항별 F1 평균
  L5 오개념       오개념 사전 ID                두 쪽 중 하나라도 적은 문항에서 일치율
  L6 10점 점수    요소에서 계산한 세부 점수       MAE, ±1점 이내 비율, ICC(2,1)
모든 지표에 문항 단위 부트스트랩 95% 신뢰구간(1,000회, 시드 고정)을 붙인다.
같은 표에 사람–사람 기준선을 함께 내면 'AI가 사람끼리만큼 맞는가'를 볼 수 있다.

10점 세부 점수 (제안, SCORE10 상수로 조정): 개념 이해 0~3 + 풀이 요소 0~5 + 최종 답 0~2
  개념: 충족 3 / 부분 1.5 / 미충족 0
  요소: (핵심 요소 가중 2, 나머지 1) 확인 1·부분 0.5·없음 0 의 가중 평균 × 5
  최종 답: 충족 2 / 부분 1 / 미충족 0

입력 형식 (어느 쪽이든 자동 인식)
  - 라벨 파일(사람): {"raterId": "...", "items": [{"itemId", "grade", "levels": {...}, "elements": {"요소 글": "확인|부분|없음"},
                     "errors": [{"type","blockId"}], "misconceptionId"}]}   ← template 명령으로 빈 양식 생성
  - AI 결과 폴더: run_eval 결과의 run1/ 또는 run2/ (03_llm_eval_output 형식, 파일 이름 = itemId)
  - 변형 정답: variant (expected.json + 바뀐 블록을 근거로)

사용
  python fine_agreement.py compare 결과/run1 variant                 # AI vs 변형 정답
  python fine_agreement.py compare 결과/run1 결과/run2               # AI 두 번 실행 일관성
  python fine_agreement.py compare labels_A.json labels_B.json labels_AI.json   # 세 쪽 모든 쌍
  python fine_agreement.py template --cases P01_V4 P04_V2 > 라벨양식.json      # 사람 채점 양식
  python fine_agreement.py selftest
"""
from __future__ import annotations

import json
import math
import random
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODE = HERE.parent
REPO = CODE.parent
sys.path.insert(0, str(REPO / "03_JSON_Schema"))

GRADES = ["C", "B", "A"]
LEVELS = ["미충족", "부분충족", "충족"]
ELEM = {"없음": 0.0, "부분": 0.5, "확인": 1.0}
CRIT = ["CONCEPT_UNDERSTANDING", "SOLUTION_PROCESS", "FINAL_ANSWER"]
SCORE10 = {"concept": {"충족": 3, "부분충족": 1.5, "미충족": 0}, "elements_max": 5, "final": {"충족": 2, "부분충족": 1, "미충족": 0}}
ETYPE = {"CALCULATION": "CALCULATION_ERROR", "CONCEPT": "CONCEPT_ERROR", "REASONING": "REASONING_ERROR", "NOTATION": "NOTATION"}


# ------------------------------------------------------------------ 지표
def qwk(a, b, cats):
    """가중 카파 (이차 가중). 범주가 하나뿐이면 일치 여부로 1 또는 0."""
    k = len(cats); idx = {c: i for i, c in enumerate(cats)}
    pairs = [(idx[x], idx[y]) for x, y in zip(a, b) if x in idx and y in idx]
    if not pairs:
        return None
    n = len(pairs)
    O = [[0] * k for _ in range(k)]
    for i, j in pairs:
        O[i][j] += 1
    ra = [sum(O[i]) for i in range(k)]; rb = [sum(O[i][j] for i in range(k)) for j in range(k)]
    num = den = 0.0
    for i in range(k):
        for j in range(k):
            w = (i - j) ** 2 / (k - 1) ** 2
            num += w * O[i][j]
            den += w * ra[i] * rb[j] / n
    return 1.0 if den == 0 else 1 - num / den


def kappa(a, b):
    pairs = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
    if not pairs:
        return None
    n = len(pairs)
    po = sum(x == y for x, y in pairs) / n
    ca, cb = Counter(x for x, _ in pairs), Counter(y for _, y in pairs)
    pe = sum(ca[c] * cb[c] for c in set(ca) | set(cb)) / n / n
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def f1(x: set, y: set):
    if not x and not y:
        return 1.0
    tp = len(x & y)
    return 0.0 if tp == 0 else 2 * tp / (len(x) + len(y))


def icc21(a, b):
    """ICC(2,1): 두 채점자, 절대 일치."""
    n = len(a)
    if n < 2:
        return None
    rows = list(zip(a, b)); k = 2
    gm = sum(a + b) / (n * k)
    rm = [(x + y) / 2 for x, y in rows]; cm = [sum(a) / n, sum(b) / n]
    ssr = k * sum((m - gm) ** 2 for m in rm); ssc = n * sum((m - gm) ** 2 for m in cm)
    sst = sum((v - gm) ** 2 for r in rows for v in r); sse = sst - ssr - ssc
    msr, msc, mse = ssr / (n - 1), ssc / (k - 1), sse / ((n - 1) * (k - 1))
    den = msr + (k - 1) * mse + k * (msc - mse) / n
    return None if den == 0 else (msr - mse) / den


def boot(items, fn, n=1000, seed=0):
    """문항을 복원 추출해 지표를 다시 계산 → (값, 하한, 상한)."""
    val = fn(items)
    if val is None or len(items) < 3:
        return val, None, None
    rnd = random.Random(seed); vals = []
    for _ in range(n):
        s = [items[rnd.randrange(len(items))] for _ in items]
        v = fn(s)
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            vals.append(v)
    vals.sort()
    return val, vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1]


# ------------------------------------------------------------------ 정규화
def score10(it):
    lv = it.get("levels", {})
    if lv.get("CONCEPT_UNDERSTANDING") not in LEVELS or lv.get("FINAL_ANSWER") not in LEVELS:
        return None
    el = it.get("elements") or {}
    core = set(it.get("coreElements") or [])
    if el:
        w = {e: (2 if e in core else 1) for e in el}
        frac = sum(ELEM.get(v, 0) * w[e] for e, v in el.items()) / sum(w.values())
    else:  # 요소 표가 없으면 풀이 수준으로 대신
        frac = {"충족": 1, "부분충족": 0.5, "미충족": 0}.get(lv.get("SOLUTION_PROCESS"), 0)
    return SCORE10["concept"][lv["CONCEPT_UNDERSTANDING"]] + SCORE10["elements_max"] * frac + SCORE10["final"][lv["FINAL_ANSWER"]]


def _norm_el(t):
    return "".join(ch for ch in t if ch.isalnum())[:40]


def from_ai(o):
    lv = {c["criterion_id"]: c["level"] for c in o.get("criteria", [])}
    try:  # 서버 규칙(최종 답 상한 등)을 적용한 최종 등급 — analyze_v11과 같은 기준
        from llm_to_api import compute
        g = compute(o)[2]
    except Exception:
        g = None
    el = {_norm_el(e["element"]): e["status"] for e in o.get("element_checks", [])}
    core = [_norm_el(e["element"]) for e in o.get("element_checks", []) if e.get("core")]
    errs = [{"type": e["type"], "blockId": (e.get("evidence_block_ids") or [None])[0]} for e in o.get("errors", [])]
    it = {"grade": o.get("grade") or g, "levels": lv, "elements": el, "coreElements": core, "errors": errs,
          "misconceptionId": o.get("misconception_id")}
    if not it["grade"]:
        pts = {"충족": 2, "부분충족": 1, "미충족": 0}
        if lv.get("CONCEPT_UNDERSTANDING") in pts and lv.get("SOLUTION_PROCESS") in pts:
            t = pts[lv["CONCEPT_UNDERSTANDING"]] + pts[lv["SOLUTION_PROCESS"]]
            it["grade"] = "A" if t == 4 else "B" if t >= 2 else "C"
    return it


def load(src):
    """→ (이름, {itemId: 정규화 문항})"""
    p = Path(src)
    if src == "variant":
        sys.path.insert(0, str(CODE / "feedback"))
        from run_feedback import changed_block  # noqa: E402
        exp = json.loads((CODE / "variant_tests" / "expected.json").read_text(encoding="utf-8"))["cases"]
        out = {}
        for cid, e in exp.items():
            if "levels" not in e:
                continue
            lv = {k: (v[0] if isinstance(v, list) else v) for k, v in e["levels"].items()}
            blk = None if cid.endswith("V1") else changed_block(cid)
            out[cid] = {"grade": e.get("grade"), "levels": lv, "elements": {}, "coreElements": [],
                        "errors": [{"type": ETYPE[t], "blockId": blk} for t in e.get("errors_any", []) if t in ETYPE],
                        "misconceptionId": None, "_alt_levels": {k: v for k, v in e["levels"].items() if isinstance(v, list)}}
        return "변형 정답", out
    if p.is_dir():
        return p.name, {f.stem: from_ai(json.loads(f.read_text(encoding="utf-8"))) for f in sorted(p.glob("*.json")) if not f.name.startswith("_")}
    d = json.loads(p.read_text(encoding="utf-8"))
    out = {}
    for it in d["items"]:  # 요소 이름은 AI 출력과 짝짓도록 정규화 (띄어쓰기·기호 무시)
        it = {**it, "elements": {_norm_el(k): v for k, v in (it.get("elements") or {}).items() if v},
              "coreElements": [_norm_el(k) for k in it.get("coreElements") or []], "errors": it.get("errors") or []}
        out[it["itemId"]] = it
    return d.get("raterId", p.stem), out


# ------------------------------------------------------------------ 비교
def compare(A, B):
    keys = sorted(set(A) & set(B))
    rows = [(A[k], B[k]) for k in keys]
    res = {"n": len(rows)}
    if not rows:
        return res

    def g_exact(rs):
        v = [(a["grade"], b["grade"]) for a, b in rs if a.get("grade") and b.get("grade")]
        return sum(x == y for x, y in v) / len(v) if v else None

    def g_qwk(rs):
        return qwk([a.get("grade") for a, _ in rs], [b.get("grade") for _, b in rs], GRADES)
    res["L1 등급 일치율"] = boot(rows, g_exact)
    res["L1 등급 QWK"] = boot(rows, g_qwk)
    for c in CRIT:
        def lv_exact(rs, c=c):
            v = []
            for a, b in rs:
                x, y = a["levels"].get(c), b["levels"].get(c)
                if x and y:
                    ok = x == y or x in (b.get("_alt_levels", {}).get(c) or []) or y in (a.get("_alt_levels", {}).get(c) or [])
                    v.append(ok)
            return sum(v) / len(v) if v else None
        res[f"L2 {c} 일치율"] = boot(rows, lv_exact)

    def el_pairs(rs):
        out = []
        for a, b in rs:
            for e in set(a.get("elements") or {}) & set(b.get("elements") or {}):
                out.append((a["elements"][e], b["elements"][e]))
        return out
    if el_pairs(rows):
        res["L3 요소 일치율"] = boot(rows, lambda rs: (lambda p: sum(x == y for x, y in p) / len(p) if p else None)(el_pairs(rs)))
        res["L3 요소 κ"] = boot(rows, lambda rs: (lambda p: kappa([x for x, _ in p], [y for _, y in p]) if p else None)(el_pairs(rs)))
    res["L4 오류 유형 F1"] = boot(rows, lambda rs: sum(f1({e["type"] for e in a["errors"]}, {e["type"] for e in b["errors"]}) for a, b in rs) / len(rs))
    res["L4 오류 유형+위치 F1"] = boot(rows, lambda rs: sum(f1({(e["type"], e["blockId"]) for e in a["errors"]},
                                                              {(e["type"], e["blockId"]) for e in b["errors"]}) for a, b in rs) / len(rs))

    def mc(rs):
        v = [a.get("misconceptionId") == b.get("misconceptionId") for a, b in rs if a.get("misconceptionId") or b.get("misconceptionId")]
        return sum(v) / len(v) if v else None
    if mc(rows) is not None:
        res["L5 오개념 일치율"] = boot(rows, mc)

    def s_pairs(rs):
        return [(score10(a), score10(b)) for a, b in rs if score10(a) is not None and score10(b) is not None]
    if s_pairs(rows):
        res["L6 10점 MAE"] = boot(rows, lambda rs: (lambda p: sum(abs(x - y) for x, y in p) / len(p) if p else None)(s_pairs(rs)))
        res["L6 10점 ±1 이내"] = boot(rows, lambda rs: (lambda p: sum(abs(x - y) <= 1 for x, y in p) / len(p) if p else None)(s_pairs(rs)))
        res["L6 10점 ICC(2,1)"] = boot(rows, lambda rs: (lambda p: icc21([x for x, _ in p], [y for _, y in p]) if len(p) > 2 else None)(s_pairs(rs)))
    return res


def fmt(v):
    val, lo, hi = v
    if val is None:
        return "—"
    s = f"{val:.3f}" if isinstance(val, float) else str(val)
    return s + (f" [{lo:.2f}, {hi:.2f}]" if lo is not None else "")


def report(sources):
    loaded = [load(s) for s in sources]
    pairs = [(i, j) for i in range(len(loaded)) for j in range(i + 1, len(loaded))]
    results = {f"{loaded[i][0]} – {loaded[j][0]}": compare(loaded[i][1], loaded[j][1]) for i, j in pairs}
    metrics = []
    for r in results.values():
        for k in r:
            if k != "n" and k not in metrics:
                metrics.append(k)
    head = "| 층·지표 | " + " | ".join(f"{p} (n={r['n']})" for p, r in results.items()) + " |"
    lines = [head, "|" + "---|" * (len(results) + 1)]
    for m in metrics:
        lines.append(f"| {m} | " + " | ".join(fmt(r.get(m, (None, None, None))) for r in results.values()) + " |")
    return "\n".join(lines), results


# ------------------------------------------------------------------ 라벨 양식
def template(cases):
    rows = json.loads((REPO / "04_개념사전" / "평가요소표_미적분1_v0.json").read_text(encoding="utf-8"))["rows"]
    els = {r["concept_code"]: (r["elements"] if isinstance(r["elements"], list) else json.loads(r["elements"].replace("'", '"'))) for r in rows}
    exp = json.loads((CODE / "variant_tests" / "expected.json").read_text(encoding="utf-8"))["cases"]
    items = []
    for cid in cases:
        concept = exp.get(cid, {}).get("concept")
        items.append({"itemId": cid, "concept": concept, "grade": None,
                      "levels": {c: None for c in CRIT},
                      "elements": {e: None for e in els.get(concept, [])},
                      "coreElements": [e for e in els.get(concept, []) if e.startswith("★")],
                      "errors": [], "misconceptionId": None, "_안내": "elements 값: 확인/부분/없음. errors: [{type, blockId}]. 오개념은 05_피드백자료 사전 ID"})
    return {"raterId": "이름을 쓰세요", "rubric": "v1.1", "items": items}


def selftest():
    ok = lambda c, m: print(("  ✓ " if c else "  ✗ ") + m) or c
    r = [ok(abs(qwk(list("AABBC"), list("AABBC"), GRADES) - 1) < 1e-9, "QWK 완전 일치 = 1"),
         ok(qwk(list("AC"), list("CA"), GRADES) < 0, "QWK 정반대 < 0"),
         ok(abs(kappa([1, 1, 0, 0], [1, 1, 0, 0]) - 1) < 1e-9, "κ 완전 일치 = 1"),
         ok(abs(f1({1, 2}, {2, 3}) - 0.5) < 1e-9, "F1 = 0.5"),
         ok(abs(icc21([1, 2, 3, 4], [1, 2, 3, 4]) - 1) < 1e-9, "ICC 완전 일치 = 1")]
    it = {"levels": {"CONCEPT_UNDERSTANDING": "충족", "SOLUTION_PROCESS": "충족", "FINAL_ANSWER": "충족"},
          "elements": {"a": "확인", "b": "부분"}, "coreElements": ["a"]}
    r.append(ok(abs(score10(it) - (3 + 5 * (2 * 1 + 0.5) / 3 + 2)) < 1e-9, "10점 = 3 + 5×(가중 요소) + 2"))
    _, v = load("variant")
    res = compare(v, v)
    r.append(ok(res["L1 등급 일치율"][0] == 1 and res["L4 오류 유형+위치 F1"][0] == 1, f"변형 정답끼리 비교 = 1 (n={res['n']})"))
    print(f"\n{sum(r)}/{len(r)} 통과")
    return all(r)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "selftest"
    if cmd == "compare":
        table, res = report(sys.argv[2:])
        print(table)
    elif cmd == "template":
        cases = sys.argv[sys.argv.index("--cases") + 1:] if "--cases" in sys.argv else []
        print(json.dumps(template(cases), ensure_ascii=False, indent=1))
    else:
        sys.exit(0 if selftest() else 1)
