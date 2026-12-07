"""첨삭 생성 (feedback-v0.1): 채점이 끝난 문항 하나 → 07_feedback_result.

흐름
  1. 프롬프트 채우기 (문제·학생 블록·채점 결과·정답·이 개념의 오개념 후보)
  2. AI 호출 (ask_json, 08 스키마 검증, 실패 시 1회 재시도)
  3. 정확도 검사 6가지 (checks.py) → AI 출력을 고치거나 지움
  4. 사전·DB·SymPy로 보강: 반례·원리·습관 문장(오개념 사전), 그림(viz.py), 유사 기출·이전/다음 개념·등급 수준(link.py)
  5. 07 스키마로 최종 검증

AI가 실패하면(AICallFailed·AIOutputInvalid) 채점 결과만으로 만든 기본 첨삭을 돌려주고 needsReview=True.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import jsonschema

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pipeline"))
from ai_client import AICallFailed, AIClient, AIOutputInvalid, make_validator, to_strict_schema  # noqa: E402

import checks  # noqa: E402
import data  # noqa: E402
import student_text as st  # noqa: E402
import link  # noqa: E402
import viz  # noqa: E402

REPO = HERE.parents[1]
PROMPT = REPO / "02_프롬프트" / "prompt_feedback_v0.2.md"   # 11/26 v0.2: 보완 권장, 다른 풀이
LLM_SCHEMA = REPO / "03_JSON_Schema" / "08_llm_feedback_output.schema.json"
RESULT_SCHEMA = REPO / "03_JSON_Schema" / "07_feedback_result.schema.json"
CONTRACT = "FEEDBACK_20261101"
VERSION = "feedback-v0.2"

_validate_llm = make_validator(LLM_SCHEMA)
_result_validator = jsonschema.Draft202012Validator(json.loads(RESULT_SCHEMA.read_text(encoding="utf-8")))


def _prompt_parts():
    text = PROMPT.read_text(encoding="utf-8")
    system = text.split("## [System]", 1)[1].split("## [User]", 1)[0].strip()
    user = text.split("## [User]", 1)[1].strip()
    return system, user


def _concepts_of(evaluation):
    cs = [evaluation.get("mainConceptId")] + [e.get("conceptId") for e in evaluation.get("errors", [])] \
        + [w["conceptId"] for w in evaluation.get("weakConcepts", [])]
    out = []
    for c in cs:
        if c and c not in out:
            out.append(c)
    return out


def build_user(item_tr, evaluation, answer_key, learner_text=None):
    _, tmpl = _prompt_parts()
    problem = "\n".join(b["content"] for b in item_tr.get("printed_blocks", [])) or "(문제 글 없음)"
    blocks = "\n".join(f"[{b['block_id']}]{' (불확실)' if b.get('low_confidence') else ''}\n{b['content']}"
                       for b in item_tr.get("student_blocks", []))
    ev = {k: evaluation.get(k) for k in ("grade", "score", "methodScope", "mainConceptId", "appliedRules")}
    ev["criteria"] = [{k: c.get(k) for k in ("criterionId", "level", "rationale", "evidenceBlockIds")}
                      for c in evaluation.get("criteria", [])]
    ev["errors"] = evaluation.get("errors", [])
    cands = []
    for c in _concepts_of(evaluation):
        for m in data.misconceptions_for(c):
            cands.append(f"{m['id']} | {m['name']} | 학생이 믿는 규칙: {m['studentBelief']} | 단서: {', '.join(m['signals'])}")
    refs = []
    for c in _concepts_of(evaluation):
        info = data.concept_reference()["concepts"].get(c)
        for s in (info or {}).get("standards", []):
            refs.append(f"{c} ({info['name']}) · {s['standardCode']} {s['statement']}\n  해설: {s['explanation']}\n  대표 오류: {s['commonError']}")
    tmpl = tmpl.replace("{{learner}}", learner_text or "(이력 없음: 이력을 언급하지 말고 이 풀이만 보고 쓴다)")
    return (tmpl.replace("{{reference}}", "\n".join(refs) or "(없음)").replace("{{problem}}", problem).replace("{{student_blocks}}", blocks)
            .replace("{{evaluation}}", json.dumps(ev, ensure_ascii=False, indent=1))
            .replace("{{answer_key}}", str(answer_key) if answer_key else "없음")
            .replace("{{misconception_candidates}}", "\n".join(cands) or "(없음)"))


# ---------------------------------------------------------------- 가짜 응답 (키 없이 연결 시험)
def _expr_from_problem(item_tr):
    text = " ".join(b["content"] for b in item_tr.get("printed_blocks", []))
    m = re.search(r"f\(x\)\s*=\s*([^$,]+)\$", text)
    return m.group(1).strip() if m else None


def mock_output(item_tr, evaluation, answer_key=None):
    """채점 결과에서 규칙으로 만드는 가짜 AI 출력. 형식·검사·연결을 시험하기 위한 것이지 품질 평가용이 아니다."""
    blocks = [b for b in item_tr.get("student_blocks", []) if not b.get("low_confidence")]
    errs = evaluation.get("errors", [])
    scope = evaluation.get("methodScope")
    concept = evaluation.get("mainConceptId")
    first = blocks[0]["content"].split("\n")[0] if blocks else ""
    out = {"summary": {"headline": "", "nextAction": ""}, "strengthNote": f"'{first[:40]}' 처럼 첫 단계를 바르게 세웠어요." if first else "",
           "diagnoses": [], "hints": [], "modelFeedback": None, "visual": None}
    expr = _expr_from_problem(item_tr)
    if expr and concept and concept.endswith(("DIFF-006", "DIFF-007", "DIFF-008")):
        out["visual"] = {"kind": "sign_table", "expr": expr, "variable": "x", "range": None}
    if not errs and scope not in checks.PARTIAL_SCOPES:
        out["summary"] = {"headline": "근거와 계산이 모두 맞는 풀이예요.", "nextAction": "다음 개념의 발전 문제를 풀어 보세요."}
        return out
    if errs:
        e = errs[0]
        etype = e["type"]
    else:
        e, etype = {"evidenceBlockIds": []}, "METHOD_SCOPE"
    bid = (e.get("evidenceBlockIds") or [blocks[-1]["block_id"] if blocks else "p1-b1"])[0]
    blk = next((b for b in blocks if b["block_id"] == bid), blocks[-1] if blocks else {"content": ""})
    quote = blk["content"].split("\n")[0]
    mc = None
    if etype in ("CONCEPT_ERROR", "REASONING_ERROR"):
        cand = [m for m in data.misconceptions_for(concept) if m["errorType"] == etype]
        mc = cand[0]["id"] if cand else None
    explain = {
        "CALCULATION_ERROR": "이 줄의 계산을 다시 해 보세요. 방법은 맞고 값만 달라졌어요.",
        "CONCEPT_ERROR": "이 줄에서 쓴 규칙이 성립하지 않는 경우가 있어요.",
        "REASONING_ERROR": "결론은 적었지만 그렇게 판단한 이유가 빠져 있어요.",
        "METHOD_SCOPE": "결과는 맞아요. 다만 교과서에서 배우는 방법으로도 보일 수 있어야 해요.",
    }.get(etype, "이 줄을 다시 확인해 보세요.")
    out["diagnoses"] = [{"errorType": etype, "blockId": bid, "studentQuote": quote, "misconceptionId": mc, "explanation": explain}]
    out["hints"] = [f"{bid} 블록을 다시 보세요.", "이 단계에서 어떤 성질을 써야 하는지 떠올려 보세요.",
                    "그 성질이 성립하는 조건을 먼저 한 줄로 적어 보세요."]
    out["summary"] = {"headline": explain, "nextAction": "힌트 1부터 보고 그 줄을 다시 써 보세요."}
    out["modelFeedback"] = {"quoteBlockId": bid, "quote": quote, "misconceptionId": mc, "explanation": explain,
                            "fixedLines": [], "selfExplainPrompt": "고친 줄이 왜 맞는지 자기 말로 설명해 보세요."}
    return out


# ---------------------------------------------------------------- 조립
def _mc_obj(mid):
    if not mid:
        return None
    m = data.misconceptions()[mid]
    return {"id": mid, "name": m["name"], "studentBelief": m["studentBelief"]}


_GENERIC_WORDS = {"성질", "관계", "활용", "개념", "뜻", "계산", "연산", "의미", "그래프", "기본", "풀이"}


def _example_fits(example, concept_name):
    """개념 이름의 핵심 낱말(2자 이상, 일반 낱말 제외)이 예제 글에 나오는가."""
    text = " ".join([example.get("task", ""), " ".join(example.get("steps", [])), example.get("check", "")])
    words = [w for w in re.split(r"[\s·,()의과와및]+", concept_name or "") if len(w) >= 2 and w not in _GENERIC_WORDS]
    return any(w in text for w in words)


def _concept_card(out, evaluation):
    """고치려면 다시 볼 내용. 오류 진단이 있을 때, 또는 진단은 없지만 A가 아닐 때(끝까지 못 푼 풀이: 틀린 줄이 없어
    진단이 비지만 오히려 개념 정리가 필요함, 11/13 S0225). 오개념이 있으면 그 성취기준, 없으면 주 개념의 첫 성취기준."""
    if not out["diagnoses"] and evaluation.get("grade") in (None, "A"):
        return None
    mid = next((d["misconceptionId"] for d in out["diagnoses"] if d.get("misconceptionId")), None)
    m = data.misconceptions().get(mid) if mid else None
    concept = m["conceptCode"] if m else ((out["diagnoses"][0].get("conceptId") if out["diagnoses"] else None)
                                          or evaluation.get("mainConceptId"))
    if not concept:
        return None
    info = data.standard_info(concept, m.get("standardCode") if m else None)
    if not info:
        return None
    c, s, u = info
    # 예제는 단원 단위라 개념과 안 맞을 수 있다(인수분해 카드에 나머지정리 예제, 11/13 S0105) → 개념 이름이 예제에 나올 때만
    ex = [e for e in (u or {}).get("workedExamples") or [] if _example_fits(e, c["name"])]
    ref = data.concept_reference()
    return {"conceptCode": concept, "name": c["name"], "standardCode": s["standardCode"], "standardText": s["statement"],
            "explanation": s["explanation"], "commonError": s["commonError"],
            "studySteps": (u or {}).get("studySteps", []), "levelGoals": (u or {}).get("levelGoals", {"L1": "", "L2": "", "L3": ""}),
            "checkArtifact": (u or {}).get("checkArtifact", ""), "workedExample": ex[0] if ex else None,
            "source": {"datasetVersion": ref.get("datasetVersion") or "", "status": ref.get("status", "DRAFT")}}


def _student_words(result, item_tr):
    """학생이 읽는 문장의 'p1-b3' → '두 번째 줄', 개발용 말 문장 지우기. blockId 필드는 그대로 (앱 강조 표시용)."""
    name = st.block_namer([b["block_id"] for b in item_tr.get("student_blocks", [])],
                          [b["block_id"] for b in item_tr.get("printed_blocks", [])])

    def fix(s):
        s2, _ = st.drop_internal(s)
        s2 = st.replace_block_ids(s2, name)
        return s2, s2 != s
    st.clean_fields(result["summary"], ["headline", "strength", "nextAction"], fix)
    for d in result["diagnoses"]:
        st.clean_fields(d, ["explanation"], fix)
    for h in result["hints"]:
        st.clean_fields(h, ["text"], fix)
    if result.get("modelFeedback"):
        st.clean_fields(result["modelFeedback"], ["explanation", "selfExplainPrompt"], fix)
    if result.get("alternativeSolution"):
        st.clean_fields(result["alternativeSolution"], ["method", "whyDifferent"], fix)
    # 지우고 나서 빈 문자열이 되면 필수 문장 자리에는 기본 문장
    if not result["summary"]["headline"]:
        result["summary"]["headline"] = "채점 결과와 힌트를 차례로 확인해 보세요."
    if not result["summary"]["nextAction"]:
        result["summary"]["nextAction"] = "힌트 1부터 보고 표시된 줄을 다시 써 보세요."


ADVISORY_TYPES = ("REASONING_ERROR", "NOTATION")
ADVISORY_LABEL = "보완 권장"


def _assemble(out, evaluation, item_tr, ck, bank, source_key, ai_ok, learner_ctx=None):
    grade = evaluation.get("grade")
    concept = evaluation.get("mainConceptId")
    mc_ids = [d["misconceptionId"] for d in out["diagnoses"] if d.get("misconceptionId")]
    mf = out.get("modelFeedback")
    model = None
    if mf:
        m = data.misconceptions().get(mf.get("misconceptionId")) if mf.get("misconceptionId") else None
        ref = None
        if m:
            ref = {"text": m["counterexample"]["text"], "verified": data.verify_counterexample(m)}
            if not ref["verified"]:
                ref = None
        model = {"quoteBlockId": mf["quoteBlockId"], "quote": mf["quote"], "misconception": _mc_obj(mf.get("misconceptionId")),
                 "explanation": mf["explanation"], "refutation": ref,
                 "principle": m["principle"] if m else None, "fixedLines": mf["fixedLines"],
                 "selfExplainPrompt": mf["selfExplainPrompt"], "habit": m["habit"] if m else None,
                 "reviewPoint": m["reviewPoint"] if m else None}
    visuals, viz_problems = viz.build(out.get("visual"))
    flags = []
    if viz_problems:
        flags.append("VIZ_SKIPPED: " + "; ".join(viz_problems))
    if not ai_ok:
        flags.append("AI_FAILED_FALLBACK")
    type_code = None
    if source_key:
        q = next((q for q in bank if q["sourceKey"] == source_key), None)
        type_code = q["typeCode"] if q else None
    sims = link.similar(bank, concept, mc_ids, type_code, grade, exclude=source_key) if concept else []
    steps = link.next_steps(bank, concept, exclude={source_key} | {s["sourceKey"] for s in sims}) if concept else {"prereq": [], "next": []}
    marks = []
    # 보완 권장(advisory, eval-v0.6 표현상 생략): 등급에 반영되지 않은 줄은 '보완 권장'으로 표시 (11/26)
    advisory_blocks = {b for e in evaluation.get("errors", []) if e.get("advisory") for b in e.get("evidenceBlockIds") or []}
    strict_blocks = {b for e in evaluation.get("errors", []) if not e.get("advisory") for b in e.get("evidenceBlockIds") or []}

    def _label(d):
        if d["errorType"] in ADVISORY_TYPES and d["blockId"] in advisory_blocks and d["blockId"] not in strict_blocks:
            return ADVISORY_LABEL
        return data.ERROR_LABEL.get(d["errorType"], d["errorType"])
    for d in out["diagnoses"]:
        kind = "ERROR" if d["errorType"] in ("CALCULATION_ERROR", "CONCEPT_ERROR") else "CHECK"
        mk = {"blockId": d["blockId"], "kind": kind, "label": _label(d)}
        if mk not in marks:                                # 같은 줄·같은 유형 진단이 둘이면 표시는 하나 (11/13 S0105)
            marks.append(mk)
    result = {
        "contractVersion": CONTRACT, "itemIndex": evaluation.get("itemIndex", 0), "grade": grade,
        "summary": {"headline": out["summary"]["headline"], "strength": out.get("strengthNote") or None,
                    "nextAction": out["summary"]["nextAction"],
                    "levelEstimate": link.level_estimate(bank, source_key, grade)},
        "marks": marks,
        "diagnoses": [{"errorType": d["errorType"], "errorTypeLabel": _label(d),
                       "blockId": d["blockId"], "studentQuote": d["studentQuote"],
                       "misconception": _mc_obj(d.get("misconceptionId")), "explanation": d["explanation"]} for d in out["diagnoses"]],
        "hints": [{"level": i + 1, "text": h, "collapsed": i > 0} for i, h in enumerate(out["hints"])],
        "modelFeedback": model, "conceptCard": _concept_card(out, evaluation), "visuals": visuals, "similarQuestions": sims, "nextSteps": steps,
        "checks": ck.results, "needsReview": ck.failed or not ai_ok, "flags": flags + ck.flags,
    }
    if out.get("alternativeSolution"):                  # 다른 풀이: C9를 통과한 것만, 있을 때만 키가 생긴다 (11/26)
        result["alternativeSolution"] = out["alternativeSolution"]
    result["flags"] += out.get("_flags", [])
    _student_words(result, item_tr)
    errs = list(_result_validator.iter_errors(result))
    if errs:
        raise ValueError(f"07 스키마 위반: {errs[0].message} @ {list(errs[0].path)}")
    return result


def _fallback(evaluation):
    s = evaluation.get("feedbackSummary") or {}
    return {"summary": {"headline": s.get("improvement") or evaluation.get("feedback") or "채점 결과를 확인해 주세요.",
                        "nextAction": s.get("nextAction") or "선생님 확인 후 자세한 첨삭이 추가됩니다."},
            "strengthNote": s.get("strength") or "", "diagnoses": [], "hints": [], "modelFeedback": None, "visual": None}


def _api_schema():
    """구조화 출력에 보내는 스키마: 다른 풀이는 '있으면 쓰고 없으면 null'을 반드시 고르게 required로 (선택 필드면 모델이 항상 빼 버림, 11/26 실측).
    출력 검증(08 파일)은 그대로 선택 필드라 예전 출력·가짜 응답도 통과한다."""
    sc = json.loads(LLM_SCHEMA.read_text(encoding="utf-8"))
    sc["required"] = list(dict.fromkeys(sc["required"] + ["alternativeSolution"]))
    return sc


def build_feedback(item_tr, evaluation, answer_key=None, client=None, bank=None, source_key=None, learner_ctx=None):
    """→ (07 결과, 정보{mode, tries, usage})
    learner_ctx: 학생 모델 맥락 (12_코드/learner/bkt.feedback_context, 선택). 없으면 v0.1과 똑같이 동작한다."""
    bank = data.load_bank() if bank is None else bank
    if client is None:
        client = AIClient(mock_responder=lambda name: mock_output(item_tr, evaluation, answer_key))
    system, _ = _prompt_parts()
    info = {"mode": client.mode, "version": VERSION}
    learner_text = None
    if learner_ctx is not None:                       # 학생 모델 (12_코드/learner, 선택)
        if str(HERE.parent / "learner") not in sys.path:
            sys.path.insert(0, str(HERE.parent / "learner"))
        import bkt
        learner_text = bkt.context_text(learner_ctx)
    try:
        out, meta = client.ask_json("feedback", system, build_user(item_tr, evaluation, answer_key, learner_text), _validate_llm,
                                    max_tokens=4500, schema=to_strict_schema(_api_schema()))
        info.update(meta)
        ai_ok = True
    except (AICallFailed, AIOutputInvalid) as ex:
        out, ai_ok = _fallback(evaluation), False
        info["error"] = str(ex)[:300]
    ck = checks.run_all(out, item_tr, evaluation, answer_key)
    result = _assemble(out, evaluation, item_tr, ck, bank, source_key, ai_ok, learner_ctx)
    if learner_ctx is not None:                       # C7 이력 문장·C8 설명 방식 (학생 모델 검사)
        # 자동으로 고친 결과라 checks(실패 → needsReview, 서버 계약)가 아니라 flags로 남긴다
        result["flags"] += [f"{c['id']}: {c['detail']}" for c in bkt.enforce(result, learner_ctx) if not c["passed"]]
        result["personalization"] = learner_ctx       # 학생 모델을 쓸 때만 키가 생긴다 (서버 07 사본과 호환)
        errs = list(_result_validator.iter_errors(result))
        if errs:
            raise ValueError(f"07 스키마 위반: {errs[0].message} @ {list(errs[0].path)}")
    return result, info
