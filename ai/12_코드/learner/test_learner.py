"""학생 모델 시험 (키 없이): python test_learner.py"""
import copy
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "feedback"), str(HERE.parent / "pipeline")]
os.environ.setdefault("AI_MOCK", "1")
import bkt  # noqa: E402
from store import JsonStore  # noqa: E402

C = "MATH-2022-CAL1-DIFF-006"           # 함수의 증감과 극값 (GRAPH 가능)
S = "MATH-2022-CM2-SET-002"             # 집합의 연산 (GRAPH 불가)
DAY = 86400
passed = failed = 0


def ok(c, m):
    global passed, failed
    passed += bool(c)
    failed += not c
    print(("  ✓ " if c else "  ✗ ") + m)


def ev(level, errors=(), status="COMPLETED", main=C, eid=None):
    e = {"status": status, "evaluation": {"mainConceptId": main, "grade": None,
         "criteria": [{"criterionId": "CONCEPT_UNDERSTANDING", "level": level}],
         "errors": [{"type": t, "conceptId": main} for t in errors]}}
    if eid:
        e["evaluationId"] = eid
    return e


def fb07(mc=None, needs=False, visuals=None, text="이 줄을 다시 보세요."):
    d = [{"errorType": "CONCEPT_ERROR", "blockId": "p1-b1", "studentQuote": "x",
          "misconception": {"id": mc, "name": "", "studentBelief": ""} if mc else None, "explanation": text}]
    return {"needsReview": needs, "diagnoses": d, "summary": {"headline": text, "nextAction": "다시 풀어 보세요."},
            "hints": [{"level": 1, "text": "p1-b1 블록을 보세요.", "collapsed": False}],
            "modelFeedback": {"explanation": text, "misconception": {"id": mc} if mc else None},
            "visuals": visuals or [], "conceptCard": None}


print("── 기본 BKT")
prm, _ = bkt.load_params()
ok(len(prm) == 120, f"7과목 개념 기본값 {len(prm)}개 (v0.1은 미적분Ⅰ 17개)")
s = bkt.LearnerState("u1")
p0, n0 = bkt.mastery(s, C)
ok(abs(p0 - 0.4) < 1e-9 and n0 == 0, "처음 학생은 개념 기본값(pInit 0.4)에서 시작")
bkt.observe_evaluation(s, ev("미충족", ["CONCEPT_ERROR"]), now=0)
ok(bkt.mastery(s, C, now=0)[0] < 0.4, "개념 오류 → 숙달 하락")
bkt.observe_evaluation(s, ev("충족"), now=0)
ok(bkt.mastery(s, C, now=0)[0] > 0.3 and s.concepts[C].n == 2, "충족 → 숙달 상승, 관찰 수 증가")
before = dict(vars(s.concepts[C]))
ok(bkt.observe_evaluation(s, ev("미충족", status="NEEDS_REVIEW"), now=0) == [] and vars(s.concepts[C]) == before,
   "확인 필요(NEEDS_REVIEW) 평가는 반영하지 않음")
s2 = bkt.LearnerState("u2")
bkt.observe_evaluation(s2, ev("충족", ["CALCULATION_ERROR"]), now=0)
ok(bkt.mastery(s2, C, now=0)[0] > 0.4 and s2.concepts[C].slips == 1, "계산 실수는 개념 모름으로 보지 않음 (slip 집계)")
s3 = bkt.LearnerState("u3")
ok(bkt.observe_evaluation(s3, ev("충족", main=S), now=0) == [S], "공통수학 개념도 반영 (v0.1은 미적분Ⅰ 밖 개념을 건너뜀)")

print("── 망각 (v0.2 수정)")
hi = bkt.mastery(s2, C, now=0)[0]
mid = bkt.mastery(s2, C, now=30 * DAY)[0]
ok(abs((mid - 0.4) - (hi - 0.4) / 2) < 1e-9, "높은 숙달: 30일(반감기) 지나면 기본값과의 차이가 절반")
low = bkt.LearnerState("low")
for _ in range(2):
    bkt.observe_evaluation(low, ev("미충족", ["CONCEPT_ERROR"]), now=0)
