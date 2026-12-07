"""내구성 있는 작업 접수/확인/조회. 외부 AI 호출은 worker.py에서만 한다."""
from uuid import UUID,uuid5
from prototype_contracts import AI,digest
from prototype_storage import lock_submission,save_transcription
from source_storage import fail
from worker_evaluation_storage import read_latest_item_attempts
from service_auth import guest_usage
from feedback_storage import attach_feedback

NS=UUID('0c826564-f067-4b77-a7b4-60d29130d490')
ACTIVE=('QUEUED','RUNNING','WAITING_INTEGRATION')

def needs_check(payload):
    return bool(payload.get('checkItems')) or any(x.get('decision')=='ASK' for x in payload.get('finalSelection',[]))

def latest_version(c,owner,sid):
    return c.execute('SELECT v.* FROM public.transcription_versions v JOIN public.transcriptions t ON t.id=v.transcription_id AND t.owner_id=v.owner_id '
                     'WHERE v.owner_id=%s AND v.submission_id=%s AND t.schema_version=%s '
                     'ORDER BY t.version_no DESC,v.version_no DESC LIMIT 1',(owner,sid,AI)).fetchone()

def latest_job(c,owner,sid,request_id=None):
    return c.execute('SELECT * FROM public.processing_jobs WHERE owner_id=%s AND submission_id=%s '
                     'AND pipeline_version=%s '+('AND pipeline_request_id=%s ' if request_id else '')+
                     'ORDER BY created_at DESC,id DESC LIMIT 1',(owner,sid,AI,*([request_id] if request_id else []))).fetchone()

def queue_job(c,owner,sub,request_id,kind,version=None):
    # 호출자는 lock_submission과 transaction을 유지한다.
    old=c.execute('SELECT * FROM public.processing_jobs WHERE owner_id=%s AND pipeline_request_id=%s AND job_kind=%s',
                  (owner,request_id,kind)).fetchone()
    if old:return old
    jid=uuid5(NS,f'{owner}:{request_id}:{kind}')
    return c.execute('INSERT INTO public.processing_jobs(id,owner_id,submission_id,job_kind,client_request_id,input_sha256,'
                     'status,pipeline_version,pipeline_request_id,transcription_id,transcription_version_id,stage) '
                     "VALUES(%s,%s,%s,%s,%s,%s,'QUEUED',%s,%s,%s,%s,%s) RETURNING *",
                     (jid,owner,sub['id'],kind,uuid5(NS,f'client:{jid}'),sub['content_sha256'],AI,request_id,
                      version['transcription_id'] if version else None,version['id'] if version else None,
                      'TRANSCRIBING' if kind=='TRANSCRIPTION' else 'EVALUATING')).fetchone()

def request_evaluation(c,owner,sid,request_id):
    with c.transaction():
        sub=lock_submission(c,owner,sid)
        # 같은 요청 ID를 다른 제출에 쓰는 경쟁도 직렬화한다.
        c.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(f'{owner}:ai-request:{request_id}',))
        old=c.execute('SELECT * FROM public.ai_pipeline_requests WHERE owner_id=%s AND request_id=%s',(owner,request_id)).fetchone()
        if old:
            if old['submission_id']!=sid:fail(409,'IDEMPOTENCY_CONFLICT','같은 요청 ID는 같은 제출에만 사용할 수 있습니다.')
            return workflow_status(c,owner,sid,request_id)
        active=c.execute("SELECT id FROM public.processing_jobs WHERE owner_id=%s AND submission_id=%s AND status IN ('QUEUED','RUNNING','WAITING_INTEGRATION')",
                         (owner,sid)).fetchone()
        if active:fail(409,'JOB_ALREADY_ACTIVE','이미 진행 중인 작업이 있습니다. 상태를 조회하세요.')
        ver=latest_version(c,owner,sid)
        if ver and needs_check(ver['api_payload']):fail(409,'CONFIRMATION_REQUIRED','전사 내용을 먼저 확인하세요.')
        guest_usage(c,owner,'AI_REQUESTS')
        c.execute('INSERT INTO public.ai_pipeline_requests(owner_id,request_id,submission_id) VALUES(%s,%s,%s)',(owner,request_id,sid))
        queue_job(c,owner,sub,request_id,'EVALUATION' if ver else 'TRANSCRIPTION',ver)
        return workflow_status(c,owner,sid)

