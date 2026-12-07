"""서버 워커가 import 해서 부르는 AI 채점 어댑터 (11/5 서버·앱 연동용)

연동 문서: study-stronger-integration README (§1 목표 구조, §4 A1·A2·A5)

서버 워커 흐름 (승준 님 S6)과 이 파일의 함수
  ① 작업(processing_jobs) 가져오기
  ② 제출 파일 바이트 읽기 ─────────────▶ load_pages(files)            PDF는 쪽마다 JPEG, 사진은 그대로 + pages 목록
  ③ 전사 ─────────────────────────────▶ run_transcription(...)        01 payload (version 1, OCR) 또는 02 실패 payload
  ④ save_transcription(01)
  ⑤ needsStudentCheck면 stage=WAITING_CONFIRM 으로 멈춤
     학생 확인(POST …/transcription/confirm) ─▶ apply_confirmation(...)  01 payload (version+1, USER_EDIT, confirmed)
     save_transcription(새 버전) → 작업 재개
  ⑥ 평가 ─────────────────────────────▶ run_evaluation(...)           문항별 [02 payload + 03 raw_output]
  ⑦ 문항마다 save_evaluation(02, raw_output=03)  ← 실패 문항은 save_evaluation_failure(02)
  ⑥+⑦ 다수결 (12/5) ──────────────────▶ run_evaluation_and_feedback(...)  같은 문항 N회(기본 3) 채점·첨삭 → 다수결에 가장 가까운 1회
     반환값의 evaluation["results"]·feedback["results"]를 위와 똑같이 저장. 설정 feedback_votes=1이면 기존과 같음

원칙
  - ID는 서버가 준다(submissionId, transcriptionId, fileId). 어댑터는 서버 ID를 그대로 쓴다.
  - 결과는 모두 계약 스키마(03_JSON_Schema, $id …ai_20261027)를 통과한다. check_contract()로 서버와 같은 규칙을 미리 검사한다.
  - DB에는 손대지 않는다. 키 없이 시험: AI_MOCK=1
  - 키: 기본은 환경 변수 ANTHROPIC_API_KEY. 서버 .env가 워커 프로세스 환경에 자동으로 들어간다고 가정하지 말 것 →
    워커가 설정에서 읽은 값을 직접 넘긴다: client = make_client(key=settings.anthropic_api_key)  후 run_*(…, client=client)
"""
from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path

import pipeline as pl
from ai_client import AICallFailed, AIOutputInvalid

CONTRACT_VERSION = "AI_20261027"          # DB evaluation_results.contract_version (009 마이그레이션)
SCHEMA_DIR = pl.ROOT / "03_JSON_Schema"
SCHEMAS = {"transcription": "01_transcription.schema.json", "evaluation": "02_evaluation_result.schema.json",
           "llm": "03_llm_eval_output.schema.json"}
IMAGE_TYPES = {"image/jpeg", "image/png"}
_NS = uuid.UUID("6f1c3a52-1d0b-4c55-9d3e-0a7b2f9c1e11")   # 평가 ID를 작업·문항에서 정해진 값으로 만들 때 (같은 시도 = 같은 ID)


def make_client(key: str | None = None, **kw):
    """워커용 AI 클라이언트. key를 직접 받는다 (없으면 환경 변수). 키를 로그·DB·응답에 남기지 않는다."""
    return pl.make_client(key=key, **kw) if key else pl.make_client(**kw)


class ContractViolation(ValueError):
    """어댑터가 만든 결과가 계약을 어김 — 코드 버그. 서버에 저장하지 말고 작업을 FAILED로."""


# ---------------------------------------------------------------------------
# 계약 검사 (서버 prototype_contracts.validate 와 같은 규칙 + 스키마)
# ---------------------------------------------------------------------------
_VALIDATORS: dict = {}