pl = bkt.mastery(low, C, now=0)[0]
ok(pl < 0.4 and bkt.mastery(low, C, now=60 * DAY)[0] == pl, "낮은 숙달: 시간이 지나도 올라가지 않음 (v0.1은 0.4 쪽으로 올라갔음)")

print("── 같은 평가 두 번 (v0.2 수정)")
s4 = bkt.LearnerState("u4")
bkt.observe_evaluation(s4, ev("충족", eid="e-1"), now=0)
p_once = s4.concepts[C].p
ok(bkt.observe_evaluation(s4, ev("충족", eid="e-1"), now=0) == [] and s4.concepts[C].p == p_once and s4.concepts[C].n == 1,
   "워커 재시도로 같은 evaluationId가 다시 와도 한 번만 반영")

print("── 첨삭 지시")
ctx = bkt.feedback_context(bkt.LearnerState("new"), ev("미충족", ["CONCEPT_ERROR"]), ["MC-DIF-10"], now=0)
ok(ctx["confidence"] == "LOW" and not ctx["mentionHistory"] and ctx["verbosity"] == "NORMAL", "관찰이 적으면 이력 언급 없음·보통 길이")
ok("하지 않음" in bkt.context_text(ctx), "프롬프트 지시: 이력 언급 하지 않음")

s5 = bkt.LearnerState("u5")
strategies = []
for day in range(3):
    e = ev("미충족", ["CONCEPT_ERROR"])
    bkt.observe_evaluation(s5, e, now=day * DAY)
    c = bkt.feedback_context(s5, e, ["MC-DIF-10"], now=day * DAY)
    strategies.append(c["strategy"])
    r = fb07("MC-DIF-10", visuals=[{"kind": "sign_table"}])
    bkt.enforce(r, c)
    bkt.record_feedback(s5, r, c, now=day * DAY)
ok(strategies == ["REFUTATION", "GRAPH", "PREREQ"], f"같은 착각 반복 → 설명 방식 바꿈 {strategies}")
ok(c["mentionHistory"] and c["verbosity"] == "DETAILED", "반복·낮은 숙달 → 이력 언급, 자세히")
bkt.observe_evaluation(s5, ev("충족"), now=4 * DAY)
ok(s5.misconceptions[-1]["outcome"] == "IMPROVED", "다음에 맞히면 직전 설명 방식이 '효과 있음'")
ok(all(m["outcome"] for m in s5.misconceptions), "결과가 비어 있던 이 개념의 사건이 모두 채워짐")
ok(bkt.next_strategy(s5.misconceptions, bkt.allowed_strategies(C)) == "PREREQ", "효과 있던 방식을 다음에도 우선")
ok(bkt.feedback_context(s5, ev("충족"), ["MC-DIF-10"], now=4 * DAY)["mentionHistory"] is False, "맞힌 풀이에는 이력 언급 안 함")
ok(bkt.record_feedback(s5, fb07("MC-DIF-10", needs=True), c) == 0, "확인 필요 첨삭은 오개념 이력에 넣지 않음")
s6 = bkt.LearnerState("u6")
bkt.observe_evaluation(s6, ev("부분충족"), now=0)
s6.misconceptions.append({"id": "MC-DIF-10", "conceptCode": C, "at": 0, "strategy": "REFUTATION", "outcome": None})
bkt.observe_evaluation(s6, ev("부분충족"), now=DAY)
ok(s6.misconceptions[-1]["outcome"] == "PARTIAL", "부분충족 다음 결과는 PARTIAL (v0.1은 NOT_YET)")

