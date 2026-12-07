"""첨삭 모듈 시험 (키 없이 실행): python test_feedback.py

AI가 흔히 낼 수 있는 잘못(없는 블록 인용, 채점과 다른 진단, 틀린 고친 줄, 없는 오개념 ID,
출처·정답률 지어내기, 힌트에 정답)을 일부러 넣은 가짜 응답으로 검사 6가지가 잡아내는지 본다.
"""
import copy
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "pipeline"))
from ai_client import AIClient  # noqa: E402

import checks  # noqa: E402
import data  # noqa: E402
import feedback  # noqa: E402
import link  # noqa: E402
import viz  # noqa: E402
from run_feedback import changed_block, evaluation_from_expected  # noqa: E402

VT = HERE.parent / "variant_tests"
EXP = json.loads((VT / "expected.json").read_text(encoding="utf-8"))["cases"]
QB = HERE.parents[1] / "05_피드백자료" / "기출DB"
passed = failed = 0


def ok(cond, name):
    global passed, failed
    if cond:
        passed += 1
        print("  ✓", name)
    else:
        failed += 1
        print("  ✗", name)


def case(cid):
    item = json.loads((VT / "cases" / f"{cid}.json").read_text(encoding="utf-8"))["items"][0]
    ev = evaluation_from_expected(EXP[cid], item, None if cid.endswith("V1") else changed_block(cid))
    return item, ev, EXP[cid]["answer_key"]


def run_with(cid, out):
    item, ev, key = case(cid)
    client = AIClient(mock=True, mock_responder=lambda name: copy.deepcopy(out))
    return feedback.build_feedback(item, ev, answer_key=key, client=client)[0]


def check(res, cid_):
    return next(c for c in res["checks"] if c["id"] == cid_)


print("1. 자료")
ok(all(data.verify_counterexample(m) for m in data.misconceptions().values()), f"오개념 사전 반례 {len(data.misconceptions())}개 SymPy 검산")
names = data.concept_names()
ok(all(c in names for n in data.graph().values() for c in n["prereq"] + n["next"]), "개념 그래프 코드가 모두 개념 사전에 있음")
ok(set(data.graph()) == set(names), f"개념 연결 그래프: 전 과목 {len(data.graph())}개 개념 모두 있음")
ok(all(m["conceptCode"] in names for m in data.misconceptions().values()), "오개념 개념 코드가 모두 개념 사전에 있음")

print("2. 기출 검사기")
r = subprocess.run([sys.executable, str(QB / "validate_questions.py"), str(QB / "example_questions.json"), "--images", str(QB)], capture_output=True, text=True)
ok(r.returncode == 0, "예시 문항 18개 통과")
r = subprocess.run([sys.executable, str(QB / "validate_questions.py"), str(QB / "example_questions_errors.json")], capture_output=True, text=True)
ok(r.returncode == 1 and r.stdout.count("오류 [") == 8, "일부러 틀린 5문항에서 오류 8개 검출")
ok("AI 추정" in r.stdout, "AI 추정 정답률 거부")
sys.path.insert(0, str(QB))
import to_server_import  # noqa: E402
items = json.loads((QB / "example_questions.json").read_text(encoding="utf-8"))
conv = to_server_import.convert(items)
ok(len(conv) == 16 and all(set(q) <= set(to_server_import.SERVER_FIELDS) for q in conv), "서버 형식 변환: ACTIVE 16개, 서버 필드 12개만")

print("3. 그림 (SymPy 계산)")
st = viz.sign_table("x^3-3x^2-9x+k")
ok([c["type"] for c in st["criticalPoints"]] == ["극대", "극소"] and st["criticalPoints"][0]["fValue"] == "k + 5", "증감표: x=-1 극대(k+5), x=3 극소")
ok(viz.sign_table("x^3")["criticalPoints"][0]["type"] == "극값 아님", "x³: x=0 극값 아님")
ok(viz.build({"kind": "function_plot", "expr": "x^3+k", "variable": "x", "range": None})[0] == [], "상수 남은 식은 그래프 안 그림")