def check_contract(kind: str, payload: dict) -> None:
    if kind not in _VALIDATORS:                  # 서버와 같이 형식(uuid·date-time)까지 검사
        from jsonschema import Draft202012Validator, FormatChecker
        schema = json.loads((SCHEMA_DIR / SCHEMAS[kind]).read_text(encoding="utf-8"))
        _VALIDATORS[kind] = Draft202012Validator(schema, format_checker=FormatChecker())
    errs = sorted(_VALIDATORS[kind].iter_errors(payload), key=lambda e: str(list(e.path)))
    if errs:
        raise ContractViolation(f"{kind}: {'.'.join(map(str, errs[0].path)) or '$'} {errs[0].message[:150]}")
    if kind == "transcription":
        pages = payload["pages"]
        nums = [p["page"] for p in pages]
        if nums != list(range(1, len(pages) + 1)):
            raise ContractViolation("pages must be consecutive from 1")
        if len({(p["fileId"], p["pageInFile"]) for p in pages}) != len(pages):
            raise ContractViolation("duplicate source page")
        ids, low = [], 0
        for it in payload["items"]:
            for group in ("printedBlocks", "studentBlocks"):
                for b in it[group]:
                    ids.append(b["blockId"])
                    if b["page"] not in nums or int(b["blockId"].split("-")[0][1:]) != b["page"]:
                        raise ContractViolation(f"block/page mismatch: {b['blockId']}")
                    low += int(b.get("lowConfidence", False))
        if len(ids) != len(set(ids)):
            raise ContractViolation("duplicate blockId")
        if payload.get("lowConfidenceCount", low) != low:
            raise ContractViolation("lowConfidenceCount mismatch")
    if kind == "evaluation":
        ev = payload.get("evaluation")
        if payload["status"] == "COMPLETED" and (not ev or "completedAt" not in payload):
            raise ContractViolation("completed result requires evaluation and time")
        if payload["status"] in ("REJECTED", "FAILED") and (ev is not None or not payload.get("error")):
            raise ContractViolation("failure requires error and null evaluation")
        if ev:
            ids = [c["criterionId"] for c in ev["criteria"]]
            if len(ids) != len(set(ids)):
                raise ContractViolation("duplicate criterionId")
            if len({c["conceptId"] for c in ev["weakConcepts"]}) != len(ev["weakConcepts"]):
                raise ContractViolation("duplicate weak concept")
            if ev["scoreScale"] == "LEVEL_3":           # 009 v2 DB 제약·트리거와 같은 규칙
                sc = ev["score"]
                if not (sc in (0, 1, 2, 3, 4) and sc == int(sc)):
                    raise ContractViolation("LEVEL_3 score must be integer 0..4")
                if ev.get("itemIndex") is None:
                    raise ContractViolation("itemIndex required")
                if ev["resultStatus"] not in ("VALID", "NEEDS_REVIEW"):
                    raise ContractViolation("LEVEL_3 resultStatus must be VALID or NEEDS_REVIEW")
                pts = {"충족": 2, "부분충족": 1, "미충족": 0}
                for c in ev["criteria"]:
                    if c["score"] != pts[c["level"]]:
                        raise ContractViolation(f"criterion level/score mismatch: {c['criterionId']}")
                overall = [c for c in ev["criteria"] if c.get("inOverall")]
                if len(overall) != 2 or sum(c["score"] for c in overall) != sc:
                    raise ContractViolation("sum of in-overall criteria must equal score (2 criteria)")
                if round(sc / 4, 4) != round(ev["normalizedScore"], 4):
                    raise ContractViolation("normalizedScore must be score/4")
                want = "A" if sc == 4 else "B" if sc >= 2 else "C"
                if ev.get("gradeCapped"):
                    if not (sc == 4 and ev["grade"] == "B" and "FINAL_ANSWER_CAP" in ev["appliedRules"]):
                        raise ContractViolation("grade cap allowed only as FINAL_ANSWER_CAP (score 4 → B)")
                elif ev["grade"] != want:
                    raise ContractViolation("grade does not match score")
                fsum = ev.get("feedbackSummary") or {}
                if not fsum.get("strength") or not fsum.get("nextAction"):
                    raise ContractViolation("feedbackSummary.strength / nextAction required")
    if kind == "llm" and payload is None:
        raise ContractViolation("llm raw output missing")


# ---------------------------------------------------------------------------
# ② 제출 파일 → 쪽 이미지
# ---------------------------------------------------------------------------
def load_pages(files: list[dict]) -> tuple[list[bytes], list[dict]]:
    """files: 서버 submission_files 순서대로
         [{"fileId": uuid, "mimeType": "application/pdf"|"image/jpeg"|"image/png", "content": bytes,
           "pages": [1, 2, 5] 또는 None(전체·사진)}]
    → (쪽 이미지 bytes 목록, 01 pages 목록[{page, fileId, pageInFile, mimeType}]). 전체 최대 20쪽."""
    import preprocess as pp
    images, manifest = [], []
    for f in files:
        mime = f["mimeType"]
        if mime == "application/pdf":
            nums = f.get("pages")
            if not nums:
                import pymupdf
                with pymupdf.open(stream=bytes(f["content"]), filetype="pdf") as d:
                    nums = list(range(1, d.page_count + 1))
            imgs = pp.pdf_to_images(f["content"], nums)
            for n, img in zip(nums, imgs):
                images.append(img)
                manifest.append({"page": len(manifest) + 1, "fileId": f["fileId"], "pageInFile": n, "mimeType": mime})
        elif mime in IMAGE_TYPES:
            images.append(bytes(f["content"]))
            manifest.append({"page": len(manifest) + 1, "fileId": f["fileId"], "pageInFile": 1, "mimeType": mime})
        else:
            raise ValueError(f"지원하지 않는 파일 형식: {mime}")
    if not images:
        raise ValueError("제출 파일이 없습니다")
    if len(images) > 20:
        raise ValueError(f"전체 {len(images)}쪽 — 최대 20쪽입니다")
    return images, manifest


