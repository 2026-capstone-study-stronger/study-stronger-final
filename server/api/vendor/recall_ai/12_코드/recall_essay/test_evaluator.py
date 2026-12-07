"""키 없는 서술형 능동회상 평가 모듈 테스트.

실제 LLM 품질 검증이 아니라 점수·검토 보류·오류 방어 규칙 테스트.
"""
import copy
import unittest

from evaluator import evaluate_essay, _validate_llm

QUESTION = {
    "id": "MATH-2022-CM1-EQ-003-ES-01",
    "conceptCode": "MATH-2022-CM1-EQ-003",
    "type": "ESSAY",
    "prompt": "D=0에서 근의 종류와 이유는?",
    "correctAnswer": "판별식 D=0은 중근을 뜻한다. 서로 다른 두 근이 아니다.",
    "expectedPoints": [
        {"key": "CONCEPT", "weight": 0.3, "description": "중근"},
        {"key": "REASON", "weight": 0.5, "description": "판별식 D=0"},
        {"key": "MISCONCEPTION", "weight": 0.2, "description": "서로 다른 근이 아님"}
    ]
}
ANSWER = "D=0이면 중근이다. 서로 다른 두 근이 아니다."


def output(statuses=("MET", "MET", "MET"), similarity=0.95, contradictions=None, review=False):
    # 증거는 실제 학생 답변에서 인용해 형식검사를 통과시킨다.
    evidences = {"CONCEPT": "중근", "REASON": "D=0", "MISCONCEPTION": "서로 다른 두 근이 아니다"}
    return {
        "semanticSimilarity": similarity,
        "rubric": [{"key": key, "status": status, "evidence": evidences[key] if status != "NOT_MET" else "",
                    "rationale": "기준을 비교했다."}
                   for key, status in zip(("CONCEPT", "REASON", "MISCONCEPTION"), statuses)],
        "contradictions": contradictions or [],
        "feedback": {"strength": "중근을 알고 있습니다.", "missing": "근의 개수 설명 확인",
                     "correction": "D=0이면 중근입니다.", "nextAction": "판별식이 음수일 때는?"},
        "needsReview": review
    }


class FakeClient:
    def __init__(self, response):
        self.response = response
        self.calls = 0

    def ask_json(self, name, system, content, validate, **kwargs):
        self.calls += 1
        self.assertion_errors = validate(self.response)
        if self.assertion_errors:
            raise AssertionError(str(self.assertion_errors))
        return self.response, {"mode": "mock", "tries": 1, "usage": {}}


class TestRecallEssay(unittest.TestCase):
    def test_full_score(self):
        client = FakeClient(output())
        r = evaluate_essay(QUESTION, ANSWER, client)
        self.assertEqual(r["verdict"], "CORRECT")
        self.assertEqual(r["score"], 4)
        self.assertFalse(r["bktEligible"])
        self.assertEqual(client.calls, 1)

    def test_partial_scoring_not_similarity(self):
        r = evaluate_essay(QUESTION, ANSWER,
                           FakeClient(output(statuses=("MET", "PARTIAL", "NOT_MET"), similarity=0.99)))
        self.assertEqual(r["verdict"], "PARTIAL")
        self.assertAlmostEqual(r["score"], 2.2)

    def test_critical_contradiction_caps_score(self):
        wrong_answer = "D=0이면 서로 다른 두 근이다."
        bad = output(similarity=0.99, contradictions=[
            {"studentClaim": "서로 다른 두 근이다", "whyIncorrect": "D=0이면 중근이다", "critical": True}
        ])
        for p in bad["rubric"]:
            p["evidence"] = "D=0" if p["key"] == "REASON" else "서로 다른 두 근이다"
        r = evaluate_essay(QUESTION, wrong_answer, FakeClient(bad))
        self.assertEqual(r["verdict"], "INCORRECT")
        self.assertLessEqual(r["score"], 1.5)

    def test_uncertain_not_finalized(self):
        r = evaluate_essay(QUESTION, ANSWER, FakeClient(output(review=True)))
        self.assertEqual(r["verdict"], "NEEDS_REVIEW")
        self.assertIsNone(r["score"])
        self.assertTrue(r["needsReview"])

    def test_blank_has_no_ai_call(self):
        client = FakeClient(output())
        r = evaluate_essay(QUESTION, "   ", client)
        self.assertEqual(r["verdict"], "BLANK")
        self.assertEqual(r["score"], 0)
        self.assertEqual(client.calls, 0)

    def test_fabricated_evidence_rejected(self):
        bad = output()
        bad["rubric"][0]["evidence"] = "학생 답변에 없는 문구"
        self.assertTrue(_validate_llm(bad, ANSWER))

    def test_bad_rubric_fails(self):
        bad = output()
        bad["rubric"].pop()
        self.assertTrue(_validate_llm(bad, ANSWER))

    def test_not_essay_fails(self):
        bad = copy.deepcopy(QUESTION)
        bad["type"] = "TRUE_FALSE"
        with self.assertRaises(ValueError):
            evaluate_essay(bad, ANSWER, FakeClient(output()))


if __name__ == "__main__":
    unittest.main()
