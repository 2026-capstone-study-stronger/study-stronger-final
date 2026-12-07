"""신뢰된 평가 워커의 문항별 시도 저장. 공개 HTTP 결과 입력 경로가 아니다."""

from uuid import UUID, uuid5
from psycopg.types.json import Jsonb

from processing_storage import locked_job
from prototype_contracts import AI, ContractError, digest, public_evaluation, validate
from prototype_storage import concept, uid
from evaluation_errors import FAILURE_MESSAGES

EVALUATION_NAMESPACE=UUID('6f1c3a52-1d0b-4c55-9d3e-0a7b2f9c1e11')


def _number(value, name, minimum):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ContractError(f'{name} must be an integer >= {minimum}')
    return value


def evaluation_id_for_attempt(job_id,item_index,attempt_no):
    """AI 어댑터와 같은 UUIDv5. 같은 작업·문항·시도는 항상 같은 ID다."""
    job_id=uid(job_id)
    item_index=_number(item_index,'item_index',0)
    attempt_no=_number(attempt_no,'attempt_no',1)
    return uuid5(EVALUATION_NAMESPACE,f'{job_id}:{attempt_no}:{item_index}')


def save_item_attempt(connection, owner_id, job_id, lease_token, *, item_index,
                      attempt_no, payload, raw_output=None):
    """문항별 성공·실패를 유효한 lease에 원자적으로 기록한다.

    attempt_no는 해당 작업의 해당 문항에서 저장된 평가 시도 번호다. 워커 lease
    획득 횟수(processing_jobs.attempt_count)와 별개다. 같은 작업 내 문항 재시도는
    후속 범위다. 동일 시도의 동일 결과는 재사용하고 내용이 다르면 거부한다.
    """
    item_index=_number(item_index,'item_index',0)
    attempt_no=_number(attempt_no,'attempt_no',1)
    owner_id,job_id,lease_token=map(uid,(owner_id,job_id,lease_token))
    validate('evaluation',payload,contract_version=AI)
    status=payload['status']
    if status not in ('COMPLETED', 'FAILED', 'REJECTED'):
        raise ContractError('evaluation attempt requires a terminal status')
    if status=='COMPLETED':
        ev=payload['evaluation']
        if ev['itemIndex']!=item_index:raise ContractError('itemIndex does not match attempt key')
        if raw_output is None:raise ContractError('completed result requires LLM raw output')
        validate('llm',raw_output,contract_version=AI)
    else:
        if raw_output is not None:raise ContractError('failed result cannot include LLM raw output')
        code=payload['error'].get('errorCode')
        if code not in FAILURE_MESSAGES:raise ContractError('invalid evaluation error code')
        payload={**payload,'error':{'errorCode':code,'message':FAILURE_MESSAGES[code]}}
    eid=uid(payload['evaluationId'])
    if eid!=evaluation_id_for_attempt(job_id,item_index,attempt_no):
        raise ContractError('evaluationId does not match job/item/attempt')
    sha=digest({'payload':payload,'rawOutput':raw_output})

    with connection.transaction():
        job=locked_job(connection,owner_id,job_id,lease_token,'EVALUATION')
        if job['submission_id']!=uid(payload['submissionId']):
            raise ContractError('submission does not match evaluation job')
        if not job['transcription_id'] or not job['transcription_version_id']:
            raise ContractError('evaluation job must pin a transcription version')
        ver=connection.execute(
            'SELECT id,version_no,api_payload FROM public.transcription_versions '
            "WHERE owner_id=%s AND submission_id=%s AND transcription_id=%s AND id=%s AND status='COMPLETED'",
            (owner_id,job['submission_id'],job['transcription_id'],job['transcription_version_id'])).fetchone()
        if not ver:raise ContractError('pinned transcription version not found')
        items=ver['api_payload'].get('items',[])
        if item_index>=len(items):raise ContractError('itemIndex not present in pinned transcription')
        old=connection.execute(
            'SELECT evaluation_id,result_id,status,payload_sha256 FROM public.evaluation_job_outcomes '
            'WHERE owner_id=%s AND job_id=%s AND item_index=%s AND attempt_no=%s',
            (owner_id,job_id,item_index,attempt_no)).fetchone()
        if old:
            if old['payload_sha256'].strip()!=sha or old['evaluation_id']!=eid:
                raise ContractError('ATTEMPT_CONFLICT: same attempt has different content')
            if status=='COMPLETED':
                from learner_model import observe_evaluation
                observe_evaluation(connection, owner_id, eid)
            return {'evaluationId':eid,'itemIndex':item_index,'attemptNo':attempt_no,
                    'status':old['status'],'reused':True}
        previous=connection.execute(
            'SELECT attempt_no,status FROM public.evaluation_job_outcomes '
            'WHERE owner_id=%s AND job_id=%s AND item_index=%s ORDER BY attempt_no DESC LIMIT 1',
            (owner_id,job_id,item_index)).fetchone()
        if previous:raise ContractError('ATTEMPT_NOT_RETRYABLE: item retries are deferred')
        if attempt_no!=1:raise ContractError('ATTEMPT_SEQUENCE: first item attempt must be 1')

        if status=='COMPLETED':
            _save_completed(connection,owner_id,job,job_id,item_index,attempt_no,
                            payload,raw_output,sha,ver)
        connection.execute(
            'INSERT INTO public.evaluation_job_outcomes(owner_id,submission_id,job_id,evaluation_id,result_id,'
            'status,api_payload,payload_sha256,item_index,attempt_no) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
            (owner_id,job['submission_id'],job_id,eid,eid if status=='COMPLETED' else None,
             status,Jsonb(payload),sha,item_index,attempt_no))
        if status=='COMPLETED':
            from learner_model import observe_evaluation
            observe_evaluation(connection, owner_id, eid)
        return {'evaluationId':eid,'itemIndex':item_index,'attemptNo':attempt_no,
                'status':status,'reused':False}