# ---------------------------------------------------------------------------
# ③ 전사
# ---------------------------------------------------------------------------
def _fail(meta, status, code, message):
    out = pl.failure_result(meta, status, code, message)
    check_contract("evaluation", out)
    return {"ok": False, "failure": out}


def run_transcription(files: list[dict], meta: dict, client=None) -> dict:
    """meta: {"submissionId", "transcriptionId", "evaluationId"(실패 결과용, 선택)}
    성공: {"ok": True, "transcription": 01(v1, OCR), "needsStudentCheck": bool, "retakeRecommended": bool,
           "pageImages": [{page, fileId, pageInFile, mimeType, imageMimeType, content(bytes)}] ← 확인 화면에 띄울 쪽 이미지, "usage", "seconds"}
    실패: {"ok": False, "failure": 02 실패 payload}  → save_evaluation_failure
      REJECTED UNREADABLE     파일을 못 읽음 / 사진이 흐려 거의 못 읽음 (다시 제출)
      REJECTED NO_HANDWRITING 학생이 쓴 내용이 없음
      FAILED LLM_OUTPUT_INVALID 전사 출력이 2회 연속 형식 오류 (다시 시도 가능)
      FAILED PROVIDER_ERROR   API 오류·시간 초과 (다시 시도 가능)"""
    client = client or pl.make_client()
    t0 = time.time()
    try:
        images, manifest = load_pages(files)
    except Exception as ex:                       # 깨진 PDF·이미지, 형식 오류, 쪽 수 초과
        return _fail(meta, "REJECTED", "UNREADABLE", f"파일을 읽을 수 없습니다: {ex}")
    try:
        st = pl.transcribe_stage(images, client, {"submissionId": meta["submissionId"], "transcriptionId": meta["transcriptionId"],
                                                  "pages": manifest, "version": 1, "sourceKind": "OCR"})
    except ValueError as ex:                      # 사진 디코딩 실패·10MB 초과
        return _fail(meta, "REJECTED", "UNREADABLE", str(ex))
    except AIOutputInvalid as ex:
        return _fail(meta, "FAILED", "LLM_OUTPUT_INVALID", f"전사 출력 형식 오류: {ex}")
    except AICallFailed as ex:
        return _fail(meta, "FAILED", "PROVIDER_ERROR", str(ex))

    student = [b for it in st["transcription"]["items"] for b in it["student_blocks"]]
    if not student:
        return _fail(meta, "REJECTED", "NO_HANDWRITING", "학생이 쓴 풀이를 찾지 못했습니다")
    if st["retakeRecommended"] and all(b.get("low_confidence") for b in student):
        return _fail(meta, "REJECTED", "UNREADABLE", "사진이 흐리거나 작아서 읽을 수 없습니다. 다시 찍어 주세요")
    api = st["transcriptionApi"]
    check_contract("transcription", api)
    # 확인 화면용 쪽 이미지: bbox는 이 이미지 기준 비율. PDF 쪽도 이미지로 바꾼 것이므로 서버가 저장해 앱에 주면 된다 (10/27 팀 리뷰)
    page_images = [{**m, "imageMimeType": "image/jpeg" if m["mimeType"] == "application/pdf" else m["mimeType"], "content": img}
                   for m, img in zip(manifest, images)]
    return {"ok": True, "transcription": api, "needsStudentCheck": pl.needs_student_check(api),
            "retakeRecommended": st["retakeRecommended"], "pageImages": page_images,
            "usage": st["usage"], "seconds": round(time.time() - t0, 1)}


