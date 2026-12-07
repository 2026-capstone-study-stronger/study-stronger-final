"""Concept-grounded selection and atomic, owner-scoped recall records."""
from collections import Counter
from typing import Literal
from uuid import UUID,uuid4

from pydantic import Field,StrictInt,model_validator
from psycopg.types.json import Jsonb

from auth_verifier import auth_env
from local_study import StrictModel,request_lock
from recall_bank_grading import grade_rule,review_result
from recall_bank_import import payload_hash
from source_storage import fail

QuestionType=Literal['OX','CHOICE','SHORT','ESSAY']


def require_bank(c):
    if auth_env('RECALL_BANK_ENABLED','false')!='true':
        fail(503,'RECALL_BANK_DISABLED','능동회상 문제은행이 활성화되지 않았습니다.')
    if not c.execute("SELECT to_regclass('public.recall_bank_questions') AS t").fetchone()['t']:
        fail(503,'RECALL_BANK_NOT_INSTALLED','능동회상 DB 준비가 필요합니다.')


def audience():
    value=auth_env('RECALL_BANK_AUDIENCE','production')
    if value not in ('test','production'):
        fail(503,'RECALL_BANK_CONFIG_INVALID','능동회상 공개 환경 설정을 확인하세요.')
    return value


def active_versions(c, *, concepts=None, kind=None):
    where=["q.status='ACTIVE'","v.version=(SELECT max(v2.version) FROM public.recall_bank_versions v2 WHERE v2.question_id=q.id)"]
    params=[]
    if audience()=='production':
        where.append("q.production_public AND v.review_status='TEACHER_APPROVED'")
    if concepts is not None:
        where.append('pc.code=ANY(%s)');params.append(concepts)
    if kind:
        where.append('v.question_type=%s');params.append(kind)
    return c.execute('SELECT v.*,pc.code AS concept_code FROM public.recall_bank_versions v '
        'JOIN public.recall_bank_questions q ON q.id=v.question_id JOIN public.concepts pc ON pc.id=v.concept_id '
        'WHERE '+' AND '.join(where)+' ORDER BY v.question_id',params).fetchall()


def public_question(row):
    q=row['payload']
    return {'questionId':row['question_id'],'questionVersionId':row['id'],'questionVersion':row['version'],
            'course':q['course'],'unitCode':q['unitCode'],'conceptCode':q['conceptCode'],
            'questionType':row['question_type'],'prompt':q['prompt'],'choices':q.get('options',[]),
            'difficulty':row['difficulty'],'difficultySource':row['difficulty_source'],
            'reviewStatus':row['review_status'],'teacherReviewed':row['review_status']=='TEACHER_APPROVED',
            'sourceUrl':f"/api/v1/recall-bank/questions/{row['question_id']}/provenance"}


