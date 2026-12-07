"""worker_adapter 시험 (키 없이, 가짜 모드) — 11/5 서버 연동 계약 검사 (A7)

  python3 12_코드/pipeline/test_worker_adapter.py
  SERVER_REPO=../study-stronger-server python3 12_코드/pipeline/test_worker_adapter.py   ← 서버 검사 코드로도 확인

시험 내용
  1. 사진 1장 → 전사 01(v1, OCR) 계약 통과 · 확인 필요(7+k 오독)
  2. 학생 확인 → 01(v2, USER_EDIT, confirmed) · 확인 항목 비움 · 없는 문항 번호는 거부
  3. 평가 → 02 계약 통과 · itemIndex/itemLabel · transcriptionVersion 2 · 같은 작업·시도면 같은 평가 ID · 쪽 이미지 · 실패 문항만 재시도 · 자체 검사
  4. PDF 7쪽 + 사진 1장 = 8쪽 → 5쪽씩 2번 전사 · 쪽 번호·블록 ID가 실제 쪽 · fileId/pageInFile 그대로
  5. 21쪽 · 깨진 PDF · 지원 안 하는 형식 → REJECTED UNREADABLE
  6. API 오류 → FAILED PROVIDER_ERROR · 출력 형식 오류 → FAILED LLM_OUTPUT_INVALID (전사·평가 모두)
  7. 학생 글씨 없음 → REJECTED NO_HANDWRITING · 정답 미입력이면 최종 답 상한 미적용(D4)
  8. 과정·단원 코드 → 개념 목록·단원 이름이 바뀜 · 모르는 코드는 거부 · 단원 없으면 전체 목록 + UNIT_NOT_SPECIFIED
  9. 평가 프롬프트 v0.5 → 자리표시자가 모두 채워짐
 10. (SERVER_REPO가 있을 때) 서버 prototype_contracts.validate 규칙으로 01·02·03 통과
"""
from __future__ import annotations

import copy
import importlib
import csv
import json
import os
import sys
import uuid
from pathlib import Path

os.environ["AI_MOCK"] = "1"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import pymupdf  # noqa: F401
except ImportError:
    sys.exit("[준비] pymupdf가 없습니다: python3 -m pip install pymupdf   (PDF 시험 4·5에 필요)")
import pipeline as pl  # noqa: E402
import worker_adapter as wa  # noqa: E402
from ai_client import AIClient  # noqa: E402

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("통과" if cond else "실패"), name, detail if not cond else "")


def jpeg(text="f(x)=x^3"):
    import cv2
    import numpy as np
    img = np.full((1600, 1200, 3), 255, np.uint8)
    for i in range(6):
        cv2.putText(img, f"{text} line {i}", (80, 200 + i * 160), cv2.FONT_HERSHEY_SIMPLEX, 2.2, (20, 20, 20), 4)
    return cv2.imencode(".jpg", img)[1].tobytes()


def pdf(n):
    import pymupdf
    d = pymupdf.open()
    for i in range(n):
        p = d.new_page(width=595, height=842)
        for j in range(8):
            p.insert_text((60, 120 + j * 70), f"page {i + 1}: f'(x)=3x^2-6x-9 = 3(x-3)(x+1)", fontsize=18)
    return d.tobytes()


def client_with(transcription=None, evaluation=None):
    """가짜 응답을 바꿔 끼운 클라이언트. 값이 'FAIL'이면 API 오류, 'BAD'면 형식 오류."""
    def responder(kind):
        v = transcription if kind == "transcription" else evaluation
        if v == "FAIL":
            return None                            # → AICallFailed
        if v == "BAD":
            return {"oops": True}                  # → AIOutputInvalid
        return copy.deepcopy(v) if v is not None else pl.mock_responder(kind)
    return AIClient(mock=True, mock_responder=responder)


def ids():
    return {"submissionId": str(uuid.uuid4()), "transcriptionId": str(uuid.uuid4()), "evaluationId": str(uuid.uuid4())}


def img_file(b=None):
    return {"fileId": str(uuid.uuid4()), "mimeType": "image/jpeg", "content": b or jpeg(), "pages": None}


# 1 ---------------------------------------------------------------------------
meta = ids()
t = wa.run_transcription([img_file()], meta)
tr1 = t.get("transcription") or {}
check("1. 사진 1장 전사 → 01 v1 OCR 계약 통과", t["ok"] and tr1["version"] == 1 and tr1["sourceKind"] == "OCR"
      and tr1["submissionId"] == meta["submissionId"] and tr1["transcriptionId"] == meta["transcriptionId"], t)
check("1b. 7+k 오독 → 학생 확인 필요", t.get("needsStudentCheck") is True and len(tr1.get("checkItems", [])) >= 1)

