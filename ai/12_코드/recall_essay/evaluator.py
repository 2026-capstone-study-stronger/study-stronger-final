"""서술형 능동회상 AI 의미 채점 — 시범 모듈. 서버에 자동 배포/연결되지 않음.

AIClient.ask_json을 재사용하되 AI의 유사도 점수를 최종 점수로 사용하지 않는다.
루브릭의 충족 결과를 0~4점으로 변환하고, 수학적 모순·인용 근거를 별도 확인한다.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PIPELINE = ROOT / "12_코드" / "pipeline"
if str(PIPELINE) not in sys.path:
    sys.path.insert(0, str(PIPELINE))

from ai_client import AIClient, AICallFailed, AIOutputInvalid, make_validator  # noqa: E402

SCHEMA_PATH = ROOT / "03_JSON_Schema" / "09_recall_essay_ai.schema.json"
PROMPT_PATH = ROOT / "02_프롬프트" / "prompt_recall_essay_v0.1.md"
WEIGHTS = {"CONCEPT": 0.3, "REASON": 0.5, "MISCONCEPTION": 0.2}
SCORE_VALUE = {"MET": 1.0, "PARTIAL": 0.5, "NOT_MET": 0.0}
SCORER_VERSION = "RECALL_ESSAY_AI_V0_1"


def _check_question(question):
    if question.get("type") != "ESSAY":
        raise ValueError("ESSAY 문제만 입력하세요.")
    if not question.get("id") or not question.get("prompt") or not question.get("correctAnswer"):
        raise ValueError("문항 ID, 질문, 모범답안이 모두 필요합니다.")
    specs = question.get("expectedPoints")
    if not isinstance(specs, list) or len(specs) != 3:
        raise ValueError("CONCEPT/REASON/MISCONCEPTION 채점 요소 3개가 필요합니다.")
    keys = [x.get("key") for x in specs]
    if set(keys) != set(WEIGHTS) or len(set(keys)) != 3:
        raise ValueError("채점 요소 키가 잘못됐습니다.")
    if any(abs(float(x.get("weight", -1)) - WEIGHTS[x["key"]]) > 1e-8 for x in specs):
        raise ValueError("채점 요소 가중치가 일치하지 않습니다.")


def _validate_llm(response, answer):
    validate = make_validator(SCHEMA_PATH)
    errors = validate(response)
    if errors:
        return errors
    # jsonschema가 없는 환경에서도 필수 의미 검사를 시행한다.
    if not isinstance(response, dict):
        return ["응답은 객체여야 합니다."]
    rubric = response.get("rubric")
    if not isinstance(rubric, list) or len(rubric) != 3:
        return ["루브릭 요소 세 개 필요"]
    try:
        keys = [p["key"] for p in rubric]
        if set(keys) != set(WEIGHTS) or len(set(keys)) != 3:
            errors.append("루브릭 키가 불완전하거나 중복됨")
        for p in rubric:
            if p["status"] not in SCORE_VALUE:
                errors.append("루브릭 상태가 유효하지 않음")
            evidence = p.get("evidence", "")
            if evidence and evidence not in answer:
                errors.append(f"학생 답변에 없는 인용 근거: {p['key']}")
            if p["status"] == "MET" and not evidence:
                errors.append(f"충족 판정에 학생 답변 인용 없음: {p['key']}")
        if any(c.get("studentClaim") not in answer for c in response["contradictions"]):
            errors.append("학생 답변에 없는 모순 진술 인용")
        if not 0 <= float(response["semanticSimilarity"]) <= 1:
            errors.append("유사도 범위 오류")
    except (ValueError, KeyError, TypeError) as exc:
        errors.append("채점 응답 형식 누락: " + str(exc)[:100])
    return errors


def _feedback(strength, missing, correction, next_action):
    return {"strength": strength, "missing": missing,
            "correction": correction, "nextAction": next_action}


def _review_required(question, reason):
    return {
        "questionId": question["id"], "conceptCode": question.get("conceptCode"),
        "scorerVersion": SCORER_VERSION, "verdict": "NEEDS_REVIEW",
        "score": None, "maxScore": 4, "semanticSimilarity": None,
        "pointResults": [], "contradictions": [], "needsReview": True,
        "bktEligible": False,
        "feedback": _feedback("채점할 내용을 확인하고 있습니다.", "", "",
                             "채점 기준을 확인한 뒤 다시 안내하겠습니다."),
        "errorCode": reason
    }


def evaluate_essay(question, student_answer, client=None):
    """등록된 서술형 문항의 답변을 평가한다. 외부 라이브 호출은 client를 주거나 API 키가 있을 때만.

    반환 result는 기존 recall.v1 결과와 별도 계약이다. 서버 연동 시 리뷰 상태 확장이 필요하다.
    AI 추정 유사도 자체는 점수 계산에 사용하지 않는다.
    """
    _check_question(question)
    if not isinstance(student_answer, str):
        raise ValueError("student_answer는 문자열이어야 합니다.")
    answer = student_answer.strip()
    if not answer:
        result = _review_required(question, "BLANK_ANSWER")
        result.update(verdict="BLANK", score=0, semanticSimilarity=0.0, needsReview=False,
                      errorCode=None, feedback=_feedback("", "답변이 비어 있습니다.", "",
                          "문항의 핵심 원리와 조건을 기억해 직접 작성해 보세요."))
        return result

    payload = {
        "questionId": question["id"],
        "conceptCode": question.get("conceptCode"),
        "prompt": question["prompt"],
        "modelAnswer": question["correctAnswer"],
        "expectedPoints": question["expectedPoints"],
        "studentAnswer": answer,
    }
    try:
        client = client or AIClient()
        result, metadata = client.ask_json(
            "recall_essay", PROMPT_PATH.read_text(encoding="utf-8"),
            json.dumps(payload, ensure_ascii=False),
            lambda out: _validate_llm(out, answer),
            max_tokens=2400,
            schema=json.loads(SCHEMA_PATH.read_text(encoding="utf-8")),
        )
    except (AICallFailed, AIOutputInvalid):
        return _review_required(question, "AI_OR_RESPONSE_VALIDATION_FAILED")

    statuses = {p["key"]: p["status"] for p in result["rubric"]}
    raw_score = 4 * sum(WEIGHTS[key] * SCORE_VALUE[statuses[key]] for key in WEIGHTS)
    critical = any(c["critical"] for c in result["contradictions"])
    # 문장 유사도가 높더라도 중대한 수학적 오류에는 만점/정답을 부여하지 않음.
    safe_score = min(raw_score, 1.5) if critical else raw_score
    needs_review = result["needsReview"]
    if needs_review:
        verdict = "NEEDS_REVIEW"
        published_score = None
    elif critical:
        verdict = "INCORRECT"
        published_score = round(safe_score, 2)
    elif safe_score >= 3.5:
        verdict = "CORRECT"
        published_score = round(safe_score, 2)
    elif safe_score >= 1.5:
        verdict = "PARTIAL"
        published_score = round(safe_score, 2)
    else:
        verdict = "INCORRECT"
        published_score = round(safe_score, 2)

    return {
        "questionId": question["id"], "conceptCode": question.get("conceptCode"),
        "scorerVersion": SCORER_VERSION, "verdict": verdict,
        "score": published_score, "maxScore": 4,
        "semanticSimilarity": result["semanticSimilarity"],
        "pointResults": result["rubric"], "contradictions": result["contradictions"],
        "needsReview": needs_review,
        "bktEligible": False,  # AI 서술형 관측 신뢰도 미검증: 정식 보정 전 기본 비활성
        "feedback": result["feedback"],
        "modelMode": metadata.get("mode", "unknown")
    }
