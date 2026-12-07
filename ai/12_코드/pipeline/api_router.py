"""FastAPI 라우터 — AI 채점을 HTTP로 바로 불러 보는 시연·시험용 API (10/27 프로토타입)

⚠️ 운영 연동에는 쓰지 않는다 (11/5 연동 결정, study-stronger-integration README §1).
   이 라우터는 채점이 끝날 때까지 HTTP 응답을 붙잡는다. 서버는 작업(processing_jobs) + 워커 구조이므로
   워커가 worker_adapter.py의 함수를 직접 부르고 결과를 save_transcription / save_evaluation으로 저장한다.

붙이는 법 (서버 main.py)
    import sys; sys.path.insert(0, "<00_최신>/12_코드/pipeline")
    from api_router import router as ai_router
    app.include_router(ai_router)
필요 패키지: fastapi, python-multipart(사진 업로드), opencv-python-headless, sympy, antlr4-python3-runtime==4.11, jsonschema
키: 서버 .env의 ANTHROPIC_API_KEY (없으면 AI_MOCK=1로 가짜 모드)

엔드포인트 (피그마 10/25 화면 순서)
  GET  /ai/health                     모드(mock/live)·모델
  POST /ai/transcribe   (사진 1~5장)   「산출물 제출」 → 전사 + checkItems(「읽은 내용 확인」) + 최종 풀이 질문
  POST /ai/evaluate     (JSON)        「맞아요/수정 내용 확인」 뒤 → 평가 결과(02 스키마) 문항별
  POST /ai/grade        (사진 + 정답)  전사·평가 한 번에 (데모·시험용)

DB 저장은 서버 몫이다: /ai/transcribe의 transcription(내부 JSON)을 저장해 두었다가 /ai/evaluate에 그대로 넘기고,
evaluations[].rawOutput은 evaluation raw_output, evaluations[].result는 화면 응답으로 쓴다.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pipeline as pl  # noqa: E402
from ai_client import AICallFailed, AIOutputInvalid  # noqa: E402

router = APIRouter(prefix="/ai", tags=["AI 채점"])
_client = None


def client():
    global _client
    if _client is None:
        try:
            _client = pl.make_client()
        except AICallFailed as ex:
            raise HTTPException(503, {"errorCode": "AI_NOT_CONFIGURED", "message": str(ex)})
    return _client


async def _read(files: list[UploadFile]):
    if not files or len(files) > 5:
        raise HTTPException(422, {"errorCode": "INVALID_FILES", "message": "사진은 1~5장입니다"})
    out = []
    for f in files:
        if f.content_type not in ("image/jpeg", "image/png", "image/jpg"):
            raise HTTPException(415, {"errorCode": "UNSUPPORTED_TYPE", "message": f"JPG/PNG만 지원 (PDF는 쪽 이미지로 바꿔 보내 주세요): {f.filename}"})
        out.append(await f.read())
    return out


def _run(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except AIOutputInvalid as ex:
        raise HTTPException(502, {"errorCode": "LLM_OUTPUT_INVALID", "message": str(ex)[:300]})
    except AICallFailed as ex:
        raise HTTPException(502, {"errorCode": "AI_CALL_FAILED", "message": str(ex)[:300]})
    except ValueError as ex:
        raise HTTPException(422, {"errorCode": "INVALID_INPUT", "message": str(ex)})


@router.get("/health")
def health():
    c = client()
    return {"mode": c.mode, "model": c.model}


@router.post("/transcribe")
async def transcribe(files: list[UploadFile] = File(...), submissionId: Optional[str] = Form(None)):
    imgs = await _read(files)
    r = await run_in_threadpool(_run, pl.transcribe_stage, imgs, client(), {"submissionId": submissionId})   # 사진 처리·AI 호출은 오래 걸리므로 별도 스레드
    r["checkItems"] = [{k: v for k, v in c.items() if not k.startswith("_")} for c in r["checkItems"]]
    return r


class Edit(BaseModel):
    blockId: str
    lineIndex: Optional[int] = None
    content: str


class EvaluateRequest(BaseModel):
    transcription: dict[str, Any]                 # /ai/transcribe가 준 transcription (내부 JSON) 그대로
    edits: list[Edit] = []                        # 「읽은 내용 수정」에서 학생이 고친 줄
    answerKey: Optional[Any] = None               # 문자열 또는 {문항 번호: 정답}
    type: str = "PROBLEM_SOLVING"                 # 또는 CONCEPT_NOTE
    studentConfirmed: bool = False                # 최종 풀이 질문(ASK)에 학생이 답했는지
    finalAnswers: Optional[dict[str, str]] = None
    submissionId: Optional[str] = None
    transcriptionId: Optional[str] = None
    unitCode: Optional[str] = None                # 세션 단원 코드 (예: MATH-2022-CAL1-DIFF). 없으면 미적분Ⅰ


@router.post("/evaluate")
def evaluate(req: EvaluateRequest):
    if req.type not in ("PROBLEM_SOLVING", "CONCEPT_NOTE"):
        raise HTTPException(422, {"errorCode": "INVALID_TYPE", "message": req.type})
    tr = _run(pl.apply_student_edits, req.transcription, [e.model_dump() for e in req.edits])
    return _run(pl.evaluate_stage, tr, req.answerKey, req.type, req.studentConfirmed, req.finalAnswers, client(),
                {"submissionId": req.submissionId, "transcriptionId": req.transcriptionId}, req.unitCode)


@router.post("/grade")
async def grade(files: list[UploadFile] = File(...), answerKey: Optional[str] = Form(None),
                type: str = Form("PROBLEM_SOLVING")):
    imgs = await _read(files)
    r = await run_in_threadpool(_run, pl.grade_submission, imgs, answerKey, type, client())
    r["checkItems"] = [{k: v for k, v in c.items() if not k.startswith("_")} for c in r["checkItems"]]
    return r
