"""
수식 연결 검사 (SymPy) — 전사 오류 내부 개선 대안 ①
=====================================================

무엇을 하나
-----------
학생 풀이를 전사한 JSON(student_blocks)에서 수식을 꺼내,
"앞 줄과 뒤 줄이 수학적으로 같은 내용인가"를 기계적으로 확인한다.

예) 앞 줄  [-1/3 x^3 + x^2 + 6x]_{-1+√7}^{k}
    뒤 줄  -1/3 k^3 + k^2 + 6k - (20/3 + 2/3 √7)
    → 실제로 계산하면 28/3 이어야 하는데 20/3 → "의심 줄"로 표시

의심 줄이 나오면 (1) 전사가 숫자를 잘못 읽었거나 (2) 학생이 실제로 계산을 틀린 것이다.
어느 쪽인지는 이 코드가 판단하지 않는다. 의심 줄만 사진과 다시 대조(대안 ⑤ "의심 줄만 다시 읽기")하면
전체를 다시 읽는 것보다 비용이 훨씬 적다.

판정 종류
---------
OK_EQUAL     두 식이 같다 (항등식)
OK_SCALED    상수배만 다르다 (예: 2/3k^3-2k^2-12k → 2k^3-6k^2-36k, 양변에 3을 곱함)
OK_SOLUTION  방정식끼리 해가 같거나, 뒤 방정식의 해가 앞 방정식 해의 일부다 (근 하나 고르기)
FLAG         비교할 수 있는데 같지 않다 → 의심 줄
SKIP_PARSE   한쪽이라도 SymPy로 바꾸지 못함 (⋯, 그림 설명, 기호 정의 등)
SKIP_NEW     뒤 줄에 앞 줄에 없던 문자가 새로 나옴 → 다른 사실을 쓴 것이라 비교하지 않음
SKIP_TYPE    식과 방정식처럼 종류가 달라 비교하지 않음

오경보를 줄이는 장치
--------------------
- 새 문자가 나오면 비교하지 않는다 (예: b_3 = -d + a_3 → a + d 는 a_3=a+2d를 알아야 해서 건너뜀)
- 상수배, 해 집합 비교를 허용한다 (방정식 정리·근 선택은 정상 단계)
- 'f(x)=', 'b_3=' 처럼 이름만 있는 왼쪽은 정의로 보고 비교에서 뺀다
- (10/24 오후, 변형 시험에서 찾은 오경보) 같은 줄의 근·값 나열('$x=-1$, $x=3$'), 글+수식 여러 개인 설명 문장,
  '[증감표: …]' 줄, 글 뒤의 '= …'('거리 $=...$'), 극한 기호·함수 기호의 값(f'(1), g(2))은 비교하지 않는다
"""
from __future__ import annotations

import json
import random
import re
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path

import sympy as sp
from sympy.core.function import AppliedUndef
from sympy.parsing.latex import parse_latex

# ---------------------------------------------------------------------------
# 1. LaTeX 정리
# ---------------------------------------------------------------------------
MATH_RE = re.compile(r"\$(.+?)\$", re.S)
BRACKET_OPEN = r"\left["
BRACKET_CLOSE = r"\right]"
UNSUPPORTED = (r"\cdots", r"\ldots", r"\overline", r"\pm", r"\mp", r"\int", r"\sum",
               r"\begin", r"\rightarrow", r"\therefore", r"_n", "P_", "C_", r"\log",
               r"\left[", r"\right]",
               "<", ">", r"\le", r"\ge", r"\neq", r"\lt", r"\gt",   # 부등식은 비교하지 않음 (10/24)
               r"\lim")                                                # 극한 기호는 값 계산을 하지 않음 (10/24 오후)

# 함수 기호의 값(f'(1), g(2), f''(x), x(1) 등)은 정의를 알아야 비교할 수 있으므로 비교하지 않는다 (10/24 오후)
FUNC_VALUE_RE = re.compile(r"(?:\b|^|[^A-Za-z\\])(?:[fgFG]'*|[A-Za-z]'+)\(|(?:^|[^A-Za-z\\])[xv]\(\s*-?\d")