def scope(c,owner,session_id):
    session=c.execute('SELECT * FROM public.learning_sessions WHERE owner_id=%s AND id=%s',(owner,session_id)).fetchone()
    if not session:fail(404,'SESSION_NOT_FOUND','학습 세션이 없습니다.')
    state_filter=''
    if c.execute("SELECT to_regclass('public.learning_submission_states') AS t").fetchone()['t']:
        state_filter='AND NOT EXISTS(SELECT 1 FROM public.learning_submission_states z WHERE z.owner_id=s.owner_id AND z.submission_id=s.id) '
    rows=c.execute('SELECT DISTINCT ON (s.id,e.item_index) e.api_payload FROM public.artifact_submissions s '
        'JOIN public.evaluation_results e ON e.owner_id=s.owner_id AND e.submission_id=s.id '
        'WHERE s.owner_id=%s AND s.session_id=%s AND e.api_payload IS NOT NULL '
        'AND NOT EXISTS(SELECT 1 FROM public.artifact_submissions replacement WHERE replacement.owner_id=s.owner_id '
        'AND replacement.previous_submission_id=s.id) '
        'AND e.job_id=(SELECT j.id FROM public.processing_jobs j WHERE j.owner_id=s.owner_id '
        "AND j.submission_id=s.id AND j.job_kind='EVALUATION' ORDER BY j.created_at DESC,j.id DESC LIMIT 1) "
        +state_filter+'ORDER BY s.id,e.item_index,e.created_at DESC,e.id DESC',(owner,session_id)).fetchall()
    all_codes,weak=set(),set()
    for row in rows:
        ev=(row['api_payload'] or {}).get('evaluation') or {}
        if ev.get('resultStatus')!='VALID':
            continue
        if ev.get('mainConceptId'):all_codes.add(ev['mainConceptId'])
        for item in [*ev.get('weakConcepts',[]),*ev.get('errors',[])]:
            if item.get('conceptId'):
                all_codes.add(item['conceptId']);weak.add(item['conceptId'])
    # Reuse validated session classification if that optional deployment is installed.
    import importlib.util
    if (c.execute("SELECT to_regclass('public.learning_classifications') AS t").fetchone()['t']
            and importlib.util.find_spec('learning_context')):
        from learning_context import session_scope
        learned=session_scope(c,owner,session_id)
        for concept in learned.get('concepts',[]):
            if concept.get('conceptNamespace')=='SERVICE':
                all_codes.add(concept['conceptCode'])
    catalog=c.execute('SELECT pc.code FROM public.concepts pc JOIN public.learning_units u ON u.id=pc.unit_id '
                      'WHERE pc.code=ANY(%s) AND u.subject_id=%s AND pc.is_active AND u.is_active',
                      (list(all_codes),session['subject_id'])).fetchall()
    allowed={r['code'] for r in catalog}
    return {'sessionId':session_id,'conceptCodes':sorted(allowed),'weakConceptCodes':sorted(weak & allowed),
            'source':'EVALUATION_AND_VALIDATED_SESSION_SCOPE'}


class CreateAttempt(StrictModel):
    clientRequestId:UUID
    sessionId:UUID
    countsByType:dict[QuestionType,StrictInt]=Field(default_factory=lambda:{'OX':1,'SHORT':1,'ESSAY':1})
    prioritizeWeak:bool=True

    @model_validator(mode='after')
    def counts(self):
        if not self.countsByType or any(v<0 for v in self.countsByType.values()) or not 1<=sum(self.countsByType.values())<=10:
            raise ValueError('Select 1 to 10 questions')
        return self


class Answer(StrictModel):
    questionNo:StrictInt=Field(ge=1)
    answer:str=Field(max_length=4000)


class SubmitAnswers(StrictModel):
    answers:list[Answer]=Field(min_length=1,max_length=10)

    @model_validator(mode='after')
    def unique(self):
        if len({a.questionNo for a in self.answers})!=len(self.answers):
            raise ValueError('Duplicate question number')
        return self


def get_attempt(c,owner,attempt_id,*,lock=False):
    row=c.execute('SELECT * FROM public.recall_bank_attempts WHERE owner_id=%s AND id=%s'+(' FOR UPDATE' if lock else ''),
                  (owner,attempt_id)).fetchone()
    if not row:fail(404,'RECALL_NOT_FOUND','회상 기록이 없습니다.')
    return row


def attempt_items(c,owner,attempt_id):
    return c.execute('SELECT i.*,v.question_id,v.version,v.payload,v.question_type,v.concept_id,v.difficulty,v.difficulty_source,v.review_status '
        'FROM public.recall_bank_items i JOIN public.recall_bank_versions v ON v.id=i.question_version_id '
        'WHERE i.owner_id=%s AND i.attempt_id=%s ORDER BY i.question_no',(owner,attempt_id)).fetchall()


def public_attempt(c,row):
    items=attempt_items(c,row['owner_id'],row['id'])
    questions=[]
    for item in items:
        question=public_question({**item,'id':item['question_version_id']})
        grade=c.execute('SELECT result FROM public.recall_bank_grades WHERE owner_id=%s AND item_id=%s AND revision=%s',
                        (row['owner_id'],item['id'],item['current_revision'])).fetchone()
        questions.append({**question,'questionNo':item['question_no'],'itemId':item['id'],
            'priorUserCount':item['prior_user_count'],'priorSessionCount':item['prior_session_count'],
            'answer':item['student_answer'],'answeredAt':item['answered_at'],'gradingStatus':item['grading_status'],
            'result':grade['result'] if grade else None,'gradingRevision':item['current_revision']})
    return {'recallAttemptId':row['id'],'sessionId':row['session_id'],'status':row['status'],
            'createdAt':row['created_at'],'answeredAt':row['submitted_at'],'questions':questions,'bktStatus':'NOT_APPLIED'}


