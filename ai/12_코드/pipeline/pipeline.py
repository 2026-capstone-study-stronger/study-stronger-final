"""AI 채점 흐름 한 번에 — 서버(FastAPI)가 불러 쓰는 함수 모음 (10/27 프로토타입)

피그마 10/25 검토안 화면 순서와 같다.

  ① 산출물 제출  ─▶ transcribe_stage(사진들)
                     품질 검사 → 여백 자르기 → AI 전사 → 수식 연결 검사 → 최종 풀이 판단
                     돌려줌: 전사(01 스키마 모양), checkItems(확인할 줄 ≤3), finalSelection(ASK면 질문)
  ② 읽은 내용 확인·수정 ─▶ apply_student_edits(전사, 학생이 고친 줄들)
  ③ 평가 결과·상세 피드백 ─▶ evaluate_stage(확인된 전사, 정답, 유형, 학생 확인 여부)
                     최종 풀이 표시 → AI 평가(문항별) → 서버 등급 계산(llm_to_api) → 02 스키마 결과
  (한 번에)        grade_submission(사진들) = ① + ③ (확인 단계 없이, 데모·시험용)

화면 ↔ 결과 필드
  (evaluations[i] = {itemLabel, result(02 스키마), rawOutput(모델 출력)} — 아래 evaluation은 result.evaluation)
  평가 결과    잘한 점 / 보완할 점 / 다음에 할 일 = evaluation.feedbackSummary.strength / improvement(없으면 카드 숨김) / nextAction
  상세 피드백  evaluation.errors[] (description, evidenceBlockIds → 블록의 page·bbox로 '위치') + feedbackDetail
  개념 노트    같은 feedbackSummary (improvement는 null일 수 있음)
  등급·EXP     evaluation.grade · normalizedScore — 화면 표시 여부는 팀 결정, EXP 계산은 서버(승준) 몫

AI 호출: ANTHROPIC_API_KEY (환경 변수). 키가 없으면 AI_MOCK=1 로 가짜 모드 (예시 응답).

명령줄 데모:
  python3 12_코드/pipeline/pipeline.py 사진.jpg [사진2.jpg] --answer 5 [--type CONCEPT_NOTE] [--mock] [--out 결과.json]
"""
from __future__ import annotations

import argparse
import copy
import os
import csv
import json
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODE = HERE.parent
ROOT = CODE.parent
for p in (HERE, CODE / "line_check", CODE / "final_select", ROOT / "03_JSON_Schema", CODE / "preprocess"):
    sys.path.insert(0, str(p))

from ai_client import AIClient, AIOutputInvalid, AICallFailed, make_validator  # noqa: E402
from llm_to_api import convert, load_decisions, load_names  # noqa: E402
import student_text as st  # noqa: E402

# 평가 프롬프트 버전: 기본 v0.5 (10/27 밤 100건×2회 비교에서 v0.4보다 나아 채택 — docs/18 §5). 이전판: AI_EVAL_PROMPT=0.4
EVAL_PROMPT_VERSION = os.environ.get("AI_EVAL_PROMPT", "0.6")   # 11/26 v0.6: 표현상 생략은 감점하지 않음
EVAL_PROMPT = ROOT / "02_프롬프트" / f"prompt_eval_v{EVAL_PROMPT_VERSION}.md"
EVAL_SCHEMA = ROOT / "03_JSON_Schema" / "03_llm_eval_output.schema.json"
CONCEPTS = ROOT / "04_개념사전" / "highschool_math_2022.csv"
ELEMENTS = ROOT / "04_개념사전" / "평가요소표_미적분1_v0.json"   # 미적분Ⅰ (실험·평가 스크립트가 이 파일을 직접 씀)
ELEMENT_FILES = "평가요소표_*_v0.json"   # 11/12 전 과목: 공통수학1·2, 대수, 미적분Ⅰ·Ⅱ, 확률과 통계, 기하
MOCK_DIR = HERE / "mock"
ALL_COURSES = "ALL"   # 단원 미지정: 특정 과정을 가정하지 않고 고등 수학 전체 개념 목록으로 평가 (10/27 팀 리뷰 반영)
NO_ELEMENTS = "(이 과정의 평가 요소표는 아직 없습니다. 루브릭 정의와 특별 규칙으로 판단하고, element_checks에는 문제를 풀 때 꼭 필요한 단계를 요소로 적으세요.)"
SCOPE_GUIDANCE = """
세션의 과목·단원은 참고 정보다. 한 제출에 여러 수학 과목의 문항이 섞일 수 있다.
인쇄된 문제나 학생 풀이에 수학 학습 내용이 있으면 실제 문항에 따라 판단한다.
OFF_TOPIC은 문제와 풀이 모두 수학 학습과 무관할 때만 쓴다.
문항에 맞는 주 개념이 제공된 목록에 없으면 main_concept_code는 null로 두고, 맞는 개념과 평가 요소만 기록한다.
전체 과목 목록이 주어지면 문항의 실제 과목에서 개념과 평가 요소를 고르고, 그 과목을 기준으로 풀이 방법의 범위를 판단한다.
""".strip()
MAX_CHECK_ITEMS = 3            # 피그마 「읽은 내용 확인」: 최대 3개


