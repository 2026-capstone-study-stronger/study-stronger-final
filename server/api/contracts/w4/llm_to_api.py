"""평가 모델 출력(03 스키마) → API 응답(02 스키마) 변환 예시. 서버 담당 계산 규칙(루브릭 v1)을 코드로 보여 주는 참고 구현."""
import json, sys, csv
LABEL = {"CONCEPT_UNDERSTANDING": "개념 이해", "SOLUTION_PROCESS": "핵심 풀이 근거", "FINAL_ANSWER": "최종 답", "EXPLANATION_ACCURACY": "설명 정확성"}
LEVEL_GRADE = {"충족": "A", "부분충족": "B", "미충족": "C"}
def level(s): return "충족" if s >= 4 else "부분충족" if s == 3 else "미충족"
def convert(o, names, meta):
    if not o["gradable"]:
        return {**meta, "status": "REJECTED", "error": {"errorCode": o["reject_code"], "message": ""}, "evaluation": None}
    crit = []
    for c in o["criteria"]:
        lv = level(c["score"])  # 모델이 쓴 level은 무시하고 점수로 다시 계산
        crit.append({"criterionId": c["criterion_id"], "label": LABEL[c["criterion_id"]], "score": c["score"], "level": lv,
                     "grade": LEVEL_GRADE[lv], "inOverall": c["criterion_id"] != "FINAL_ANSWER",
                     "rationale": c["rationale"], "evidenceBlockIds": c.get("evidence_block_ids", [])})
    ov = [c["score"] for c in crit if c["inOverall"]]
    score = round(sum(ov) / len(ov), 2)
    grade = "A" if score >= 4.0 else "B" if score >= 3.0 else "C"
    fa = next((c["score"] for c in crit if c["criterionId"] == "FINAL_ANSWER"), 5)
    capped = grade == "A" and fa != 5
    if capped: grade = "B"
    weak = sorted([k for k in o["concepts"] if k["needs_review"]], key=lambda k: k["priority_order"])[:2]
    status = "NEEDS_REVIEW" if any(u["block_ids"] for u in o.get("uncertainty", []) for e in o["errors"] if set(e["evidence_block_ids"]) <= set(u["block_ids"])) else "VALID"
    return {**meta, "status": "COMPLETED", "error": None, "evaluation": {
        "resultStatus": status, "score": score, "scoreScale": "SCORE_1_5", "grade": grade, "gradeCapped": capped,
        "normalizedScore": round((score - 1) / 4, 4), "criteria": crit,
        "errors": [{"type": e["type"], "description": e["description"], "itemLabel": e.get("item_label"),
                    "conceptId": e.get("concept_code"), "evidenceBlockIds": e["evidence_block_ids"]} for e in o["errors"]],
        "weakConcepts": [{"conceptId": k["concept_code"], "name": names.get(k["concept_code"], ""), "reason": k["evidence_text"],
                          "priority": i + 1, "masteryScore": k["mastery_score"]} for i, k in enumerate(weak)],
        "feedback": o["feedback_text"], "feedbackDetail": {"strengths": o["feedback"]["strengths"], "errorCauses": o["feedback"]["error_causes"],
                     "concepts": o["feedback"]["concepts"], "nextQuestions": o["feedback"]["next_questions"]},
        "recommendedQuestionIds": [], "nextDirection": o["next_direction"],
        "uncertainty": [{"blockIds": u["block_ids"], "note": u["note"]} for u in o.get("uncertainty", [])],
        "isProvisional": True, "method": "llm", "evaluatorVersion": "eval-v0.3", "rubricVersion": "1.0",
        "modelIdentifier": "claude-opus-5-5", "transcriptionId": meta["_tid"], "transcriptionVersion": 1}}
if __name__ == "__main__":
    names = {r["개념코드"]: r["개념명"] for r in csv.DictReader(open(sys.argv[2], encoding="utf-8-sig"))}
    meta = {"submissionId": "22222222-2222-4222-8222-222222222222", "evaluationId": "55555555-5555-4555-8555-555555555555",
            "completedAt": "2026-11-12T11:03:41+00:00", "_tid": "77777777-7777-4777-8777-777777777777"}
    r = convert(json.load(open(sys.argv[1])), names, meta)
    r["evaluation"] and r["evaluation"].update(transcriptionId=meta["_tid"]); r.pop("_tid")
    r["reward"] = {"status": "NOT_APPLIED", "totalExp": None, "reasonCode": "POLICY_INACTIVE"}
    print(json.dumps(r, ensure_ascii=False, indent=2))
