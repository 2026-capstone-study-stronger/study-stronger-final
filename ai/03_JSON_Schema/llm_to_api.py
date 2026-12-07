"""평가 모델 출력(03 스키마) → API 응답(02 스키마) 변환. 서버가 하는 계산을 코드로 정한 참고 구현.

루브릭 v1.1 (3단계, 10/24)
  수준 점수   충족 2 · 부분충족 1 · 미충족 0
  합계        개념 이해 + 핵심 풀이 근거 (0~4)        ← FINAL_ANSWER는 합계에 넣지 않음
  등급        4 → A · 2~3 → B · 0~1 → C
  EXP용 점수  normalizedScore = 합계 ÷ 4 (0, 0.25, 0.5, 0.75, 1)   ← 안건 ⑱ (승준 님 댓글 10/23)

서버가 강제하는 규칙 (모델 판단과 무관하게 항상 같게)
  FINAL_ANSWER_CAP   최종 답이 미충족이면 A → B          (안건 ②, decisions.json final_answer_mode)
  METHOD_SCOPE_CAP   교과서 밖 성질·넓이 공식이면 핵심 풀이 근거 최대 부분충족 (안건 ③·⑦)
  ANSWER_ONLY        답만 썼으면 개념·풀이 미충족 → C, 최종 답이 맞으면 확정 문구로 안내
  PRESENTATION_OMISSION  (11/26, eval-v0.6) 핵심 풀이 근거를 부분충족으로 만든 오류가 모두 표현상 생략(결론 문장·표준 계산 절차·
                     대입식·공식 형태·기호)이고 최종 답이 맞으면 → 충족으로 되돌리고 그 오류는 advisory(보완 권장). decisions presentation_omission
  NEEDS_REVIEW       (1) 오류 근거가 모두 '전사 불확실' 블록 안 (2) 최종 풀이 확인 필요(final_select ASK)

v0.3 출력(1~5점)도 받는다: 점수를 수준으로 바꾼 뒤(4~5 충족, 3 부분충족, 1~2 미충족) 같은 계산을 한다.

사용: python3 llm_to_api.py <모델 출력 JSON> <개념사전 CSV> [--needs-confirm]
"""
import csv
import json
import sys
from pathlib import Path

LABEL = {"CONCEPT_UNDERSTANDING": "개념 이해", "SOLUTION_PROCESS": "핵심 풀이 근거",
         "FINAL_ANSWER": "최종 답", "EXPLANATION_ACCURACY": "설명 정확성"}
POINTS = {"충족": 2, "부분충족": 1, "미충족": 0}
LEVEL_GRADE = {"충족": "A", "부분충족": "B", "미충족": "C"}
IN_OVERALL = ("CONCEPT_UNDERSTANDING", "SOLUTION_PROCESS")
DEFAULT_DECISIONS = {"final_answer_mode": "cap", "out_of_curriculum": "partial", "prior_course": "accept",
                     "area_formula": "partial", "presentation_omission": "advisory",
                     "answer_only_message": "정답이에요. 다만 풀이 근거가 없어 등급을 줄 수 없어요. 풀이를 적어 볼까요?"}


def load_decisions():
    p = Path(__file__).resolve().parents[1] / "12_코드" / "config" / "decisions.json"
    d = dict(DEFAULT_DECISIONS)
    if p.exists():
        d.update({k: v for k, v in json.loads(p.read_text(encoding="utf-8")).items() if not k.startswith("_")})
    return d


def level_of(c):
    """v0.4는 level을 그대로, v0.3은 score(1~5)를 수준으로."""
    if "level" in c and "score" not in c:
        return c["level"]
    s = c.get("score")
    if s is None:
        return c["level"]
    if c["criterion_id"] == "FINAL_ANSWER":
        return "충족" if s == 5 else "미충족"
    return "충족" if s >= 4 else "부분충족" if s == 3 else "미충족"


def overall_keys(levels):
    """합계에 넣는 두 항목. 문제풀이: 개념 이해 + 핵심 풀이 근거 / 개념 노트: 개념 이해 + 설명 정확성."""
    if "EXPLANATION_ACCURACY" in levels:
        return ("CONCEPT_UNDERSTANDING", "EXPLANATION_ACCURACY")
    return IN_OVERALL


PRESENTATION_KINDS = {"CONCLUSION_SENTENCE", "ROUTINE_STEP", "SUBSTITUTION_SHOWN", "FORMULA_FORM", "NOTATION_ONLY"}


