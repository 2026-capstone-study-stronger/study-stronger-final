"""회상 질문/답변·복습 일정 저장. 생성·평가·간격 정책은 신뢰된 서버 모듈에서 연결한다."""
from service_auth import CurrentUser
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter,Depends,Query
from pydantic import Field,model_validator

from database import connect_db
from local_study import StrictModel,document_local_header
from source_storage import fail

router=APIRouter(tags=['로컬 개발용 회상·복습 기록'],dependencies=[Depends(document_local_header)])


def recall_public(c,row):
    answers=c.execute('SELECT question_no,question_text,answer_text,is_correct,feedback FROM public.recall_answers '
                       'WHERE owner_id=%s AND recall_id=%s ORDER BY question_no',(row['owner_id'],row['id'])).fetchall()
    result={'recallId':row['id'],'submissionId':row['submission_id'],'transcriptionId':row['transcription_id'],
            'status':row['status'],'accuracy':row['accuracy'],'submittedAt':row['submitted_at'],
            'questions':[{'questionNo':a['question_no'],'question':a['question_text'],'answer':a['answer_text'],
                          'isCorrect':a['is_correct'],'feedback':a['feedback']} for a in answers]}
    if row.get('learning_policy_id'):
        from recall_service import public_contexts
        contexts=public_contexts(c,row)
        for question in result['questions']:
            question.update(contexts.get(question['questionNo'],{}))
        result.update(sessionId=row['session_id'],policyId=row['learning_policy_id'],
                      evaluationStatus=row['grading_status'],errorCode=row['grading_error'])
    return result


@router.get('/dev/recalls')
def list_recalls(user: CurrentUser,limit: Annotated[int,Query(ge=1,le=100)]=20,offset: Annotated[int,Query(ge=0)]=0):
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        rows=c.execute('SELECT * FROM public.recall_attempts WHERE owner_id=%s ORDER BY created_at DESC,id LIMIT %s OFFSET %s',
                        (user['id'],limit+1,offset)).fetchall()
        return {'items':[recall_public(c,r) for r in rows[:limit]],'hasMore':len(rows)>limit}


@router.get('/dev/recalls/{recall_id}')
def get_recall(recall_id: UUID,user: CurrentUser):
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        row=c.execute('SELECT * FROM public.recall_attempts WHERE owner_id=%s AND id=%s',(user['id'],recall_id)).fetchone()
        if not row: fail(404,'RECALL_NOT_FOUND','회상 기록이 없습니다.')
        return recall_public(c,row)


class RecallAnswer(StrictModel):
    questionNo: int=Field(ge=1)
    answer: str=Field(min_length=1,max_length=20000)


class RecallSubmission(StrictModel):
    answers: list[RecallAnswer]=Field(min_length=1,max_length=100)

    @model_validator(mode='after')
    def unique(self):
        if len({a.questionNo for a in self.answers})!=len(self.answers): raise ValueError('질문 번호가 중복됩니다.')
        return self


@router.post('/dev/recalls/{recall_id}/answers')
def submit_recall(recall_id: UUID,body: RecallSubmission,user: CurrentUser):
    with connect_db() as c,c.transaction():
        row=c.execute('SELECT * FROM public.recall_attempts WHERE owner_id=%s AND id=%s FOR UPDATE',
                       (user['id'],recall_id)).fetchone()
        if not row: fail(404,'RECALL_NOT_FOUND','회상 기록이 없습니다.')
        questions=c.execute('SELECT question_no,answer_text FROM public.recall_answers WHERE owner_id=%s AND recall_id=%s',
                             (user['id'],recall_id)).fetchall()
        incoming={a.questionNo:a.answer for a in body.answers}
        if set(incoming)!={q['question_no'] for q in questions}: fail(422,'RECALL_QUESTIONS_MISMATCH','모든 회상 질문에 답변하세요.')
        if row['status']!='READY':
            if incoming!={q['question_no']:q['answer_text'] for q in questions}: fail(409,'RECALL_ALREADY_SUBMITTED','이미 확정한 답변입니다.')
            return {**recall_public(c,row),'reused':True}
        for no,answer in incoming.items():
            c.execute('UPDATE public.recall_answers SET answer_text=%s WHERE owner_id=%s AND recall_id=%s AND question_no=%s',
                      (answer,user['id'],recall_id,no))
        row=c.execute("UPDATE public.recall_attempts SET status='SUBMITTED',submitted_at=clock_timestamp() WHERE id=%s AND owner_id=%s RETURNING *",
                       (recall_id,user['id'])).fetchone()
        if row.get('learning_policy_id'):
            from recall_service import queue_grading
            from learning_ai import enabled
            if enabled('RECALL'):
                from service_auth import guest_usage
                guest_usage(c,user['id'],'AI_REQUESTS')
            row=queue_grading(c,row)
        return {**recall_public(c,row),'reused':False}


@router.get('/dev/reviews')
def list_reviews(user: CurrentUser,limit: Annotated[int,Query(ge=1,le=100)]=50,offset: Annotated[int,Query(ge=0)]=0):
    with connect_db() as c:
        rows=c.execute('SELECT r.*,c.code,c.name FROM public.review_tasks r JOIN public.concepts c ON c.id=r.concept_id '
                        "WHERE r.owner_id=%s AND r.status='SCHEDULED' ORDER BY r.due_at,r.id LIMIT %s OFFSET %s",
                        (user['id'],limit+1,offset)).fetchall()
    return {'items':[{'reviewId':r['id'],'conceptId':r['code'],'conceptName':r['name'],'dueAt':r['due_at'],
                      'status':r['status'],'stageIndex':r['stage_index'],'policyVersion':r['policy_version']} for r in rows[:limit]],
            'hasMore':len(rows)>limit}
