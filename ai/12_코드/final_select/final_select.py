"""
최종 풀이 판단 — 오답 정리(자기 채점 + 고친 풀이) 제출 처리 (협의 안건 ⑯, 10/23)
==========================================================================

무엇을 하나
-----------
학생이 문제를 풀고, 스스로 채점한 뒤, 틀린 곳을 고쳐 쓴 풀이까지 한 장에 제출하면
전사 결과에 "처음 풀이"와 "고친 풀이"가 섞인다. 이 코드는 문항마다
**어느 블록이 최종 풀이인지** 정하고, 자동으로 정하기 애매하면 학생에게 물을 질문을 만든다.

3단계 구조 (계획: 10/23 대화)
  1) AI(전사)가 블록마다 role을 붙인다            → 이 코드의 입력
       ATTEMPT(처음 풀이) / SELF_MARK(채점 표시) / CORRECTION(고친 풀이)
       role_evidence: 판단 근거 (예: "빨간 펜", "✗ 표시 아래에 다시 풂")
  2) 코드가 검사하고 최종 풀이를 고른다            → 이 코드
  3) 애매할 때만 학생에게 묻는다(⑮ 확인 화면)      → 이 코드가 질문 문장을 만든다

판정 규칙
---------
- 고친 풀이가 있고 AI가 근거를 적었으면        → AUTO, 최종 풀이 = 고친 풀이
- 고친 풀이가 있는데 근거가 비어 있으면         → ASK (기본값은 고친 풀이)
- 고친 풀이 표시가 없는데 최종 답이 2개 이상이면 → ASK (기본값은 나중에 쓴 답, 학생에게 유리하게)
- 고친 풀이 표시가 없고 답이 1개 이하면         → AUTO, 최종 풀이 = 처음 풀이 (보통 제출)
- 고친 풀이에 풀이 없이 답만 있으면            → answer_only_correction = true
  (평가에서 기존 규칙 ANSWER_ONLY → C. 해설 답만 옮겨 적기 방지)

보조 근거 (수식 연결 검사 연계): 처음 풀이에 의심 줄(FLAG)이 있고 고친 풀이에는 없으면
"고친 풀이가 계산 어긋남을 해소함"을 근거에 덧붙인다.

ASK여도 채점은 막지 않는다: 기본값으로 채점하고 "확인 필요"를 붙인 뒤, 학생 답을 받으면 다시 채점한다.

출력
----
문항마다 {item_label, decision(AUTO|ASK), final_block_ids, before_block_ids, mark_block_ids,
          final_answer, attempt_answers, answer_only_correction, reasons[], confirm_question}
그리고 평가 프롬프트에 넣을 입력(to_eval_input): 각 학생 블록에 eval_role 표시
  FINAL             채점 대상
  BEFORE_CORRECTION 고치기 전 풀이 (채점하지 않고 피드백에만: "스스로 찾아 고친 점")
  SELF_MARK         학생의 채점 표시 (참고)

사용: python3 final_select.py <전사 JSON>
"""
from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "line_check"))
try:
    from line_check import check_transcription, parse_expr, clean  # 수식 연결 검사 재사용
except Exception:  # line_check가 없어도 기본 기능은 동작
    check_transcription = parse_expr = clean = None

MATH_RE = re.compile(r"\$(.+?)\$", re.S)
CHOICE_RE = re.compile(r"\[보기\s*([①②③④⑤])\s*에\s*(?:체크|동그라미)")
ANSWER_BOX_RE = re.compile(r"\[답란[^\]]*?\$?([^\]$]+?)\$?\]")
ANSWER_WORD_RE = re.compile(r"(?:답|정답)\s*[:：)]?\s*\$([^$]+)\$")
NAME_EQ_RE = re.compile(r"^\s*([A-Za-z](?:_\{?\w+\}?)?)\s*=\s*(.+)$")


# ---------------------------------------------------------------------------
# 1. 블록에서 최종 답 후보 찾기
# ---------------------------------------------------------------------------
def _norm(ans: str) -> str:
    a = ans.strip().rstrip(".").strip()
    a = re.sub(r"^\\therefore\s*", "", a)
    return a.replace(" ", "")


TARGET_RE = re.compile(r"\$\s*([A-Za-z](?:_\{?\w+\}?)?)\s*\$\s*의\s*값")