def _save_completed(c,owner,job,job_id,item_index,attempt_no,payload,raw_output,sha,ver):
    e=payload['evaluation']; submission_id=job['submission_id']; eid=uid(payload['evaluationId'])
    transcription_id=uid(e['transcriptionId']) if e.get('transcriptionId') else None
    if not transcription_id or job['transcription_id']!=transcription_id:
        raise ContractError('evaluation job must reference the same transcription')
    if ver['version_no']!=e['transcriptionVersion']:
        raise ContractError('evaluation must use the pinned transcription version')
    items=ver['api_payload'].get('items',[])
    if e.get('itemLabel')!=items[item_index].get('itemLabel'):
        raise ContractError('itemLabel does not match transcription item')
    block_ids=set()
    for part in e['criteria']+e['errors']:block_ids.update(part.get('evidenceBlockIds',[]))
    for part in e.get('uncertainty',[]):block_ids.update(part.get('blockIds',[]))
    # 여러 문항이 같은 지문을 공유할 수 있다. 근거는 선택한 전사 버전에 존재해야 한다.
    known={r['block_key'] for r in c.execute(
        'SELECT block_key FROM public.transcription_blocks WHERE owner_id=%s AND version_id=%s',
        (owner,ver['id'])).fetchall()}
    if block_ids-known:raise ContractError('evidence block is not in the evaluated transcription')
    codes={x['conceptId'] for x in e['weakConcepts']+e['errors'] if x.get('conceptId')}
    if e.get('mainConceptId'):codes.add(e['mainConceptId'])
    concept_ids={code:concept(c,code) for code in codes}
    c.execute(
        'INSERT INTO public.evaluation_results(id,owner_id,submission_id,job_id,transcription_id,status,'
        'score_scale,score_breakdown,feedback,raw_output,payload_sha256,normalized_score,completed_at,'
        'contract_version,api_payload,transcription_version_id,score_value,grade,grade_capped,feedback_text,'
        'next_direction,evaluator_version,rubric_version,method,is_provisional,model_identifier,uncertainty,'
        'item_index,item_label,attempt_no,feedback_summary,applied_rules,review_reasons,method_scope,main_concept_id) '
        'VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
        (eid,owner,submission_id,job_id,transcription_id,e['resultStatus'],e['scoreScale'],Jsonb(e['criteria']),
         Jsonb(e['feedbackDetail']),Jsonb(raw_output),sha,e['normalizedScore'],payload['completedAt'],AI,
         Jsonb(payload),ver['id'],e['score'],e['grade'],e['gradeCapped'],e['feedback'],e['nextDirection'],
         e['evaluatorVersion'],e['rubricVersion'],e['method'],e.get('isProvisional'),e.get('modelIdentifier'),
         Jsonb(e.get('uncertainty',[])),item_index,e.get('itemLabel'),attempt_no,Jsonb(e['feedbackSummary']),
         Jsonb(e.get('appliedRules',[])),Jsonb(e.get('reviewReasons',[])),e.get('methodScope'),
         concept_ids.get(e.get('mainConceptId'))))
    for x in e['criteria']:
        c.execute('INSERT INTO public.evaluation_criteria(owner_id,evaluation_id,criterion_id,label,score,level,grade,in_overall,rationale,evidence_block_ids) '
                  'VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                  (owner,eid,x['criterionId'],x['label'],x['score'],x['level'],x['grade'],x.get('inOverall'),x['rationale'],Jsonb(x.get('evidenceBlockIds',[]))))
    for i,x in enumerate(e['errors'],1):
        c.execute('INSERT INTO public.evaluation_errors(owner_id,evaluation_id,error_no,error_type,description,item_label,concept_id,evidence_block_ids) '
                  'VALUES(%s,%s,%s,%s,%s,%s,%s,%s)',
                  (owner,eid,i,x['type'],x['description'],x.get('itemLabel'),concept_ids.get(x.get('conceptId')),Jsonb(x.get('evidenceBlockIds',[]))))
    for x in e['weakConcepts']:
        c.execute('INSERT INTO public.evaluation_result_concepts(owner_id,evaluation_id,concept_id,name_snapshot,reason,priority,mastery_score) '
                  'VALUES(%s,%s,%s,%s,%s,%s,%s)',
                  (owner,eid,concept_ids[x['conceptId']],x['name'],x['reason'],x['priority'],x.get('masteryScore')))
    for block in sorted(block_ids):
        c.execute('INSERT INTO public.evaluation_evidence(owner_id,evaluation_id,version_id,block_key) VALUES(%s,%s,%s,%s)',
                  (owner,eid,ver['id'],block))
    for i,question in enumerate(e.get('recommendedQuestionIds',[]),1):
        c.execute('INSERT INTO public.evaluation_recommendations(owner_id,evaluation_id,question_id,position_no) VALUES(%s,%s,%s,%s)',
                  (owner,eid,uid(question),i))


def read_latest_item_attempts(connection,owner_id,job_id):
    """한 평가 작업에서 각 문항의 마지막으로 저장된 시도(실패 포함)를 반환한다."""
    owner_id,job_id=map(uid,(owner_id,job_id))
    job=connection.execute('SELECT id FROM public.processing_jobs WHERE owner_id=%s AND id=%s AND job_kind=%s',
                           (owner_id,job_id,'EVALUATION')).fetchone()
    if not job:raise ContractError('evaluation job not found for owner')
    rows=connection.execute(
        'SELECT DISTINCT ON (item_index) item_index,attempt_no,status,api_payload '
        'FROM public.evaluation_job_outcomes WHERE owner_id=%s AND job_id=%s AND item_index IS NOT NULL '
        'ORDER BY item_index,attempt_no DESC', (owner_id,job_id)).fetchall()
    return [{'itemIndex':r['item_index'],'attemptNo':r['attempt_no'],'status':r['status'],
             'result':public_evaluation(r['api_payload'])} for r in rows]