print("── 설명 방식: 개념마다 쓸 수 있는 것만 (v0.2 수정)")
ok("GRAPH" not in bkt.allowed_strategies(S) and "GRAPH" in bkt.allowed_strategies(C), "집합 개념에는 GRAPH 없음, 극값 개념에는 있음")
ok("PREREQ" not in bkt.allowed_strategies("MATH-2022-CM1-POLY-001"), "선행 개념이 없는 개념(다항식의 연산)에는 PREREQ 없음")
hist = [{"id": "M", "strategy": "REFUTATION", "outcome": "NOT_YET"}]
ok(bkt.next_strategy(hist, bkt.allowed_strategies(S)) == "PREREQ", "집합 개념은 반례 다음에 GRAPH를 건너뛰고 PREREQ")
ok(bkt.next_strategy([{"id": "M", "strategy": "REFUTATION", "outcome": "NOT_YET"},
                      {"id": "M", "strategy": "GRAPH", "outcome": "NOT_YET", "visualMissing": True}], bkt.allowed_strategies(C)) == "GRAPH",
   "그림이 안 나왔던 GRAPH는 써 본 것으로 치지 않음 → 다시 GRAPH")

print("── C7 이력 문장 검사 (v0.2 수정)")
s7 = copy.deepcopy(s5)
c7 = bkt.feedback_context(s7, ev("미충족", ["CONCEPT_ERROR"]), ["MC-DIF-10", "MC-DIF-11"], now=5 * DAY)
r = fb07("MC-DIF-11", text="지난번에도 극대와 극소를 바꿨어요. x=1에서 f'의 부호를 보세요.")
chk = {x["id"]: x for x in bkt.enforce(r, c7)}
ok(not chk["C7_HISTORY"]["passed"] and "지난번" not in r["modelFeedback"]["explanation"] and "부호" in r["modelFeedback"]["explanation"],
   "오늘 확정 오개념(MC-DIF-11)이 반복 목록(MC-DIF-10)과 다르면 이력 문장만 지움")
r2 = fb07("MC-DIF-10", text="지난번에도 극대와 극소를 바꿨어요.")
c7b = bkt.feedback_context(s7, ev("미충족", ["CONCEPT_ERROR"]), ["MC-DIF-10"], now=5 * DAY)
ok(bkt.enforce(r2, c7b)[0]["passed"] and "지난번" in r2["modelFeedback"]["explanation"], "같은 오개념 반복이면 이력 문장 유지")
r3 = fb07("MC-DIF-10", text="전에도 이렇게 풀었네요. 다시 보세요.")
bkt.enforce(r3, ctx)
ok("전에도" not in r3["modelFeedback"]["explanation"], "이력 언급 '하지 않음'인데 쓴 이력 문장은 지움")

print("── C8 GRAPH인데 그림 없음")
cg = dict(c, strategy="GRAPH")
chk = {x["id"]: x for x in bkt.enforce(fb07("MC-DIF-10"), cg)}
ok(bkt.enforce(dict(fb07(), diagnoses=[]), dict(c, strategy="GRAPH"))[1]["passed"], "고칠 내용이 없는 첨삭(맞은 풀이)은 그림이 없어도 C8 통과")
ok(not chk["C8_STRATEGY"]["passed"] and cg["visualMissing"], "GRAPH 지시 + 그림 없음 → 표시하고 사건에 visualMissing 기록")

print("── 초기값: 등급 입력칸 (구현 예정 기능 대비)")
pr = bkt.load_priors()
p1 = bkt.prior_from_rate(bkt.grade_rate(1), prm[C])
p7 = bkt.prior_from_rate(bkt.grade_rate(7), prm[C])
ok(abs(p1 - 0.914) < 0.01 and abs(p7 - 0.171) < 0.01, f"모의고사 1등급 → {p1:.2f}, 7등급 → {p7:.2f}")
ok(bkt.grade_rate(3, "SCHOOL_5") == bkt.grade_rate(5), "내신 3등급 → 모의고사 5등급 정답률로 대응")
s8 = bkt.LearnerState("u8")
bkt.observe_evaluation(s8, ev("미충족", ["CONCEPT_ERROR"]), now=0)
kept = s8.concepts[C].p
k = bkt.set_prior(s8, "MATH-2022-CAL1", 2, learned_units=["MATH-2022-CAL1-LIMIT", "MATH-2022-CAL1-DIFF"], now=0)
ok(k == 16 and s8.concepts[C].p == kept, "이미 채점 반영된 개념은 등급 입력으로 덮어쓰지 않음 (17개 중 16개만)")
ok(s8.concepts["MATH-2022-CAL1-INT-001"].p <= pr["notLearnedCap"] and s8.concepts["MATH-2022-CAL1-LIMIT-001"].p > 0.7,
   "안 배운 단원(적분)은 낮게, 배운 단원은 등급대로")