print("4. 연결 로직")
bank = data.load_bank()
sims = link.similar(bank, "MATH-2022-CAL1-DIFF-006", ["MC-DIF-10"], grade="C", exclude="TEAM-2026-11-CAL-1")
ok(len(sims) == 3 and "TEAM-2026-11-CAL-1" not in [s["sourceKey"] for s in sims], "유사 기출 3개, 푼 문제 제외")
ok(all(s["sourceKey"] != "TEAM-2026-11-CAL-17" for s in link.similar(bank, "MATH-2022-CAL1-DIFF-006", [], k=10)), "DRAFT 문항은 추천 안 함")
ok(link.level_estimate(bank, "TEAM-2026-11-CAL-2", "B") is None, "틀린 문제는 등급 수준 표시 안 함")
ok(link.level_estimate(bank, "TEAM-2026-11-CAL-2", "A")["band"] == "약 5등급 이하", "맞힌 문제 + 정답률 → 약 ○등급")
ok(link.level_estimate(bank, None, "A") is None, "앱 밖 문제(출처 없음)는 등급 수준 없음")
ok(link.band_of(0.03) == "약 1등급" and link.band_of(0.2) == "약 3등급", "정답률 → 등급 구간")

import sqlite3, tempfile  # noqa: E402
_db = Path(tempfile.mkdtemp()) / "m.sqlite"
_c = sqlite3.connect(_db)
_c.executescript("""CREATE TABLE qm_questions(source_key,version,source_status);CREATE TABLE qm_jobs(id,source_key,version);
CREATE TABLE qm_question_concepts(job_id,concept_code,role,status);
INSERT INTO qm_questions VALUES('TEAM-2026-11-CAL-3',1,'ACTIVE'),('TEAM-2026-11-CAL-2',1,'ACTIVE'),('TEAM-2026-11-CAL-5',1,'DRAFT');
INSERT INTO qm_jobs VALUES('j3','TEAM-2026-11-CAL-3',1),('j2','TEAM-2026-11-CAL-2',1),('j5','TEAM-2026-11-CAL-5',1);
INSERT INTO qm_question_concepts VALUES('j3','MATH-2022-CAL1-DIFF-007','PRIMARY','CONFIRMED'),('j2','MATH-2022-CAL1-DIFF-006','PRIMARY','CANDIDATE'),
('j5','MATH-2022-CAL1-DIFF-008','PRIMARY','CONFIRMED');""")
_c.commit()
mb = data.load_bank(mapping_db=_db)
ok([(q["sourceKey"], q["conceptCodes"]) for q in mb] == [("TEAM-2026-11-CAL-3", ["MATH-2022-CAL1-DIFF-007"])],
   "자동연결 시스템 연결: 승인(CONFIRMED)·ACTIVE 문항만, 승인된 개념 코드로 추천")

print("5. 고친 줄 검산")
ok(checks.verify_line("$f(-1)=-1-3+9+k=5+k$") is True, "맞는 고친 줄 → True")
ok(checks.verify_line("$f(-1)=-1-3+9+k=7+k$") is False, "틀린 고친 줄 → False")
ok(checks.verify_line("$x=-1$에서 극대") is None, "비교할 식 없음 → None")
ok(checks.verify_line("$1+a+b=0$") is None and checks.verify_line("$k-27=10$") is None, "조건 방정식(1+a+b=0, k-27=10)은 틀렸다고 하지 않음 (실제 실행 오탐 수정)")
ok(checks.verify_line("$3x^2-6x-9=3(x-3)(x-1)$") is False, "틀린 인수분해는 여전히 잡음")
ok(checks.verify_line(r"$x=0,\ x=2$ 이고 $0<x<2 \text{ 에서 } x(x-2)<0$") is None, "쉼표 나열(x=0, x=2)·부등식은 틀렸다고 하지 않음 (P03_V2 오탐 수정)")
ok(checks.verify_line("$x=0$, $f(0)=1-3=-1$") is False, "나열 속 틀린 계산은 잡음")
ok(checks.verify_line("$M=f(3)=27-9=18$") is True, "함숫값 f(3)을 거친 계산(27-9=18)은 맞음 (P05_V4 오탐 수정)")
ok(checks.verify_line("$0<x<2$일 때 $x^2-2x<0$이므로 $|x^2-2x|=-(x^2-2x)$") is None, "구간 조건이 붙은 절댓값 식은 틀렸다고 하지 않음 (P03_V2 오탐 수정)")
ok(checks.verify_line("$M=f(3)=27-9=17$") is False, "함숫값 뒤 틀린 계산은 잡음")

print("6. 정확도 검사 (일부러 틀린 AI 응답)")
item, ev, key = case("P01_V3")
base = feedback.mock_output(item, ev, key)
res = run_with("P01_V3", base)
ok(not res["needsReview"] and all(c["passed"] for c in res["checks"]), "정상 응답은 6가지 모두 통과")