# ---------------------------------------------------------------------------
# 가짜 모드 응답
# ---------------------------------------------------------------------------
def mock_responder(kind):
    f = MOCK_DIR / ("transcription.json" if kind == "transcription" else "evaluation.json")
    return json.loads(f.read_text(encoding="utf-8"))


def make_client(mock=None, **kw):
    return AIClient(mock=mock, mock_responder=mock_responder, **kw)


# ---------------------------------------------------------------------------
# ① 전사 단계
# ---------------------------------------------------------------------------
def find_check_items(tr: dict) -> list[dict]:
    """「읽은 내용 확인」에 띄울 줄: 수식 연결 검사 의심 줄 먼저, 다음 전사 불확실 블록. 최대 3개."""
    import line_check as lc
    blocks = {b["block_id"]: b for it in tr["items"] for b in it["student_blocks"]}
    # 각 문항의 마지막 풀이 줄(그림·표시 설명 제외) = 최종 답이 있을 가능성이 큰 줄
    answer_lines = set()
    for it in tr["items"]:
        att = [b for b in it["student_blocks"] if not b["content"].lstrip().startswith("[")]
        if att:
            answer_lines.add(att[-1]["block_id"])
    out, seen = [], set()
    try:
        _, pairs = lc.check_transcription("submission", tr)
    except Exception:                      # antlr4 없음 등 → 검사 생략 (채점은 계속)
        pairs = []
    for r in pairs:
        if r.status != "FLAG":
            continue
        # 한 블록에 하나만: 앞 줄을 잘못 읽으면 뒤 줄도 연달아 어긋나므로 첫 의심 줄만 보여 준다
        if r.b_block in seen or r.b_block not in blocks:
            continue
        seen.add(r.b_block)
        b = blocks[r.b_block]
        lines = b["content"].split("\n")
        idx = r.b_line - 1
        out.append({"checkId": f"c{len(out) + 1}", "blockId": r.b_block, "page": b.get("page", 1), "bbox": b.get("bbox"),
                    "aiReading": lines[idx] if 0 <= idx < len(lines) else b["content"], "lineIndex": idx,
                    "reason": "CALC_MISMATCH", "_note": f"{r.a} → {r.b}: {r.note}"})
    for bid, b in blocks.items():
        # 그림 설명·표시([그림: …], [보기 ④에 체크])는 학생이 고칠 '읽은 내용'이 아니므로 띄우지 않는다 (10/27 실측)
        if b["content"].lstrip().startswith("["):
            continue
        if b.get("low_confidence") and not any(c["blockId"] == bid for c in out):
            # 11/26: 확인 부담 줄이기 (decisions check_low_confidence). 1,000건 실측 확인 요청 비율
            #   all 61.4% · answer_line 50.0% (판독 불가 줄 + 각 문항의 마지막 답 줄) · unreadable_only 43.0%
            mode = load_decisions().get("check_low_confidence", "all")
            if mode != "all" and "판독 불가" not in b["content"] and not (mode == "answer_line" and bid in answer_lines):
                continue
            lines = [l for l in b["content"].split("\n")]
            idx = next((i for i, l in enumerate(lines) if "판독 불가" in l), None)   # 읽지 못한 줄이 있으면 그 줄만
            out.append({"checkId": f"c{len(out) + 1}", "blockId": bid, "page": b.get("page", 1), "bbox": b.get("bbox"),
                        "aiReading": lines[idx] if idx is not None else b["content"], "lineIndex": idx, "reason": "LOW_CONFIDENCE"})
    return out[:MAX_CHECK_ITEMS]