hi_self = bkt.LearnerState("hi")
bkt.set_prior(hi_self, "MATH-2022-CAL1", 1, now=0)
cx = bkt.feedback_context(hi_self, ev("충족", ["CALCULATION_ERROR"]), [], now=0)
ok(cx["verbosity"] == "NORMAL" and cx["priorSource"] == "SELF_REPORT", "1등급 자기 입력만으로는 짧은 첨삭(BRIEF) 안 함")
lo_self = bkt.LearnerState("lo")
bkt.set_prior(lo_self, "MATH-2022-CAL1", 8, now=0)
ok(bkt.feedback_context(lo_self, ev("미충족", ["CONCEPT_ERROR"]), [], now=0)["verbosity"] == "DETAILED",
   "8등급 자기 입력은 첫 첨삭부터 자세히(DETAILED) 허용")
try:
    bkt.grade_rate(6, "SCHOOL_5")
    ok(False, "없는 등급은 오류")
except ValueError:
    ok(True, "없는 등급(내신 6등급)은 오류")

print("── 초기값: 진단 시험 (구현 예정 기능 대비)")
easy = [{"conceptCode": "MATH-2022-CAL1-LIMIT-001", "correct": True, "correctRate": 0.8},
        {"conceptCode": "MATH-2022-CAL1-DIFF-003", "correct": True, "correctRate": 0.7}]
hard = [{"conceptCode": "MATH-2022-CAL1-DIFF-007", "correct": True, "correctRate": 0.25},
        {"conceptCode": "MATH-2022-CAL1-DIFF-008", "correct": True, "correctRate": 0.15}]
miss = [{"conceptCode": "MATH-2022-CAL1-LIMIT-001", "correct": False, "correctRate": 0.8},
        {"conceptCode": "MATH-2022-CAL1-DIFF-003", "correct": False, "correctRate": 0.7}]
g_hi, g_lo = bkt.estimate_grade(easy + hard)["grade"], bkt.estimate_grade(miss)["grade"]
ok(g_hi < g_lo, f"어려운 문항까지 맞히면 높은 등급({g_hi}), 쉬운 문항을 틀리면 낮은 등급({g_lo})")
ok(bkt.estimate_grade([{"conceptCode": C, "correct": True, "correctRate": None}]) is None, "정답률 없는 문항만 있으면 추정 안 함")
d = bkt.LearnerState("d")
res = bkt.observe_diagnostic(d, "MATH-2022-CAL1", easy + hard, now=0)
ok(res["estimate"] and res["priorSet"] == 17 and d.concepts["MATH-2022-CAL1-DIFF-008"].n == 1
   and d.concepts["MATH-2022-CAL1-INT-001"].n == 0 and d.concepts["MATH-2022-CAL1-INT-001"].source == "DIAGNOSTIC",
   "응답한 개념은 관찰 1회, 응답 안 한 개념은 추정 등급으로 처음 값")
p_before = bkt.prior_from_rate(bkt.grade_rate(res["estimate"]["grade"]), prm["MATH-2022-CAL1-DIFF-008"])
_r8 = next(r for r in easy + hard if r["conceptCode"] == "MATH-2022-CAL1-DIFF-008")
_p8 = {**prm["MATH-2022-CAL1-DIFF-008"], **bkt.item_params(prm["MATH-2022-CAL1-DIFF-008"], None, None, _r8["correctRate"])}
ok(abs(d.concepts["MATH-2022-CAL1-DIFF-008"].p - bkt._bkt(p_before, 1.0, _p8, learn=False)) < 1e-9,
   "진단 문항은 가르치지 않으므로 pLearn 없이 갱신 (11/16: 정답률로 관찰 무게 조정)")

print("── 서버 API 0.10 프로필·문제은행 (11/13)")
ok(bkt.scale_from_server("SCHOOL", 9) == "SCHOOL_9" and bkt.scale_from_server("CSAT", 9) == "CSAT_9"
   and bkt.scale_from_server("SCHOOL", 5) == "SCHOOL_5", "서버 등급 조합 → 등급 체계 (내신 9등급·수능 포함)")
