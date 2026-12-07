"""분류 함수 시험 (키 없이): python test_classify.py
자동연결 시스템 없이 model_request 모양의 가짜 요청으로 검사 규칙을 확인한다."""
import copy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "pipeline"))
from ai_client import AIClient  # noqa: E402

from predictor import ClassifyDeclined, make_predictor  # noqa: E402

SHA = "a" * 64
IMG = [{"file": "images/K-17_p.png", "sha256": SHA, "mimeType": "image/png", "bytes": b"\x89PNG"}]
REQ = {"datasetVersion": "2022.2026-10-31.v2", "policyVersion": "question-concept-mapping-1.0",
       "question": {"sourceKey": "K-17", "unitCode": "MATH-2022-CAL1-INT", "assets": [{"role": "PROMPT", "file": IMG[0]["file"], "sha256": SHA}]},
       "textEvidenceSources": {"sourceIntent": "부정적분을 이용하여 함수를 구할 수 있는가", "prompt": "원본 이미지 참조"},
       "allowedConceptCodes": ["MATH-2022-CAL1-INT-001", "MATH-2022-CAL1-INT-002"],
       "candidateReferences": [{"code": "MATH-2022-CAL1-INT-001", "name": "다항함수의 부정적분", "references": []}],
       "unitCandidates": [{"unitCode": "MATH-2022-CAL1-INT", "name": "적분"}]}
passed = failed = 0


def ok(c, name):
    global passed, failed
    passed += bool(c); failed += not c
    print(("  ✓ " if c else "  ✗ ") + name)


def run(out, stage="CONCEPT", req=REQ):
    log = []
    p = make_predictor(client=AIClient(mock=True, mock_responder=lambda n: copy.deepcopy(out)), log=log)
    return p(stage, copy.deepcopy(req), IMG), log


img_ev = {"assetFile": IMG[0]["file"], "description": "f'(x)=6x^2+5, f(0)=3에서 f(1)"}
r, _ = run({"concepts": [{"conceptCode": "MATH-2022-CAL1-INT-001", "role": "PRIMARY", "rankingScore": 0.9, "evidence": img_ev}], "insufficient": False})
ok(r["concepts"][0]["evidence"]["assetSha256"] == SHA and r["policyVersion"] == REQ["policyVersion"], "이미지 근거에 sha256·버전을 코드가 채움")

r, log = run({"concepts": [{"conceptCode": "MATH-2022-CAL1-INT-009", "role": "PRIMARY", "rankingScore": 0.9, "evidence": img_ev},
                           {"conceptCode": "MATH-2022-CAL1-INT-001", "role": "SUPPORTING", "rankingScore": 0.5, "evidence": img_ev}], "insufficient": False})
ok([c["conceptCode"] for c in r["concepts"]] == ["MATH-2022-CAL1-INT-001"] and r["concepts"][0]["role"] == "PRIMARY"
   and log[0]["dropped"][0]["reason"] == "허용 목록 밖", "허용 목록 밖 코드는 버리고, 남은 첫 후보를 주개념으로")

r, log = run({"concepts": [{"conceptCode": "MATH-2022-CAL1-INT-001", "role": "PRIMARY", "rankingScore": 0.9,
                            "evidence": {"field": "sourceIntent", "quote": "정적분을 계산"}},
                           {"conceptCode": "MATH-2022-CAL1-INT-002", "role": "SUPPORTING", "rankingScore": 0.4,
                            "evidence": {"field": "sourceIntent", "quote": "부정적분을 이용하여"}}], "insufficient": False})
ok([c["conceptCode"] for c in r["concepts"]] == ["MATH-2022-CAL1-INT-002"], "원문에 없는 인용은 버림, 글자 그대로 인용만 통과")

try:
    run({"concepts": [{"conceptCode": "MATH-2022-CAL1-INT-001", "role": "PRIMARY", "rankingScore": 0.9,
                       "evidence": {"field": "prompt", "quote": "원본 이미지 참조"}}], "insufficient": False})
    ok(False, "전사 대기 안내문 인용 거부")
except ClassifyDeclined:
    ok(True, "전사 대기 안내문('원본 이미지 참조')은 근거로 인정 안 함")

try:
    run({"concepts": [{"conceptCode": "MATH-2022-CAL1-INT-001", "role": "PRIMARY", "rankingScore": 0.9,
                       "evidence": {"assetFile": "images/OTHER_p.png", "description": "x"}}], "insufficient": False})
    ok(False, "받지 않은 이미지 거부")
except ClassifyDeclined:
    ok(True, "받지 않은 이미지를 근거로 대면 거부")

try:
    run({"concepts": [], "insufficient": True})
    ok(False, "자료 부족")
except ClassifyDeclined:
    ok(True, "AI가 자료 부족이라고 하면 작업을 바꾸지 않음")

r, _ = run({"unitCode": "MATH-2022-CAL1-INT", "evidence": img_ev, "insufficient": False}, stage="UNIT")
ok(r == {"unitCode": "MATH-2022-CAL1-INT", "evidence": {"assetFile": IMG[0]["file"], "assetSha256": SHA, "description": img_ev["description"]}},
   "UNIT 단계: 목록 안 단원 + 근거")
try:
    run({"unitCode": "MATH-2022-GEO-VEC", "evidence": img_ev, "insufficient": False}, stage="UNIT")
    ok(False, "목록 밖 단원")
except ClassifyDeclined:
    ok(True, "UNIT 단계: 목록 밖 단원 거부")

print(f"\n{passed}개 통과, {failed}개 실패")
sys.exit(1 if failed else 0)
