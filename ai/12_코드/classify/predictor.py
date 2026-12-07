"""승준 문항–개념 자동연결 시스템의 AI 분류 함수 (classify-v0.1).

계약 (curriculum_question_system 설명서 4쪽):
    predictor(stage, request, images) -> dict
      stage   "UNIT" | "CONCEPT"
      request mapper.model_request(job_id)  (+ UNIT이면 unitCandidates)
      images  [{"file","sha256","mimeType","bytes"}]  (worker_adapter.load_images)

하는 일: 이미지와 텍스트 근거를 AI에 보내 허용 목록 안에서 단원·개념을 고르게 하고, 돌려받은 답을
코드가 다시 검사한다. AI는 이미지 해시를 쓰지 않는다(파일 이름만 → 코드가 sha256을 채움).
허용 목록 밖 코드, 받은 적 없는 이미지, 원문에 없는 인용은 버린다. 남는 후보가 없거나 AI가
'자료 부족'이라고 하면 ClassifyDeclined를 올려 작업을 그대로 둔다(사람 검수 대기 유지).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pipeline"))
from ai_client import AIClient, image_block  # noqa: E402

PROMPT = HERE.parents[1] / "02_프롬프트" / "prompt_classify_v0.1.md"
VERSION = "classify-v0.1"
MAX_CONCEPTS = 4
PLACEHOLDER = ("원본 이미지 참조", "전사는 대기", "전사 대기", "이미지에 보관")

_EVIDENCE = {"type": "object", "additionalProperties": False,
             "properties": {"field": {"type": "string"}, "quote": {"type": "string"},
                            "assetFile": {"type": "string"}, "description": {"type": "string"}}}
UNIT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["unitCode", "evidence", "insufficient"],
               "properties": {"unitCode": {"type": "string"}, "evidence": _EVIDENCE, "insufficient": {"type": "boolean"}}}
CONCEPT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["concepts", "insufficient"],
                  "properties": {"insufficient": {"type": "boolean"},
                                 "concepts": {"type": "array", "items": {
                                     "type": "object", "additionalProperties": False,
                                     "required": ["conceptCode", "role", "rankingScore", "evidence"],
                                     "properties": {"conceptCode": {"type": "string"},
                                                    "role": {"enum": ["PRIMARY", "SUPPORTING"]},
                                                    "rankingScore": {"type": "number"}, "evidence": _EVIDENCE}}}}}


class ClassifyDeclined(Exception):
    """AI가 자료 부족이라고 했거나, 검사 뒤 남은 후보가 없음 → 작업을 바꾸지 않는다."""


def _system():
    t = PROMPT.read_text(encoding="utf-8")
    return t.split("## [System]", 1)[1].strip()


def _validate(schema):
    import jsonschema
    v = jsonschema.Draft202012Validator(schema)
    return lambda o: [e.message for e in v.iter_errors(o)]


def _texts(request):
    return {k: v for k, v in (request.get("textEvidenceSources") or {}).items()
            if isinstance(v, str) and v.strip() and not any(p in v for p in PLACEHOLDER)}


def build_content(stage, request, images):
    q = request.get("question", {})
    meta = {k: q.get(k) for k in ("sourceKey", "version", "unitCode", "format", "conceptCodes")}
    meta["sourceMetadata"] = q.get("sourceMetadata")
    lines = [f"[단계] {stage}", "[문항]", json.dumps(meta, ensure_ascii=False),
             "[텍스트 근거 (인용은 이 값에서만)]", json.dumps(_texts(request), ensure_ascii=False) or "{}",
             "[받은 이미지]", json.dumps([im["file"] for im in images], ensure_ascii=False)]
    if stage == "UNIT":
        lines += ["[unitCandidates]", "\n".join(f"{u['unitCode']} | {u['name']}" for u in request.get("unitCandidates", []))]
    else:
        lines.append("[allowedConceptCodes]")
        for c in request.get("candidateReferences", []):
            refs = "; ".join(f"{r.get('standard_code', '')} {r.get('core_explanation', '')[:90]}" for r in c.get("references", [])[:2])
            lines.append(f"{c['code']} | {c.get('name', '')} | {refs}")
        listed = {c["code"] for c in request.get("candidateReferences", [])}
        for code in request.get("allowedConceptCodes", []):
            if code not in listed:
                lines.append(code)
    blocks = [image_block(im["bytes"], im.get("mimeType", "image/png")) for im in images]
    return blocks + [{"type": "text", "text": "\n".join(lines)}]


def _fix_evidence(ev, request, images):
    """AI 근거 → 시스템 형식. 맞지 않으면 None."""
    ev = ev or {}
    by_file = {im["file"]: im["sha256"] for im in images}
    if ev.get("assetFile"):
        sha = by_file.get(ev["assetFile"])
        desc = (ev.get("description") or "").strip()
        return {"assetFile": ev["assetFile"], "assetSha256": sha, "description": desc} if sha and desc else None
    if ev.get("field"):
        src = _texts(request).get(ev["field"], "")
        quote = (ev.get("quote") or "").strip()
        return {"field": ev["field"], "quote": quote} if quote and quote in src else None
    return None


def mock_output(stage, request, images):
    """키 없이 연결 시험용. 첫 허용 코드를 첫 이미지(또는 첫 텍스트) 근거로 고른다."""
    ev = ({"assetFile": images[0]["file"], "description": "시험용 가짜 근거"} if images else
          (lambda t: {"field": next(iter(t)), "quote": next(iter(t.values()))[:20]} if t else {})(_texts(request)))
    if stage == "UNIT":
        unit = request["question"].get("unitCode") or request["unitCandidates"][0]["unitCode"]
        return {"unitCode": unit, "evidence": ev, "insufficient": not ev}
    codes = request.get("allowedConceptCodes", [])[:1]
    return {"concepts": [{"conceptCode": c, "role": "PRIMARY", "rankingScore": 0.5, "evidence": ev} for c in codes],
            "insufficient": not codes or not ev}


def make_predictor(client=None, log=None):
    """run_model_job(mapper, job_id, make_predictor(), asset_root)에 넘길 함수를 만든다.
    log: 리스트를 주면 단계별 AI 원본 출력·버린 항목을 쌓는다 (오분류 점검용)."""
    state = {}

    def predictor(stage, request, images):
        cl = client or AIClient(mock_responder=lambda name: mock_output(stage, request, images))
        schema = UNIT_SCHEMA if stage == "UNIT" else CONCEPT_SCHEMA
        out, info = cl.ask_json(f"classify_{stage.lower()}", _system(), build_content(stage, request, images),
                                _validate(schema), max_tokens=1500, schema=schema)
        dropped = []
        if out.get("insufficient"):
            if log is not None:
                log.append({"stage": stage, "raw": out, "dropped": [], "declined": True})
            raise ClassifyDeclined("AI가 자료 부족으로 판단")
        if stage == "UNIT":
            units = {u["unitCode"] for u in request.get("unitCandidates", [])}
            ev = _fix_evidence(out.get("evidence"), request, images)
            if out.get("unitCode") not in units or ev is None:
                raise ClassifyDeclined(f"단원 답 거부: {out.get('unitCode')} / 근거 {'있음' if ev else '없음'}")
            result = {"unitCode": out["unitCode"], "evidence": ev}
        else:
            allowed, seen, items = set(request.get("allowedConceptCodes", [])), set(), []
            for c in out.get("concepts", []):
                code, ev = c.get("conceptCode"), _fix_evidence(c.get("evidence"), request, images)
                why = ("허용 목록 밖" if code not in allowed else "중복" if code in seen else "근거 불일치" if ev is None else None)
                if why:
                    dropped.append({"conceptCode": code, "reason": why})
                    continue
                seen.add(code)
                items.append({"conceptCode": code, "role": c.get("role", "SUPPORTING"),
                              "rankingScore": min(1.0, max(0.0, float(c.get("rankingScore", 0)))), "evidence": ev})
            if items and not any(i["role"] == "PRIMARY" for i in items):
                items[0]["role"] = "PRIMARY"
            items = items[:MAX_CONCEPTS]
            if not items:
                raise ClassifyDeclined(f"남은 후보 없음 (버림 {dropped})")
            result = {"datasetVersion": request["datasetVersion"], "policyVersion": request["policyVersion"], "concepts": items}
        if log is not None:
            log.append({"stage": stage, "raw": out, "dropped": dropped, "mode": info.get("mode"), "result": result})
        state["last"] = result
        return result

    predictor.version = VERSION
    return predictor