def to_api_transcription(tr, checks, selections, meta=None) -> dict:
    """내부 전사(snake_case) → 01 스키마 API 응답(camelCase)."""
    meta = meta or {}
    # pages: 서버 submission_pages 그대로 받는 것이 원칙 (meta["pages"] = [{page, fileId, pageInFile, mimeType}])
    if meta.get("pages"):
        pages = [{k: pg[k] for k in ("page", "fileId", "pageInFile", "mimeType")} for pg in meta["pages"]]
    else:
        used = {b.get("page", 1) for it in tr["items"] for b in it["printed_blocks"] + it["student_blocks"]}
        n = max([tr.get("page_count", 1), *used])
        file_ids = meta.get("fileIds") or [str(uuid.uuid4()) for _ in range(n)]
        pages = [{"page": p, "fileId": file_ids[min(p - 1, len(file_ids) - 1)],
                  "pageInFile": p if len(file_ids) == 1 and n > 1 else 1, "mimeType": "image/jpeg"} for p in range(1, n + 1)]
    api = {
        "submissionId": meta.get("submissionId") or str(uuid.uuid4()),
        "transcriptionId": meta.get("transcriptionId") or str(uuid.uuid4()),
        "transcriptionStatus": "COMPLETED", "version": meta.get("version", 1), "sourceKind": meta.get("sourceKind", "OCR"),
        "qualityFlags": tr.get("quality_flags", []),
        "pages": pages,
        "items": [{"itemLabel": it.get("item_label"),
                   "printedBlocks": [{"blockId": b["block_id"], "page": b.get("page", 1), "content": b["content"]} for b in it["printed_blocks"]],
                   "studentBlocks": [{k: v for k, v in {
                       "blockId": b["block_id"], "page": b.get("page", 1), "content": b["content"],
                       "lowConfidence": bool(b.get("low_confidence")), "edited": bool(b.get("edited")),
                       "role": b.get("role"), "roleEvidence": b.get("role_evidence"), "bbox": b.get("bbox")}.items() if v is not None}
                       for b in it["student_blocks"]]} for it in tr["items"]],
        "lowConfidenceCount": sum(1 for it in tr["items"] for b in it["student_blocks"] if b.get("low_confidence")),
        "confirmed": bool(meta.get("confirmed", False)),
        "checkItems": [{k: v for k, v in c.items() if not k.startswith("_")} for c in checks],
        "excludedItems": [{"itemLabel": x.get("item_label"), "reason": x["reason"], "note": x.get("note", ""), "pages": x.get("pages", [1])}
                          for x in tr.get("excluded_items", [])],
        "finalSelection": [{"itemIndex": i, "itemLabel": s["item_label"], "decision": s["decision"], "finalAnswer": s["final_answer"],
                            "answerOnlyCorrection": s["answer_only_correction"], "confirmQuestion": s["confirm_question"]}
                           for i, s in enumerate(selections)],
        "error": None,
    }
    return api