def clean(tex: str) -> str:
    """전사 LaTeX를 SymPy가 읽을 수 있게 다듬는다."""
    t = tex.strip()
    t = t.rstrip(".").strip()             # 문장 끝 마침표 '6.' → '6'
    t = re.sub(r"^\\(therefore|rightarrow|Rightarrow)\s*", "", t)   # 줄 앞 '∴', '→'
    t = t.replace(r"\times", r"\cdot")
    t = t.replace(r"\left(", "(").replace(r"\right)", ")")
    # \left 없이 쓴 정적분 계산 표기 '[F]_{a}^{b}' → '\left[F\right]_{a}^{b}' (10/27 실측: 전사가 \left를 빼고 씀)
    t = re.sub(r"(?<!\\left)\[([^\[\]]*)\](?=\s*[_^])", lambda m: r"\left[" + m.group(1) + r"\right]", t)
    t = re.sub(r"\\[,;! ]", " ", t)        # LaTeX 공백 명령
    t = re.sub(r"\.\s*$", "", t)
    t = re.sub(r"\.(?=\s*=)", "", t)       # 'a_3. = a+d' 의 마침표
    return t.strip()


def fix_implicit_mul(t: str) -> str:
    """'2k(k^2-3k)'를 parse_latex가 함수 k(...)로 읽지 않게 'k\\cdot(' 로 바꾼다.
    f, g 같은 함수 이름은 그대로 둔다."""
    return re.sub(r"(?<![A-Za-z\\])([a-eh-zA-EH-Z])\s*\(", r"\1\\cdot (", t)


def is_supported(t: str) -> bool:
    return not any(u in t for u in UNSUPPORTED)


def _braced(t: str, i: int):
    """t[i]가 '{'일 때 짝이 맞는 '}'까지의 내용과 끝 위치."""
    assert t[i] == "{"
    depth = 0
    for j in range(i, len(t)):
        depth += {"{": 1, "}": -1}.get(t[j], 0)
        if depth == 0:
            return t[i + 1:j], j + 1
    raise ValueError("괄호 짝이 맞지 않음")


def find_bracket_eval(t: str):
    """'\\left[ F \\right]_{a}^{b}' 를 찾아 (앞, F, a, b, 뒤) 반환. 없으면 None."""
    i = t.find(BRACKET_OPEN)
    if i < 0:
        return None
    j = t.find(BRACKET_CLOSE, i)
    if j < 0:
        return None
    body = t[i + len(BRACKET_OPEN):j]
    k = j + len(BRACKET_CLOSE)
    lo = hi = None
    for _ in range(2):
        if k < len(t) and t[k] in "_^":
            mark = t[k]
            k += 1
            if t[k] == "{":
                val, k = _braced(t, k)
            else:
                val, k = t[k], k + 1
            if mark == "_":
                lo = val
            else:
                hi = val
    return t[:i], body, lo, hi, t[k:]


def _coef(before: str):
    """대괄호 앞 계수: '' → 1, '-' → -1, '2' → 2, 그 밖은 None(비교 안 함)."""
    before = before.strip()
    if before in ("", "="):
        return 1
    if before == "-":
        return -1
    if re.fullmatch(r"-?\d+", before):
        return int(before)
    return None