def target_variable(item) -> str | None:
    """인쇄된 문제에서 구하는 문자 찾기. 예: '상수 $k$의 값을 구하시오' → 'k'. 없으면 None."""
    for b in item.get("printed_blocks", []):
        m = TARGET_RE.findall(b.get("content", ""))
        if m:
            return m[-1]
    return None


def answer_of_block(block, target: str | None = None) -> str | None:
    """블록 하나에서 '최종 답'으로 볼 값. 없으면 None.

    확실한 표시만 답으로 본다 (중간 계산값을 답으로 오해하면 보통 제출도 '답이 여러 개'가 되기 때문):
      1) 답란 표시 '[답란에 … $6$]', '답: $..$'
      2) 보기 체크 '[보기 ④에 체크 표시]'
      3) 구하는 문자(target)를 알 때만: 마지막 수식이 'target = 값'  (예: 'k=5'. 'x=-1, 3'은 중간값이라 제외)
      4) 블록 전체가 값 하나뿐일 때: '4', '29.', '$k=5$'처럼 다른 글이 없는 블록
    """
    c = block.get("content", "")
    for rx in (ANSWER_BOX_RE, ANSWER_WORD_RE):
        m = rx.findall(c)
        if m:
            return _norm(m[-1])
    m = CHOICE_RE.findall(c)
    if m:
        return m[-1]
    maths = [s for s in MATH_RE.findall(c) if s.strip()]
    key = lambda name: name.replace("{", "").replace("}", "")
    if maths and target is not None:
        parts = [p.strip() for p in maths[-1].strip().rstrip(".").split("=")]
        m = NAME_EQ_RE.match(parts[0] + "=" + parts[-1]) if len(parts) >= 2 else None
        if m and key(m.group(1)) == key(target):
            return _norm(parts[-1])
    plain = c.strip()
    if re.fullmatch(r"-?\d+(\.\d+)?\.?", plain):                 # S07 '4', S08 '29.'
        return _norm(plain)
    m = re.fullmatch(r"\$([^$]+)\$\.?", plain)                       # 블록 전체가 수식 하나
    if m and len(m.group(1)) <= 20:
        parts = [p.strip() for p in m.group(1).rstrip(".").split("=")]
        if len(parts) == 1 and not re.search(r"[A-Za-z\\]", parts[0]):
            return _norm(parts[0])
        if len(parts) == 2 and NAME_EQ_RE.match(m.group(1)) and (target is None or key(parts[0]) == key(target)):
            return _norm(parts[1])
    return None


def same_answer(a: str, b: str) -> bool:
    if a == b:
        return True
    if parse_expr is not None:
        ea, eb = parse_expr(clean(a)), parse_expr(clean(b))
        if ea is not None and eb is not None:
            try:
                return abs(complex((ea - eb).evalf())) < 1e-9
            except Exception:
                pass
    return False


def distinct(answers):
    out = []
    for a in answers:
        if not any(same_answer(a, b) for b in out):
            out.append(a)
    return out


def math_statement_count(blocks) -> int:
    n = 0
    for b in blocks:
        for seg in MATH_RE.findall(b.get("content", "")):
            n += len([p for p in seg.split("\n") if p.strip()])
    return n


# ---------------------------------------------------------------------------
# 2. 수식 연결 검사로 보조 근거 만들기
# ---------------------------------------------------------------------------
def flags_in(blocks) -> int:
    if check_transcription is None or not blocks:
        return 0
    _, pairs = check_transcription("tmp", {"items": [{"student_blocks": blocks}]})
    return sum(p.status == "FLAG" for p in pairs)


