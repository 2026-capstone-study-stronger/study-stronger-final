"""시각화 자료 계산. AI는 '무슨 그림을 어떤 식으로' 만 정하고, 값·부호·극값은 여기서 SymPy로 계산한다.

kind
  sign_table     f(x)의 도함수 부호표 (증감표). f에 상수(k 등)가 남아 있어도 f'에 없으면 만든다
  function_plot  y=f(x) 그래프 점 목록 + 극점 표시. 상수가 남아 있으면 만들지 않는다
앱은 이 결과를 그대로 그린다 (그래프 라이브러리, 표 위젯).
"""
from __future__ import annotations

import sys
from pathlib import Path

import sympy as sp

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "line_check"))
from line_check import clean, parse_expr  # noqa: E402

MAX_POINTS = 121


class VizError(Exception):
    pass


def _parse(expr_tex: str, var: str):
    t = clean(expr_tex.strip().strip("$"))
    if "=" in t:                                   # 'f(x)=x^3-3x' → 오른쪽만
        t = t.split("=")[-1]
    e = parse_expr(t)
    if e is None:
        raise VizError(f"식을 읽지 못함: {expr_tex}")
    v = sp.Symbol(var)
    if v not in e.free_symbols:
        raise VizError(f"변수 {var} 가 식에 없음")
    return e, v


def _real_roots(e, v):
    try:
        sols = sp.solve(sp.Eq(e, 0), v)
    except Exception as ex:
        raise VizError(f"도함수의 근을 구하지 못함: {ex}")
    out = []
    for s in sols:
        if s.is_real is False or s.free_symbols:
            continue
        try:
            out.append((float(s), s))
        except TypeError:
            continue
    return sorted(set(out), key=lambda p: p[0])


def _sign(e, v, at):
    val = e.subs(v, at)
    try:
        val = float(val)
    except TypeError:                                   # 정의역 밖(복소수 값) — 11/13 실측 3건
        raise VizError("정의역 밖의 값이 있어 부호를 정할 수 없음")
    return "+" if val > 0 else "-" if val < 0 else "0"


def sign_table(expr_tex: str, var: str = "x") -> dict:
    f, v = _parse(expr_tex, var)
    d = sp.expand(sp.diff(f, v))
    if d.free_symbols - {v}:
        raise VizError("도함수에 상수가 남아 있어 부호를 정할 수 없음")
    roots = _real_roots(d, v)
    xs = [r[0] for r in roots]
    # 구간 대표점: 근 사이 중점, 양 끝은 ±1
    cuts = [xs[0] - 1] + [(a + b) / 2 for a, b in zip(xs, xs[1:])] + [xs[-1] + 1] if xs else [0.0]
    intervals = []
    bounds = [None] + [r[1] for r in roots] + [None]
    for i, c in enumerate(cuts):
        s = _sign(d, v, sp.nsimplify(c))
        intervals.append({"from": None if bounds[i] is None else sp.latex(bounds[i]),
                          "to": None if bounds[i + 1] is None else sp.latex(bounds[i + 1]),
                          "sign": s, "trend": {"+": "증가", "-": "감소", "0": "일정"}[s]})
    crit = []
    for i, (xf, xs_) in enumerate(roots):
        left, right = intervals[i]["sign"], intervals[i + 1]["sign"]
        kind = "극대" if (left, right) == ("+", "-") else "극소" if (left, right) == ("-", "+") else "극값 아님"
        crit.append({"x": sp.latex(xs_), "xValue": xf, "fValue": sp.latex(sp.simplify(f.subs(v, xs_))), "type": kind})
    return {"kind": "sign_table", "variable": var, "expr": sp.latex(sp.expand(f)), "derivative": sp.latex(sp.factor(d)),
            "criticalPoints": crit, "intervals": intervals, "computedBy": "sympy"}


def function_plot(expr_tex: str, var: str = "x", rng=None) -> dict:
    f, v = _parse(expr_tex, var)
    if f.free_symbols - {v}:
        raise VizError("상수가 남은 식은 그래프를 그리지 않음 (값을 넣은 식이 필요)")
    d = sp.diff(f, v)
    roots = _real_roots(d, v) if d.free_symbols else []
    # 볼거리(극값 위치·x절편)가 다 들어오는 범위. AI가 준 범위가 이보다 훨씬 좁으면(꼭짓점 주변만 확대, 11/13 S0225:
    # 68≤x≤72, y축 32396~32400) 의미 없는 그림이 되므로 이 범위로 바꾼다
    pois = [r[0] for r in roots]
    try:
        pois += [z[0] for z in _real_roots(f, v)] if f.free_symbols else []
    except Exception:
        pass
    if pois:
        a, b = min(pois), max(pois)
        pad = max(2.0, (b - a) * 0.15)
        span = (a - pad, b + pad)
    else:
        span = (-3.0, 3.0)
    if rng and len(rng) == 2 and rng[0] < rng[1]:
        lo, hi = float(rng[0]), float(rng[1])
        if pois and (hi - lo) < 0.25 * (span[1] - span[0]):
            lo, hi = min(lo, span[0]), max(hi, span[1])
    else:
        lo, hi = span
    fn = sp.lambdify(v, f, "math")
    pts = []
    for i in range(MAX_POINTS):
        xv = lo + (hi - lo) * i / (MAX_POINTS - 1)
        try:
            yv = float(fn(xv))
        except (ValueError, ZeroDivisionError, OverflowError):
            continue
        pts.append([round(xv, 4), round(yv, 4)])
    # 극값 점은 찍지 않는다: 최대·최소를 묻는 문제에서 점 좌표가 곧 답이 된다 (11/13 S0225: x=70에 점 → 가격 180원).
    # 모양으로 '어디서 최대인지'를 스스로 찾게 하고, 정확한 값은 부호표(sign_table)나 모범 수정에서 본다
    marks = []
    return {"kind": "function_plot", "variable": var, "expr": sp.latex(sp.expand(f)), "range": [lo, hi],
            "points": pts, "marks": marks, "computedBy": "sympy"}


def build(spec: dict | None):
    """AI의 visual 스펙 → (자료 목록, 문제 메시지 목록)."""
    if not spec:
        return [], []
    try:
        if spec["kind"] == "sign_table":
            return [sign_table(spec["expr"], spec.get("variable") or "x")], []
        if spec["kind"] == "function_plot":
            return [function_plot(spec["expr"], spec.get("variable") or "x", spec.get("range"))], []
        return [], [f"모르는 시각화 종류 {spec['kind']}"]
    except VizError as ex:
        return [], [str(ex)]
    except Exception as ex:                             # 그림은 부가 기능: 어떤 계산 오류도 첨삭 전체를 멈추지 않게
        return [], [f"그림 계산 실패 ({type(ex).__name__})"]