# ---------------------------------------------------------------------------
# ⑤ 학생 확인 반영
# ---------------------------------------------------------------------------
def apply_confirmation(transcription: dict, edits: list[dict] | None = None, answers: list[dict] | None = None) -> dict:
    """transcription: 서버에 저장된 01 (최신 버전)
    edits:   [{"blockId": "p1-b4", "lineIndex": 0 또는 None, "content": "고친 내용"}]   (「고칠게요」)
    answers: [{"itemIndex": 0, "finalAnswer": "5"}]   (최종 답 질문 ASK에 대한 답. itemIndex 권장, 번호가 확실하면 itemLabel도 가능)
    → 01 새 버전 (version+1, sourceKind USER_EDIT, confirmed=true). checkItems는 비우고(학생이 확인함),
      답한 문항은 finalSelection.decision=CONFIRMED."""
    import final_select as fs
    tr = pl.apply_student_edits(pl.from_api_transcription(transcription), edits or [])
    # 학생이 확인 화면에서 보고 고치지 않은 불확실 줄은 학생이 확인한 것으로 본다 (11/26 실사진: 불확실 줄의
    # 오류를 첨삭이 진단하지 못해 13문항 중 6개가 검토 대기). '판독 불가'가 남은 줄은 그대로 불확실.
    shown = {c["blockId"] for c in transcription.get("checkItems") or []}
    for it in tr["items"]:
        for b in it["student_blocks"]:
            if b["block_id"] in shown and b.get("low_confidence") and "판독 불가" not in b["content"]:
                b["low_confidence"] = False
    sels = fs.select(tr)
    labels = [s["item_label"] for s in sels]
    by_index = {}
    for a in answers or []:
        if "itemIndex" in a:
            idx = a["itemIndex"]
            if not isinstance(idx, int) or not 0 <= idx < len(sels):
                raise ValueError(f"없는 문항 번호(itemIndex): {idx}")
        else:
            hits = [i for i, lb in enumerate(labels) if lb is not None and lb == a.get("itemLabel")]
            if len(hits) != 1:
                raise ValueError(f"문항 번호를 하나로 정할 수 없음(itemLabel): {a.get('itemLabel')} → itemIndex로 보내 주세요")
            idx = hits[0]
        by_index[idx] = a["finalAnswer"]
    for i, s in enumerate(sels):
        if i in by_index:
            s["decision"], s["final_answer"] = "CONFIRMED", by_index[i]
    meta = {"submissionId": transcription["submissionId"], "transcriptionId": transcription["transcriptionId"],
            "pages": transcription["pages"], "version": transcription["version"] + 1, "sourceKind": "USER_EDIT", "confirmed": True}
    api = pl.to_api_transcription(tr, [], sels, meta)
    check_contract("transcription", api)
    return api


# ---------------------------------------------------------------------------
# ⑥ 평가
# ---------------------------------------------------------------------------
def _answer_map(answer_keys):
    if not answer_keys:
        return None
    if isinstance(answer_keys, (str, dict)):
        return answer_keys
    return {a["itemLabel"]: a["answer"] for a in answer_keys}


def run_evaluation(transcription: dict, answer_keys=None, sub_type: str = "PROBLEM_SOLVING", unit_code: str | None = None,
                   meta: dict | None = None, client=None, only_items: list[int] | None = None) -> dict:
    """transcription: 서버에 저장된 01 (확인했으면 확인한 버전)
    answer_keys: 운영에서는 None (10/28 팀 결정: 제출 화면에 정답 입력 없음, D4) → 최종 답은 AI가 직접 풀어 판정, 오답이면 A→B 상한 + 확인 필요, NO_ANSWER_KEY 표시 (10/28 재결정).
                 시험·평가 실행기에서는 [{"itemLabel": "1", "answer": "5"}] / {"1": "5"} / "5"로 줄 수 있음
    unit_code: 세션 단원 코드 (MATH-2022-CAL1 또는 MATH-2022-CAL1-DIFF, 결정 D9)
    meta: {"jobId": 작업 ID(선택), "attempt": 시도 번호(선택, 기본 1)}
    → {"results": [{"itemIndex", "itemLabel", "attemptNo", "status", "evaluation": 02, "rawOutput": 03 또는 None}], "usage", "seconds"}
      저장 키는 (jobId, itemIndex, attemptNo) — 009 v2. 실패 문항만 attempt+1로 다시 부르면 된다 (only_items).
      status COMPLETED → save_evaluation(evaluation, raw_output=rawOutput) / 그 밖 → save_evaluation_failure(evaluation)"""
    meta = meta or {}
    client = client or pl.make_client()
    tr = pl.from_api_transcription(transcription)
    confirmed = {s.get("itemIndex", i): s["finalAnswer"] for i, s in enumerate(transcription.get("finalSelection", []))
                 if s.get("decision") == "CONFIRMED"}
    still_ask = any(s.get("decision") == "ASK" for s in transcription.get("finalSelection", []))
    eids = None
    if meta.get("jobId"):                        # 같은 작업·시도·문항 → 같은 평가 ID (다시 저장해도 충돌 없음)
        eids = {i: str(uuid.uuid5(_NS, f"{meta['jobId']}:{meta.get('attempt', 1)}:{i}")) for i in range(len(tr["items"]))}
    st = pl.evaluate_stage(tr, _answer_map(answer_keys), sub_type, student_confirmed=not still_ask,
                           final_answers=confirmed or None, client=client, unit_code=unit_code, only_items=only_items,
                           meta={"submissionId": transcription["submissionId"], "transcriptionId": transcription["transcriptionId"],
                                 "transcriptionVersion": transcription["version"], "evaluationIds": eids})
    out = []
    for e in st["evaluations"]:
        r = e["result"]
        check_contract("evaluation", r)
        if r["status"] == "COMPLETED":
            check_contract("llm", e["rawOutput"])
        out.append({"itemIndex": e["itemIndex"], "itemLabel": e["itemLabel"], "attemptNo": meta.get("attempt", 1),
                    "status": r["status"], "evaluation": r, "rawOutput": e.get("rawOutput")})
    return {"results": out, "usage": st["usage"], "seconds": st["seconds"], "contractVersion": CONTRACT_VERSION}