# ---------------------------------------------------------------------------
# 3. 문항별 판단
# ---------------------------------------------------------------------------
def decide_item(item) -> dict:
    blocks = item.get("student_blocks", [])
    role = lambda b: (b.get("role") or "ATTEMPT").upper()
    attempt = [b for b in blocks if role(b) == "ATTEMPT"]
    marks = [b for b in blocks if role(b) == "SELF_MARK"]
    corr = [b for b in blocks if role(b) == "CORRECTION"]
    has_role_info = any(b.get("role") for b in blocks)
    target = target_variable(item)
    # 답란·'답:'·보기 체크처럼 확실한 표시가 하나라도 있으면, 그 표시만 답으로 본다
    # (S02: 보기 ② 체크가 있는데 'a_n = 2n-6' 같은 중간 결론을 답으로 세지 않게)
    strong = any(rx.search(b.get("content", "")) for b in blocks
                 for rx in (ANSWER_BOX_RE, ANSWER_WORD_RE, CHOICE_RE))

    def ans(b):
        if strong and not any(rx.search(b.get("content", "")) for rx in (ANSWER_BOX_RE, ANSWER_WORD_RE, CHOICE_RE)):
            return None
        return answer_of_block(b, target)

    attempt_answers = [a for a in (ans(b) for b in attempt) if a]
    corr_answers = [a for a in (ans(b) for b in corr) if a]
    reasons, decision = [], "AUTO"
    ids = lambda bs: [b["block_id"] for b in bs]

    if corr:
        final, before = corr, attempt
        final_answer = corr_answers[-1] if corr_answers else None
        missing = [b["block_id"] for b in corr if not (b.get("role_evidence") or "").strip()]
        if missing:
            decision = "ASK"
            reasons.append(f"고친 풀이로 표시됐지만 근거가 없음: {', '.join(missing)}")
        else:
            reasons.append("고친 풀이 근거: " + " / ".join(b["role_evidence"] for b in corr))
        fa, fc = flags_in(attempt), flags_in(corr)
        if fa and not fc:
            reasons.append(f"수식 연결 검사: 처음 풀이 의심 줄 {fa}개 → 고친 풀이 0개 (고친 풀이가 어긋남을 해소)")
        elif fc:
            reasons.append(f"수식 연결 검사: 고친 풀이에도 의심 줄 {fc}개 (평가에서 확인)")
    else:
        final, before = attempt, []
        d = distinct(attempt_answers)
        final_answer = attempt_answers[-1] if attempt_answers else None
        if len(d) >= 2:
            decision = "ASK"
            reasons.append(f"고친 풀이 표시 없이 최종 답 후보가 {len(d)}개: {', '.join(d)}"
                           + ("" if has_role_info else " (전사에 role 정보 없음)"))
            # 기본값(학생에게 유리하게): 마지막 답과 '다른 답'이 나온 마지막 블록 다음부터를 나중 풀이로 본다
            j = max(i for i, b in enumerate(attempt)
                    if ans(b) and not same_answer(ans(b), final_answer))
            final, before = attempt[j + 1:], attempt[:j + 1]
            reasons.append(f"기본값: {final[0]['block_id']}부터를 나중 풀이로 보고 채점, 답 {final_answer}")
        else:
            reasons.append("고친 풀이 없음 — 보통 제출로 채점")

    answer_only = bool(corr) and math_statement_count(corr) <= 1
    if answer_only:
        reasons.append("고친 풀이에 풀이 과정 없이 답만 있음 → 평가에서 ANSWER_ONLY 규칙(C) 적용")

    question = None
    if decision == "ASK":
        if corr:
            question = "이 부분을 처음 풀이를 고쳐 다시 쓴 것으로 봐도 될까요?"
        else:
            question = (f"답이 {', '.join(distinct(attempt_answers))}(으)로 여러 개 보여요. "
                        f"최종 답은 {final_answer}인가요?")

    return {
        "item_label": item.get("item_label"),
        "decision": decision,
        "final_block_ids": ids(final),
        "before_block_ids": ids(before),
        "mark_block_ids": ids(marks),
        "target_variable": target,
        "final_answer": final_answer,
        "attempt_answers": attempt_answers,
        "self_marks": [b.get("content", "") for b in marks],
        "answer_only_correction": answer_only,
        "reasons": reasons,
        "confirm_question": question,
    }


def select(transcription: dict) -> list[dict]:
    return [decide_item(it) for it in transcription.get("items", [])]


def to_eval_input(transcription: dict, decisions: list[dict]) -> dict:
    """평가 프롬프트용: 학생 블록마다 eval_role을 붙인 전사 JSON."""
    out = copy.deepcopy(transcription)
    for it, d in zip(out.get("items", []), decisions):
        for b in it.get("student_blocks", []):
            bid = b["block_id"]
            b["eval_role"] = ("FINAL" if bid in d["final_block_ids"] else
                              "SELF_MARK" if bid in d["mark_block_ids"] else
                              "BEFORE_CORRECTION" if bid in d["before_block_ids"] else "FINAL")
        it["final_answer"] = d["final_answer"]
        it["needs_confirm"] = d["decision"] == "ASK"
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("사용법: python3 final_select.py <전사 JSON>")
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    print(json.dumps(select(data), ensure_ascii=False, indent=1))