def create_attempt(c,owner,body):
    request_lock(c,'recall-bank',body.clientRequestId,owner=owner)
    sha=payload_hash(body.model_dump(mode='json'))
    old=c.execute('SELECT * FROM public.recall_bank_attempts WHERE owner_id=%s AND client_request_id=%s',
                  (owner,body.clientRequestId)).fetchone()
    if old:
        if old['request_sha256'].strip()!=sha:fail(409,'RECALL_REQUEST_CONFLICT','같은 요청 ID에는 같은 출제 조건을 사용하세요.')
        return {**public_attempt(c,old),'reused':True}
    # Serialize selections in the same session so duplicate counters are accurate.
    c.execute('SELECT id FROM public.learning_sessions WHERE owner_id=%s AND id=%s FOR UPDATE',(owner,body.sessionId))
    context=scope(c,owner,body.sessionId)
    if not context['conceptCodes']:
        fail(409,'LEARNING_CONTEXT_NOT_READY','평가에서 확인된 학습 개념이 필요합니다.')
    candidates=active_versions(c,concepts=context['conceptCodes'])
    history=c.execute('SELECT v.question_id,count(*) AS user_count,'
        'count(*) FILTER(WHERE a.session_id=%s) AS session_count '
        'FROM public.recall_bank_items i JOIN public.recall_bank_versions v ON v.id=i.question_version_id '
        'JOIN public.recall_bank_attempts a ON a.id=i.attempt_id AND a.owner_id=i.owner_id '
        'WHERE i.owner_id=%s GROUP BY v.question_id',(body.sessionId,owner)).fetchall()
    prior={r['question_id']:r for r in history}
    coverage=Counter();selected=[]
    for kind,count in sorted(body.countsByType.items()):
        pool=[q for q in candidates if q['question_type']==kind]
        if len(pool)<count:fail(409,'RECALL_SOURCE_UNAVAILABLE','요청한 개념·유형의 문항이 부족합니다.')
        for _ in range(count):
            def order(q):
                old=prior.get(q['question_id'],{})
                return (old.get('session_count',0),q['concept_code'] not in context['weakConceptCodes'] if body.prioritizeWeak else False,
                        old.get('user_count',0),coverage[q['concept_code']],q['question_id'])
            chosen=min(pool,key=order);pool.remove(chosen);selected.append(chosen);coverage[chosen['concept_code']]+=1
    attempt=c.execute('INSERT INTO public.recall_bank_attempts(owner_id,session_id,client_request_id,request_sha256,selection_context) '
        'VALUES(%s,%s,%s,%s,%s) RETURNING *',(owner,body.sessionId,body.clientRequestId,sha,Jsonb(context, dumps=_json_dumps))).fetchone()
    for no,q in enumerate(selected,1):
        old=prior.get(q['question_id'],{})
        c.execute('INSERT INTO public.recall_bank_items(owner_id,attempt_id,question_no,question_version_id,prior_user_count,prior_session_count) '
                  'VALUES(%s,%s,%s,%s,%s,%s)',(owner,attempt['id'],no,q['id'],old.get('user_count',0),old.get('session_count',0)))
    return {**public_attempt(c,attempt),'reused':False}


def _json_dumps(value):
    import json
    from fastapi.encoders import jsonable_encoder
    return json.dumps(jsonable_encoder(value),ensure_ascii=False,allow_nan=False)


def update_attempt_status(c,owner,attempt_id):
    c.execute("UPDATE public.recall_bank_attempts a SET status=CASE "
        "WHEN EXISTS(SELECT 1 FROM public.recall_bank_items i WHERE i.attempt_id=a.id AND i.grading_status IN ('QUEUED','RUNNING')) THEN 'GRADING' "
        "WHEN EXISTS(SELECT 1 FROM public.recall_bank_items i WHERE i.attempt_id=a.id AND i.grading_status='NEEDS_REVIEW') THEN 'NEEDS_REVIEW' "
        "ELSE 'COMPLETED' END WHERE a.owner_id=%s AND a.id=%s",(owner,attempt_id))