def from_api_transcription(api: dict) -> dict:
    """01 스키마(서버에 저장된 전사) → 내부 전사(snake_case). 확인 대기 뒤 평가할 때 서버 DB 값에서 다시 만든다."""
    items = []
    for it in api["items"]:
        items.append({"item_label": it.get("itemLabel"),
                      "printed_blocks": [{"block_id": b["blockId"], "page": b["page"], "content": b["content"]} for b in it["printedBlocks"]],
                      "student_blocks": [{k: v for k, v in {
                          "block_id": b["blockId"], "page": b["page"], "content": b["content"],
                          "low_confidence": bool(b.get("lowConfidence")), "edited": bool(b.get("edited")),
                          "role": b.get("role", "ATTEMPT"), "role_evidence": b.get("roleEvidence", ""), "bbox": b.get("bbox")}.items()
                          if v is not None} for b in it["studentBlocks"]]})
    return {"quality_flags": list(api.get("qualityFlags", [])), "items": items, "page_count": len(api.get("pages", [])) or 1,
            "excluded_items": [{"item_label": x.get("itemLabel"), "reason": x["reason"], "note": x.get("note", ""), "pages": x.get("pages", [1])}
                               for x in api.get("excludedItems", [])]}


def needs_student_check(api: dict) -> bool:
    """결정 D3: 확인할 줄이 있거나 최종 답을 물어볼 문항이 있으면 학생 확인 화면을 띄운다."""
    return bool(api.get("checkItems")) or any(s.get("decision") == "ASK" for s in api.get("finalSelection", []))


def transcribe_stage(images, client=None, meta=None) -> dict:
    """images: 사진 경로/bytes 목록 (PDF는 preprocess.pdf_to_images로 먼저 바꿈). 최대 20장, 5장씩 나눠 전사."""
    import final_select as fs
    from transcribe import transcribe
    client = client or make_client()
    t0 = time.time()
    tr, preps, info = transcribe(images, client)
    checks = find_check_items(tr)
    selections = fs.select(tr)
    return {
        "mode": client.mode,
        "transcription": tr,                                       # 내부용 (평가 단계 입력, DB raw 저장)
        "transcriptionApi": to_api_transcription(tr, checks, selections, meta),   # 화면용 (01 스키마)
        "checkItems": checks,
        "finalSelection": selections,
        "retakeRecommended": any(p["retake_recommended"] for p in preps),
        "preprocess": preps,
        "usage": info.get("usage", {}), "seconds": round(time.time() - t0, 1),
    }


# ---------------------------------------------------------------------------
# ② 학생 확인·수정 반영
# ---------------------------------------------------------------------------
def apply_student_edits(tr: dict, edits: list[dict]) -> dict:
    """edits: [{"blockId": "p1-b4", "lineIndex": 0 또는 None(블록 전체), "content": "학생이 고친 내용"}]
    「고칠게요」로 고친 줄을 전사에 반영. 고친 블록은 edited=true, low_confidence=false."""
    out = copy.deepcopy(tr)
    blocks = {b["block_id"]: b for it in out["items"] for b in it["student_blocks"]}
    for e in edits or []:
        b = blocks.get(e["blockId"])
        if b is None:
            raise ValueError(f"없는 블록: {e['blockId']}")
        if e.get("lineIndex") is None:
            b["content"] = e["content"]
        else:
            lines = b["content"].split("\n")
            if not 0 <= e["lineIndex"] < len(lines):
                raise ValueError(f"줄 번호가 범위를 벗어남: {e}")
            lines[e["lineIndex"]] = e["content"]
            b["content"] = "\n".join(lines)
        b["edited"], b["low_confidence"] = True, False
    return out


# ---------------------------------------------------------------------------
# ③ 평가 단계
# ---------------------------------------------------------------------------
_FIXED: dict = {}


def course_of(unit_code: str | None) -> str:
    """세션 단원 코드(MATH-2022-CAL1 또는 MATH-2022-CAL1-DIFF) → 과정 코드(MATH-2022-CAL1). 결정 D9.
    None → ALL_COURSES (미적분Ⅰ로 가정하지 않음 — 공통수학 문제를 미적분 기준으로 채점하는 일을 막음)"""
    if not unit_code:
        return ALL_COURSES
    code = unit_code
    parts = code.split("-")
    if len(parts) < 3 or parts[0] != "MATH":
        raise ValueError(f"알 수 없는 단원 코드: {code}")
    return "-".join(parts[:3])


