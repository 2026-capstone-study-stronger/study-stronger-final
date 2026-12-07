"""Mount behind the host server's verified administrator dependency."""
from .core import Mapper, MappingError


def create_router(database, require_admin):
    from fastapi import APIRouter, Body, Depends, HTTPException, Query
    if require_admin is None:
        raise ValueError("기존 서버의 관리자 인증 dependency가 필요합니다.")
    router = APIRouter(prefix="/admin/question-mapping", tags=["문항 개념 매핑"], dependencies=[Depends(require_admin)])
    mapper = Mapper(database)

    def call(function, *args, **kwargs):
        try:
            return function(*args, **kwargs)
        except MappingError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post("/questions")
    def ingest(body: dict = Body(...)):
        if not isinstance(body.get("question"), dict) or not isinstance(body.get("context", {}), dict):
            raise HTTPException(422, "question 객체와 선택 context 객체가 필요합니다.")
        return call(mapper.ingest, body["question"], body.get("context"))

    @router.get("/jobs/{job_id}")
    def job(job_id: str):
        return call(mapper.job, job_id)

    @router.get("/jobs/{job_id}/model-request")
    def model_request(job_id: str):
        return call(mapper.model_request, job_id)

    @router.post("/jobs/{job_id}/model-proposal")
    def model_proposal(job_id: str, body: dict = Body(...)):
        call(mapper.submit_model_proposal, job_id, body)
        return call(mapper.job, job_id)

    @router.post("/jobs/{job_id}/unit-hint")
    def unit_hint(job_id: str, body: dict = Body(...)):
        call(mapper.submit_unit_hint, job_id, body)
        return call(mapper.model_request, job_id)

    @router.post("/jobs/{job_id}/review")
    def review(job_id: str, body: dict = Body(...)):
        fields = ("conceptCode", "decision", "reviewer", "note")
        if not all(isinstance(body.get(k), str) for k in fields):
            raise HTTPException(422, "conceptCode/decision/reviewer/note 문자열이 필요합니다.")
        call(mapper.review_question, job_id, *(body[k] for k in fields))
        return call(mapper.job, job_id)

    @router.get("/questions/{source_key}/references")
    def references(source_key: str, version: int | None = Query(None, ge=1), includeCandidates: bool = False):
        return call(mapper.references, source_key, version, includeCandidates)

    @router.get("/search")
    def search(concept: str | None = None, standard: str | None = None, includeCandidates: bool = False, limit: int = Query(30, ge=1, le=100)):
        return call(mapper.find_questions, concept, standard, includeCandidates, limit)

    @router.post("/reference-links")
    def propose_reference(body: dict = Body(...)):
        fields = ("conceptCode", "knowledgeId", "note")
        if not all(isinstance(body.get(k), str) for k in fields):
            raise HTTPException(422, "conceptCode/knowledgeId/note 문자열이 필요합니다.")
        call(mapper.propose_reference, *(body[k] for k in fields))
        return {"status": "candidate_proposed"}

    @router.post("/reference-links/review")
    def review_reference(body: dict = Body(...)):
        fields = ("conceptCode", "knowledgeId", "decision", "reviewer", "note")
        if not all(isinstance(body.get(k), str) for k in fields):
            raise HTTPException(422, "연결·판정·검수자·근거 문자열이 필요합니다.")
        call(mapper.review_reference, *(body[k] for k in fields))
        return {"status": "review_recorded"}

    return router