try:
    bkt.scale_from_server("MOCK", 5)
    ok(False, "모의고사 5등급은 없는 조합")
except ValueError:
    ok(True, "없는 조합(모의고사 5등급)은 오류")
pf = bkt.LearnerState("pf")
T0 = 1_794_000_000                                                 # 2026-11 무렵
r = bkt.set_prior_from_profile(pf, {"mathGrade": 2, "mathGradeScale": 9, "mathExamType": "MOCK", "mathExamDate": None}, now=T0)
ok(len(r["courses"]) == 7 and sum(r["courses"].values()) == 120, "프로필 등급 하나를 7과목 120개 개념에 적용")
fresh = pf.concepts[C].p
old = bkt.LearnerState("old")
bkt.set_prior_from_profile(old, {"mathGrade": 2, "mathGradeScale": 9, "mathExamType": "MOCK", "mathExamDate": "2026-05-13"}, now=T0)
ok(0.4 < old.concepts[C].p < fresh, f"반년 전 시험 성적은 약하게 반영 ({fresh:.2f} → {old.concepts[C].p:.2f})")
bkt.observe_evaluation(pf, ev("충족"), now=T0)
cl = bkt.set_prior_from_profile(pf, {"mathGrade": None}, now=T0)
ok(cl["cleared"] == 119 and C in pf.concepts and not pf.priors, "등급 삭제(null) → 관찰 없는 개념만 기본값으로 되돌림")
est = bkt.estimate_grade([{"correct": True, "difficulty": "HARD"}, {"correct": True, "difficulty": "HARD"},
                          {"correct": True, "difficulty": "MEDIUM"}, {"correct": False, "difficulty": "UNKNOWN"}])
ok(est and est["n"] == 3 and est["grade"] <= 3, f"정답률 없는 문항은 난이도로 추정, UNKNOWN은 제외 (→ {est and est['grade']}등급)")
pr_ = bkt.LearnerState("pr")
A, B, D = "MATH-2022-CAL1-DIFF-004", "MATH-2022-CAL1-DIFF-005", "MATH-2022-CAL1-LIMIT-003"
done = bkt.observe_practice(pr_, [{"correct": True, "primaryConcept": C, "completeness": "COMPLETE",
                                   "requiredConceptSets": [[A, B], [A, D]]}], now=0)
ok(set(done) == {C, A}, "맞힘 + 필수 개념 COMPLETE → 주 개념 + 모든 풀이 경로에 공통인 개념만 반영")
done = bkt.observe_practice(pr_, [{"correct": True, "primaryConcept": C, "completeness": "PARTIAL",
                                   "requiredConceptSets": [[A, B]]}], now=0)
ok(done == [C], "필수 개념 PARTIAL이면 주 개념만")
done = bkt.observe_practice(pr_, [{"correct": False, "primaryConcept": C, "completeness": "COMPLETE",
                                   "requiredConceptSets": [[A, B]]}], now=0)
ok(done == [C] and pr_.concepts[A].n == 1, "틀림 → 주 개념만 '모름', 필수 개념은 건드리지 않음")

print("── 저장소")
st = JsonStore(tempfile.mkdtemp())
st.save(d)
ok(st.get("d").to_json() == d.to_json(), "저장·불러오기 왕복 (초기값 출처·이미 반영한 평가 포함)")
st.delete("d")
ok(st.get("d").concepts == {}, "계정 삭제 → 학습 기록 삭제")

print("── 워커 연결 (가짜 AI)")
import worker_adapter as wa  # noqa: E402
st = JsonStore(tempfile.mkdtemp())
wa.learner_set_prior(st, "acc-1", "MATH-2022-CAL1", 8)
api ={"submissionId": "s", "transcriptionId": "t", "version": 1, "pages": [], "finalSelection": [],
       "items": [{"itemLabel": "1", "printedBlocks": [{"blockId": "p1-b0", "page": 1, "content": "f(x)=x^3-3x+k 의 극댓값"}],
                  "studentBlocks": [{"blockId": "p1-b1", "page": 1, "content": "f'(x)=3x^2-3=0, x=1"}]}]}