def parse_expr(t: str):
    """식 하나를 SymPy 식으로 바꾼다. 못 바꾸면 None.

    대괄호 처리
      2[ F ]_{a}^{b}  → 2·(F(b) − F(a))   (정적분 계산 표기, 변수는 x)
      2[ ... ]        → 2·(...)            (그냥 묶음)
    """
    m = find_bracket_eval(t)
    if m:
        before, body_raw, lo_raw, hi_raw, after = m
        coef = _coef(before)
        if coef is None or after.strip():
            return None
        try:
            body = parse_latex(fix_implicit_mul(body_raw))
            if lo_raw is None or hi_raw is None:
                return sp.expand(coef * body)
            lo = parse_latex(fix_implicit_mul(lo_raw))
            hi = parse_latex(fix_implicit_mul(hi_raw))
            # 적분 변수: 본문에 문자가 하나뿐이면 그 문자(t 등), 아니면 x (10/24)
            fs = sorted(body.free_symbols, key=str)
            x = fs[0] if len(fs) == 1 else sp.Symbol("x")
            return sp.expand(coef * (body.subs(x, hi) - body.subs(x, lo)))
        except Exception:
            return None
    if not is_supported(t):
        return None
    try:
        e = parse_latex(fix_implicit_mul(t))
        if isinstance(e, sp.Equality):
            return None
        return e.subs({sp.Symbol("pi"): sp.pi, sp.Symbol("e"): sp.E})   # \pi 를 원주율로
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 2. 한 줄 = '진술(statement)'.  'A = B = C' 처럼 등호로 이어진 부분(part)들로 나눈다
# ---------------------------------------------------------------------------
@dataclass
class Statement:
    block_id: str
    line_no: int          # 블록 안 줄 번호(1부터)
    raw: str              # 원래 LaTeX
    parts_raw: list
    parts: list           # SymPy 식 또는 None
    leading_eq: bool      # '= ...' 로 시작(앞 줄에 이어짐)
    low_confidence: bool
    mention: bool = False     # 한 줄에 글+수식 여러 개 → 나열/설명 문장 (앞뒤 줄과 비교하지 않음, 10/24 오후)
    ends_math: bool = True    # 줄이 수식으로 끝남 → 다음 줄 '= ...'이 이어 붙을 수 있음
    prose_prefix: bool = False  # 수식 앞에 글이 있음 (예: '거리 $=...$') → '= ...'라도 앞 줄에 잇지 않음

    @property
    def kind(self):
        n = len(self.parts)
        if n == 1:
            return "expr"
        return "eq"


NAME_RE = re.compile(r"^\s*(?:[A-Za-z](?:_\{?\w+\}?)?(?:'+)?(?:\((?:[a-z]|-?[\w.]+)\))?|f\(x\)|f'\(x\))\s*$")
# 예: f(x), f'(x), b_3, x_1, k, 그리고 f(3), f(-1) 같은 함숫값 이름 (10/23 추가)


def is_name(raw: str) -> bool:
    """'f(x)', 'b_3', 'x_1', 'k' 처럼 이름만 있는 왼쪽인지 (정의로 취급)."""
    return bool(NAME_RE.match(raw))


def split_top_level_eq(t: str):
    parts, depth, cur = [], 0, ""
    for ch in t:
        if ch in "({[":
            depth += 1
        elif ch in ")}]":
            depth -= 1
        if ch == "=" and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    return parts


ARROW_RE = re.compile(r"\\to\b|\\rightarrow|\\Rightarrow|\\longrightarrow|→|⇒")
NOTE_RE = re.compile(r"\((?=[^()]*[가-힣])[^()]*(?:\([^()]*\)[^()]*)*\)")


def split_top_level_comma(t: str):
    parts, depth, cur = [], 0, ""
    for ch in t:
        depth += {"(": 1, "{": 1, "[": 1, ")": -1, "}": -1, "]": -1}.get(ch, 0)
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    return [p for p in (x.strip() for x in parts) if p]


def statements_from_block(block) -> list[Statement]:
    out = []
    content = block["content"]
    if content.strip().startswith("["):        # [그림: ...], [보기 체크] 같은 설명 블록
        return out
    for line_no, line in enumerate(content.split("\n"), 1):
        if line.strip().startswith("["):           # 블록 중간의 [증감표: ...] 같은 설명 줄 (10/24 오후)
            continue
        # '(밑에 $-d$)', '(b 위에 $a+2$를 적음: ...)' 같은 여백 메모는 풀이 줄이 아니므로 뺀다
        line = NOTE_RE.sub("", line)
        found = MATH_RE.findall(line)
        prose = re.sub(MATH_RE, "", line)
        has_prose = bool(re.search(r"[가-힣]", prose))
        mention = has_prose and len(found) >= 2
        ends_math = not re.search(r"[가-힣]", line.rsplit("$", 1)[-1]) if "$" in line else False   # 끝에 글(한글)이 붙었는지
        prefix = bool(re.search(r"[가-힣]", line.split("$", 1)[0])) if "$" in line else False
        segs = []
        for seg in found:
            # 'A=0 \to B=0', 'A ⇒ B': 화살표 양쪽은 '같다'가 아니라 '이어서 얻은 식'이므로 따로 진술로 나눈다 (12/5 실제 제출)
            for piece in ARROW_RE.split(seg):
                segs.extend(split_top_level_comma(piece))     # 'a=1,\ b=3' → 'a=1', 'b=3'
        for seg in segs:
            t = clean(seg)
            if not t:
                continue
            leading = t.startswith("=")
            if leading:
                t = t[1:].strip()
            raw_parts = [p.strip() for p in split_top_level_eq(t)]
            raw_parts = [clean(p) for p in raw_parts]
            if raw_parts and raw_parts[-1] == "":       # '... =' 로 끝나는 줄
                raw_parts = raw_parts[:-1]
            if not raw_parts:
                continue
            parsed = [parse_expr(p) for p in raw_parts]
            out.append(Statement(block["block_id"], line_no, seg, raw_parts, parsed,
                                 leading, bool(block.get("low_confidence")),
                                 mention, ends_math, prefix))
    return out