bad = copy.deepcopy(base)
bad["diagnoses"][0]["blockId"] = "p9-b9"
res = run_with("P01_V3", bad)
ok(all(d["blockId"] != "p9-b9" for d in res["diagnoses"]) and check(res, "C1_EVIDENCE")["detail"].startswith("자동 수정")
   and any(f.startswith("C1_EVIDENCE") for f in res["flags"]), "C1: 없는 블록 진단 → 제외하고 flags에 기록 (12/5: 자동 수정은 검토 대기 아님)")

item_lc = copy.deepcopy(item)
for b in item_lc["student_blocks"]:
    b["low_confidence"] = True
client = AIClient(mock=True, mock_responder=lambda n: copy.deepcopy(base))
res = feedback.build_feedback(item_lc, ev, answer_key=key, client=client)[0]
ok(all(d["errorType"] not in checks.LOW_CONF_BLOCKED for d in res["diagnoses"])
   and (res["modelFeedback"] is None or res["modelFeedback"]["fixedLines"] == []),
   "C1: 불확실 블록에는 계산·표기 진단과 고친 줄(모범 수정)을 하지 않음 (인용·설명은 12/5부터 허용)")
item_unread = copy.deepcopy(item)
qb = base["modelFeedback"]["quoteBlockId"] if base.get("modelFeedback") else None
for b in item_unread["student_blocks"]:
    if b["block_id"] == qb:
        b["content"] += " [판독 불가]"
res = feedback.build_feedback(item_unread, ev, answer_key=key, client=AIClient(mock=True, mock_responder=lambda n: copy.deepcopy(base)))[0]
ok(qb is None or res["modelFeedback"] is None, "C1: '판독 불가'가 남은 줄은 모범 피드백에 인용하지 않음")
lc2 = copy.deepcopy(base); lc2["diagnoses"][0]["errorType"] = "REASONING_ERROR"
ev_r = copy.deepcopy(ev); ev_r["errors"] = [dict(ev_r["errors"][0], type="REASONING_ERROR")] if ev_r.get("errors") else ev_r.get("errors", [])
res = feedback.build_feedback(item_lc, ev_r, answer_key=key, client=AIClient(mock=True, mock_responder=lambda n: copy.deepcopy(lc2)))[0]
ok(any(d["errorType"] == "REASONING_ERROR" for d in res["diagnoses"]), "C1: 불확실 블록이어도 근거 생략 진단은 남김 (11/26)")

bad = copy.deepcopy(base)
bad["diagnoses"][0]["errorType"] = "CONCEPT_ERROR"
res = run_with("P01_V3", bad)
ok(not check(res, "C2_CONSISTENT")["passed"], "C2: 채점(계산 실수)과 다른 진단(개념 오류) → 실패")

a_item, a_ev, a_key = case("P01_V1")
bad = copy.deepcopy(base)
client = AIClient(mock=True, mock_responder=lambda n: copy.deepcopy(bad))
res = feedback.build_feedback(a_item, a_ev, answer_key=a_key, client=client)[0]
ok(res["diagnoses"] == [] and res["hints"] == [] and not check(res, "C2_CONSISTENT")["passed"], "C2: A 등급에 오류 첨삭 → 지움")

good = copy.deepcopy(base)
good["modelFeedback"]["fixedLines"] = [{"blockId": "p1-b4", "original": "$f(-1)=-1-3+9+k=7+k$", "fixed": "$f(-1)=-1-3+9+k=5+k$"}]
res = run_with("P01_V3", good)
ok(res["modelFeedback"]["fixedLines"][0]["verified"] is True, "C3: 맞는 고친 줄 verified=True")
bad = copy.deepcopy(base)
bad["modelFeedback"]["fixedLines"] = [{"blockId": "p1-b4", "original": "$f(-1)=7+k$", "fixed": "$f(-1)=-1-3+9+k=6+k$"}]
res = run_with("P01_V3", bad)
ok(res["modelFeedback"]["fixedLines"] == [] and check(res, "C3_FIXED_LINES")["detail"].startswith("자동 수정")
   and not res["needsReview"], "C3: 틀린 고친 줄 → 지우고 검토 대기로 보내지 않음 (12/5)")