e02 = {"status": "COMPLETED", "evaluationId": "ev-1", "evaluation": dict(ev("미충족", ["CONCEPT_ERROR"])["evaluation"],
       itemIndex=0, grade="C", score=1, methodScope="IN_CURRICULUM", appliedRules=[], weakConcepts=[],
       errors=[{"type": "CONCEPT_ERROR", "conceptId": C, "evidenceBlockIds": ["p1-b1"]}])}
out = wa.run_feedback(api, [{"itemIndex": 0, "evaluation": e02}], answer_keys="5", learner_store=st, learner_id="acc-1")
f = out["results"][0]["feedback"]
ok(f and f["personalization"]["verbosity"] == "DETAILED" and not any(c["id"].startswith(("C7", "C8")) for c in f["checks"]),
   "run_feedback(learner_store, learner_id): 개인화 지시 붙음, C7·C8은 checks가 아니라 flags로 (서버 계약: 실패 check → needsReview)")
ok(st.get("acc-1").concepts[C].n == 1, "평가 반영 후 저장됨")
out2 = wa.run_feedback(api, [{"itemIndex": 0, "evaluation": e02}], answer_keys="5")
ok(wa.learner_set_profile(st, "acc-2", {"mathGrade": 3, "mathGradeScale": 5, "mathExamType": "SCHOOL"})["scale"] == "SCHOOL_5"
   and wa.learner_observe_practice(st, "acc-2", [{"correct": True, "primaryConcept": C}])["updated"] == [C],
   "워커 함수: 프로필 등급 적용·문제은행 풀이 반영")
ok("personalization" not in out2["results"][0]["feedback"], "학생 모델 인자를 빼면 v0.1과 같음 (personalization 키 자체가 없음 → 서버 07 사본 그대로 통과)")

print("── 문항 방식 × 난이도 (11/16)")
P0 = bkt.load_params()[0][C]


def after(rec, start=None):
    st = bkt.LearnerState("w")
    if start is not None:
        st.concepts[C] = bkt.ConceptState(p=start, updatedAt=0)
    bkt.observe(st, [{"sourceType": "RECALL", "conceptCode": C, **rec}], now=0)
    return st.concepts[C].p


ok(bkt.item_params(P0) is None, "방식·난이도 모두 없으면 개념 기본값 그대로 (v0.2와 같음)")
ox, mc4, mc5, sa = (after({"format": f, "value": 1.0, "nChoices": n}) for f, n in
                    (("TRUE_FALSE", None), ("MULTIPLE_CHOICE", 4), ("MULTIPLE_CHOICE", 5), ("SHORT_ANSWER", None)))
ok(ox < mc4 < mc5 < sa, f"정답의 무게: OX {ox:.3f} < 4지 {mc4:.3f} < 5지 {mc5:.3f} < 단답 {sa:.3f} (찍기 확률 순)")
hard_ok, easy_ok = after({"format": "SHORT_ANSWER", "value": 1.0, "rate": 0.18}), after({"format": "SHORT_ANSWER", "value": 1.0, "rate": 0.8})
hard_no, easy_no = after({"format": "SHORT_ANSWER", "value": 0.0, "rate": 0.18}, 0.7), after({"format": "SHORT_ANSWER", "value": 0.0, "rate": 0.8}, 0.7)
ok(hard_ok > easy_ok and easy_no < hard_no, f"어려운 문항 정답이 더 오르고({hard_ok:.3f}>{easy_ok:.3f}), 쉬운 문항 오답이 더 내림({easy_no:.3f}<{hard_no:.3f})")
worst = max(sum(bkt.item_params(P0, f, n, r).values()) for f, n in (("TRUE_FALSE", None), ("MULTIPLE_CHOICE", 2), ("SHORT_ANSWER", None))
            for r in (0.01, 0.3, 0.6, 0.99))