def run_feedback(transcription: dict, evaluation_results: list, answer_keys=None, client=None,
                 bank_path: str | None = None, mapping_db: str | None = None,
                 learner_store=None, learner_id: str | None = None,
                 bank_paths=None, classification: str | None = None, use_candidates=None, learner_params=None) -> dict:
    """평가가 끝난 뒤 문항별 첨삭 (feedback-v0.1, 11/02 추가). 평가 저장 다음 단계에서 부른다.
    transcription: run_evaluation에 넣은 것과 같은 01
    evaluation_results: run_evaluation()["results"] (각 원소의 evaluation=02, rawOutput=03)
    answer_keys: 운영에서는 None → AI가 푼 답(03 solved_steps.answer)을 힌트 정답 노출 검사에만 쓴다
    bank_path: 기출 JSON (검수 ACTIVE만 추천), mapping_db: 승준 자동연결 시스템 sqlite (승인된 문항–개념만 추천)
    bank_paths: 서버 문제은행 v0.3 JSON 파일(들) (11/14). 주면 data.load_server_bank로 읽는다
      classification: 기출 분류 결과 jsonl (정답률 없는 문항의 AI 난이도), use_candidates: 시험용 검수 전 후보 사용
    learner_store·learner_id: 학생 모델 (12_코드/learner, 선택). 둘 다 주면 평가로 숙달 갱신 → 첨삭 길이·설명 방식 지시
      → 첨삭 → 이력 문장 검사(C7·C8) → 오개념 이력 기록 → 저장. 빼면 지금과 똑같다 (personalization 없음)
    → {"results": [{"itemIndex", "itemLabel", "evaluationId", "status": COMPLETED|SKIPPED, "feedback": 07 또는 None,
                    "needsReview", "mode"}], "contractVersion": "FEEDBACK_20261101"}
    첨삭이 실패해도 평가 결과에는 영향이 없다 (AI 실패 시 기본 첨삭 + needsReview)."""
    fb_dir = str(Path(__file__).resolve().parents[1] / "feedback")
    if fb_dir not in sys.path:
        sys.path.insert(0, fb_dir)
    import data as fb_data
    import feedback as fb
    tr = pl.from_api_transcription(transcription)
    amap = _answer_map(answer_keys)
    if bank_paths:
        bank = fb_data.load_server_bank(bank_paths, classification, mapping_db, use_candidates)
    else:
        bank = fb_data.load_bank(bank_path, mapping_db)
    client = client or pl.make_client()
    out, obs_rows = [], []      # obs_rows: 학생 모델 관찰 행 (서버 learner_observations에 저장, 11/16)
    for r in evaluation_results:
        ev02 = r.get("evaluation", r)
        ev = ev02.get("evaluation") if isinstance(ev02, dict) else None
        if ev02.get("status") not in ("COMPLETED", "NEEDS_REVIEW") or not ev:
            out.append({"itemIndex": r.get("itemIndex"), "itemLabel": r.get("itemLabel"), "evaluationId": ev02.get("evaluationId"),
                        "status": "SKIPPED", "feedback": None, "needsReview": False, "mode": None})
            continue
        idx = ev.get("itemIndex", r.get("itemIndex", 0))
        item = tr["items"][idx]
        label = item.get("item_label")
        key = amap.get(label) if isinstance(amap, dict) else amap
        if key is None:
            key = ((r.get("rawOutput") or {}).get("solved_steps") or {}).get("answer")
        ctx = state = None
        if learner_store is not None and learner_id:
            bkt = _bkt()
            state = learner_store.get(learner_id)
            bkt.observe_evaluation(state, ev02, params=learner_params, log=obs_rows)
            cands = [m["id"] for m in fb_data.misconceptions_for(ev.get("mainConceptId"))]
            ctx = bkt.feedback_context(state, ev02, cands, params=learner_params)
        res, info = fb.build_feedback(item, ev, answer_key=key, client=client, bank=bank, learner_ctx=ctx)
        if ctx is not None:
            bkt.record_feedback(state, res, ctx)
            learner_store.save(state)
        out.append({"itemIndex": idx, "itemLabel": label, "evaluationId": ev02.get("evaluationId"), "status": "COMPLETED",
                    "feedback": res, "needsReview": res["needsReview"], "mode": info.get("mode")})
    res = {"results": out, "contractVersion": fb.CONTRACT}
    if learner_store is not None and learner_id:
        res["learnerObservations"] = obs_rows
    return res