c_item, c_ev, c_key = case("P01_V4")
c_base = feedback.mock_output(c_item, c_ev, c_key)
for mid, why in (("MC-DIF-99", "없는 ID"), ("MC-INT-03", "다른 개념의 ID")):
    bad = copy.deepcopy(c_base)
    bad["diagnoses"][0]["misconceptionId"] = mid
    client = AIClient(mock=True, mock_responder=lambda n, b=bad: copy.deepcopy(b))
    res = feedback.build_feedback(c_item, c_ev, answer_key=c_key, client=client)[0]
    ok(res["diagnoses"][0]["misconception"] is None and not check(res, "C4_MISCONCEPTION")["passed"], f"C4: {why} → 없앰")
bad = copy.deepcopy(base)
bad["diagnoses"][0]["misconceptionId"] = "MC-DIF-09"
res = run_with("P01_V3", bad)
ok(res["diagnoses"][0]["misconception"] is None, "C4: 계산 실수에 오개념 → 없앰")
client = AIClient(mock=True, mock_responder=lambda n: copy.deepcopy(c_base))
res = feedback.build_feedback(c_item, c_ev, answer_key=c_key, client=client)[0]
mf = res["modelFeedback"]
ok(mf["refutation"]["verified"] and mf["principle"] and mf["habit"], "개념 오류: 반례(검산됨)·원리·습관 문장이 사전에서 붙음")

bad = copy.deepcopy(base)
bad["summary"]["headline"] = "2024학년도 6월 모의평가에 나온 유형이에요. 이 줄의 계산을 다시 보세요."
bad["diagnoses"][0]["explanation"] = "정답률 23% 문제라 어려워요. 부호를 다시 보세요."
res = run_with("P01_V3", bad)
ok("모의평가" not in res["summary"]["headline"] and "계산" in res["summary"]["headline"]
   and "정답률" not in res["diagnoses"][0]["explanation"] and not check(res, "C5_NO_INVENTED_SOURCE")["passed"],
   "C5: 지어낸 출처·정답률 문장만 지움")

bad = copy.deepcopy(base)
bad["hints"][1] = "결국 k = 5 가 나와야 해요."
res = run_with("P01_V3", bad)
ok(res["hints"][1]["text"] == checks.GENERIC_HINT and not check(res, "C6_HINT_NO_ANSWER")["passed"], "C6: 힌트에 정답 → 바꿈")
ok(checks._answer_patterns("5")[0].search("f(-1)=5+k") is None, "C6: '5+k' 같은 식은 정답 노출로 보지 않음")
ok(checks._answer_patterns("3")[0].search("f'(x)=3x^2-3") is None, "C6: '=3x^2' 은 정답 3 노출 아님 (실제 실행 오탐 수정)")
ok(checks._answer_patterns("3")[0].search("정수 k는 3개예요") is not None, "C6: '3개'는 정답 노출로 잡음")

ok(mf and res["conceptCard"]["standardCode"] == "12미적Ⅰ-02-07" and res["conceptCard"]["studySteps"], "고칠 내용 카드: 오개념의 성취기준(12미적Ⅰ-02-07)·공부 순서 연결")
client = AIClient(mock=True, mock_responder=lambda n: feedback.mock_output(a_item, a_ev, a_key))
ok(feedback.build_feedback(a_item, a_ev, answer_key=a_key, client=client)[0]["conceptCard"] is None, "A 등급은 고칠 내용 카드 없음")
ok("성취기준 참고자료" in feedback.build_user(c_item, c_ev, c_key) and "도함수의 영점을 모두 극값으로 처리" in feedback.build_user(c_item, c_ev, c_key),
   "AI 입력에 성취기준 해설·대표 오류가 참고자료로 들어감")
ref = data.concept_reference()
ok(len(ref["concepts"]) == len(names) == 120 and all(m["standardCode"] in {s["standardCode"] for s in ref["concepts"][m["conceptCode"]]["standards"]}
   for m in data.misconceptions().values()), f"전 과목 개념 120개 참고자료 · 오개념 {len(data.misconceptions())}개의 성취기준이 그 개념의 성취기준과 일치")
by_course = {}
for m in data.misconceptions().values():
    by_course.setdefault(m["conceptCode"].split("-")[2], set()).add(m["conceptCode"])
ok(sorted(by_course) == ["ALG", "CAL1", "CAL2", "CM1", "CM2", "GEO", "PROB"] and len(set().union(*by_course.values())) >= 115,
   f"7과목 모두 오개념 사전 있음 ({', '.join(f'{k} {len(v)}개념' for k, v in sorted(by_course.items()))})")