# 2 ---------------------------------------------------------------------------
c = tr1["checkItems"][0]
tr2 = wa.apply_confirmation(tr1, [{"blockId": c["blockId"], "lineIndex": c["lineIndex"], "content": "$f(-1)=-1-3+9+k=5+k=10$"}],
                            [{"itemIndex": 0, "finalAnswer": "5"}])
edited = [b for it in tr2["items"] for b in it["studentBlocks"] if b["blockId"] == c["blockId"]][0]
check("2. 확인 반영 → 01 v2 USER_EDIT confirmed", tr2["version"] == 2 and tr2["sourceKind"] == "USER_EDIT" and tr2["confirmed"]
      and tr2["pages"] == tr1["pages"] and tr2["transcriptionId"] == tr1["transcriptionId"])
check("2b. 고친 줄 반영 · edited · 확인 항목 비움 · 답 CONFIRMED", "5+k=10" in edited["content"] and edited["edited"]
      and tr2["checkItems"] == [] and tr2["finalSelection"][0]["decision"] == "CONFIRMED" and tr2["finalSelection"][0]["finalAnswer"] == "5")
try:
    wa.apply_confirmation(tr1, [], [{"itemIndex": 9, "finalAnswer": "1"}])
    check("2c. 없는 문항 번호 거부", False)
except ValueError:
    check("2c. 없는 문항 번호 거부", True)

# 3 ---------------------------------------------------------------------------
job = str(uuid.uuid4())
ev = wa.run_evaluation(tr2, [{"itemLabel": "1", "answer": "5"}], unit_code="MATH-2022-CAL1-DIFF", meta={"jobId": job})
r = ev["results"][0]
e = r["evaluation"]["evaluation"]
check("3. 평가 → 02 COMPLETED 계약 통과 · LEVEL_3", r["status"] == "COMPLETED" and e["scoreScale"] == "LEVEL_3" and ev["contractVersion"] == "AI_20261027")
check("3b. itemIndex 0 · itemLabel · 확인한 전사 버전(2) · 전사 ID · attemptNo", e["itemIndex"] == 0 and r["itemIndex"] == 0 and e["itemLabel"] == "1"
      and r["attemptNo"] == 1 and e["transcriptionVersion"] == 2 and e["transcriptionId"] == tr2["transcriptionId"])
check("3i. 문항 난이도(채점 AI 추정) → evaluation.difficulty (11/16, 학생 모델용)", e.get("difficulty") == {"value": "MEDIUM", "basis": "AI_ESTIMATE"})
by_label = wa.apply_confirmation(tr1, [], [{"itemLabel": "1", "finalAnswer": "5"}])
check("3f. 번호가 하나로 정해지면 itemLabel로 답해도 됨", by_label["finalSelection"][0]["decision"] == "CONFIRMED" and by_label["finalSelection"][0]["itemIndex"] == 0)
check("3g. 확인 화면용 쪽 이미지(pageImages) 함께 돌려줌", len(t["pageImages"]) == len(tr1["pages"]) == 1 and isinstance(t["pageImages"][0]["content"], bytes)
      and t["pageImages"][0]["fileId"] == tr1["pages"][0]["fileId"])
only = wa.run_evaluation(tr2, None, meta={"jobId": job, "attempt": 2}, only_items=[0])["results"]
check("3h. 실패 문항만 다시(only_items, attempt 2)", len(only) == 1 and only[0]["itemIndex"] == 0 and only[0]["attemptNo"] == 2)
bad = copy.deepcopy(r["evaluation"])
bad["evaluation"].update({"score": 0, "grade": "A", "gradeCapped": True, "normalizedScore": 0})
bad2 = copy.deepcopy(r["evaluation"])
bad2["evaluation"]["criteria"][0].update({"score": 0, "level": "미충족"})
fails = 0
for x in (bad, bad2):
    try:
        wa.check_contract("evaluation", x)
    except wa.ContractViolation:
        fails += 1
check("3i. 자체 검사: 상한인데 0점·A, 항목 합≠총점 → 거부 (009 v2와 같은 규칙)", fails == 2)
check("3c. 학생이 답했으니 '최종 풀이 확인 필요' 사유 없음", not any("최종 풀이" in x for x in e["reviewReasons"]))
again = wa.run_evaluation(tr2, None, meta={"jobId": job})["results"][0]["evaluation"]["evaluationId"]
other = wa.run_evaluation(tr2, None, meta={"jobId": job, "attempt": 2})["results"][0]["evaluation"]["evaluationId"]
check("3d. 같은 작업·시도 = 같은 평가 ID, 다시 시도 = 다른 ID", again == r["evaluation"]["evaluationId"] and other != again)
check("3e. raw_output(03) 함께 돌려줌", isinstance(r["rawOutput"], dict) and "criteria" in r["rawOutput"])