# ---------------------------------------------------------------------------
# 3. 비교
# ---------------------------------------------------------------------------
def _num_samples(e1, e2, syms, n=6):
    rnd = random.Random(0)
    vals = []
    for _ in range(n):
        sub = {s: sp.Rational(rnd.randint(11, 47), 10) for s in syms}
        try:
            a, b = complex(e1.subs(sub).evalf()), complex(e2.subs(sub).evalf())
        except Exception:
            return None
        vals.append((a, b))
    return vals


def same_value(e1, e2) -> bool:
    syms = sorted(e1.free_symbols | e2.free_symbols, key=str)
    if not syms:
        try:
            return abs(complex(e1.evalf()) - complex(e2.evalf())) < 1e-9 * max(1, abs(complex(e1.evalf())))
        except Exception:
            return sp.simplify(e1 - e2) == 0
    vals = _num_samples(e1, e2, syms)
    if vals is None:
        return False
    return all(abs(a - b) < 1e-8 * max(1, abs(a)) for a, b in vals)


def scalar_multiple(e1, e2) -> bool:
    syms = sorted(e1.free_symbols | e2.free_symbols, key=str)
    if not syms:
        return False                 # 숫자끼리 상수배는 '같다'가 아니다
    vals = _num_samples(e1, e2, syms)
    if vals is None:
        return False
    ratios = []
    for a, b in vals:
        if abs(a) < 1e-12 or abs(b) < 1e-12:
            continue
        ratios.append(b / a)
    return len(ratios) >= 3 and all(abs(r - ratios[0]) < 1e-8 * max(1, abs(ratios[0])) for r in ratios)


def const_scaled(e1, e2) -> bool:
    """숫자끼리: 둘 다 무리수를 포함하고 비가 ±2, ±3, ±1/2, ±1/3, -1이면 상수배로 본다.
    (28/9+2/3√7 → 56/9+4/3√7 처럼 괄호 앞 계수를 곱한 단계. 유리수끼리는 우연히 맞기 쉬워 제외)"""
    if e1.free_symbols or e2.free_symbols:
        return False
    try:
        a, b = sp.nsimplify(e1), sp.nsimplify(e2)
        if a == 0 or a.is_rational or b.is_rational:
            return False
        r = sp.nsimplify(sp.simplify(b / a))
        return r in {2, 3, -2, -3, sp.Rational(1, 2), sp.Rational(1, 3), -sp.Rational(1, 2), -sp.Rational(1, 3), -1}
    except Exception:
        return False


def is_factor(e1, e2) -> bool:
    """다항식에서 e2가 e1을 나누어떨어지게 하는 인수인가 (2k(k-6)(k+3) → (k-6)(k+3))."""
    syms = list(e1.free_symbols | e2.free_symbols)
    if len(syms) != 1:
        return False
    try:
        p1, p2 = sp.Poly(sp.expand(e1), syms[0]), sp.Poly(sp.expand(e2), syms[0])
        if p2.degree() < 1 or p2.degree() >= p1.degree():
            return False
        return p1.rem(p2).is_zero
    except Exception:
        return False


def eq_residual(st: Statement):
    """방정식 'L = R' → L - R (정의 형태 'k = 5'도 k - 5).
    'f(-1) = 5+k = 10'처럼 이어진 식은 마지막 두 부분(5+k = 10)을 방정식으로 본다 (10/23 추가)."""
    if len(st.parts) < 2 or st.parts[-1] is None or st.parts[-2] is None:
        return None
    if len(st.parts) > 2 and not (st.parts[-2].free_symbols and not st.parts[-1].free_symbols):
        return None
    return st.parts[-2] - st.parts[-1]


