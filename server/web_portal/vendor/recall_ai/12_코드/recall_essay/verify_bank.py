"""120개 수학 개념별 독립 정답표와 능동회상 480문항 자동 정합성 검사.

이 검사는 수학 교사 검증을 대체하지 않는다. 정답표는 2026-11-16 별도로 계산·검수한 값이다.
"""
from __future__ import annotations
from collections import Counter
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "06_능동회상_문항사전"
EXPECTED = {
    "common_math1": ["3","3","6","x-2","(x-3)(x+3)","-1","2","0","6","2","1","3","2","2","5","0","1","7","12","10","6","3","6","19"],
    "common_math2": ["5","2","y=2x","2","5","(1,-2)","A⊂B","{3}","참","q가 아니면 p가 아니다","충분조건","0","정의역","y축","5","f⁻¹(x)=x-3","0","x≥2"],
    "algebra": ["3","1","3","10","y=0","x>0","4","5","π","1","π","0,π","2R","1","5","9","18","10","5","시작 명제"],
    "calculus1": ["3","2","3","최대최소 정리","4","아니오","3x²","2","1","아니오","3","2","6","x²+C","2","2","0"],
    "probability_statistics": ["9","4","3","1/2","0.7","0.4","0.2","1","1.5","3","2","표본","2","0.05","95%"],
    "calculus2": ["0","0","2","e^x","cos x","6x(x²+1)²","3/2","6x","4","√5","ln|x|+C","(1/2)e^(x²)+C","1/2","π/5","10"],
    "geometry": ["(2,0)","4","5","y=x-1","꼬인 위치","5","4","(4,6)","(3,4,0)","11","r=(1,0,0)+t(0,1,0)"]
}
TYPES = {"SHORT_ANSWER", "MULTIPLE_CHOICE", "TRUE_FALSE", "ESSAY"}


def verify():
    total = 0
    concept_count = 0
    ids = set()
    report = []
    for alias, expected in EXPECTED.items():
        path = BASE / ("20261116_" + alias + "_draft.json")
        data = json.loads(path.read_text(encoding="utf-8"))
        groups = {}
        for q in data["questions"]:
            assert q["id"] not in ids, ("duplicate ID", q["id"])
            ids.add(q["id"])
            assert q["status"] == "DRAFT_NOT_APPROVED" and q["published"] is False
            assert q["correctAnswer"] and q["explanation"] and q["provenance"]["creditLine"]
            assert q["provenance"]["curriculum"]["achievementCodes"]
            assert q["grading"] and q["mathAudit"]["needsTeacherReview"]
            groups.setdefault(q["conceptCode"], {})[q["type"]] = q
            total += 1
        assert len(groups) == len(expected), (alias, len(groups), len(expected))
        for idx, group in enumerate(groups.values()):
            assert set(group) == TYPES, (alias, idx, "missing type")
            sa, mc, tf, essay = (group[t] for t in
                                 ("SHORT_ANSWER", "MULTIPLE_CHOICE", "TRUE_FALSE", "ESSAY"))
            assert sa["correctAnswer"] == expected[idx], ("math answer changed", sa["id"])
            assert mc["prompt"] == sa["prompt"], mc["id"]
            assert len(mc["options"]) == 4 and len({o["text"] for o in mc["options"]}) == 4
            correct_options = [o for o in mc["options"] if o["text"] == sa["correctAnswer"]]
            assert len(correct_options) == 1 and mc["correctAnswer"] == correct_options[0]["id"]
            assert tf["correctAnswer"] in ("O", "X")
            assert tf["prompt"].startswith("다음 명제가 참이면 O")
            true_assertion = tf["prompt"].endswith("'" + sa["correctAnswer"] + "'이다.")
            assert (tf["correctAnswer"] == "O") == true_assertion, tf["id"]
            assert len(essay["expectedPoints"]) == 3
            assert {x["key"] for x in essay["expectedPoints"]} == {"CONCEPT", "REASON", "MISCONCEPTION"}
            assert abs(sum(x["weight"] for x in essay["expectedPoints"]) - 1) < 1e-12
            assert essay["grading"]["method"] == "SEMANTIC_AI_OR_TEACHER"
            concept_count += 1
        report.append({"subject": data["subject"], "concepts": len(groups), "questions": len(data["questions"])})
    assert concept_count == 120 and total == 480, (concept_count, total)
    print(json.dumps({"status": "PASS", "subjects": report, "concepts": concept_count,
                      "questions": total, "byType": {t: 120 for t in sorted(TYPES)}}, ensure_ascii=False))
    return report


if __name__ == "__main__":
    verify()