# 4 ---------------------------------------------------------------------------
calls = []
base = client_with()
orig = base.ask_json
def counting(name, *a, **k):
    calls.append(name)
    return orig(name, *a, **k)
base.ask_json = counting
pdf_file = {"fileId": str(uuid.uuid4()), "mimeType": "application/pdf", "content": pdf(9), "pages": [1, 2, 3, 5, 6, 8, 9]}
photo = img_file()
t4 = wa.run_transcription([pdf_file, photo], ids(), base)
tr4 = t4.get("transcription") or {}
pages = tr4.get("pages", [])
check("4. PDF 7쪽 + 사진 1장 = 8쪽 · 전사 2번(5+3)", t4["ok"] and len(pages) == 8 and calls.count("transcription") == 2, (t4.get("failure"), calls))
check("4b. pageInFile = 고른 PDF 쪽 번호 · 사진은 1", [p["pageInFile"] for p in pages] == [1, 2, 3, 5, 6, 8, 9, 1]
      and pages[-1]["fileId"] == photo["fileId"] and pages[-1]["mimeType"] == "image/jpeg")
blk = [b for it in tr4["items"] for b in it["printedBlocks"] + it["studentBlocks"]]
check("4c. 두 번째 묶음 블록이 실제 쪽(6쪽~)으로 바뀜", any(b["page"] >= 6 and b["blockId"].startswith(f"p{b['page']}-") for b in blk))

# 5 ---------------------------------------------------------------------------
too_many = wa.run_transcription([{"fileId": str(uuid.uuid4()), "mimeType": "application/pdf", "content": pdf(21), "pages": None}], ids())
broken = wa.run_transcription([{"fileId": str(uuid.uuid4()), "mimeType": "application/pdf", "content": b"%PDF-1.4 broken", "pages": None}], ids())
heic = wa.run_transcription([{"fileId": str(uuid.uuid4()), "mimeType": "image/heic", "content": b"x", "pages": None}], ids())
bad_img = wa.run_transcription([img_file(b"not an image")], ids())
codes = [(x["failure"]["status"], x["failure"]["error"]["errorCode"]) for x in (too_many, broken, heic, bad_img) if not x["ok"]]
check("5. 21쪽·깨진 PDF·HEIC·깨진 사진 → REJECTED UNREADABLE", codes == [("REJECTED", "UNREADABLE")] * 4, codes)

# 6 ---------------------------------------------------------------------------
m = ids()
f1 = wa.run_transcription([img_file()], m, client_with(transcription="FAIL"))
f2 = wa.run_transcription([img_file()], m, client_with(transcription="BAD"))
check("6. 전사 API 오류 → FAILED PROVIDER_ERROR (evaluationId 유지)", not f1["ok"] and f1["failure"]["status"] == "FAILED"
      and f1["failure"]["error"]["errorCode"] == "PROVIDER_ERROR" and f1["failure"]["evaluationId"] == m["evaluationId"])
check("6b. 전사 형식 오류 → FAILED LLM_OUTPUT_INVALID", not f2["ok"] and f2["failure"]["error"]["errorCode"] == "LLM_OUTPUT_INVALID")
e1 = wa.run_evaluation(tr2, None, client=client_with(evaluation="FAIL"))["results"][0]
e2 = wa.run_evaluation(tr2, None, client=client_with(evaluation="BAD"))["results"][0]
check("6c. 평가 API 오류 → 문항 FAILED PROVIDER_ERROR", e1["status"] == "FAILED" and e1["evaluation"]["error"]["errorCode"] == "PROVIDER_ERROR"
      and e1["rawOutput"] is None)
check("6d. 평가 형식 오류 → 문항 FAILED LLM_OUTPUT_INVALID", e2["status"] == "FAILED" and e2["evaluation"]["error"]["errorCode"] == "LLM_OUTPUT_INVALID")

# 7 ---------------------------------------------------------------------------
blank = pl.mock_responder("transcription")
for it in blank["items"]:
    it["student_blocks"] = []
f3 = wa.run_transcription([img_file()], ids(), client_with(transcription=blank))
check("7. 학생 글씨 없음 → REJECTED NO_HANDWRITING", not f3["ok"] and f3["failure"]["error"]["errorCode"] == "NO_HANDWRITING")

# 7b (결정 D4) -----------------------------------------------------------------
allA = pl.mock_responder("evaluation")
for cr in allA["criteria"]:
    cr["level"] = "미충족" if cr["criterion_id"] == "FINAL_ANSWER" else "충족"