def save_grade(c,item,result):
    revision=item['current_revision']+1
    result={**result,'eventKey':f"recall:{item['id']}:{item['payload']['conceptCode']}",'gradingRevision':revision}
    c.execute('INSERT INTO public.recall_bank_grades(owner_id,item_id,revision,verdict,score,max_score,semantic_similarity,feedback,'
        'grading_method,grading_model,rubric_version,grading_confidence,needs_review,result) VALUES('+','.join(['%s']*14)+')',
        (item['owner_id'],item['id'],revision,result['verdict'],result['score'],result['maxScore'],result.get('semanticSimilarity'),
         Jsonb(result['feedback']),result['gradingMethod'],result.get('gradingModel'),result['rubricVersion'],
         result.get('gradingConfidence'),result['needsReview'],Jsonb(result)))
    c.execute('UPDATE public.recall_bank_items SET current_revision=%s,grading_status=%s,lease_token=NULL,lease_expires_at=NULL '
        'WHERE owner_id=%s AND id=%s',(revision,'NEEDS_REVIEW' if result['needsReview'] else 'COMPLETED',item['owner_id'],item['id']))
    observation=None if result['needsReview'] else result['score']/result['maxScore']
    c.execute('INSERT INTO public.recall_bank_observations(owner_id,item_id,concept_id,event_key,revision,observation_value) '
        'VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(owner_id,event_key) DO UPDATE SET revision=EXCLUDED.revision,'
        'observation_value=EXCLUDED.observation_value,updated_at=clock_timestamp()',
        (item['owner_id'],item['id'],item['concept_id'],result['eventKey'],revision,observation))


def submit_answers(c,owner,attempt_id,body):
    row=get_attempt(c,owner,attempt_id,lock=True)
    items=attempt_items(c,owner,attempt_id)
    incoming={a.questionNo:a.answer for a in body.answers}
    if set(incoming)!={i['question_no'] for i in items}:
        fail(400,'RECALL_ANSWERS_MISMATCH','모든 문항의 답안을 한 번씩 제출하세요. 빈 답안은 빈 문자열로 보낼 수 있습니다.')
    if row['status']!='READY':
        if incoming!={i['question_no']:i['student_answer'] for i in items}:
            fail(409,'RECALL_ALREADY_SUBMITTED','이미 확정된 답안입니다.')
        return {**public_attempt(c,row),'reused':True}
    for item in items:
        answer=incoming[item['question_no']]
        if item['question_type'] in ('OX','CHOICE') and answer.strip() and answer.strip() not in {o['id'] for o in item['payload']['options']}:
            fail(400,'INVALID_CHOICE_ID','제공된 보기 ID를 선택하세요.')
    from worker_config import worker_settings
    settings=worker_settings()
    for item in items:
        answer=incoming[item['question_no']]
        c.execute('UPDATE public.recall_bank_items SET student_answer=%s,answered_at=clock_timestamp() WHERE owner_id=%s AND id=%s',
                  (answer,owner,item['id']))
        if item['question_type']=='ESSAY' and answer.strip():
            if settings.enabled and not settings.mock and settings.key:
                from service_auth import guest_usage
                guest_usage(c,owner,'AI_REQUESTS')
                c.execute("UPDATE public.recall_bank_items SET grading_status='QUEUED' WHERE owner_id=%s AND id=%s",(owner,item['id']))
            else:
                save_grade(c,item,review_result(item['payload'],'AI_NOT_CONFIGURED'))
        else:
            save_grade(c,item,grade_rule(item['payload'],answer))
    c.execute('UPDATE public.recall_bank_attempts SET submitted_at=clock_timestamp() WHERE owner_id=%s AND id=%s',(owner,attempt_id))
    update_attempt_status(c,owner,attempt_id)
    return {**public_attempt(c,get_attempt(c,owner,attempt_id)),'reused':False}