# ---------------------------------------------------------------------------
# ⑥+⑦ 다수결 채점·첨삭 (12/5). 서버는 run_evaluation → run_feedback 대신 이 함수 하나를 불러도 된다.
#   같은 문항을 N번(기본 3, decisions feedback_votes) 따로 채점·첨삭하고, 다수결 결과(2회 이상 나온 등급·오류 유형·
#   빨간 줄·진단)와 가장 많이 겹치는 1회 결과를 그대로 쓴다. 지적을 합쳐 새 문장을 만들지 않으므로 첨삭 문장은 자연스럽다.
#   12/3 실측 (같은 300건 6회, 3회 다수결 두 번끼리 비교): 원인 진단 일치 63.4% → 73.1%, 오류 유형 81.8% → 88.7%,
#   틀린 줄 93.1% → 95.3%, 등급 93.3% → 95.7%. 풀이당 빨간 줄·진단 수는 그대로 (지적을 줄여서 얻은 값이 아님).
#   비용은 N배, 시간은 N번을 동시에 돌려 거의 같다.
# ---------------------------------------------------------------------------
def _vote_view(ev_res: dict, fb_res: dict | None) -> dict:
    ev02 = ev_res.get("evaluation") or {}
    e = ev02.get("evaluation") or {}
    errs = e.get("errors") or []
    f = (fb_res or {}).get("feedback") or {}
    marks = [(m.get("blockId"), m.get("kind")) for m in f.get("marks") or []]
    return {"grade": e.get("grade"),
            "ety": frozenset(x.get("type") for x in errs),
            "mlines": frozenset(b for b, _ in marks),
            "err": frozenset(b for b, k in marks if k == "ERROR"),
            "diag": frozenset((d.get("blockId"), d.get("errorType")) for d in f.get("diagnoses") or []),
            "fixq": (f.get("modelFeedback") or {}).get("quoteBlockId")}


def _pick_majority(views: list[dict]) -> tuple[int, float]:
    """views 중 다수결 결과와 가장 가까운 것의 번호와 점수(0~1)."""
    n = len(views)
    need = n // 2 + 1

    def maj(key):
        from collections import Counter
        c = Counter(z for v in views for z in v[key])
        return frozenset(k for k, m in c.items() if m >= need)

    from collections import Counter
    grade = Counter(v["grade"] for v in views).most_common(1)[0][0]
    fixq = Counter(v["fixq"] for v in views).most_common(1)[0][0]
    m = {k: maj(k) for k in ("ety", "mlines", "err", "diag")}
    jac = lambda a, b: 1.0 if not a and not b else len(a & b) / len(a | b)
    scores = [((v["grade"] == grade) * 2 + sum(jac(v[k], m[k]) for k in m) + (v["fixq"] == fixq) * 0.5) / 6.5
              for v in views]
    best = max(range(n), key=lambda i: (scores[i], -i))
    return best, round(scores[best], 3)


class _ShadowLearnerStore:
    """다수결 실행마다 학생 모델을 따로 갱신하지 않도록 복사본으로 첨삭만 만든다. 실제 갱신은 고른 결과로 한 번."""
    def __init__(self, real):
        self.real, self.states = real, {}

    def get(self, learner_id):
        import copy
        if learner_id not in self.states:
            self.states[learner_id] = copy.deepcopy(self.real.get(learner_id))
        return self.states[learner_id]

    def save(self, state):
        pass


def _add_usage(a: dict, b: dict) -> dict:
    out = dict(a or {})
    for k, v in (b or {}).items():
        out[k] = out.get(k, 0) + v if isinstance(v, (int, float)) else v
    return out