cl = client_with(evaluation=allA)
with_key = wa.run_evaluation(tr2, {"1": "5"}, client=cl)["results"][0]["evaluation"]["evaluation"]
no_key = wa.run_evaluation(tr2, None, client=cl)["results"][0]["evaluation"]["evaluation"]
check("7b. D4 정답 있음: 최종 답 오답이면 A→B 상한", with_key["grade"] == "B" and with_key["gradeCapped"] and "FINAL_ANSWER_CAP" in with_key["appliedRules"])
check("7c. D4 정답 없음(10/28 재결정): AI 판정 오답이면 A→B 상한 · NO_ANSWER_KEY · 확인 필요",
      no_key["grade"] == "B" and no_key["gradeCapped"] and no_key["score"] == 4
      and "NO_ANSWER_KEY" in no_key["appliedRules"] and "FINAL_ANSWER_CAP" in no_key["appliedRules"]
      and no_key["resultStatus"] == "NEEDS_REVIEW" and any("정답 미입력" in r for r in no_key["reviewReasons"]))
check("7c-2. 정답 있음: 상한은 확인 필요를 붙이지 않음", with_key["resultStatus"] == "VALID")

# 7g (11/13 1,000건 검증) -------------------------------------------------------
# 모델이 프롬프트대로 낸 '채점 불가' 출력(배열 비움·null)이 스키마에 막혀 FAILED(LLM_OUTPUT_INVALID)가 되던 문제
unread = {"gradable": False, "reject_code": "UNREADABLE", "solved_steps": None, "student_final_answer": None,
          "main_concept_code": None, "element_checks": [], "method_scope": None, "answer_only": False, "criteria": [],
          "errors": [], "concepts": [], "feedback": {"strengths": [], "error_causes": [], "concepts": [], "next_questions": []},
          "feedback_summary": {"strength": "", "improvement": "", "next_action": ""}, "uncertainty": []}
r7d = wa.run_evaluation(tr2, None, client=client_with(evaluation=unread))["results"][0]
check("7g. 채점 불가 출력 → FAILED가 아니라 REJECTED UNREADABLE (다시 찍기 안내)",
      r7d["status"] == "REJECTED" and r7d["evaluation"]["error"]["errorCode"] == "UNREADABLE", r7d["status"])
half = dict(unread, gradable=True, reject_code=None)
r7e = wa.run_evaluation(tr2, None, client=client_with(evaluation=half))["results"][0]
check("7h. 채점 가능인데 평가 요소가 비면 여전히 형식 오류 (조건은 그대로)", r7e["status"] == "FAILED", r7e["status"])
import ai_client as _ac
_s = _ac.to_strict_schema(json.loads(pl.EVAL_SCHEMA.read_text(encoding="utf-8")), require_all=True)
def _opt(o):
    n = 0
    if isinstance(o, dict):
        if "properties" in o:
            n += len(set(o["properties"]) - set(o.get("required", [])))
        n += sum(_opt(v) for v in o.values())
    elif isinstance(o, list):
        n += sum(_opt(v) for v in o)
    return n
_s0 = _ac.to_strict_schema(json.loads(pl.EVAL_SCHEMA.read_text(encoding="utf-8")))
check("7i. 구조화 출력용 채점 스키마: 선택 키 0개 (공식 한도 24개, 문법 크기 줄이기) · 조건부 규칙은 보내지 않음",
      _opt(_s) == 0 and "if" not in _s and _opt(_s0) > 0, f"선택 키 {_opt(_s0)} → {_opt(_s)}")
uncA = json.loads(json.dumps(allA))
bid = next(b for c in uncA["criteria"] for b in c.get("evidence_block_ids", []))
for cr in uncA["criteria"]:
    if cr["criterion_id"] == "FINAL_ANSWER":
        cr["evidence_block_ids"] = [bid]
uncA["uncertainty"] = [{"block_ids": [bid], "note": "숫자 판독 불확실"}]
unc_ev = wa.run_evaluation(tr2, None, client=client_with(evaluation=uncA))["results"][0]["evaluation"]["evaluation"]
check("7d. 정답 없음 + 최종 답 판독 불확실: 상한 보류(A) · 확인 필요", unc_ev["grade"] == "A" and not unc_ev["gradeCapped"]
      and "FINAL_ANSWER_CAP" not in unc_ev["appliedRules"] and unc_ev["resultStatus"] == "NEEDS_REVIEW")