ok(len([m for m in data.misconceptions().values() if m["conceptCode"].startswith("MATH-2022-CAL1-")]) == 33
   and len([c for c in ref["concepts"] if c.startswith("MATH-2022-CAL1-")]) == 17, "미적분Ⅰ: 오개념 33개 · 참고자료 개념 17개 그대로")

o = {"hints": ["극한값이 3이 되려면 분자가 0으로 가야 해요.", "b", "c"]}
ck = checks.Checker(); checks.check_hint_leak(o, "3", ck, "$\\lim_{x\\to1}\\frac{x^2+ax+b}{x-1}=3$일 때 a-b의 값")
ok(ck.results[0]["passed"], "C6: 문제 조건의 값(극한값 3)을 인용한 힌트는 노출 아님 (P02_V4 오탐 수정)")
o = {"hints": ["답은 3이에요", "b", "c"]}
ck = checks.Checker(); checks.check_hint_leak(o, "3", ck, "$\\lim_{x\\to1}\\frac{x^2+ax+b}{x-1}=3$일 때 a-b의 값")
ok(not ck.results[0]["passed"], "C6: 그래도 '답은 3'은 잡음")

v7_item, v7_ev, v7_key = case("P08_V7")
v7 = {"summary": {"headline": "결과는 맞아요. 넓이 공식 대신 교과서 방법도 써 보세요.", "nextAction": "t=1부터 3까지 적분을 직접 계산해 보세요."},
      "strengthNote": "", "diagnoses": [{"errorType": "METHOD_SCOPE", "blockId": v7_item["student_blocks"][1]["block_id"],
      "studentQuote": "거리", "misconceptionId": None, "explanation": "1/6 공식은 교과서 밖이에요."}],
      "hints": ["a", "b", "c"], "modelFeedback": None, "visual": None}
client = AIClient(mock=True, mock_responder=lambda n: copy.deepcopy(v7))
res = feedback.build_feedback(v7_item, v7_ev, answer_key=v7_key, client=client)[0]
ok(res["diagnoses"] and check(res, "C2_CONSISTENT")["passed"], "C2: 넓이 공식(AREA_FORMULA) 풀이의 METHOD_SCOPE 진단 허용 (P08_V7 오탐 수정)")

print("7. AI 실패 시")
from ai_client import AIOutputInvalid  # noqa: E402
client = AIClient(mock=True, mock_responder=lambda n: {"wrong": 1})
res, info = feedback.build_feedback(item, ev, answer_key=key, client=client)
ok("AI_FAILED_FALLBACK" in res["flags"] and res["needsReview"], "형식 틀린 응답 → 기본 첨삭 + 검토")

print("8. 42건 일괄 (가짜 응답)")
r = subprocess.run([sys.executable, str(HERE / "run_feedback.py")], capture_output=True, text=True, env={**__import__("os").environ, "AI_MOCK": "1"})
ok("42건 · 검사 전부 통과 42건" in r.stdout, "변형 42건 모두 07 스키마·검사 통과")

print("9. 서버 워커 연결 (worker_adapter.run_feedback)")
import worker_adapter as wa  # noqa: E402
import pipeline as pl  # noqa: E402
SCH = HERE.parents[1] / "03_JSON_Schema" / "examples"
tr01 = json.loads((SCH / "01_transcription.confirmed_v2.example.json").read_text(encoding="utf-8"))
ev02 = json.loads((SCH / "02_evaluation_result.completed.example.json").read_text(encoding="utf-8"))
ev02["evaluation"]["itemIndex"] = 0
_bid = tr01["items"][0]["studentBlocks"][0]["blockId"]
for _c in ev02["evaluation"]["criteria"] + ev02["evaluation"]["errors"]:
    _c["evidenceBlockIds"] = [_bid]
_item = pl.from_api_transcription(tr01)["items"][0]
_cl = AIClient(mock=True, mock_responder=lambda n: feedback.mock_output(_item, ev02["evaluation"], None))
_r = wa.run_feedback(tr01, [{"itemIndex": 0, "evaluation": ev02, "rawOutput": {"solved_steps": {"answer": "5"}}},
                            {"itemIndex": 1, "evaluation": {"status": "FAILED", "evaluation": None}}], client=_cl)
ok(_r["results"][0]["status"] == "COMPLETED" and _r["results"][0]["feedback"]["contractVersion"] == "FEEDBACK_20261101"
   and _r["results"][1]["status"] == "SKIPPED", "서버 01·02 형식 그대로 넣으면 첨삭 07, 실패한 평가는 건너뜀")