def run_evaluation_and_feedback(transcription: dict, answer_keys=None, sub_type: str = "PROBLEM_SOLVING",
                                unit_code: str | None = None, meta: dict | None = None, client=None,
                                only_items: list[int] | None = None, votes: int | None = None,
                                learner_store=None, learner_id: str | None = None, learner_params=None,
                                **feedback_kwargs) -> dict:
    """run_evaluation + run_feedback를 votes번 동시에 돌려 문항마다 다수결에 가장 가까운 1회 결과를 고른다.
    votes: 기본은 decisions.json feedback_votes (없으면 1). 1이면 지금과 똑같이 한 번만 돈다.
    feedback_kwargs: run_feedback의 나머지 인자 (bank_paths, classification, mapping_db 등)
    → {"evaluation": run_evaluation과 같은 형식, "feedback": run_feedback과 같은 형식,
       "votes": N, "chosen": {itemIndex: 고른 실행 번호}, "agreement": {itemIndex: 다수결과 겹친 정도 0~1}}
    저장은 지금처럼 evaluation["results"]를 save_evaluation, feedback["results"]를 첨삭 저장에 쓰면 된다.
    학생 모델(learner_store)은 고른 결과로 한 번만 갱신한다."""
    from concurrent.futures import ThreadPoolExecutor
    from llm_to_api import load_decisions
    votes = int(votes or load_decisions().get("feedback_votes", 1) or 1)

    def chain(k):
        shadow = _ShadowLearnerStore(learner_store) if (learner_store is not None and learner_id and votes > 1) else learner_store
        c = client or pl.make_client()
        ev = run_evaluation(transcription, answer_keys, sub_type, unit_code, meta=meta, client=c, only_items=only_items)
        fb = run_feedback(transcription, ev["results"], answer_keys, client=c, learner_store=shadow, learner_id=learner_id,
                          learner_params=learner_params, **feedback_kwargs)
        return ev, fb

    if votes <= 1:
        ev, fb = chain(0)
        return {"evaluation": ev, "feedback": fb, "votes": 1,
                "chosen": {r["itemIndex"]: 0 for r in ev["results"]}, "agreement": {}}

    with ThreadPoolExecutor(max_workers=votes) as ex:
        runs = list(ex.map(chain, range(votes)))

    by_item = {}
    for k, (ev, fb) in enumerate(runs):
        fmap = {f["itemIndex"]: f for f in fb["results"]}
        for r in ev["results"]:
            by_item.setdefault(r["itemIndex"], []).append((k, r, fmap.get(r["itemIndex"])))

    ev_out, fb_out, chosen, agree = [], [], {}, {}
    usage, seconds = {}, 0
    for ev, _ in runs:
        usage = _add_usage(usage, ev.get("usage"))
        seconds = max(seconds, ev.get("seconds") or 0)
    for idx in sorted(by_item):
        cands = by_item[idx]
        ok = [c for c in cands if c[1]["status"] == "COMPLETED" and c[2] and c[2]["status"] == "COMPLETED"]
        if len(ok) >= 2:
            i, score = _pick_majority([_vote_view(r, f) for _, r, f in ok])
            k, r, f = ok[i]
            agree[idx] = score
        else:
            k, r, f = (ok or cands)[0]
        chosen[idx] = k
        ev_out.append(r)
        fb_out.append(f or {"itemIndex": idx, "itemLabel": r.get("itemLabel"), "status": "SKIPPED", "feedback": None,
                            "needsReview": False, "mode": None})

    fb_res = {"results": fb_out, "contractVersion": runs[0][1].get("contractVersion")}
    if learner_store is not None and learner_id:
        obs_rows = []
        fb_dir = str(Path(__file__).resolve().parents[1] / "feedback")
        if fb_dir not in sys.path:
            sys.path.insert(0, fb_dir)
        import data as fb_data
        bkt = _bkt()
        state = learner_store.get(learner_id)
        for r, f in zip(ev_out, fb_out):
            ev02 = r.get("evaluation") or {}
            ev = ev02.get("evaluation")
            if not ev or not f or f.get("status") != "COMPLETED":
                continue
            bkt.observe_evaluation(state, ev02, params=learner_params, log=obs_rows)
            cands = [m["id"] for m in fb_data.misconceptions_for(ev.get("mainConceptId"))]
            ctx = bkt.feedback_context(state, ev02, cands, params=learner_params)
            bkt.record_feedback(state, f["feedback"], ctx)
        learner_store.save(state)
        fb_res["learnerObservations"] = obs_rows

    return {"evaluation": {"results": ev_out, "usage": usage, "seconds": seconds, "contractVersion": CONTRACT_VERSION},
            "feedback": fb_res, "votes": votes, "chosen": chosen, "agreement": agree}


# ---------------------------------------------------------------------------
# ⑧ 학생 모델 초기값 (앱 등급 입력칸·초기 진단 시험: 구현 예정. AI 호출 없음)
# ---------------------------------------------------------------------------
def _bkt():
    lr_dir = str(Path(__file__).resolve().parents[1] / "learner")
    if lr_dir not in sys.path:
        sys.path.insert(0, lr_dir)
    import bkt
    return bkt


def learner_set_prior(learner_store, learner_id: str, course: str, grade: int, scale: str = "MOCK_9",
                      learned_units: list | None = None) -> dict:
    """등급 입력칸: 학생이 넣은 등급으로 그 과정 개념들의 처음 숙달을 정한다 (이미 채점 반영된 개념은 그대로).
    course: MATH-2022-CAL1 처럼 과정 코드 / scale: MOCK_9(모의고사 1~9) | SCHOOL_5(내신 1~5)
    learned_units: 배운 단원 코드 목록 (예: ["MATH-2022-CAL1-LIMIT"]) — 그 밖 단원은 낮게 둔다. None이면 모두 배운 것으로 본다
    → {"course", "grade", "scale", "conceptsSet"}"""
    bkt = _bkt()
    state = learner_store.get(learner_id)
    k = bkt.set_prior(state, course, grade, scale, "SELF_REPORT", learned_units)
    learner_store.save(state)
    return {"course": course, "grade": grade, "scale": scale, "conceptsSet": k}