# 8 ---------------------------------------------------------------------------
fx = pl._fixed("MATH-2022-PROB-STAT")
u = pl.build_eval_user({"items": []}, None, "PROBLEM_SOLVING", "MATH-2022-PROB-STAT")
check("8. 확률과 통계 → 그 과정 개념 목록·평가 요소표·단원 이름", "MATH-2022-PROB-STAT-" in fx["system"] and "MATH-2022-CAL1-" not in fx["system"]
      and pl.NO_ELEMENTS not in fx["system"] and "MATH-2022-PROB-STAT-001" in fx["system"].split("{{evaluation_elements}}")[-1]
      and "확률과 통계 · 통계" in u and "미적분Ⅰ" not in fx["system"])
rows = pl.element_rows()
codes = [r["개념코드"] for r in csv.DictReader(open(pl.CONCEPTS, encoding="utf-8-sig"))]
check("8e. 전 과목 평가 요소표: 120개 개념 모두 · 개념사전 순서 · 중복 없음",
      [r["concept_code"] for r in rows] == codes and len(codes) == 120)
cal = pl._fixed("MATH-2022-CAL1")
check("8b. 미적분Ⅰ → 요소표 있음", "MATH-2022-CAL1-DIFF-006" in cal["system"] and pl.NO_ELEMENTS not in cal["system"])
anyc = pl._fixed(None)
nounit = wa.run_evaluation(tr2, {"1": "5"})["results"][0]["evaluation"]["evaluation"]
check("8d. 단원 없음 → 미적분Ⅰ로 가정하지 않음(전체 개념 목록) · UNIT_NOT_SPECIFIED", "MATH-2022-CM1-POLY-001" in anyc["system"]
      and "MATH-2022-CAL1-DIFF-006" in anyc["system"] and "과정 미지정" in anyc["system"] and "UNIT_NOT_SPECIFIED" in nounit["appliedRules"]
      and "UNIT_NOT_SPECIFIED" not in e["appliedRules"])
try:
    pl._fixed("SCIENCE-1")
    check("8c. 모르는 단원 코드 거부", False)
except ValueError:
    check("8c. 모르는 단원 코드 거부", True)

# 9 ---------------------------------------------------------------------------
os.environ["AI_EVAL_PROMPT"] = "0.5"
pl5 = importlib.reload(pl)
s5 = pl5._fixed("MATH-2022-CAL1")["system"]
check("9. 프롬프트 v0.5 자리표시자 모두 채움 · 새 규칙 들어감", "{{" not in s5 and "직접 적혀 있을 때만" in s5 and "answer_key와 같은 값인지만" in s5
      and pl5.EVAL_PROMPT.name == "prompt_eval_v0.5.md")
os.environ.pop("AI_EVAL_PROMPT")
importlib.reload(pl)

# 10 --------------------------------------------------------------------------
srv = os.environ.get("SERVER_REPO")
if srv:
    sys.path.insert(0, str(Path(srv).resolve()))
    import prototype_contracts as pc
    from jsonschema import Draft202012Validator, FormatChecker
    mine = {k: wa.SCHEMA_DIR / v for k, v in wa.SCHEMAS.items()}

    def my_validator(kind):                     # 서버 검사 함수를 그대로 쓰되 스키마만 새 계약(ai_20261027)으로
        return Draft202012Validator(json.loads(mine[kind].read_text(encoding="utf-8")), format_checker=FormatChecker())
    w4 = pc.validator
    pc.validator = my_validator
    ok = True
    try:
        for kind, payload in [("transcription", tr1), ("transcription", tr2), ("transcription", tr4), ("evaluation", r["evaluation"]),
                              ("llm", r["rawOutput"]), ("evaluation", f1["failure"]), ("evaluation", e2["evaluation"])]:
            pc.validate(kind, payload)
    except Exception as ex:
        ok = False
        print("   ", ex)
    check("10. 서버 validate 규칙 + 새 계약 스키마로 01·02·03 통과", ok)
    pc.validator = w4
    try:
        pc.validate("evaluation", r["evaluation"])
        old = "통과(?)"
    except Exception as ex:
        old = f"거부 — {ex}"
    print(f"   참고: 지금 서버 W4 스키마로는 {old}  → 서버 S2(계약 교체) 필요")
else:
    print("건너뜀 10. 서버 검사 (SERVER_REPO 환경 변수 없음)")

# 12. 전사 롤백 이전에 저장된 제외 문항은 조회·확인 계약에서 보존한다.
import pipeline as _pl

def fixture_block(i):
    return {
        "block_id": f"p1-b{i}", "page": 1, "content": "x",
        "low_confidence": False, "role": "ATTEMPT", "role_evidence": "",
    }