print("\n9. 학생 화면 점검에서 나온 문제 (11/13, 1,000건 검증)")
import student_text as stx  # noqa: E402
ok(stx.contains_answer("최종 답: 정답은 9x³+7y³인데 9x³+8y³으로 적었다.", "9x^3+7y^3"), "위첨자·LaTeX 표기가 달라도 식 정답을 찾음")
ok(not stx.contains_answer("극한값이 5가 되도록 a를 정한다", "5") and stx.contains_answer("따라서 답은 5입니다", "5"),
   "숫자 정답은 '답은 5' 꼴만 노출로 봄 (조건 속 5는 아님)")
_t, _h = stx.hide_answer("전개는 맞습니다. 정답은 $9x^3+7y^3$인데 다르게 적었다.", "9x³+7y³")
ok(_h and "7y" not in _t and _t.startswith("전개는 맞습니다."), "정답이 든 문장만 바꾸고 나머지는 둠")
_t, _h = stx.drop_internal("직접 푼 결과와 같습니다. answer_key는 없으므로 직접 푼 답을 기준으로 했습니다.")
ok(_h and _t == "직접 푼 결과와 같습니다.", "개발용 말(answer_key)이 든 문장을 지움")
_nm = stx.block_namer(["p1-b2", "p1-b3"], ["p1-b1"])
ok(stx.replace_block_ids("p1-b3에서 부호를 보세요. 쓴 줄(p1-b2)은 맞아요. p1-b1 조건", _nm)
   == "두 번째 줄에서 부호를 보세요. 쓴 줄(첫 번째)은 맞아요. 문제 조건", "블록 번호 → '두 번째 줄'·'문제'")
_ev = {"criteria": [{"criterionId": "FINAL_ANSWER", "level": "미충족", "rationale": "정답은 9x³+7y³인데 9x³+8y³으로 적었다."}],
       "errors": [], "feedback": "p1-b3을 보세요.", "feedbackSummary": {"strength": "", "improvement": None, "nextAction": "p1-b3 계수 확인"},
       "feedbackDetail": {"strengths": [], "errorCauses": [], "concepts": [], "nextQuestions": []}, "nextDirection": "", "uncertainty": []}
_notes = stx.clean_evaluation(_ev, "9x^3+7y^3", True, _nm)
ok("7y" not in _ev["criteria"][0]["rationale"] and _ev["feedback"] == "두 번째 줄을 보세요." and _notes,
   "채점 결과: 틀린 답이면 평가 요소 설명의 정답을 가리고 블록 번호를 바꿈 (S0035)")
_ev2 = {"criteria": [{"criterionId": "FINAL_ANSWER", "level": "충족", "rationale": "직접 푼 결과 13x²+7xy−19y²와 같습니다."}], "errors": []}
stx.clean_evaluation(_ev2, "13x^2+7xy-19y^2", False, _nm)
ok("13x" in _ev2["criteria"][0]["rationale"], "맞은 답이면 정답을 가리지 않음 (자기 답)")

_p = viz.function_plot("-x^2+140x+27500", "x", [68, 72])
ok(_p["range"][0] < 0 and _p["range"][1] > 250 and _p["marks"] == [],
   "그래프: AI가 꼭짓점 주변만(68~72) 주면 x절편까지 넓힘 · 극값 점은 찍지 않음 (S0225)")
ok(viz.function_plot("x^2", "x", [-1, 1])["range"] == [-1.0, 1.0], "그래프: AI 범위가 충분히 넓으면 그대로")

_card_ev = {"grade": "C", "mainConceptId": "MATH-2022-CM1-POLY-005", "criteria": [], "errors": []}
_card = feedback._concept_card({"diagnoses": []}, _card_ev)
ok(_card is not None and _card["name"] == "인수분해", "끝까지 못 푼 풀이(진단 없음·C)에도 개념 카드 (S0225)")
ok(_card["workedExample"] is None, "인수분해 카드에 나머지정리 예제를 붙이지 않음 (S0105)")
ok(feedback._concept_card({"diagnoses": []}, {**_card_ev, "grade": "A"}) is None, "A 등급·진단 없음이면 개념 카드 없음 (기존 그대로)")

_item, _ev, _key = case("P01_V4")
_raw = feedback.mock_output(_item, _ev, _key)
_raw["diagnoses"] = _raw["diagnoses"] + copy.deepcopy(_raw["diagnoses"])
_res = run_with("P01_V4", _raw)
ok(len(_res["marks"]) == len({(m["blockId"], m["kind"], m["label"]) for m in _res["marks"]}) and _res["marks"],
   "같은 줄·같은 유형 표시는 하나만 (S0105)")