def confirm(c,owner,sid,body,adapter):
    with c.transaction():
        sub=lock_submission(c,owner,sid)
        current=latest_version(c,owner,sid)
        if not current:fail(409,'TRANSCRIPTION_NOT_READY','전사 결과가 없습니다.')
        sha=digest(body)
        if current['version_no']==body['version']+1 and current['confirmation_sha256'] and current['confirmation_sha256'].strip()==sha:
            return workflow_status(c,owner,sid)
        if current['version_no']!=body['version']:fail(409,'VERSION_CONFLICT','최신 전사 버전을 확인하세요.')
        if not needs_check(current['api_payload']):fail(409,'CONFIRMATION_NOT_REQUIRED','확인 대기 중인 전사가 아닙니다.')
        job=latest_job(c,owner,sid)
        if not job or job['job_kind']!='TRANSCRIPTION' or job['status']!='SUCCEEDED':fail(409,'INVALID_JOB_TRANSITION','전사 완료 후 확인할 수 있습니다.')
        try:
            payload=adapter.apply_confirmation(current['api_payload'],body['edits'],body['answers'])
        except ValueError:fail(422,'INVALID_CONFIRMATION','수정 블록·줄 번호와 문항 번호를 확인하세요.')
        if needs_check(payload):fail(422,'FINAL_ANSWER_REQUIRED','최종 답 확인이 필요한 문항에 응답하세요.')
        vid=save_transcription(c,owner,payload,contract_version=AI)
        c.execute('UPDATE public.transcription_versions SET confirmation_sha256=%s WHERE id=%s AND owner_id=%s',(sha,vid,owner))
        ver=c.execute('SELECT * FROM public.transcription_versions WHERE id=%s AND owner_id=%s',(vid,owner)).fetchone()
        queue_job(c,owner,sub,job['pipeline_request_id'],'EVALUATION',ver)
        return workflow_status(c,owner,sid)

def aggregate(items):
    states={x['status'] for x in items}
    if 'COMPLETED' in states and states-{'COMPLETED'}:return 'NEEDS_REVIEW'
    if 'FAILED' in states:return 'FAILED'
    if 'REJECTED' in states:return 'REJECTED'
    if any((x['result'].get('evaluation') or {}).get('resultStatus')=='NEEDS_REVIEW' for x in items):return 'NEEDS_REVIEW'
    return 'COMPLETED'

def workflow_status(c,owner,sid,request_id=None,*,job=None,items=None):
    job=job or latest_job(c,owner,sid,request_id)
    if not job:return None
    state={'QUEUED':'QUEUED','RUNNING':'PROCESSING','SUCCEEDED':'COMPLETED','FAILED':'FAILED','CANCELLED':'FAILED','WAITING_INTEGRATION':'QUEUED'}[job['status']]
    if job['status']=='FAILED' and job['stage']=='REJECTED':state='REJECTED'
    stage=None
    items=items if items is not None else (read_latest_item_attempts(c,owner,job['id']) if job['job_kind']=='EVALUATION' else [])
    ver=(c.execute('SELECT api_payload FROM public.transcription_versions WHERE owner_id=%s AND id=%s',
                   (owner,job['transcription_version_id'])).fetchone() if job['job_kind']=='EVALUATION' else latest_version(c,owner,sid))
    item_count=len(ver['api_payload']['items']) if ver else None
    if job['status'] in ACTIVE:stage='TRANSCRIBING' if job['job_kind']=='TRANSCRIPTION' else 'EVALUATING'
    elif job['job_kind']=='TRANSCRIPTION' and job['status']=='SUCCEEDED':
        if ver and needs_check(ver['api_payload']):state='WAITING_CONFIRM';stage='WAITING_CONFIRM'
    if job['job_kind']=='EVALUATION':
        if job['status']=='SUCCEEDED':state=aggregate(items)
    error={'errorCode':job['error_code'],'message':job['error_message'] or 'AI 처리에 실패했습니다.'} if job['error_code'] else None
    if error is None and state in ('FAILED','REJECTED'):
        error=next((x['result'].get('error') for x in items if x['status']==state),None)
    return {'submissionId':sid,'jobId':job['id'],'requestId':job['pipeline_request_id'],'status':state,'stage':stage,
            'attemptCount':job['attempt_count'],'createdAt':job['created_at'],'startedAt':job['started_at'],'finishedAt':job['finished_at'],
            'itemCount':item_count,'processedItemCount':len(items),'completedItemCount':sum(x['status']=='COMPLETED' for x in items),
            'error':error}

def workflow_result(c,owner,sid):
    job=latest_job(c,owner,sid)
    if not job:return None
    items=read_latest_item_attempts(c,owner,job['id']) if job['job_kind']=='EVALUATION' else []
    if items:attach_feedback(c,owner,job['id'],items)
    return {**workflow_status(c,owner,sid,job=job,items=items),'contractVersion':AI,'items':items,'reward':{'status':'NOT_APPLIED','totalExp':None}}