_tr = {
    "quality_flags": [],
    "items": [{"item_label": "1", "printed_blocks": [fixture_block(2)],
               "student_blocks": [fixture_block(3)]}],
    "excluded_items": [
        {"item_label": None, "reason": "CUT_OFF", "note": "맨 위 앞 페이지 조각", "pages": [1]},
        {"item_label": "6", "reason": "CUT_OFF", "note": "맨 아래 잘림", "pages": [1]},
    ],
}
_api = _pl.to_api_transcription(_tr, [], [
    {"item_label": "1", "decision": "AUTO", "final_answer": None,
     "answer_only_correction": False, "confirm_question": None},
])
check("12a. 이전 제외 문항을 01 계약에서 보존", _pl.from_api_transcription(_api)["excluded_items"] == _tr["excluded_items"])
try:
    wa.check_contract("transcription", _api)
    _ok = True
except Exception as _e:
    _ok = False
    print("   ", _e)
check("12b. 이전 제외 문항을 포함한 01 계약 검사 통과", _ok)

# 13. 표현상 생략은 등급 유지 (11/26, eval-v0.6 omission_kind · llm_to_api PRESENTATION_OMISSION)
sys.path.insert(0, str(HERE.parents[1] / "03_JSON_Schema"))
import llm_to_api as _L
_raw = json.loads((HERE.parents[1] / "03_JSON_Schema" / "examples" / "03_llm_eval_output.raw.example.json").read_text(encoding="utf-8"))
def _g(errs, fa="충족"):
    o = copy.deepcopy(_raw); o["errors"] = errs; o["answer_only"] = False; o["method_scope"] = "IN_CURRICULUM"
    for c in o["criteria"]:
        c["level"] = {"CONCEPT_UNDERSTANDING": "충족", "SOLUTION_PROCESS": "부분충족", "FINAL_ANSWER": fa}[c["criterion_id"]]
    return _L.compute(o)[2]
_E = lambda k, t="REASONING_ERROR": {"type": t, "omission_kind": k, "description": "d", "evidence_block_ids": ["p1-b2"]}
check("13a. 결론 문장·표준 계산 절차 생략만 → A", _g([_E("CONCLUSION_SENTENCE"), _E("ROUTINE_STEP"), _E("NOTATION_ONLY", "NOTATION")]) == "A")
check("13b. 판정 근거 생략이 섞이면 B", _g([_E("ROUTINE_STEP"), _E("JUDGMENT_BASIS")]) == "B")
check("13c. 최종 답이 틀리면 B 유지", _g([_E("CONCLUSION_SENTENCE")], fa="미충족") == "B")
check("13d. v0.5 출력(생략 종류 없음)은 예전과 같음", _g([{"type": "REASONING_ERROR", "description": "d", "evidence_block_ids": []}]) == "B")
_o = copy.deepcopy(_raw); _o["errors"] = [_E("ROUTINE_STEP")]
_c = _L.convert(_o, {}, {"_tid": str(uuid.uuid4()), "submissionId": str(uuid.uuid4()), "evaluationId": str(uuid.uuid4())})
check("13e. 02 errors에 omissionKind·advisory", _c["evaluation"]["errors"][0].get("advisory") is True
      and _c["evaluation"]["errors"][0]["omissionKind"] == "ROUTINE_STEP")

# 14. 학생이 확인한 불확실 줄은 확인된 것으로 (11/26 실사진 3장: 불확실 줄 오류를 첨삭이 진단 못 해 6/13 검토 대기)
_lb = lambda i, c, lc: {"block_id": f"p1-b{i}", "page": 1, "content": c, "low_confidence": lc, "role": "ATTEMPT", "role_evidence": ""}
_t14 = {"quality_flags": [], "items": [{"item_label": "1", "printed_blocks": [], "student_blocks": [
    _lb(1, "$x=2$", True), _lb(2, "[판독 불가]", True), _lb(3, "$y=3$", True)]}]}
_chk = [{"checkId": "c1", "blockId": "p1-b1", "page": 1, "bbox": None, "aiReading": "$x=2$", "lineIndex": None, "reason": "LOW_CONFIDENCE"},
        {"checkId": "c2", "blockId": "p1-b2", "page": 1, "bbox": None, "aiReading": "[판독 불가]", "lineIndex": 0, "reason": "LOW_CONFIDENCE"}]
_sel = [{"item_label": "1", "decision": "AUTO", "final_answer": None, "answer_only_correction": False, "confirm_question": None}]
_meta = {"submissionId": str(uuid.uuid4()), "transcriptionId": str(uuid.uuid4()), "pages": [{"page": 1, "fileId": str(uuid.uuid4()), "pageInFile": 1, "mimeType": "image/jpeg"}],
         "version": 1, "sourceKind": "OCR", "confirmed": False}
_a14 = wa.apply_confirmation(_pl.to_api_transcription(_t14, _chk, _sel, _meta))
_lc = [b["lowConfidence"] for b in _a14["items"][0]["studentBlocks"]]
check("14. 확인 화면에 띄운 줄은 확인됨 · 판독 불가 줄과 띄우지 않은 줄은 그대로 불확실", _lc == [False, True, True], _lc)

