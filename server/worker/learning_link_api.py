"""Additive account API routes; existing recall/run/answer routes are reused."""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query,Depends
from auth_api import private_response

from database import connect_db
from learning_context import session_scope
from recall_service import RecallCreate, create_recall, queue_grading
from retention import get_recall, recall_public
from review_selection import availability
from service_auth import CurrentUser, guest_usage
from source_storage import fail

router=APIRouter(prefix='/api/v1',tags=['세션 학습 범위·회상·복습'],dependencies=[Depends(private_response)])


@router.get('/sessions/{session_id}/learning-context')
def learning_context(session_id:UUID,user:CurrentUser):
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        return session_scope(c,user['id'],session_id)


@router.get('/learning-classifications/{classification_id}')
def classification(classification_id:UUID,user:CurrentUser):
    with connect_db() as c:
        row=c.execute('SELECT * FROM public.learning_classifications WHERE owner_id=%s AND id=%s',
                      (user['id'],classification_id)).fetchone()
        if not row:fail(404,'CLASSIFICATION_NOT_FOUND','분류 기록이 없습니다.')
        scope=session_scope(c,user['id'],row['session_id'])
        return {'classificationId':row['id'],'sessionId':row['session_id'],'submissionId':row['submission_id'],
                'version':row['version_no'],'submissionVersion':row['submission_version'],
                'transcriptionVersionId':row['transcription_version_id'],'evaluationId':row['evaluation_result_id'],
                'jobId':row['job_id'],'status':row['status'],'errors':row['errors'],
                'modelIdentifier':row['model_identifier'],'promptVersion':row['prompt_version'],
                'datasetVersion':row['dataset_version'],'policyId':row['policy_id'],'expertReviewed':False,
                'isCurrent':any(s['classificationId']==row['id'] for s in scope['submissions'])}


@router.post('/recalls',status_code=201)
def generate_recall(body:RecallCreate,user:CurrentUser):
    with connect_db() as c,c.transaction():
        return create_recall(c,user['id'],body)


router.add_api_route('/recalls/{recall_id}/result',get_recall,methods=['GET'])


@router.post('/recalls/{recall_id}/evaluate',status_code=202)
def evaluate_recall(recall_id:UUID,user:CurrentUser):
    from learning_ai import enabled
    with connect_db() as c,c.transaction():
        row=c.execute('SELECT * FROM public.recall_attempts WHERE owner_id=%s AND id=%s FOR UPDATE',
                      (user['id'],recall_id)).fetchone()
        if not row:fail(404,'RECALL_NOT_FOUND','회상 기록이 없습니다.')
        if not row.get('learning_policy_id'):fail(409,'LEGACY_RECALL_NOT_SUPPORTED','이전 회상 계약의 평가 어댑터를 사용하세요.')
        if row['status']=='READY':fail(409,'RECALL_ANSWERS_REQUIRED','회상 답변을 먼저 제출하세요.')
        if row['grading_status'] in ('COMPLETED','QUEUED','RUNNING'):
            return {**recall_public(c,row),'reused':True}
        if not enabled('RECALL'):fail(503,'AI_NOT_CONFIGURED','회상 의미 평가 AI 설정과 워커를 확인하세요.')
        guest_usage(c,user['id'],'AI_REQUESTS')
        return {**recall_public(c,queue_grading(c,row)),'reused':False}


@router.get('/sessions/{session_id}/review-candidates')
def review_candidates(session_id:UUID,user:CurrentUser,
                      difficulty:Literal['EASY','MEDIUM','HARD','UNKNOWN','ALL']='ALL',
                      conceptKeys:Annotated[list[str]|None,Query()]=None,
                      limit:Annotated[int,Query(ge=1,le=50)]=20):
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        return availability(c,user['id'],session_id,difficulty=difficulty,concept_keys=conceptKeys,limit=limit)


@router.get('/sessions/{session_id}/recall-options')
def available_recalls(session_id:UUID,user:CurrentUser):
    from recall_service import recall_options
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        return recall_options(c,user['id'],session_id)
