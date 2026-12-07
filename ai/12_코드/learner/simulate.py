"""가상 학생 시뮬레이션: 첨삭 지시(길이·설명 방식·이력 언급)가 학생 이력에 따라 어떻게 바뀌는가.

    python simulate.py            # 키 없이 (첨삭 AI는 가짜 응답, 학생 모델 판단은 실제 코드)

학생 A: 처음 상태(0.4)에서 같은 착각(극대·극소 뒤바꿈)을 반복하다 고친다 (v0.1 시나리오 그대로)
학생 B: 같은 제출, 가입 때 모의고사 2등급을 입력 (등급 입력칸, 구현 예정)
학생 C: 같은 제출, 가입 때 7등급을 입력
규칙이 코드대로 도는지 보는 것이지 학습 효과를 보여 주는 것은 아니다.
'이력(지시/C7 뒤)': 가짜 첨삭 AI는 이 변형에서 다른 오개념(MC-DIF-09)을 고르므로, 이력 언급 지시가 있어도
C7 검사가 '오늘 오개념이 반복 목록과 다름'으로 보고 이력 문장을 끈다 (실제 AI가 MC-DIF-10을 고르면 유지).
"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("AI_MOCK", "1")
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "feedback"), str(HERE.parent / "pipeline")]
import bkt  # noqa: E402
import data  # noqa: E402
import feedback  # noqa: E402
from run_feedback import changed_block, evaluation_from_expected  # noqa: E402
from store import JsonStore  # noqa: E402

VT = HERE.parent / "variant_tests"
EXP = json.loads((VT / "expected.json").read_text(encoding="utf-8"))["cases"]
DAY = 86400


def case(cid):
    item = json.loads((VT / "cases" / f"{cid}.json").read_text(encoding="utf-8"))["items"][0]
    ev = evaluation_from_expected(EXP[cid], item, None if cid.endswith("V1") else changed_block(cid))
    return item, {"status": "COMPLETED", "evaluationId": f"ev-{cid}", "evaluation": ev}


def run(plan, grade=None, t0=1_790_000_000):
    store = JsonStore(tempfile.mkdtemp())
    if grade:
        st = store.get("student")
        bkt.set_prior(st, "MATH-2022-CAL1", grade, now=t0)
        store.save(st)
    rows = []
    for day, cid in plan:
        now = t0 + day * DAY
        item, e02 = case(cid)
        e02["evaluationId"] = f"ev-{day}-{cid}"
        st = store.get("student")
        bkt.observe_evaluation(st, e02, now=now)
        main = e02["evaluation"]["mainConceptId"]
        ctx = bkt.feedback_context(st, e02, [m["id"] for m in data.misconceptions_for(main)], now=now)
        planned = ctx["mentionHistory"]                      # 첨삭 전 지시 (C7 검사 전)
        res, _ = feedback.build_feedback(item, e02["evaluation"], answer_key=EXP[cid]["answer_key"], learner_ctx=ctx)
        # 가짜 응답의 오개념 대신 이 변형의 실제 착각(MC-DIF-10)을 기록해 반복 상황을 만든다
        if cid.endswith("V4"):
            res["needsReview"] = False
            res["diagnoses"] = [{"misconception": {"id": "MC-DIF-10"}}]
            res["modelFeedback"] = dict(res.get("modelFeedback") or {}, misconception={"id": "MC-DIF-10"})
        n = bkt.record_feedback(st, res, ctx, now=now)
        store.save(st)
        rows.append((day, cid, e02["evaluation"]["grade"], ctx["mastery"], ctx["observations"], ctx["verbosity"],
                     ctx["strategy"], f"{planned}/{ctx['mentionHistory']}", n))
    return rows, store.get("student")


def show(title, rows, st):
    print(f"\n[{title}]")
    print("일  사례    등급 숙달  관찰 길이      설명방식      이력(지시/C7 뒤) 기록")
    for r in rows:
        print(f"{r[0]:<3} {r[1]:<7} {r[2]:<4} {r[3]!s:<5} {r[4]:<4} {r[5]:<9} {r[6]:<13} {r[7]:<16} {r[8]}")
    print("오개념 사건:", [(m["id"], m["strategy"], m["outcome"]) for m in st.misconceptions])


if __name__ == "__main__":
    plan = [(0, "P01_V4"), (2, "P01_V4"), (5, "P07_V4"), (9, "P01_V1"), (40, "P01_V3")]
    for title, g in (("학생 A · 등급 입력 없음", None), ("학생 B · 모의고사 2등급 입력", 2), ("학생 C · 모의고사 7등급 입력", 7)):
        show(title, *run(plan, g))