# 15. 확인 화면 불확실 줄 줄이기 (11/26 decisions check_low_confidence=answer_line, 1,000건 61.4% → 50.0%)
_t15 = {"quality_flags": [], "items": [{"item_label": "1", "printed_blocks": [], "student_blocks": [
    _lb(1, "$x=2$", True), _lb(2, "$y=$[판독 불가]", True), _lb(3, "$z=1$", False)]}]}
_c15 = [c["blockId"] for c in _pl.find_check_items(_t15)]
check("15. 판독 불가 줄과 마지막 답 줄만 확인 요청, 중간의 읽은 불확실 줄은 묻지 않음", _c15 == ["p1-b2"], _c15)
_t15b = {"quality_flags": [], "items": [{"item_label": "1", "printed_blocks": [], "student_blocks": [
    _lb(1, "$x=2$", True), _lb(2, "$y=3$", False), _lb(3, "$z=1$", True)]}]}
_c15b = [c["blockId"] for c in _pl.find_check_items(_t15b)]
check("15b. 마지막 답 줄이 불확실하면 확인 요청", _c15b == ["p1-b3"], _c15b)

# 16. 미적분 세션에 경우의 수 문항을 함께 제출하는 경우
counting_concept = "MATH-2022-CM1-COUNT-002"
mixed = copy.deepcopy(tr2)
mixed["items"].append({
    "itemLabel": "2",
    "printedBlocks": [{"blockId": "p1-b20", "page": 1, "content": "책 3권을 나란히 놓는 경우의 수를 구하시오."}],
    "studentBlocks": [{"blockId": "p1-b21", "page": 1, "content": "$3!=6$", "role": "ATTEMPT",
                       "lowConfidence": False, "edited": False}],
})
mixed["finalSelection"].append(dict(mixed["finalSelection"][0], itemIndex=1, itemLabel="2", finalAnswer="6"))
wa.check_contract("transcription", mixed)
off_topic = dict(unread, reject_code="OFF_TOPIC")
counting_result = dict(pl.mock_responder("evaluation"), main_concept_code=counting_concept,
                       errors=[], concepts=[], element_checks=[])


def grade_mixed(responses, only_items=None, unit_code="MATH-2022-CAL1-LIMIT"):
    responses = iter(responses)
    requests = []
    client = AIClient(key="test-only", mock=False)

    def respond(body):
        requests.append(body)
        return {"content": [{"type": "text", "text": json.dumps(next(responses))}],
                "usage": {"input_tokens": 5}, "stop_reason": "end_turn"}

    client._post = respond
    result = wa.run_evaluation(mixed, {0: "5", 1: "6"}, unit_code=unit_code, client=client, only_items=only_items)
    return result, requests


graded, sent = grade_mixed([pl.mock_responder("evaluation"), off_topic, counting_result])
rows = graded["results"]
check("16a. 다른 과목의 문항만 다시 평가해 두 문항 모두 완료",
      [(row["itemIndex"], row["status"]) for row in rows] == [(0, "COMPLETED"), (1, "COMPLETED")]
      and rows[1]["evaluation"]["evaluation"]["mainConceptId"] == counting_concept
      and graded["usage"]["input_tokens"] == 15 and len(sent) == 3)
check("16b. 재평가의 실제 문항·확인한 답 유지와 전체 수학 개념 목록",
      counting_concept not in sent[1]["system"][0]["text"]
      and counting_concept in sent[2]["system"][0]["text"]
      and all("책 3권" in call["messages"][0]["content"] and "정답(answer_key): 6" in call["messages"][0]["content"]
              for call in sent[1:]))
check("16c. 전체 로컬 검증과 별개인 구조화 출력 요청은 보내지 않음",
      all("output_config" not in call for call in sent))
regraded, sent = grade_mixed([dict(counting_result, main_concept_code=None), counting_result], [1])
check("16d. 주 개념을 찾지 못한 문항에 전체 목록을 한 번 사용",
      len(sent) == 2 and regraded["results"][0]["rawOutput"]["main_concept_code"] == counting_concept)
rejected, sent = grade_mixed([off_topic, off_topic], [1])
check("16e. 전체 수학 평가도 범위 밖이면 OFF_TOPIC을 유지",
      len(sent) == 2 and rejected["results"][0]["status"] == "REJECTED"
      and rejected["results"][0]["evaluation"]["error"]["errorCode"] == "OFF_TOPIC")