def learner_observe_diagnostic(learner_store, learner_id: str, course: str, responses: list,
                               learned_units: list | None = None) -> dict:
    """초기 진단 시험: 서버가 정답 비교로 채점한 응답을 반영한다.
    responses: [{"conceptCode", "correct": bool, "correctRate": 0~1 또는 None, "itemId"(선택)}]
      correctRate(그 문항의 실제 정답률)가 있는 문항으로 과목 수준을 추정해 응답하지 않은 개념의 처음 값도 정한다
    → {"updated": [개념 코드], "estimate": {"theta", "se", "grade", "n"} 또는 None, "priorSet": 개수}"""
    bkt = _bkt()
    state = learner_store.get(learner_id)
    rows = []
    out = bkt.observe_diagnostic(state, course, responses, learned_units=learned_units, log=rows)
    learner_store.save(state)
    return {**out, "observations": rows}


def learner_set_profile(learner_store, learner_id: str, profile: dict, courses: list | None = None,
                        learned_units: list | None = None) -> dict:
    """API 0.10 가입·PATCH /me의 등급(mathGrade, mathGradeScale, mathExamType, mathExamDate)을 그대로 넘긴다.
    등급은 수학 전체 하나라 7과목에 함께 적용, mathGrade=null이면 처음 값을 지운다. 관찰이 있는 개념은 그대로."""
    bkt = _bkt()
    state = learner_store.get(learner_id)
    out = bkt.set_prior_from_profile(state, profile, courses, learned_units)
    learner_store.save(state)
    return out


def learner_observe_practice(learner_store, learner_id: str, responses: list) -> dict:
    """문제은행·복습 풀이(question-runs 답안, 서버 정답 비교 채점) 반영.
    responses: [{"correct", "primaryConcept", "requiredConceptSets"(선택), "completeness"(COMPLETE|PARTIAL|UNKNOWN, 선택),
                 11/16 선택: "format"(CHOICE|INTEGER), "correctRate"(question_versions.source_correct_rate),
                 "difficulty"(정답률 없을 때 AI 추정), "sourceType"(BANK|REVIEW), "sourceId"(답안 ID)}]
    → {"updated": [개념], "observations": [learner_observations 행]}"""
    bkt = _bkt()
    state = learner_store.get(learner_id)
    rows = []
    done = bkt.observe_practice(state, responses, log=rows)
    learner_store.save(state)
    return {"updated": done, "observations": rows}


def learner_observe_recall(learner_store, learner_id: str, responses: list) -> dict:
    """능동회상 응답 반영 (11/16). 단답·4지선다·OX는 서버가 정답 비교, 서술형은 AI 평가 판정(충족 1·부분충족 0.5·미충족 0).
    responses: [{"conceptCode", "type": SHORT_ANSWER|MULTIPLE_CHOICE|TRUE_FALSE|ESSAY,
                 "verdict": CORRECT|PARTIAL|INCORRECT|BLANK 또는 "score": 0~1, "sourceId"(답안 ID), "needsReview"(불확실하면 true → 반영 안 함)}]
    → {"updated": [개념], "observations": [learner_observations 행]}"""
    bkt = _bkt()
    state = learner_store.get(learner_id)
    rows = []
    done = bkt.observe_recall(state, responses, log=rows)
    learner_store.save(state)
    return {"updated": done, "observations": rows}


if __name__ == "__main__":                       # AI_MOCK=1 python3 worker_adapter.py 사진.jpg
    import sys
    paths = sys.argv[1:]
    files = [{"fileId": str(uuid.uuid4()), "mimeType": "application/pdf" if p.lower().endswith(".pdf") else "image/jpeg",
              "content": Path(p).read_bytes(), "pages": None} for p in paths]
    t = run_transcription(files, {"submissionId": str(uuid.uuid4()), "transcriptionId": str(uuid.uuid4())})
    print(json.dumps({k: v for k, v in t.items() if k != "transcription"}, ensure_ascii=False, indent=1))
    if t["ok"]:
        ev = run_evaluation(t["transcription"], None, meta={"jobId": str(uuid.uuid4())})
        for r in ev["results"]:
            e = r["evaluation"].get("evaluation") or {}
            print(r["itemLabel"], r["status"], e.get("grade"), e.get("score"), (r["evaluation"].get("error") or {}).get("errorCode"))
