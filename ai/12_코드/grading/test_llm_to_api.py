"""등급 계산 규칙 시험 (루브릭 v1.1 기준 사례 ①~⑥ + 서버 강제 규칙). 사용: python3 12_코드/grading/test_llm_to_api.py"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # 00_최신
sys.path.insert(0, str(ROOT / "03_JSON_Schema"))
from llm_to_api import compute, load_decisions       # noqa: E402

D = load_decisions()


def out(c, p, f, **kw):
    o = {"criteria": [{"criterion_id": "CONCEPT_UNDERSTANDING", "level": c},
                      {"criterion_id": "SOLUTION_PROCESS", "level": p},
                      {"criterion_id": "FINAL_ANSWER", "level": f}], "errors": []}
    o.update(kw)
    return o


# 루브릭 v1.1 anchor_cases (교사 자문 사례 ①~⑥, 문제: 극댓값 10일 때 k)
rubric = json.loads((ROOT / "01_루브릭" / "rubric_v1.1.json").read_text(encoding="utf-8"))
cases = []
for a in rubric["anchor_cases"]["cases"]:
    c, p, f = a["v1.1"]
    f = "충족" if f == "정답" else "미충족"
    kw = {"answer_only": True} if a["id"] == "⑥" else {}
    cases.append((f"사례 {a['id']} {a['summary']}", out(c, p, f, **kw), a["grade"]))

cases += [
    ("교과서 밖 성질 + 모델이 풀이 충족", out("충족", "충족", "충족", method_scope="OUT_OF_CURRICULUM"), "B"),
    ("넓이 공식 + 모델이 풀이 충족", out("충족", "충족", "충족", method_scope="AREA_FORMULA"), "B"),
    ("이전 과목 방법(타당) + 충족", out("충족", "충족", "충족", method_scope="PRIOR_COURSE"), "A"),
    ("답만 썼는데 모델이 개념 충족으로 냄", out("충족", "미충족", "충족", answer_only=True), "C"),
    ("모두 충족 + 오답 → 상한", out("충족", "충족", "미충족"), "B"),
    ("부분충족 2개 + 정답", out("부분충족", "부분충족", "충족"), "B"),
]
ok = 0
for name, o, exp in cases:
    levels, total, grade, capped, rules, _ = compute(o, D)
    good = grade == exp
    ok += good
    print(f"{'통과' if good else '실패'}  {name:32s} 합계 {total} → {grade} (기대 {exp}) {rules}")
print(f"\n결과: {ok}/{len(cases)}")
sys.exit(0 if ok == len(cases) else 1)
