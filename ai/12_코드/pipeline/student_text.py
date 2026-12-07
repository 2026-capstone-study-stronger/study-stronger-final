"""학생에게 보이는 문장 정리 (11/13, 1,000건 검증 화면 점검에서 나온 문제).

1. 정답 노출 막기   학생 답이 틀렸을 때, 채점 설명·요약·진단 문장에 AI가 직접 푼 정답이 그대로 나오면 그 문장을 바꾼다.
                    (모범 수정 fixedLines는 힌트를 다 본 뒤 보는 곳이라 그대로 둔다)
2. 블록 번호 바꾸기 'p1-b3' 같은 내부 번호 → '두 번째 줄'. blockId 필드는 그대로 두므로 앱은 강조 표시에 계속 쓸 수 있다.
3. 내부 용어 지우기 'answer_key' 같은 개발용 말이 들어간 문장을 지운다.

채점(pipeline.evaluate_stage)과 첨삭(feedback/checks.py C6, feedback._assemble)이 같이 쓴다.
"""
from __future__ import annotations

import re

SUP = str.maketrans({"⁰": "^0", "¹": "^1", "²": "^2", "³": "^3", "⁴": "^4", "⁵": "^5", "⁶": "^6", "⁷": "^7", "⁸": "^8",
                     "⁹": "^9", "−": "-", "×": "*", "·": "*", "＝": "="})