def is_advisory(e):
    """등급에 반영하지 않는 '보완 권장' 오류: 표기, 또는 표현상 생략인 근거 생략."""
    return e.get("type") == "NOTATION" or (e.get("type") == "REASONING_ERROR" and e.get("omission_kind") in PRESENTATION_KINDS)


def grade_of(total):
    return "A" if total == 4 else "B" if total >= 2 else "C"


def compute(o, decisions=None, needs_confirm=False):
    """모델 출력 하나 → (criteria 목록, 합계, 등급, 상한 여부, 적용 규칙, 확인 필요 사유). 분석 코드도 이 함수를 쓴다."""
    d = decisions or load_decisions()
    levels = {c["criterion_id"]: level_of(c) for c in o["criteria"]}
    rules = []
    in_overall = overall_keys(levels)

    # ANSWER_ONLY: 답만 썼으면 개념·풀이는 미충족 (모델이 놓쳐도 서버가 맞춘다)
    if o.get("answer_only"):
        for k in in_overall:
            if levels.get(k) != "미충족":
                levels[k] = "미충족"
        rules.append("ANSWER_ONLY")

    # METHOD_SCOPE_CAP: 교과서 밖 성질(③)·넓이 공식(⑦)·이전 과목(⑥)
    scope = o.get("method_scope") or "IN_CURRICULUM"
    cap_scope = ((scope == "OUT_OF_CURRICULUM" and d["out_of_curriculum"] == "partial")
                 or (scope == "AREA_FORMULA" and d["area_formula"] == "partial")
                 or (scope == "PRIOR_COURSE" and d["prior_course"] == "partial"))
    if cap_scope and levels.get("SOLUTION_PROCESS") == "충족":
        levels["SOLUTION_PROCESS"] = "부분충족"
        rules.append("METHOD_SCOPE_CAP")
    if scope == "OUT_OF_CURRICULUM" and d["out_of_curriculum"] == "reject" and levels.get("SOLUTION_PROCESS") != "미충족":
        levels["SOLUTION_PROCESS"] = "미충족"
        rules.append("METHOD_SCOPE_REJECT")

    # PRESENTATION_OMISSION (11/26): 표현상 생략만으로 핵심 풀이 근거가 깎였으면 되돌린다 (omission_kind가 있는 v0.6 출력만)
    errs = o.get("errors", [])
    if (d.get("presentation_omission", "advisory") == "advisory" and levels.get("SOLUTION_PROCESS") == "부분충족"
            and not o.get("answer_only") and not rules and levels.get("FINAL_ANSWER") != "미충족"
            and errs and any(e.get("omission_kind") for e in errs) and all(is_advisory(e) for e in errs)):
        levels["SOLUTION_PROCESS"] = "충족"
        rules.append("PRESENTATION_OMISSION")

    total = sum(POINTS[levels[k]] for k in in_overall if k in levels)
    grade = grade_of(total)
    capped = False
    reasons = []
    unc = [set(u["block_ids"]) for u in o.get("uncertainty", []) if u.get("block_ids")]
    # 최종 답 상한 (안건 ②, 10/28 재결정): 정답이 입력되지 않은 문항(answer_source=AI_SOLVED)도
    # AI가 직접 푼 답으로 판정해 오답이면 A→B. 다만 AI 풀이가 틀렸을 수 있으므로 확인 필요로 표시하고,
    # 최종 답 블록 자체가 판독 불확실이면 상한을 보류한다.
    ai_solved = d.get("answer_source") == "AI_SOLVED"
    if d["final_answer_mode"] == "cap" and levels.get("FINAL_ANSWER") == "미충족" and grade == "A":
        fa = next((c for c in o["criteria"] if c["criterion_id"] == "FINAL_ANSWER"), {})
        fa_blocks = set(fa.get("evidence_block_ids") or [])
        if ai_solved and fa_blocks and any(fa_blocks & u for u in unc):
            reasons.append("최종 답 판독이 불확실해 등급 상한을 보류함 (정답 미입력)")
        else:
            grade, capped = "B", True
            rules.append("FINAL_ANSWER_CAP")
            if ai_solved:
                reasons.append("정답 미입력: AI가 직접 푼 답과 학생 답이 달라 A→B (최종 답 정오 확인 필요)")

    if any(e.get("evidence_block_ids") and any(set(e["evidence_block_ids"]) <= u for u in unc) for e in o.get("errors", [])):
        reasons.append("오류 근거가 전사 불확실 블록 안에 있음")
    if needs_confirm:
        reasons.append("최종 풀이 확인 필요 (오답 정리 제출)")
    return levels, total, grade, capped, rules, reasons


