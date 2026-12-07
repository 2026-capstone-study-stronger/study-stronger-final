"""첨삭 정확도 검사 6가지 (+ 불확실 줄 진단 금지). AI 출력을 고치거나 지우고, 결과를 기록한다.

C1 근거 줄      진단·인용이 실제 학생 블록을 가리키고, 인용 글이 그 블록에 있다. low_confidence 블록은 진단하지 않는다
C2 채점과 일치   등급 A에 오류 진단 없음 / 채점 오류 유형 안의 진단만 / 채점에 오류가 있으면 진단이 하나 이상
C3 고친 줄 검산  등호로 이어진 변이 같은 값인지 SymPy로 확인 (틀리면 지움, 검산 못 하면 verified=null)
C4 오개념 사전   ID가 사전에 있고 이 문항 개념 소속. 계산 실수는 오개념 없음. 반례 식이 참인지 확인
C5 출처·수치     AI 글에 출처·정답률·등급·% 가 없다 (그 문장은 지움). 이 값은 DB에서만 붙인다
C6 힌트 정답     힌트에 정답 값이 나오지 않는다 (나오면 그 힌트를 일반 문장으로 바꿈).
C9 다른 풀이    (11/26) 최종 답이 정답과 같고, 등호로 이어진 줄이 모두 검산을 통과해야 보여 준다. 아니면 다른 풀이만 버린다
                (첨삭 전체를 확인 필요로 돌리지 않음 → 통과로 기록하고 버린 이유는 detail·flags에)
                 학생 답이 틀렸으면 요약·잘한 점·진단 문장도 본다 (11/13). 모범 수정은 힌트 뒤에 보는 곳이라 제외
하나라도 실패하면 needsReview=True (학생에게는 고친 결과를 보여 주고, 교사 검토 목록에 올림).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "line_check"))
sys.path.insert(1, str(Path(__file__).resolve().parents[1] / "pipeline"))
from line_check import FUNC_VALUE_RE, clean, is_name, parse_expr, same_value, split_top_level_comma, split_top_level_eq  # noqa: E402

import data
import student_text as st  # noqa: E402  (12_코드/pipeline, feedback.py가 경로를 넣음)

ALLOWED_EXTRA = {"NOTATION", "OTHER"}
# 결과는 인정하되 근거를 부분충족으로 보는 방법 범위 (교과서 밖 방법, 넓이 공식). PRIOR_COURSE는 그대로 인정이라 제외
PARTIAL_SCOPES = {"OUT_OF_CURRICULUM", "AREA_FORMULA"}          # 채점 오류에 없어도 허용
SOURCE_RE = re.compile(r"정답률|오답률|\d+\s*%|퍼센트|[1-9]\s*등급|학년도|모의평가|모의고사|수능|평가원|교육청|기출")
SENT_RE = re.compile(r"[^.!?。\n]*(?:[.!?。]|$)")


def _norm(s: str) -> str:
    return re.sub(r"[\s$\\{}]", "", s or "")


def _blocks(item_tr):
    return {b["block_id"]: b for b in item_tr.get("student_blocks", [])}


class Checker:
    def __init__(self):
        self.results = []
        self.flags = []          # 검사기가 스스로 고치고 끝난 것 (교사 검토 대기로 보내지 않음, 12/5)

    def add(self, cid, passed, detail, fixed=False):
        """fixed=True: 문제를 찾았지만 그 부분을 빼거나 학생 글로 바꿔 이미 고친 경우.
        학생에게 가는 첨삭에 문제가 남지 않으므로 통과로 기록하고 flags에만 남긴다 (12/5 실제 제출: 검토 대기 15문항 중 10문항,
        그중 9문항이 이런 자동 수정이었음). 진단이 모두 빠져 설명이 없어지면 C2가 따로 잡는다."""
        if fixed and not passed:
            self.results.append({"id": cid, "passed": True, "detail": f"자동 수정: {detail}"})
            self.flags.append(f"{cid}: {detail}")
            return
        self.results.append({"id": cid, "passed": bool(passed), "detail": detail})

    @property
    def failed(self):
        return any(not r["passed"] for r in self.results)


LOW_CONF_BLOCKED = {"CALCULATION_ERROR", "NOTATION"}


# ---------------------------------------------------------------- C1
def check_evidence(out, item_tr, ck: Checker):
    blocks = _blocks(item_tr)
    kept, problems = [], []
    for d in out["diagnoses"]:
        b = blocks.get(d["blockId"])
        if b is None:
            problems.append(f"없는 블록 {d['blockId']}")
            continue
        # 불확실 줄은 숫자·부호를 잘못 읽었을 수 있어 계산·표기 진단만 막는다. 개념·근거 오류는 오독에 덜 민감하므로 둔다
        # (11/26 실사진 3장: 불확실 줄을 모두 막자 13문항 중 6개가 진단 0개로 검토 대기)
        if b.get("low_confidence") and d["errorType"] in LOW_CONF_BLOCKED:
            problems.append(f"불확실 블록 {d['blockId']} {d['errorType']} 진단 제외")
            continue
        if _norm(d["studentQuote"]) not in _norm(b["content"]):
            problems.append(f"{d['blockId']} 인용이 학생 글과 다름 → 블록 글로 바꿈")
            d["studentQuote"] = b["content"].split("\n")[0][:120]
        kept.append(d)
    out["diagnoses"] = kept
    mf = out.get("modelFeedback")
    if mf:
        b = blocks.get(mf["quoteBlockId"])
        # 불확실 줄도 인용은 허용한다: 인용은 학생 글을 그대로 옮기는 것이라 오독이 있어도 학생이 바로 알아본다.
        # '판독 불가'가 남은 줄만 막는다 (12/5 실제 제출: 확인을 마친 제출도 묻지 않은 줄은 불확실 표시가 남아 6문항이 검토 대기)
        if b is None or "판독 불가" in b.get("content", ""):
            problems.append(f"모범 피드백 인용 블록 {mf['quoteBlockId']} 사용 불가 → 모범 피드백 제외")
            out["modelFeedback"] = None
        elif b.get("low_confidence") or any((blocks.get(fl.get("blockId")) or {}).get("low_confidence") for fl in mf.get("fixedLines") or []):
            # 불확실 줄을 고친 줄(모범 수정)은 오독을 '실수'로 고칠 수 있어 뺀다. 인용과 설명은 남긴다
            n0 = len(mf.get("fixedLines") or [])
            mf["fixedLines"] = [fl for fl in mf.get("fixedLines") or [] if not (blocks.get(fl.get("blockId")) or {}).get("low_confidence")
                                and not (fl.get("blockId") is None and b.get("low_confidence"))]
            if len(mf["fixedLines"]) != n0:
                problems.append(f"불확실 블록의 고친 줄 {n0 - len(mf['fixedLines'])}개 제외")
            if _norm(mf["quote"]) not in _norm(b["content"]):
                mf["quote"] = b["content"].split("\n")[0][:120]
                problems.append("모범 피드백 인용을 학생 글로 바꿈")
        elif _norm(mf["quote"]) not in _norm(b["content"]):
            mf["quote"] = b["content"].split("\n")[0][:120]
            problems.append("모범 피드백 인용을 학생 글로 바꿈")
    ck.add("C1_EVIDENCE", not problems, "; ".join(problems) or "모든 진단이 학생 줄을 가리킴", fixed=True)


# ---------------------------------------------------------------- C2
def check_consistency(out, evaluation, ck: Checker):
    grade = evaluation.get("grade")
    etypes = {e["type"] for e in evaluation.get("errors", [])}
    if evaluation.get("methodScope") in PARTIAL_SCOPES:
        etypes.add("METHOD_SCOPE")
    levels = {c["criterionId"]: c["level"] for c in evaluation.get("criteria", [])}
    problems, kept = [], []
    for d in out["diagnoses"]:
        t = d["errorType"]
        if t not in etypes and t not in ALLOWED_EXTRA:
            problems.append(f"채점에 없는 오류 유형 {t} 진단 제외")
            continue
        if t == "CONCEPT_ERROR" and levels.get("CONCEPT_UNDERSTANDING") == "충족":
            problems.append("개념 충족인데 개념 오류 진단 → 제외")
            continue
        kept.append(d)
    out["diagnoses"] = kept
    if grade == "A" and not etypes and (out["diagnoses"] or out.get("modelFeedback")):
        problems.append("A 등급·오류 없음인데 오류 첨삭 → 제외")
        out["diagnoses"], out["modelFeedback"], out["hints"] = [], None, []
    # 보완 권장(advisory, 표현상 생략)은 진단이 없어도 된다 (11/26, eval-v0.6)
    serious = {e["type"] for e in evaluation.get("errors", []) if not e.get("advisory")} - ALLOWED_EXTRA
    if serious and not any(d["errorType"] in serious for d in out["diagnoses"]):
        problems.append(f"채점 오류 {sorted(serious)} 에 대한 진단이 없음")
    ck.add("C2_CONSISTENT", not problems, "; ".join(problems) or "채점 결과와 일치")


# ---------------------------------------------------------------- C3
def verify_line(tex: str):
    """True: 등호 양쪽 값이 모두 같음 / False: 다른 곳이 있음 / None: 비교할 수 있는 쌍이 없음."""
    pieces = re.findall(r"\$(.+?)\$", tex, re.S) or [tex]
    # 'x=0, x=2' 처럼 쉼표로 나열한 것은 따로 본다 (P03_V2 실측 오탐)
    pieces = [q for p in pieces for q in split_top_level_comma(re.sub(r"\\[,;! ]", " ", p))]
    compared, ok = 0, True
    for piece in pieces:
        parts = [p.strip() for p in split_top_level_eq(clean(piece))]
        # 함숫값 f(3)·절댓값 |…|은 비교하지 않음: f의 정의를 모르고, 절댓값은 구간 조건에 따라 달라짐 (P05_V4·P03_V2 실측 오탐)
        exprs = [None if (i == 0 and is_name(p)) or FUNC_VALUE_RE.search(p) or "|" in p else parse_expr(p)
                 for i, p in enumerate(parts)]
        for a, b in zip(exprs, exprs[1:]):
            if a is None or b is None:
                continue
            # '1+a+b=0', 'k-27=10' 처럼 한쪽이 숫자이고 다른 쪽에 미지수가 있으면 '푸는 방정식'이지 항등식이 아님 → 비교 안 함
            if bool(a.free_symbols) != bool(b.free_symbols):
                continue
            compared += 1
            if not same_value(a, b):
                ok = False
    return None if compared == 0 else ok


def check_fixed_lines(out, ck: Checker):
    mf = out.get("modelFeedback")
    if not mf:
        ck.add("C3_FIXED_LINES", True, "고친 줄 없음")
        return
    kept, problems, n_ok, n_none = [], [], 0, 0
    for fl in mf["fixedLines"]:
        if _norm(fl["fixed"]) == _norm(fl["original"]):
            problems.append("고친 줄이 원래 줄과 같음 → 제외")
            continue
        v = verify_line(fl["fixed"])
        if v is False:
            problems.append(f"검산 불일치 → 제외: {fl['fixed'][:60]}")
            continue
        fl["verified"] = v
        n_ok += v is True
        n_none += v is None
        kept.append(fl)
    mf["fixedLines"] = kept
    # 검산이 맞지 않는 줄은 빼고 보여 준다. '$a+b=1-c$'처럼 문제 조건을 써야 맞는 줄도 여기서 빠지므로 검토 대기로 보내지 않는다 (12/5)
    ck.add("C3_FIXED_LINES", not problems,
           "; ".join(problems) or f"검산 통과 {n_ok}줄, 검산 대상 아님 {n_none}줄", fixed=True)


# ---------------------------------------------------------------- C4
def check_misconceptions(out, evaluation, ck: Checker):
    mcs = data.misconceptions()
    concepts = {evaluation.get("mainConceptId")} | {w["conceptId"] for w in evaluation.get("weakConcepts", [])} \
        | {e.get("conceptId") for e in evaluation.get("errors", [])}
    problems = []

    def fix(obj, etype):
        mid = obj.get("misconceptionId")
        if mid is None:
            return
        if etype == "CALCULATION_ERROR":
            problems.append(f"계산 실수에 오개념 {mid} → 없앰")
            obj["misconceptionId"] = None
        elif mid not in mcs:
            problems.append(f"사전에 없는 오개념 {mid} → 없앰")
            obj["misconceptionId"] = None
        elif mcs[mid]["conceptCode"] not in concepts:
            problems.append(f"{mid} 는 이 문항 개념이 아님 → 없앰")
            obj["misconceptionId"] = None
        elif not data.verify_counterexample(mcs[mid]):
            problems.append(f"{mid} 반례 검산 실패 → 반례 없이 표시")

    for d in out["diagnoses"]:
        fix(d, d["errorType"])
    mf = out.get("modelFeedback")
    if mf:
        main_type = out["diagnoses"][0]["errorType"] if out["diagnoses"] else None
        fix(mf, main_type)
    ck.add("C4_MISCONCEPTION", not problems, "; ".join(problems) or "오개념 ID 모두 사전·개념과 일치")


# ---------------------------------------------------------------- C5
def _strip_sources(text):
    if not text or not SOURCE_RE.search(text):
        return text, False
    sents = [s for s in SENT_RE.findall(text) if s.strip()]
    keep = [s for s in sents if not SOURCE_RE.search(s)]
    return "".join(keep).strip(), True


def check_sources(out, ck: Checker):
    hit = []

    def scrub(obj, key, where):
        new, bad = _strip_sources(obj.get(key))
        if bad:
            hit.append(where)
            obj[key] = new

    scrub(out["summary"], "headline", "요약")
    scrub(out["summary"], "nextAction", "다음 행동")
    scrub(out, "strengthNote", "잘한 점")
    for i, d in enumerate(out["diagnoses"]):
        scrub(d, "explanation", f"진단{i + 1}")
    for i in range(len(out["hints"])):
        holder = {"t": out["hints"][i]}
        scrub(holder, "t", f"힌트{i + 1}")
        out["hints"][i] = holder["t"]
    mf = out.get("modelFeedback")
    if mf:
        scrub(mf, "explanation", "모범 피드백")
        scrub(mf, "selfExplainPrompt", "자기 설명 질문")
    ck.add("C5_NO_INVENTED_SOURCE", not hit,
           ("출처·수치 문장 지움: " + ", ".join(hit)) if hit else "AI 글에 출처·정답률·등급 없음")


# ---------------------------------------------------------------- C6
def _answer_patterns(ans: str):
    ans = str(ans).strip()
    pats = [re.escape(ans)]
    m = re.fullmatch(r"(-?)(\d+)/(\d+)", ans)
    if m:
        pats.append(re.escape(m.group(1)) + r"\\frac\{?" + m.group(2) + r"\}?\{?" + m.group(3) + r"\}?")
    # 뒤에 숫자·영문자·연산자·괄호가 오면 식의 일부('=3x^2', '=5+k')라서 정답 노출로 보지 않음. 한글('3개')은 노출로 봄
    return [re.compile(r"(?:=|은|는|이|답|:)\s*\$?\s*" + p + r"\s*\$?(?![0-9A-Za-z.+\-*/^\\(_{])") for p in pats]


GENERIC_HINT = "이 단계에서 쓴 식을 처음부터 한 줄씩 다시 확인해 보세요."


def check_hint_leak(out, answer_key, ck: Checker, problem_text: str = "", student_wrong: bool = False):
    if not answer_key or (not out["hints"] and not student_wrong):
        ck.add("C6_HINT_NO_ANSWER", True, "정답 없음 또는 힌트 없음")
        return
    pats = _answer_patterns(answer_key)
    # 문제 글에 같은 값이 조건으로 나오면('극한값이 3일 때') 힌트가 조건을 인용한 것일 수 있다 → '답은 3' 꼴만 검사
    plain = re.sub(r"[$\\{}]", "", problem_text)
    if any(p.search(plain) for p in pats):
        pats = [re.compile(r"(?:정답|답|결과)\s*(?:은|는|이|:|=)?\s*\$?\s*" + re.escape(str(answer_key).strip()) + r"\s*\$?(?![0-9A-Za-z.])")]
    in_problem = st.contains_answer(problem_text, answer_key)
    leaked = []
    for i, h in enumerate(out["hints"]):
        # 식 정답(9x³+7y³ 등)은 표기가 달라도(위첨자·LaTeX) 잡는다 (11/13 S0035)
        if any(p.search(h) for p in pats) or (not in_problem and st.contains_answer(h, answer_key)):
            leaked.append(i + 1)
            out["hints"][i] = GENERIC_HINT
    # 요약·잘한 점·진단 문장도 본다 (힌트를 숨겨도 같은 화면에 답이 보이면 소용없음). 모범 수정은 힌트 뒤에 보는 곳이라 제외
    others = []
    if student_wrong and not in_problem:
        for obj, key, where in [(out["summary"], "headline", "요약"), (out["summary"], "nextAction", "다음 행동"),
                                (out, "strengthNote", "잘한 점")] + [(d, "explanation", f"진단{i + 1}") for i, d in enumerate(out["diagnoses"])]:
            new, hit = st.hide_answer(obj.get(key), answer_key, replacement=None if key == "strengthNote" else st.ANSWER_HIDDEN)
            if hit:
                obj[key] = new
                others.append(where)
    detail = []
    if leaked:
        detail.append(f"힌트 {leaked} 에 정답 → 일반 문장으로 바꿈")
    if others:
        detail.append("정답이 든 문장 가림: " + ", ".join(others))
    ck.add("C6_HINT_NO_ANSWER", not detail, "; ".join(detail) or "힌트·요약·진단에 정답 없음")


# ---------------------------------------------------------------- C9
def _ans_norm(a):
    a = str(a or "").replace("−", "-").replace("–", "-")
    if "발산" in a or "무한대" in a or "∞" in a:          # '양의 무한대로 발산' = '∞로 발산한다' (11/26 실측)
        return "-oo" if re.search(r"음의\s*무한대|-\s*∞|-\\infty", a) else ("oo" if re.search(r"무한대|∞|\\infty", a) else "발산")
    a = re.sub(r"\$|\\left|\\right|\\displaystyle|\s", "", str(a or ""))
    a = re.sub(r"^[a-zA-Z_]\w*(\([^)]*\))?=", "", a)          # 'k=5', 'f(2)=3' → 값만
    return a.strip(" .")


_CIRCLED = {c: str(i + 1) for i, c in enumerate("①②③④⑤⑥⑦⑧⑨")}


def _answer_forms(a):
    """'⑤ (12)' → {'⑤', '5', '12'}: 보기 번호와 괄호 안 값을 모두 후보로 (채점 AI의 정답 표기, 11/26 실측)."""
    raw = str(a or "")
    forms = {raw}
    forms |= set(re.findall(r"\(([^()]+)\)", raw))
    forms.add(re.sub(r"\([^()]*\)", "", raw))
    forms |= {_CIRCLED[c] for c in raw if c in _CIRCLED}
    forms.add(re.sub("[" + "".join(_CIRCLED) + "]", "", re.sub(r"\([^()]*\)", "", raw)))
    return {f for f in (_ans_norm(x) for x in forms) if f and not any(c in f for c in _CIRCLED)}


def same_answer(a, b):
    """두 최종 답이 같은가: 글자가 같거나, 수식으로 읽어 값이 같으면 같다. 보기 번호·괄호 값 표기도 맞춰 본다."""
    for x in _answer_forms(a):
        for y in _answer_forms(b):
            if x == y:
                return True
            if _safe_same(parse_expr(clean(x)), parse_expr(clean(y))):
                return True
    return False


def _safe_same(a, b):
    """same_value가 참/거짓 값(BooleanAtom) 등으로 예외를 내면 '같다고 확인 못 함' (11/26 S0895: 첨삭 전체가 실패하던 문제)."""
    if a is None or b is None:
        return False
    try:
        return bool(same_value(a, b))
    except Exception:
        return False


DEFINE_RE = re.compile(r"놓으면|놓자|라\s*하면|이라\s*하자|라\s*두면|로\s*두면|으로\s*두면|치환")


def verify_alt_line(tex: str):
    """다른 풀이 한 줄 검산. verify_line과 같되 (11/26 실측 오탐)
    - '4^n=t로 놓으면'처럼 새 문자를 정의하는 줄은 검산하지 않는다
    - 양변의 문자가 다르면(b/2a = 24a/2a: 조건 b=24a를 대입) 비교하지 않는다 → 조건 대입은 맞는 줄일 수 있음"""
    if DEFINE_RE.search(tex):
        return None
    pieces = re.findall(r"\$(.+?)\$", tex, re.S) or [tex]
    pieces = [q for p in pieces for q in split_top_level_comma(re.sub(r"\\[,;! ]", " ", p))]
    compared, ok = 0, True
    for piece in pieces:
        parts = [p.strip() for p in split_top_level_eq(clean(piece))]
        exprs = [None if (i == 0 and is_name(p)) or FUNC_VALUE_RE.search(p) or "|" in p else parse_expr(p)
                 for i, p in enumerate(parts)]
        for a, b in zip(exprs, exprs[1:]):
            try:
                if a is None or b is None or a.free_symbols != b.free_symbols:
                    continue
                same = same_value(a, b)
            except Exception:                     # 비교할 수 없는 식(참/거짓 값 등)은 검산 대상 아님
                continue
            compared += 1
            if not same:
                ok = False
    return None if compared == 0 else ok


def check_alternative(out, answer_key, ck: Checker):
    alt = out.get("alternativeSolution")
    if not alt:
        out["alternativeSolution"] = None
        ck.add("C9_ALTERNATIVE", True, "다른 풀이 없음")
        return
    why = None
    steps = [s for s in alt.get("steps") or [] if str(s).strip()]
    if not answer_key:
        why = "정답을 몰라 최종 답을 확인할 수 없음"
    elif not 2 <= len(steps) <= 10:
        why = f"줄 수 {len(steps)}"
    elif not same_answer(alt.get("answer"), answer_key):
        why = f"최종 답 불일치 ({alt.get('answer')} ≠ {answer_key})"
    checked = []
    if why is None:
        for s in steps:
            v = verify_alt_line(s)
            if v is False:
                why = f"검산 불일치: {s[:60]}"
                break
            checked.append({"text": s, "verified": v})
    if why:
        out["alternativeSolution"] = None
        out.setdefault("_flags", []).append(f"ALTERNATIVE_DROPPED: {why}")
        ck.add("C9_ALTERNATIVE", True, f"다른 풀이 제외 ({why})")
        return
    out["alternativeSolution"] = {"method": alt["method"], "whyDifferent": alt["whyDifferent"], "steps": checked,
                                  "answer": alt["answer"], "verified": True}
    ck.add("C9_ALTERNATIVE", True, f"다른 풀이 {len(checked)}줄, 검산 통과 {sum(c['verified'] is True for c in checked)}줄")


def run_all(out, item_tr, evaluation, answer_key):
    ck = Checker()
    check_evidence(out, item_tr, ck)
    check_consistency(out, evaluation, ck)
    check_fixed_lines(out, ck)
    check_misconceptions(out, evaluation, ck)
    check_sources(out, ck)
    problem = " ".join(b["content"] for b in item_tr.get("printed_blocks", []))
    fa = next((c for c in evaluation.get("criteria", []) if c.get("criterionId") == "FINAL_ANSWER"), None)
    check_hint_leak(out, answer_key, ck, problem, student_wrong=bool(fa and fa.get("level") != "충족"))
    check_alternative(out, answer_key, ck)
    if out["hints"] and len(out["hints"]) != 3:
        ck.add("HINT_COUNT", False, f"힌트 {len(out['hints'])}개 (3개여야 함)")
    return ck