rejected, sent = grade_mixed([unread], [1])
check("16f. 판독 불가 문항은 범위를 넓혀 다시 물을 필요가 없음",
      len(sent) == 1 and rejected["results"][0]["evaluation"]["error"]["errorCode"] == "UNREADABLE")
regraded, sent = grade_mixed([{"gradable": True}, counting_result], [1], unit_code=None)
check("16g. 일반 JSON 형식 오류도 재시도하고 원래 스키마로 검증",
      len(sent) == 2 and "[형식 검사 실패]" in sent[1]["messages"][0]["content"]
      and regraded["results"][0]["status"] == "COMPLETED")

# 17. 다수결 채점·첨삭 (12/5): 3회 중 다수결에 가장 가까운 1회 결과를 그대로 고름
def _fake_runs(plan):
    """plan[k] = (등급, 오류 유형, 빨간 줄) 실행 k의 결과. run_evaluation / run_feedback 대역."""
    calls = {"ev": 0, "fb": 0}
    import threading
    lock = threading.Lock()

    def fake_ev(transcription, *a, **kw):
        with lock:
            k = calls["ev"]; calls["ev"] += 1
        grade, ety, red = plan[k]
        ev02 = {"status": "COMPLETED", "evaluationId": f"e{k}",
                "evaluation": {"grade": grade, "errors": [{"type": ety, "evidenceBlockIds": [red]}] if ety else []}}
        return {"results": [{"itemIndex": 0, "itemLabel": "1", "attemptNo": 1, "status": "COMPLETED",
                             "evaluation": ev02, "rawOutput": {"run": k}}], "usage": {"input_tokens": 10}, "seconds": 1.0}

    def fake_fb(transcription, results, *a, **kw):
        with lock:
            calls["fb"] += 1
        k = results[0]["rawOutput"]["run"]
        grade, ety, red = plan[k]
        fb = {"marks": [{"blockId": red, "kind": "ERROR"}] if ety else [],
              "diagnoses": [{"blockId": red, "errorType": ety}] if ety else [], "modelFeedback": {"quoteBlockId": red}}
        return {"results": [{"itemIndex": 0, "itemLabel": "1", "evaluationId": f"e{k}", "status": "COMPLETED",
                             "feedback": fb, "needsReview": False, "mode": "AI"}], "contractVersion": "FEEDBACK_20261101"}
    return fake_ev, fake_fb, calls


_orig = (wa.run_evaluation, wa.run_feedback)
try:
    wa.run_evaluation, wa.run_feedback, calls = _fake_runs(
        [("B", "CALCULATION_ERROR", "p1-b3"), ("A", None, None), ("B", "CALCULATION_ERROR", "p1-b3")])
    out = wa.run_evaluation_and_feedback({"submissionId": "s"}, votes=3, client=object())
    ev0 = out["evaluation"]["results"][0]["evaluation"]["evaluation"]
    fb0 = out["feedback"]["results"][0]["feedback"]
    check("17a. 3회 중 2회 나온 결과(B·계산 오류·p1-b3)를 고름",
          out["votes"] == 3 and ev0["grade"] == "B" and fb0["diagnoses"][0]["blockId"] == "p1-b3"
          and out["chosen"][0] in (0, 2) and calls == {"ev": 3, "fb": 3})
    check("17b. 고른 실행의 채점과 첨삭이 짝이 맞음 (같은 evaluationId)",
          out["evaluation"]["results"][0]["evaluation"]["evaluationId"] == out["feedback"]["results"][0]["evaluationId"])
    check("17c. 사용량은 3회 합계", out["evaluation"]["usage"]["input_tokens"] == 30)
    wa.run_evaluation, wa.run_feedback, calls = _fake_runs([("A", None, None)])
    one = wa.run_evaluation_and_feedback({"submissionId": "s"}, votes=1, client=object())
    check("17d. votes=1이면 기존처럼 한 번만", calls == {"ev": 1, "fb": 1} and one["votes"] == 1)
    import llm_to_api as _L2
    check("17e. 기본 설정 feedback_votes = 3", _L2.load_decisions().get("feedback_votes") == 3)

    class _Store:
        def __init__(self): self.saves = 0; self.st = {"n": 0}
        def get(self, _): return self.st
        def save(self, _): self.saves += 1
    shadow = wa._ShadowLearnerStore(_Store())
    s1 = shadow.get("u"); s1["n"] = 5; shadow.save(s1)
    check("17f. 다수결 실행 중 학생 모델은 복사본만 바뀌고 실제 저장은 없음",
          shadow.real.st["n"] == 0 and shadow.real.saves == 0)
finally:
    wa.run_evaluation, wa.run_feedback = _orig

print(f"\n결과: {len(PASS)}/{len(PASS) + len(FAIL)}")
sys.exit(1 if FAIL else 0)