def convert(o, names, meta, decisions=None, needs_confirm=False):
    d = decisions or load_decisions()
    tid, model = meta.get("_tid"), meta.get("_model", "unknown")
    tver, evaluator, item = meta.get("_tver", 1), meta.get("_evaluator", "eval-v0.4"), meta.get("_item")
    idx = meta.get("_idx")
    meta = {k: v for k, v in meta.items() if not k.startswith("_")}
    if not o["gradable"]:
        return {**meta, "status": "REJECTED", "error": {"errorCode": o["reject_code"], "message": ""}, "evaluation": None}
    levels, total, grade, capped, rules, reasons = compute(o, d, needs_confirm)
    crit = []
    for c in o["criteria"]:
        cid = c["criterion_id"]
        lv = levels[cid]
        crit.append({"criterionId": cid, "label": LABEL[cid], "score": POINTS[lv], "level": lv,
                     "grade": LEVEL_GRADE[lv], "inOverall": cid in overall_keys(levels),
                     "rationale": c["rationale"], "evidenceBlockIds": c.get("evidence_block_ids", [])})
    weak = sorted([k for k in o["concepts"] if k["needs_review"]], key=lambda k: k["priority_order"])[:2]

    fs = o.get("feedback_summary") or {"strength": (o.get("feedback_text") or ""), "improvement": None,
                                       "next_action": o.get("next_direction") or ""}
    if "ANSWER_ONLY" in rules and levels.get("FINAL_ANSWER") == "충족":
        fs = {**fs, "improvement": d["answer_only_message"]}
    feedback_text = " ".join(x for x in (fs["strength"], fs.get("improvement")) if x)

    return {**meta, "status": "COMPLETED", "error": None, "evaluation": {
        "itemIndex": idx, "itemLabel": item,
        "resultStatus": "NEEDS_REVIEW" if reasons else "VALID",
        "reviewReasons": reasons,
        "score": total, "scoreScale": "LEVEL_3", "grade": grade, "gradeCapped": capped,
        "normalizedScore": round(total / 4, 4), "appliedRules": rules,
        "methodScope": o.get("method_scope"), "mainConceptId": o.get("main_concept_code"),
        "difficulty": ({"value": o["difficulty_estimate"], "basis": "AI_ESTIMATE"} if o.get("difficulty_estimate") else None),
        "criteria": crit,
        "errors": [{"type": e["type"], "description": e["description"], "itemLabel": e.get("item_label"),
                    "conceptId": e.get("concept_code"), "evidenceBlockIds": e["evidence_block_ids"],
                    **({"omissionKind": e["omission_kind"], "advisory": is_advisory(e)} if "omission_kind" in e else {})}
                   for e in o["errors"]],
        "weakConcepts": [{"conceptId": k["concept_code"], "name": names.get(k["concept_code"], ""), "reason": k["evidence_text"],
                          "priority": i + 1, "masteryScore": k["mastery_score"]} for i, k in enumerate(weak)],
        "feedback": feedback_text,
        "feedbackSummary": {"strength": fs["strength"], "improvement": fs.get("improvement"), "nextAction": fs["next_action"]},
        "feedbackDetail": {"strengths": o["feedback"]["strengths"], "errorCauses": o["feedback"]["error_causes"],
                           "concepts": o["feedback"]["concepts"], "nextQuestions": o["feedback"]["next_questions"]},
        "recommendedQuestionIds": [], "nextDirection": fs["next_action"],
        "uncertainty": [{"blockIds": u["block_ids"], "note": u["note"]} for u in o.get("uncertainty", [])],
        "isProvisional": True, "method": "llm", "evaluatorVersion": evaluator, "rubricVersion": "1.1",
        "modelIdentifier": model, "transcriptionId": tid, "transcriptionVersion": tver}}


def load_names(csv_path):
    return {r["개념코드"]: r["개념명"] for r in csv.DictReader(open(csv_path, encoding="utf-8-sig"))}


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        sys.exit("사용법: python3 llm_to_api.py <모델 출력 JSON> <개념사전 CSV> [--needs-confirm]")
    names = load_names(args[1])
    meta = {"submissionId": "22222222-2222-4222-8222-222222222222", "evaluationId": "55555555-5555-4555-8555-555555555555",
            "completedAt": "2026-11-12T11:03:41+00:00", "_tid": "77777777-7777-4777-8777-777777777777", "_model": "claude-sonnet-5-5"}
    r = convert(json.load(open(args[0], encoding="utf-8")), names, meta, needs_confirm="--needs-confirm" in sys.argv)
    r["reward"] = {"status": "NOT_APPLIED", "totalExp": None, "reasonCode": "POLICY_INACTIVE"}
    print(json.dumps(r, ensure_ascii=False, indent=2))