def solutions(expr):
    syms = list(expr.free_symbols)
    if len(syms) != 1:
        return None
    try:
        sol = sp.solve(sp.Eq(expr, 0), syms[0])
        return syms[0], {sp.nsimplify(s) for s in sol}
    except Exception:
        return None


@dataclass
class PairResult:
    sample: str
    a_block: str
    a_line: int
    a: str
    b_block: str
    b_line: int
    b: str
    status: str
    note: str = ""
    low_confidence: bool = False


def compare(a_raw, a, b_raw, b, allow_scale=True):
    """allow_scale=False: 같은 줄의 'A = B'는 '같다'는 주장이므로 상수배·인수를 허용하지 않는다."""
    if a is None or b is None:
        return "SKIP_PARSE", ""
    if FUNC_VALUE_RE.search(a_raw) or FUNC_VALUE_RE.search(b_raw):
        return "SKIP_PARSE", "함수 기호의 값 (정의 필요)"
    if a.atoms(AppliedUndef) or b.atoms(AppliedUndef):
        # 'f(x)=(x-1)^2Q_1(x)+x+2 = (x-2)Q_2(x)+3': 같은 f(x)를 두 가지로 나타낸 식. 몫 Q_1, Q_2를 모르면 비교할 수 없다 (12/5)
        return "SKIP_PARSE", "정의되지 않은 함수 (몫 Q(x) 등)"
    if not (b.free_symbols <= a.free_symbols):
        return "SKIP_NEW", f"새 문자 {sorted(map(str, b.free_symbols - a.free_symbols))}"
    if same_value(a, b):
        return "OK_EQUAL", ""
    if not allow_scale:
        pass
    elif scalar_multiple(a, b):
        return "OK_SCALED", ""
    elif const_scaled(a, b):
        return "OK_SCALED", "무리수 포함 상수의 정수배 (예: 괄호 앞 2를 곱함)"
    if allow_scale and is_factor(a, b):
        return "OK_FACTOR", "뒤 식이 앞 식의 인수 (일부만 인수분해)"
    try:
        diff = sp.nsimplify(sp.simplify(b - a))
    except Exception:
        diff = "?"
    return "FLAG", f"차이 = {diff}"


def is_value_listing(st: Statement) -> bool:
    """'x=-1', 'x(1)=4/3', '3' 처럼 '이름 = 값' 또는 값 하나 → 근·함숫값 나열 (10/24 오후)."""
    if len(st.parts) == 1:
        e = st.parts[0]
        return e is not None and (not e.free_symbols or e.is_Symbol)
    if len(st.parts) == 2:
        l, r = st.parts
        return r is not None and not r.free_symbols and (is_name(st.parts_raw[0]) or (l is not None and l.is_Symbol))
    return False


def _terms_shape(e):
    """전개된 다항식의 항 모양(차수 묶음). 전개된 꼴이 아니면 None."""
    try:
        if not e.free_symbols:
            return None
        terms = e.args if e.is_Add else (e,)
        # 괄호 묶음(덧셈이 안에 든 곱·거듭제곱)이 있으면 전개된 꼴이 아니다
        if any(isinstance(x, sp.Add) for t in terms for x in sp.preorder_traversal(t) if x is not t or not e.is_Add and x is not e):
            return None
        return frozenset(sp.Poly(e, *sorted(e.free_symbols, key=str)).monoms())
    except Exception:
        return None


def listing_not_step(a, b):
    """등호 없이 이어진 두 식이 '계산 단계'가 아니라 나열·대입·새 식인 경우의 이유 (12/5 실제 제출 13건 중 12건 오경보).
    인공 오독(숫자·부호만 바뀜)은 문자 구성과 식 모양을 바꾸지 않으므로 이 규칙으로 놓치지 않는다."""
    if a is None or b is None:
        return None
    if a.is_Atom:                                   # '30' 다음 '60+30', '0' 다음 '8': 값 하나 뒤의 새 식·값
        return "값 하나 다음 줄"
    if a.free_symbols != b.free_symbols:            # 'ax^2+bx+c' → 'ax^2-9ax+6', '1-(a+b+c)+…' → '1-1-10-8': 조건 대입
        return "문자 구성이 다름 (조건 대입·새 식)"
    sa, sb = _terms_shape(a), _terms_shape(b)
    if sa is not None and sa == sb:                 # '3x^2-9x+6', '2x^2-8x+6': 같은 꼴의 후보 나열
        return "같은 꼴의 식 나열"
    return None