def unit_info(unit_code: str | None) -> dict:
    """과정 이름·대단원 이름 (개념사전 CSV: 과정, 대단원, 단원코드, 개념코드, 개념명)."""
    course = course_of(unit_code)
    if course == ALL_COURSES:
        rows = list(csv.DictReader(open(CONCEPTS, encoding="utf-8-sig")))
        name = "고등학교 수학(과정 미지정)"
        return {"course": course, "course_name": name, "unit_name": name, "rows": rows}
    rows = [r for r in csv.DictReader(open(CONCEPTS, encoding="utf-8-sig")) if r["단원코드"].startswith(course + "-")]
    if not rows:
        raise ValueError(f"개념사전에 없는 과정: {course}")
    course_name = rows[0]["과정"]
    sub = next((r["대단원"] for r in rows if unit_code and r["단원코드"] == unit_code), None)
    return {"course": course, "course_name": course_name, "unit_name": f"{course_name} · {sub}" if sub else course_name, "rows": rows}


def element_rows() -> list:
    """모든 과목의 평가 요소표 행을 개념사전 CSV 순서대로. 과정별로 거르면 그 과정 파일의 행 순서 그대로다."""
    order = {r["개념코드"]: i for i, r in enumerate(csv.DictReader(open(CONCEPTS, encoding="utf-8-sig")))}
    rows = []
    for f in sorted((ROOT / "04_개념사전").glob(ELEMENT_FILES)):
        rows += json.loads(f.read_text(encoding="utf-8"))["rows"]
    return sorted(rows, key=lambda r: order.get(r["concept_code"], len(order)))


def _fixed(unit_code: str | None = None):
    course = course_of(unit_code)
    if course not in _FIXED:
        info = unit_info(unit_code)
        text = EVAL_PROMPT.read_text(encoding="utf-8")
        sys_t = text.split("## [System]", 1)[1].split("## [User]", 1)[0].strip()
        concepts = "\n".join(f"{r['개념코드']} | {r['개념명']}" for r in info["rows"])
        el = [r for r in element_rows() if course == ALL_COURSES or r["concept_code"].startswith(course + "-")]
        elements = "\n".join(f"{r['concept_code']} | {r['concept_name']} | {' ｜ '.join(r['elements'])} | {r.get('allowed_omission', '—')} | "
                             f"{r.get('outside_method', '—')} | {r.get('common_error', '—')}" for r in el) or NO_ELEMENTS
        system = (sys_t.replace("{{concept_list}}", concepts).replace("{{evaluation_elements}}", elements)
                  .replace("{{course_name}}", info["course_name"]))
        # v0.4는 '미적분Ⅰ'이 본문에 적혀 있음 → 다른 과정이면 바꿔 준다
        if info["course_name"] != "미적분Ⅰ":
            system = system.replace("미적분Ⅰ", info["course_name"])
        left = re.findall(r"\{\{\w+\}\}", system)
        if left:
            raise ValueError(f"채우지 못한 자리표시자 {left}")
        _FIXED[course] = {
            "system": f"{system}\n\n{SCOPE_GUIDANCE}",
            "user": text.split("## [User]", 1)[1].strip(),
            "unit_name": info["unit_name"],
            "concept_codes": frozenset(r["개념코드"] for r in info["rows"]),
        }
    if "_common" not in _FIXED:
        _FIXED["_common"] = {"names": load_names(CONCEPTS), "validate": make_validator(EVAL_SCHEMA)}
    f = dict(_FIXED[course])
    if unit_code and unit_code != course:              # 대단원 이름은 user 쪽에만 들어가므로 단원마다 다시 계산
        f["unit_name"] = unit_info(unit_code)["unit_name"]
    return {**f, **_FIXED["_common"]}


