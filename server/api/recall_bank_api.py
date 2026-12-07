"""Authenticated application API; protected keys/rubrics only appear after answering."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter,Query
from database import connect_db
from service_auth import CurrentUser
from source_storage import fail
import recall_bank_service as service

router=APIRouter(prefix='/api/v1/recall-bank',tags=['능동회상 문제은행'])


@router.get('/config')
def config(user:CurrentUser):
    with connect_db() as c:
        service.require_bank(c)
    return {'available':True,'audience':service.audience(),'maxQuestions':10,'defaultQuestionCount':3,
            'questionTypes':['OX','CHOICE','SHORT','ESSAY'],'bktUpdatesEnabled':False}


@router.get('/questions')
def questions(user:CurrentUser,conceptCode:str|None=None,questionType:service.QuestionType|None=None,
              limit:Annotated[int,Query(ge=1,le=100)]=20,offset:Annotated[int,Query(ge=0)]=0):
    with connect_db() as c:
        service.require_bank(c)
        rows=service.active_versions(c,concepts=[conceptCode] if conceptCode else None,kind=questionType)
    return {'items':[service.public_question(r) for r in rows[offset:offset+limit]],'hasMore':len(rows)>offset+limit}


@router.get('/questions/{question_id}/provenance')
def provenance(question_id:str,user:CurrentUser):
    with connect_db() as c:
        service.require_bank(c)
        row=next((r for r in service.active_versions(c) if r['question_id']==question_id),None)
        if not row:fail(404,'QUESTION_NOT_FOUND','제공 중인 문항이 없습니다.')
    return {'questionId':question_id,'questionVersion':row['version'],'creator':'Study Stronger 자체 제작',
            'curriculumAuthority':'교육부 2022 개정 수학과 교육과정',
            'referenceInstitutionsAreOriginalQuestionSources':False,'provenance':row['payload']['provenance'],
            'sourceCommit':row['source_commit'],'reviewStatus':row['review_status']}


@router.get('/sessions/{session_id}/concepts')
def concepts(session_id:UUID,user:CurrentUser):
    with connect_db() as c,c.transaction():
        service.require_bank(c)
        return service.scope(c,user['id'],session_id)


@router.post('/attempts')
def create(body:service.CreateAttempt,user:CurrentUser):
    with connect_db() as c,c.transaction():
        service.require_bank(c)
        return service.create_attempt(c,user['id'],body)


@router.get('/attempts')
def attempts(user:CurrentUser,sessionId:UUID|None=None,limit:Annotated[int,Query(ge=1,le=100)]=20,
             offset:Annotated[int,Query(ge=0)]=0):
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        service.require_bank(c)
        rows=c.execute('SELECT * FROM public.recall_bank_attempts WHERE owner_id=%s '
            +('AND session_id=%s ' if sessionId else '')+'ORDER BY created_at DESC,id LIMIT %s OFFSET %s',
            (user['id'],*([sessionId] if sessionId else []),limit+1,offset)).fetchall()
        return {'items':[service.public_attempt(c,r) for r in rows[:limit]],'hasMore':len(rows)>limit}


@router.get('/attempts/{attempt_id}')
def get(attempt_id:UUID,user:CurrentUser):
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        service.require_bank(c)
        return service.public_attempt(c,service.get_attempt(c,user['id'],attempt_id))


@router.post('/attempts/{attempt_id}/answers')
def answers(attempt_id:UUID,body:service.SubmitAnswers,user:CurrentUser):
    with connect_db() as c,c.transaction():
        service.require_bank(c)
        return service.submit_answers(c,user['id'],attempt_id,body)


@router.get('/observations')
def observations(user:CurrentUser,limit:Annotated[int,Query(ge=1,le=100)]=50,offset:Annotated[int,Query(ge=0)]=0):
    with connect_db() as c:
        service.require_bank(c)
        rows=c.execute('SELECT o.id,o.event_key,o.revision,o.observation_value,o.bkt_status,i.attempt_id AS recall_attempt_id,'
            'a.session_id,v.question_id,v.version AS question_version,v.question_type,pc.code AS concept_code,'
            'v.difficulty,v.difficulty_source,g.verdict,g.score,g.max_score,g.needs_review,i.answered_at '
            'FROM public.recall_bank_observations o JOIN public.recall_bank_items i ON i.id=o.item_id AND i.owner_id=o.owner_id '
            'JOIN public.recall_bank_attempts a ON a.id=i.attempt_id AND a.owner_id=i.owner_id '
            'JOIN public.recall_bank_versions v ON v.id=i.question_version_id JOIN public.concepts pc ON pc.id=o.concept_id '
            'JOIN public.recall_bank_grades g ON g.owner_id=o.owner_id AND g.item_id=o.item_id AND g.revision=o.revision '
            'WHERE o.owner_id=%s ORDER BY i.answered_at DESC,o.id LIMIT %s OFFSET %s',(user['id'],limit+1,offset)).fetchall()
    return {'items':rows[:limit],'hasMore':len(rows)>limit,'bktUpdatesEnabled':False}