def compare_statements(s1: Statement, s2: Statement):
    """연속한 두 진술 비교. 결과 (status, note, 비교한 앞쪽 raw, 뒤쪽 raw)."""
    # (0) 같은 줄의 두 진술('$x=-1$, $x=3$')은 나열이므로 비교하지 않는다 / 설명 문장은 비교하지 않는다 (10/24 오후)
    if s1.line_no == s2.line_no and is_value_listing(s1) and is_value_listing(s2):
        return "SKIP_TYPE", "같은 줄 나열", s1.raw, s2.raw
    if s1.mention or s2.mention:
        return "SKIP_TYPE", "설명 문장(글+수식 여러 개)", s1.raw, s2.raw
    # (가) '= ...' 로 시작 → 앞 줄의 마지막 부분과 이 줄의 첫 부분이 같아야 한다
    #      단, 앞 줄이 글로 끝나거나('... 이용') 이 줄 수식 앞에 글이 있으면('거리 $=...$') 잇지 않는다
    if s2.leading_eq and (not s1.ends_math or s2.prose_prefix):
        return "SKIP_TYPE", "앞 줄과 이어지지 않는 '= ...'", s1.raw, s2.raw
    if s2.leading_eq:
        return (*compare(s1.parts_raw[-1], s1.parts[-1], s2.parts_raw[0], s2.parts[0], allow_scale=False),
                s1.parts_raw[-1], s2.parts_raw[0])
    # (나) 식 → 식
    if s1.kind == "expr" and s2.kind == "expr":
        skip = listing_not_step(s1.parts[0], s2.parts[0])
        if skip:
            return "SKIP_TYPE", skip, s1.raw, s2.raw
        return (*compare(s1.parts_raw[0], s1.parts[0], s2.parts_raw[0], s2.parts[0]),
                s1.parts_raw[0], s2.parts_raw[0])
    # (다) 방정식 → 방정식 : 해 집합 비교
    if (s1.kind == "eq" and s2.kind == "eq"
            and (len(s1.parts) == 2 or eq_residual(s1) is not None)
            and (len(s2.parts) == 2 or eq_residual(s2) is not None)):
        if is_value_listing(s1) and not is_value_listing(s2):
            # 'a=2' 다음 줄 '12-a=-5a': 앞 경우의 답을 구한 뒤 다른 경우를 새로 세운 것 (12/5 실제 제출)
            return "SKIP_TYPE", "앞 줄이 구한 값 → 새 식 시작", s1.raw, s2.raw
        r1, r2 = eq_residual(s1), eq_residual(s2)
        if r1 is None or r2 is None:
            return "SKIP_PARSE", "", s1.raw, s2.raw
        if not (r2.free_symbols <= r1.free_symbols):
            return "SKIP_NEW", f"새 문자 {sorted(map(str, r2.free_symbols - r1.free_symbols))}", s1.raw, s2.raw
        if same_value(r1, r2) or scalar_multiple(r1, r2) or same_value(r1, -r2):
            return "OK_SCALED", "", s1.raw, s2.raw
        so1, so2 = solutions(r1), solutions(r2)
        if so1 and so2 and so1[0] == so2[0]:
            if so2[1] and so2[1] <= so1[1]:
                return "OK_SOLUTION", f"해 {so2[1]} ⊆ {so1[1]}", s1.raw, s2.raw
            if so1[1] and so1[1] <= so2[1]:          # 'a^3=-1' → 'a^6=1': 양변을 제곱해 얻은 식 (앞 식이면 뒤 식도 성립, 12/5)
                return "OK_SOLUTION", f"앞 식에서 얻은 식: 해 {so1[1]} ⊆ {so2[1]}", s1.raw, s2.raw
            return "FLAG", f"해가 다름: 앞 {so1[1]} / 뒤 {so2[1]}", s1.raw, s2.raw
        return "SKIP_TYPE", "해 집합 비교 불가(문자 여러 개)", s1.raw, s2.raw
    # (라) 방정식 → 식 : 방정식 오른쪽 값을 이어서 정리한 경우만 비교
    if s1.kind == "eq" and s2.kind == "expr" and not is_name(s1.parts_raw[-1]):
        skip = listing_not_step(s1.parts[-1], s2.parts[0])
        if skip:                                     # 'a+bx=0' 다음 줄 '8': '= 0'과 새 값 8은 이어진 계산이 아님 (12/5)
            return "SKIP_TYPE", skip, s1.raw, s2.raw
        return (*compare(s1.parts_raw[-1], s1.parts[-1], s2.parts_raw[0], s2.parts[0]),
                s1.parts_raw[-1], s2.parts_raw[0])
    return "SKIP_TYPE", "", s1.raw, s2.raw