ok(not any(stx.BLOCK_RE.search(h["text"]) for h in _res["hints"]) and not stx.BLOCK_RE.search(_res["summary"]["headline"])
   and all(d["blockId"].startswith("p") for d in _res["diagnoses"]), "첨삭 문장에 블록 번호가 남지 않음 (blockId 칸은 그대로)")

print("10. 추천 보완 (11/14): AI 난이도 대체 · 다음 개념 같은 과목 · 서버 문제은행 · 검수 전 후보")
import json as _json, tempfile as _tf  # noqa: E402
_d = Path(_tf.mkdtemp())
def _q(k, concept, rate=None, ai=None, status="DRAFT", ver=1):
    return {"sourceKey": k, "version": ver, "status": status, "conceptCodes": [concept] if concept else [], "correctRate": rate,
            "correctRateSource": "메가스터디" if rate is not None else None, "aiDifficultyEstimate": ai, "typeCode": None,
            "sourceMetadata": {"org": "KICE", "schoolYear": 2025, "exam": "수능", "section": "COMMON", "number": 1}}
_qs = [_q("R1", "MATH-2022-CAL1-DIFF-006", rate=0.62, status="ACTIVE"),
       _q("A1", "MATH-2022-CAL1-DIFF-006", ai={"value": "EASY", "by": "m", "promptVersion": "p"}),
       _q("A2", "MATH-2022-CAL1-DIFF-006", ai="HARD"),
       _q("N0", None), _q("R1", "MATH-2022-CAL1-DIFF-006", rate=0.62, status="ACTIVE", ver=0)]
(_d / "b.json").write_text(_json.dumps(_qs, ensure_ascii=False), encoding="utf-8")
(_d / "c.jsonl").write_text("\n".join(_json.dumps(r, ensure_ascii=False) for r in [
    {"sourceKey": "N0", "finalStatus": "READY_FOR_REVIEW", "primaryConcept": "MATH-2022-CAL1-DIFF-006", "supportingConcepts": [],
     "aiDifficultyEstimate": {"value": "MEDIUM", "by": "m", "promptVersion": "p"}},
    {"sourceKey": "A2", "finalStatus": "OUT_OF_SCOPE", "primaryConcept": None, "supportingConcepts": [], "aiDifficultyEstimate": None}]), encoding="utf-8")
_prod = data.load_server_bank(_d / "b.json", _d / "c.jsonl")
ok([q["sourceKey"] for q in _prod] == ["R1"], "서버 문제은행 운영: ACTIVE만, sourceKey마다 최신 버전 하나")
_test = data.load_server_bank([_d / "b.json"], _d / "c.jsonl", use_candidates=True)
ok({q["sourceKey"] for q in _test} == {"N0"} and _test[0]["_candidate"] and _test[0]["aiDifficultyEstimate"]["value"] == "MEDIUM",
   "검수 전 후보 모드: AI 분류 후보만 추가, 분류 결과의 AI 난이도를 채움 · 범위 밖은 제외")
_mix = [{**q, "conceptCodes": ["MATH-2022-CAL1-DIFF-006"]} for q in data.load_server_bank(_d / "b.json", _d / "c.jsonl")] + [
    {**q, "conceptCodes": ["MATH-2022-CAL1-DIFF-006"], "typeCode": None, "misconceptionIds": []} for q in _qs[1:3]]
ok(link.pick_rate(_mix[1]) == (0.785, "AI_ESTIMATE") and link.pick_rate(_mix[0]) == (0.62, "REAL") and link.pick_rate(_qs[3]) == (None, None),
   "추천 순서용 정답률: 실제 → AI 난이도 대표값(EASY 0.785) → 없음")
_s = link.similar(_mix, "MATH-2022-CAL1-DIFF-006", grade="C", k=3)
ok(_s[0]["sourceKey"] == "R1" and _s[1]["sourceKey"] == "A1" and _s[1]["correctRate"] is None and _s[1]["band"] is None
   and "AI 추정 난이도: 쉬움" in _s[1]["reason"], "C 등급(목표 0.6): 실제 0.62 → AI 쉬움 순. AI 추정 문항은 정답률·등급 구간을 비우고 이유에 표시")