ok(worst <= bkt.GS_MAX + 1e-9, f"모든 조합에서 guess + slip ≤ {bkt.GS_MAX} (관찰이 거꾸로 해석되지 않음, 최대 {worst:.3f})")
ok(bkt.resolve_rate(55) == (0.55, "REAL") and bkt.resolve_rate(0.3, "EASY") == (0.3, "REAL")
   and bkt.resolve_rate(None, {"value": "HARD"}) == (0.183, "AI_ESTIMATE") and bkt.resolve_rate() == (None, None),
   "난이도 근거: 실제 정답률(0~1·0~100) > AI 추정(902문항 실측 평균) > 없음")

e_plain = {"evaluationId": "e-plain", "status": "COMPLETED", "evaluation": {"mainConceptId": C, "criteria": [
    {"criterionId": "CONCEPT_UNDERSTANDING", "level": "충족"}], "errors": []}}
e_hard = {**e_plain, "evaluationId": "e-hard", "evaluation": {**e_plain["evaluation"], "difficulty": {"value": "HARD", "basis": "AI_ESTIMATE"}}}
s1, s2, rows = bkt.LearnerState("a"), bkt.LearnerState("b"), []
bkt.observe_evaluation(s1, e_plain, now=0)
bkt.observe_evaluation(s2, e_hard, now=0, log=rows)
ok(s2.concepts[C].p > s1.concepts[C].p, "산출물: 채점 AI가 HARD로 본 문항을 개념 충족하면 더 크게 오름")
ok(len(rows) == 1 and rows[0]["sourceType"] == "SUBMISSION" and rows[0]["rateBasis"] == "AI_ESTIMATE"
   and rows[0]["after"] > rows[0]["before"] and set(bkt.OBS_FIELDS) <= set(rows[0]),
   "log: 서버 learner_observations에 넣을 행 (출처·방식·난이도 근거·전후 숙달)")

s3, rows3 = bkt.LearnerState("c"), []
pr = [{"correct": True, "primaryConcept": C, "format": "CHOICE", "correctRate": 0.442, "sourceId": "ans-1"}]
bkt.observe_practice(s3, pr, now=0, log=rows3)
bkt.observe_practice(s3, pr, now=10, log=rows3)
ok(s3.concepts[C].n == 1 and rows3[0]["format"] == "CHOICE" and abs(rows3[0]["pGuess"] - bkt.item_params(P0, "MULTIPLE_CHOICE", 5, 0.442)["pGuess"]) < 1e-9,
   "문제은행: 서버 CHOICE = 5지선다로 계산, 같은 답안 ID는 한 번만 반영")

s4 = bkt.LearnerState("r")
got = bkt.observe_recall(s4, [
    {"conceptCode": C, "type": "TRUE_FALSE", "verdict": "CORRECT", "sourceId": "r1"},
    {"conceptCode": C, "type": "ESSAY", "score": 0.5, "sourceId": "r2", "needsReview": True},
    {"conceptCode": C, "type": "SHORT_ANSWER", "verdict": "BLANK", "sourceId": "r3"},
    {"conceptCode": C, "type": "DRAWING", "verdict": "CORRECT", "sourceId": "r4"}], now=0)
ok(got == [C, C] and s4.concepts[C].n == 2, "능동회상: 확인 필요 서술형·모르는 방식은 건너뜀, BLANK는 '모름'으로 반영")

live, log5 = bkt.LearnerState("live"), []
bkt.observe_evaluation(live, e_hard, now=0, log=log5)
bkt.observe_recall(live, [{"conceptCode": C, "type": "MULTIPLE_CHOICE", "verdict": "INCORRECT", "sourceId": "x"}], now=5 * DAY, log=log5)
bkt.observe_practice(live, pr, now=9 * DAY, log=log5)
again = bkt.LearnerState("re")
bkt.replay(again, log5)
ok(abs(again.concepts[C].p - live.concepts[C].p) < 1e-9 and again.concepts[C].n == live.concepts[C].n,
   "replay: 저장한 관찰 행만으로 같은 숙달을 다시 계산 (계수 변경·채점 수정 대비)")

print(f"\n{passed}개 통과, {failed}개 실패")
sys.exit(1 if failed else 0)