def build_eval_user(item_tr, answer_key, sub_type, unit_code=None):
    f = _fixed(unit_code)
    u = (f["user"].replace("{{type}}", sub_type).replace("{{unit_name}}", f["unit_name"])
         .replace("{{answer_key}}", answer_key or "없음")
         .replace("{{transcription_json}}", json.dumps(item_tr, ensure_ascii=False, indent=1)))
    left = re.findall(r"\{\{\w+\}\}", u)
    if left:
        raise ValueError(f"채우지 못한 자리표시자 {left}")
    return u


def failure_result(meta: dict, status: str, code: str, message: str, item_label=None) -> dict:
    """02 스키마 실패 결과. status: REJECTED(채점 불가 — 다시 제출) / FAILED(일시 오류 — 다시 시도).
    code는 02 스키마 error.errorCode 목록 안에서 (서버 W4와 같은 목록)."""
    return {"submissionId": meta.get("submissionId") or str(uuid.uuid4()), "evaluationId": meta.get("evaluationId") or str(uuid.uuid4()),
            "status": status, "completedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "error": {"errorCode": code, "message": message[:300]}, "evaluation": None}


def evaluate_stage(tr: dict, answer_key=None, sub_type="PROBLEM_SOLVING", student_confirmed=False,
                   final_answers=None, client=None, meta=None, unit_code=None, only_items=None) -> dict:
    """확인된 전사 → 문항별 평가 결과(02 스키마).
    student_confirmed: 최종 풀이 질문(ASK)에 학생이 답했으면 True → '확인 필요' 사유를 붙이지 않음
    문항은 itemIndex(전사 items 안 순서, 0부터 = 서버 transcription_blocks.item_index)로 구분한다. itemLabel은 표시용(없거나 겹칠 수 있음).
    final_answers: {itemIndex(int) 또는 itemLabel(str): 학생이 확인한 최종 답} (선택)
    answer_key: 문자열(모든 문항 같음) 또는 {itemLabel(str) 또는 itemIndex(int): 정답}
    unit_code: 세션 단원 코드 (MATH-2022-CAL1 또는 MATH-2022-CAL1-DIFF). 없으면 고등 수학 전체 + appliedRules UNIT_NOT_SPECIFIED
    meta: submissionId, transcriptionId, transcriptionVersion, evaluationIds({itemIndex: uuid}, 선택)"""
    import final_select as fs
    client = client or make_client()
    d = load_decisions()
    meta = meta or {}
    sels = fs.select(tr)
    ev_in = fs.to_eval_input(tr, sels)
    results, usage, t0 = [], {}, time.time()
    scopes = (unit_code, None) if unit_code else (None,)
    def pick(mapping, idx, label):
        if not isinstance(mapping, dict):
            return mapping
        if idx in mapping:
            return mapping[idx]
        return mapping.get(label) if label is not None else None

    for idx, (it, sel) in enumerate(zip(ev_in["items"], sels)):
        if only_items is not None and idx not in only_items:    # 실패한 문항만 다시 평가할 때
            continue
        label = it.get("item_label")
        fa = pick(final_answers or {}, idx, label)
        if fa is not None:
            it["final_answer"] = fa
        needs_confirm = sel["decision"] == "ASK" and not student_confirmed
        it["needs_confirm"] = needs_confirm
        key = pick(answer_key, idx, label)
        item_tr = {"quality_flags": ev_in.get("quality_flags", []), "items": [it]}
        eid = (meta.get("evaluationIds") or {}).get(idx) or str(uuid.uuid4())
        fmeta = {"submissionId": meta.get("submissionId"), "evaluationId": eid}
        try:
            for scope in scopes:
                f = _fixed(scope)
                # Claude rejects the compiled grading grammar. Use the already
                # supported JSON path with the full local validator and retry.
                o, info = client.ask_json("evaluation", f["system"], build_eval_user(item_tr, key, sub_type, scope),
                                          f["validate"], max_tokens=8000)
                for k, v in info.get("usage", {}).items():
                    usage[k] = usage.get(k, 0) + v
                if scope is None:
                    break
                # The selected course provides a smaller rubric, but does not
                # determine which math problems can be graded.
                needs_full_catalog = (o.get("main_concept_code") not in f["concept_codes"] if o["gradable"]
                                      else o.get("reject_code") == "OFF_TOPIC")
                if not needs_full_catalog:
                    break
        except AIOutputInvalid as ex:
            for k, v in ex.usage.items():
                usage[k] = usage.get(k, 0) + v
            results.append({"itemIndex": idx, "itemLabel": label, "result": failure_result(fmeta, "FAILED", "LLM_OUTPUT_INVALID", str(ex)),
                            "rawOutput": None, "debugTries": ex.tries})        # 실패한 응답 원문(앞 2000자) — 원인 확인용
            continue
        except AICallFailed as ex:                 # API 오류·시간 초과·한도 → 다시 시도할 수 있는 실패
            results.append({"itemIndex": idx, "itemLabel": label, "result": failure_result(fmeta, "FAILED", "PROVIDER_ERROR", str(ex)),
                            "rawOutput": None})
            continue
        m = {"submissionId": meta.get("submissionId") or str(uuid.uuid4()), "evaluationId": eid,
             "completedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "_tid": meta.get("transcriptionId") or str(uuid.uuid4()), "_model": client.model,
             "_tver": meta.get("transcriptionVersion", 1), "_item": label, "_idx": idx, "_evaluator": f"eval-v{EVAL_PROMPT_VERSION}"}
        # 결정 D4 (10/28 재결정): 정답이 입력되지 않은 문항은 모델이 직접 푼 답으로 최종 답을 판정하고,
        # 오답이면 정답이 있을 때와 같이 A→B 상한(FINAL_ANSWER_CAP)을 적용한다. 대신 확인 필요(NEEDS_REVIEW)로 표시하고,
        # 최종 답 블록이 판독 불확실이면 상한을 보류한다 (llm_to_api.compute). appliedRules에는 NO_ANSWER_KEY
        api = convert(o, f["names"], m, d if key else {**d, "answer_source": "AI_SOLVED"}, needs_confirm)
        if not key and api.get("evaluation"):
            api["evaluation"]["appliedRules"].append("NO_ANSWER_KEY")
        if not unit_code and api.get("evaluation"):       # 과정을 모른 채 평가함 → 앱·통계에서 구분할 수 있게
            api["evaluation"]["appliedRules"].append("UNIT_NOT_SPECIFIED")
        if api.get("evaluation"):                         # 학생용 문장 정리: 틀린 답일 때 정답 가림·블록 번호→'n번째 줄'·내부 용어 (11/13)
            ev = api["evaluation"]
            fa = next((c for c in ev.get("criteria", []) if c.get("criterionId") == "FINAL_ANSWER"), None)
            wrong = bool(fa and fa.get("level") != "충족")
            solved = (o.get("solved_steps") or {}).get("answer") if not key else (key if isinstance(key, str) else None)
            name = st.block_namer([b["block_id"] for b in it.get("student_blocks", [])],
                                  [b["block_id"] for b in it.get("printed_blocks", [])])
            st.clean_evaluation(ev, solved, wrong, name)
        # result = 02 스키마 그대로 (화면용) · rawOutput = 모델 출력 (DB raw_output 저장용, 화면에는 안 씀)
        results.append({"itemIndex": idx, "itemLabel": label, "result": api, "rawOutput": o})
    return {"mode": client.mode, "evaluations": results, "usage": usage, "seconds": round(time.time() - t0, 1)}


def grade_submission(images, answer_key=None, sub_type="PROBLEM_SOLVING", client=None, meta=None, unit_code=None) -> dict:
    """사진 → 전사 → (확인 없이) 평가. 데모·시험용."""
    client = client or make_client()
    st1 = transcribe_stage(images, client, meta)
    st2 = evaluate_stage(st1["transcription"], answer_key, sub_type, False, None, client,
                         {"submissionId": st1["transcriptionApi"]["submissionId"],
                          "transcriptionId": st1["transcriptionApi"]["transcriptionId"]}, unit_code)
    return {**st1, **{"evaluations": st2["evaluations"]},
            "usage": {"transcription": st1["usage"], "evaluation": st2["usage"]},
            "seconds": {"transcription": st1["seconds"], "evaluation": st2["seconds"]}}


# ---------------------------------------------------------------------------
# 명령줄 데모
# ---------------------------------------------------------------------------
def print_summary(r):
    print(f"\n=== 모드: {r['mode']} ===")
    print("품질:", r["transcription"]["quality_flags"] or "문제 없음", "· 다시 찍기 권장" if r["retakeRecommended"] else "")
    print("\n[읽은 내용]")
    for it in r["transcription"]["items"]:
        for b in it["printed_blocks"]:
            print(f"  (문제) {b['content'][:80]}")
        for b in it["student_blocks"]:
            tag = f" [{b.get('role')}]" if b.get("role") and b.get("role") != "ATTEMPT" else ""
            print(f"  {b['block_id']}{tag}: {b['content'].replace(chr(10), ' / ')[:100]}")
    print("\n[읽은 내용 확인] " + (f"{len(r['checkItems'])}곳" if r["checkItems"] else "없음"))
    for c in r["checkItems"]:
        print(f"  {c['blockId']} {c['reason']}: {c['aiReading']}  ({c.get('_note', '')})")
    for s in r["finalSelection"]:
        if s["decision"] == "ASK":
            print(f"  학생에게 질문: {s['confirm_question']}")
    for e in r["evaluations"]:
        ev = e["result"].get("evaluation")
        print(f"\n[평가 결과] 문항 {e.get('itemLabel')}")
        if not ev:
            print("  실패:", e["result"].get("error"))
            continue
        print(f"  등급 {ev['grade']} (합계 {ev['score']}/4, EXP용 {ev['normalizedScore']}) {ev['resultStatus']} {ev['appliedRules']}")
        if ev.get("reviewReasons"):
            print(f"  확인 필요 사유: {ev['reviewReasons']}")
        if ev.get("methodScope") and ev["methodScope"] != "IN_CURRICULUM":
            print(f"  방법 범위: {ev['methodScope']}")
        for c in ev["criteria"]:
            print(f"   - {c['label']}: {c['level']}")
        fsum = ev["feedbackSummary"]
        print(f"  잘한 점: {fsum['strength']}")
        if fsum.get("improvement"):
            print(f"  보완할 점: {fsum['improvement']}")
        print(f"  다음에 할 일: {fsum['nextAction']}")
        for er in ev["errors"]:
            print(f"   · 오류 {er['type']}: {er['description']} {er['evidenceBlockIds']}")
    print(f"\n시간(초): {r['seconds']}  토큰: {r['usage']}")


def main():
    ap = argparse.ArgumentParser(description="AI 채점 흐름 데모 (사진 → 전사 → 평가)")
    ap.add_argument("images", nargs="*")
    ap.add_argument("--answer", default=None, help="정답 (없으면 모델이 직접 풂)")
    ap.add_argument("--type", default="PROBLEM_SOLVING", choices=["PROBLEM_SOLVING", "CONCEPT_NOTE"])
    ap.add_argument("--unit", default=None, help="단원 코드 (예: MATH-2022-CAL1-DIFF). 없으면 미적분Ⅰ")
    ap.add_argument("--pdf", default=None, help="PDF 파일 (쪽마다 이미지로 바꿔 전사)")
    ap.add_argument("--mock", action="store_true", help="가짜 모드 (키 없이)")
    ap.add_argument("--out", default=None, help="결과 JSON 저장 위치")
    a = ap.parse_args()
    try:
        client = make_client(mock=True if a.mock else None)
        images = list(a.images)
        if a.pdf:
            import preprocess as pp
            images += pp.pdf_to_images(Path(a.pdf))
        r = grade_submission(images, a.answer, a.type, client, unit_code=a.unit)
    except (AICallFailed, AIOutputInvalid, ValueError) as ex:
        sys.exit(f"[오류] {ex}")
    print_summary(r)
    if a.out:
        Path(a.out).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"결과 저장: {a.out}")


if __name__ == "__main__":
    main()