def chain_pairs(st: Statement):
    """한 줄 안 'A = B = C' 비교. 이름만 있는 왼쪽(f(x)=, b_3=)은 정의로 보고 뺀다."""
    res = []
    idx = list(range(len(st.parts)))
    if len(idx) >= 2 and is_name(st.parts_raw[0]):
        idx = idx[1:]
    # 방정식 하나 'L = R'(두 부분)은 '같다'고 주장하는 것이 아니라 조건일 수 있다
    # (예: t^2+t-6 = -t^3+7t^2).  세 부분 이상 이어질 때만 연쇄 등식으로 본다.
    if len(st.parts) == 2 and not is_name(st.parts_raw[0]):
        a, b = st.parts
        # 단, 양쪽이 모두 숫자면 '계산 결과'를 쓴 것이므로 비교한다 (예: 2+22=24, 0+π+2π=6π)
        if a is not None and b is not None and not a.free_symbols and not b.free_symbols:
            status, note = compare(st.parts_raw[0], a, st.parts_raw[1], b, allow_scale=False)
            res.append((st.parts_raw[0], st.parts_raw[1], status, note))
        return res
    for i, j in zip(idx, idx[1:]):
        a, b = st.parts[i], st.parts[j]
        # 'f(-1) = 5+k = 10' 의 마지막 '= 10'은 항등식이 아니라 조건(방정식)이다 (10/23 추가)
        if j == idx[-1] and a is not None and b is not None and a.free_symbols and not b.free_symbols:
            res.append((st.parts_raw[i], st.parts_raw[j], "SKIP_TYPE", "조건식(미지수 = 값)"))
            continue
        status, note = compare(st.parts_raw[i], a, st.parts_raw[j], b, allow_scale=False)
        res.append((st.parts_raw[i], st.parts_raw[j], status, note))
    return res


# ---------------------------------------------------------------------------
# 4. 실행
# ---------------------------------------------------------------------------
def check_transcription(sample_id: str, data: dict):
    stmts_all, pairs = [], []
    for item in data.get("items", []):
        for block in item.get("student_blocks", []):
            stmts = statements_from_block(block)
            stmts_all.extend(stmts)
            for st in stmts:
                for a_raw, b_raw, status, note in chain_pairs(st):
                    pairs.append(PairResult(sample_id, st.block_id, st.line_no, a_raw,
                                            st.block_id, st.line_no, b_raw, status, note + " (같은 줄)",
                                            st.low_confidence))
            for s1, s2 in zip(stmts, stmts[1:]):          # 블록 안에서만 앞뒤 비교
                status, note, a_raw, b_raw = compare_statements(s1, s2)
                pairs.append(PairResult(sample_id, s1.block_id, s1.line_no, a_raw,
                                        s2.block_id, s2.line_no, b_raw, status, note,
                                        s1.low_confidence or s2.low_confidence))
    return stmts_all, pairs


def main(paths):
    report = {"statements": 0, "parsed_statements": 0, "pairs": []}
    for p in paths:
        p = Path(p)
        data = json.loads(p.read_text(encoding="utf-8"))
        stmts, pairs = check_transcription(p.stem, data)
        report["statements"] += len(stmts)
        report["parsed_statements"] += sum(all(x is not None for x in s.parts) for s in stmts)
        report["pairs"].extend(asdict(x) for x in pairs)
    return report


if __name__ == "__main__":
    rep = main(sys.argv[1:])
    print(json.dumps(rep, ensure_ascii=False, indent=1))