SENT_RE = re.compile(r"[^.!?。\n]*(?:[.!?。]|\n|$)")
BLOCK_RE = re.compile(r"(?<![A-Za-z0-9])p(\d+)-b(\d+)(?![0-9])")   # 한글이 바로 붙어도(p1-b3에서) 잡히게
INTERNAL_RE = re.compile(r"answer[_ ]?key|solved_steps|student_final_answer|evidence_block|criterion_id", re.I)
ORD = ["첫", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉", "열"]
ANSWER_HIDDEN = "최종 답이 AI가 직접 푼 답과 다릅니다. 힌트를 차례로 본 뒤 모범 풀이에서 확인해 보세요."


def norm(s: str) -> str:
    """비교용: 위첨자·특수 기호를 보통 표기로, 공백·$·중괄호·\\left 등 제거."""
    s = str(s or "").translate(SUP)
    s = re.sub(r"\\(left|right|,|;|!|quad|qquad|cdot|times)", lambda m: "*" if m.group(1) in ("cdot", "times") else "", s)
    s = s.replace("\\dfrac", "\\frac").replace("\\tfrac", "\\frac")
    s = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", s)
    return re.sub(r"[\s${}\\]", "", s)


def _answer_variants(answer: str) -> list[str]:
    a = norm(answer)
    out = {a}
    a2 = re.sub(r"^\(?([^()]+)\)?$", r"\1", a)        # 바깥 괄호
    out.add(a2)
    if "*" in a:
        out.add(a.replace("*", ""))
    return [v for v in out if v]


def contains_answer(text: str, answer: str | None) -> bool:
    """문장에 정답이 '값으로' 나오는가. 짧은 수(예: 5)는 '답은 5', '= 5' 꼴일 때만, 식(문자 포함·3자 이상)은 그대로 들어 있으면."""
    if not text or not answer or not str(answer).strip():
        return False
    t = norm(text)
    for v in _answer_variants(answer):
        if re.fullmatch(r"-?\d+(\.\d+)?|\(?-?\d+\)?/\(?\d+\)?", v) or len(v) < 3:
            # 숫자 답: '답은 5', '결과: 5', '= 5' 꼴이고 뒤에 숫자·문자·연산자가 이어지지 않을 때만 ('극한값이 5', '=3x' 제외)
            if re.search(r"(?:(?:정답|답|결과)(?:은|는|이|:|=)?|=)" + re.escape(v) + r"(?![0-9A-Za-z.+\-*/^(_])", t):
                return True
        elif v in t:
            return True
    return False


def hide_answer(text: str | None, answer: str | None, replacement: str | None = ANSWER_HIDDEN):
    """정답이 든 문장을 replacement로 바꾼다(여러 문장이면 한 번만). → (새 글, 바꿨는가)"""
    if not text or not contains_answer(text, answer):
        return text, False
    out, replaced = [], False
    for s in SENT_RE.findall(text):
        if not s.strip():
            continue
        if contains_answer(s, answer):
            if replacement and not replaced:
                out.append(replacement + (" " if not s.endswith("\n") else "\n"))
            replaced = True
        else:
            out.append(s)
    return "".join(out).strip(), True


def drop_internal(text: str | None):
    """'answer_key는 없으므로 …' 같은 개발용 말이 든 문장을 지운다. → (새 글, 지웠는가)"""
    if not text or not INTERNAL_RE.search(text):
        return text, False
    keep = [s for s in SENT_RE.findall(text) if s.strip() and not INTERNAL_RE.search(s)]
    return "".join(keep).strip(), True


def ordinal_line(n: int) -> str:
    return f"{ORD[n - 1]} 번째 줄" if 1 <= n <= len(ORD) else f"{n}번째 줄"


def block_namer(student_block_ids: list[str], printed_block_ids: list[str] = ()):
    """blockId → 학생이 읽을 이름. 학생 블록은 나온 순서대로 '첫 번째 줄'…, 문제 블록은 '문제'."""
    pos = {b: i + 1 for i, b in enumerate(student_block_ids)}
    printed = set(printed_block_ids)

    def name(bid: str) -> str | None:
        if bid in pos:
            return ordinal_line(pos[bid])
        if bid in printed:
            return "문제"
        return None
    return name


def replace_block_ids(text: str | None, name) -> str | None:
    """문장 속 'p1-b3' → '두 번째 줄'. '줄(p1-b2)' 처럼 '줄'이 이미 있으면 '(두 번째)'로."""
    if not text or not BLOCK_RE.search(text):
        return text

    def sub_paren(m):
        n = name(m.group(1))
        return f"줄({n.replace(' 줄', '')})" if n and n.endswith("줄") else m.group(0)
    text = re.sub(r"줄\s*\((p\d+-b\d+)\)", sub_paren, text)

    def sub(m):
        return name(m.group(0)) or "해당 부분"
    return BLOCK_RE.sub(sub, text)


def clean_fields(obj: dict, keys, fn):
    """obj[key] (문자열 또는 문자열 목록)에 fn(str)->(str, bool)을 적용. → 바뀐 key 목록."""
    changed = []
    for k in keys:
        v = obj.get(k)
        if isinstance(v, str):
            new, hit = fn(v)
            if hit:
                obj[k], changed = new, changed + [k]
        elif isinstance(v, list):
            hit_any = False
            for i, x in enumerate(v):
                if isinstance(x, str):
                    new, hit = fn(x)
                    if hit:
                        v[i], hit_any = new, True
            if hit_any:
                changed.append(k)
    return changed


def clean_evaluation(ev: dict, solved_answer: str | None, student_wrong: bool, name) -> list[str]:
    """02 평가 결과(evaluation 객체)의 학생용 문장 정리. → 무엇을 바꿨는지 목록 (기록용)."""
    notes = []
    targets = [(c, ["rationale"], f"criteria.{c.get('criterionId')}") for c in ev.get("criteria", [])]
    targets += [(e, ["description"], "errors") for e in ev.get("errors", [])]
    targets += [(ev, ["feedback", "nextDirection"], "")]
    if ev.get("feedbackSummary"):
        targets.append((ev["feedbackSummary"], ["strength", "improvement", "nextAction"], "feedbackSummary"))
    if ev.get("feedbackDetail"):
        targets.append((ev["feedbackDetail"], ["strengths", "errorCauses", "concepts", "nextQuestions"], "feedbackDetail"))
    for obj, keys, where in targets:
        if student_wrong and solved_answer:
            for k in clean_fields(obj, keys, lambda s: hide_answer(s, solved_answer)):
                notes.append(f"정답 가림 {where}.{k}".replace("..", "."))
        for k in clean_fields(obj, keys, drop_internal):
            notes.append(f"내부 용어 문장 지움 {where}.{k}".replace("..", "."))
        clean_fields(obj, keys, lambda s: (replace_block_ids(s, name), BLOCK_RE.search(s) is not None))
    for u in ev.get("uncertainty", []) or []:
        if isinstance(u, dict) and isinstance(u.get("note"), str):
            u["note"] = replace_block_ids(u["note"], name)
    return notes