_cand = link.as_ref({**_qs[3], "_candidate": True, "aiDifficultyEstimate": "MEDIUM"}, "같은 개념")
ok(_cand["reason"].startswith("[검수 전 후보] ") and "보통" in _cand["reason"], "검수 전 후보는 추천 이유 앞에 표시")
_g = data.graph()
_cross = next((c for c, n in _g.items() if any(link.course_of(x) != link.course_of(c) for x in n["next"])), None)
_ns = link.next_steps([], _cross)
ok(_cross is not None and all(link.course_of(x["conceptCode"]) == link.course_of(_cross) for x in _ns["next"]),
   f"다음 개념은 같은 과목만 ({_cross}의 과목 밖 발전 개념 제외)")
ok(link.level_estimate([{**_qs[1]}], "A1", "A") is None, "AI 난이도만 있는 문항은 '약 ○등급' 표시 안 함 (실제 정답률만)")

print("11. 보완 권장 · 다른 풀이 (11/26, feedback-v0.2)")
_item, _ev, _key = case("P01_V1")
_base = {"summary": {"headline": "근거와 계산이 맞아요.", "nextAction": "다음 문제를 풀어 보세요."}, "strengthNote": "",
         "diagnoses": [], "hints": [], "modelFeedback": None, "visual": None}
_good = dict(_base, alternativeSolution={"method": "다른 방법", "whyDifferent": "접근이 달라요.",
             "steps": ["$f'(x)=3x^2-6x-9=3(x+1)(x-3)$", "$f(-1)=-1-3+9+k=5+k$", "$5+k=10$"], "answer": f"k={_key}"})
_r = run_with("P01_V1", _good)
ok(_r.get("alternativeSolution", {}).get("verified") is True and len(_r["alternativeSolution"]["steps"]) == 3 and not _r["needsReview"],
   "다른 풀이: 답 일치·검산 통과 → 07에 들어감, 첨삭은 그대로 통과")
_r = run_with("P01_V1", dict(_base, alternativeSolution={**_good["alternativeSolution"], "answer": "7"}))
ok("alternativeSolution" not in _r and not _r["needsReview"] and any("ALTERNATIVE_DROPPED" in f for f in _r["flags"]),
   "다른 풀이: 답이 정답과 다르면 다른 풀이만 버림 (첨삭은 확인 필요로 돌리지 않음)")
_r = run_with("P01_V1", dict(_base, alternativeSolution={**_good["alternativeSolution"], "steps": ["$3+4=8$", "$k=5$"]}))
ok("alternativeSolution" not in _r, "다른 풀이: 등호 검산이 틀린 줄이 있으면 버림")
_r = run_with("P01_V1", _base)
ok("alternativeSolution" not in _r and check(_r, "C9_ALTERNATIVE")["passed"], "다른 풀이가 없으면 키 없음 (서버 07 사본과 호환)")
ok(checks.same_answer("k=5", "5") and checks.same_answer("$\\frac{1}{2}$", "0.5") and not checks.same_answer("12", "21"),
   "최종 답 비교: 'k=5'=5, 1/2=0.5")
_bid = _item["student_blocks"][0]["block_id"]
_adv = {**_ev, "errors": [{"type": "REASONING_ERROR", "description": "결론 문장 없음", "evidenceBlockIds": [_bid],
                           "omissionKind": "CONCLUSION_SENTENCE", "advisory": True}]}
_out = dict(_base, diagnoses=[{"errorType": "REASONING_ERROR", "blockId": _bid, "studentQuote": _item["student_blocks"][0]["content"].split("\n")[0],
                               "misconceptionId": None, "explanation": "결론을 한 줄 쓰면 더 분명해져요."}])
_r = feedback.build_feedback(_item, _adv, answer_key=_key, client=AIClient(mock=True, mock_responder=lambda n: copy.deepcopy(_out)))[0]
ok(_r["marks"] and _r["marks"][0]["label"] == "보완 권장" and _r["diagnoses"][0]["errorTypeLabel"] == "보완 권장",
   "표현상 생략(advisory)은 사진 표시·진단 라벨이 '보완 권장'")
_r = feedback.build_feedback(_item, _adv, answer_key=_key, client=AIClient(mock=True, mock_responder=lambda n: copy.deepcopy(_base)))[0]
ok(check(_r, "C2_CONSISTENT")["passed"], "보완 권장만 있으면 진단이 없어도 C2 통과 (확인 필요로 돌리지 않음)")

print(f"\n{passed}개 통과, {failed}개 실패")
sys.exit(1 if failed else 0)
