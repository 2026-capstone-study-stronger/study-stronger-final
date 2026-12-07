"""python worker.py [--once]. API와 별도 실행; 외부 AI 호출 중 DB 트랜잭션을 유지하지 않는다."""
import argparse
import logging
import threading
import time
from contextlib import contextmanager
from uuid import uuid5
from pathlib import Path

from database import connect_db,DatabaseConfigurationError
from local_study_config import local_study_settings
from processing_storage import claim_job,locked_job,finish_job
from prototype_contracts import AI,ContractError
from prototype_storage import save_transcription,lock_submission
from source_storage import verified_path
from ai_workflow import NS,needs_check,queue_job
from worker_config import worker_settings,load_adapter,make_worker_client
from worker_evaluation_storage import read_latest_item_attempts,save_item_attempt
from worker_images import persist_images
from feedback_contracts import FEEDBACK
from feedback_storage import feedback_source,feedback_exists,save_feedback

log=logging.getLogger(__name__)

def claim_next(c,settings):
    with c.transaction():
        row=c.execute("SELECT * FROM public.processing_jobs WHERE pipeline_version=%s AND "
                      "(status='QUEUED' OR (status='RUNNING' AND lease_expires_at<=clock_timestamp())) "
                      'ORDER BY created_at,id FOR UPDATE SKIP LOCKED LIMIT 1',(AI,)).fetchone()
        if not row:return None
        return claim_job(c,row['owner_id'],row['id'],settings.lease_seconds)

@contextmanager
def heartbeat(job,settings,connection_factory=connect_db,enabled=True):
    stop=threading.Event()
    def renew():
        while not stop.wait(settings.lease_seconds/3):
            try:
                with connection_factory() as c:
                    row=c.execute("UPDATE public.processing_jobs SET lease_expires_at=clock_timestamp()+(%s*interval '1 second'),updated_at=clock_timestamp() "
                                  "WHERE id=%s AND owner_id=%s AND status='RUNNING' AND lease_token=%s AND lease_expires_at>clock_timestamp() RETURNING id",
                                  (settings.lease_seconds,job['id'],job['owner_id'],job['lease_token'])).fetchone()
                    if not row:return
            except Exception:
                # 이후 저장의 locked_job이 만료/탈취된 lease를 반드시 거부한다.
                log.warning('heartbeat unavailable job=%s',job['id'])
    thread=threading.Thread(target=renew,daemon=True) if enabled else None
    if thread:thread.start()
    try:yield
    finally:
        stop.set()
        if thread:thread.join(timeout=6)

def fail_current(c,job,code='WORKER_ERROR',*,rejected=False):
    messages={'PROVIDER_ERROR':'AI 제공자 호출에 실패했습니다. 다시 요청할 수 있습니다.',
              'LLM_OUTPUT_INVALID':'AI 응답 형식을 확인하지 못했습니다. 다시 요청할 수 있습니다.',
              'UNREADABLE':'파일을 읽을 수 없습니다. 선명한 원본을 다시 제출하세요.',
              'NO_HANDWRITING':'학생이 쓴 내용을 찾지 못했습니다.',
              'WORKER_RETRY_LIMIT':'작업 재시도 한도에 도달했습니다.'}
    if code not in messages:code='WORKER_ERROR'
    with c.transaction():
        locked_job(c,job['owner_id'],job['id'],job['lease_token'],job['job_kind'])
        c.execute("UPDATE public.processing_jobs SET status='FAILED',stage=%s,error_code=%s,error_message=%s,"
                  'lease_token=NULL,lease_expires_at=NULL,finished_at=clock_timestamp(),updated_at=clock_timestamp() WHERE id=%s AND owner_id=%s',
                  ('REJECTED' if rejected else None,code,messages.get(code,'AI 처리에 실패했습니다. 서버 작업 설정을 확인하세요.'),job['id'],job['owner_id']))

def transcribe(c,job,adapter,client):
    owner,sid=job['owner_id'],job['submission_id'];settings=local_study_settings()
    rows=c.execute('SELECT f.*,sf.selected_pages FROM public.submission_files sf JOIN public.file_assets f '
                   'ON f.id=sf.file_asset_id AND f.owner_id=sf.owner_id WHERE sf.owner_id=%s AND sf.submission_id=%s ORDER BY sf.file_order',
                   (owner,sid)).fetchall()
    if not rows or any(x['status']!='READY' for x in rows):raise ContractError('source files unavailable')
    files=[{'fileId':str(x['id']),'mimeType':x['mime_type'],'content':verified_path(settings,x).read_bytes(),'pages':x['selected_pages']} for x in rows]
    tid=uuid5(NS,f'transcription:{job["id"]}')
    result=adapter.run_transcription(files,{'submissionId':str(sid),'transcriptionId':str(tid),'evaluationId':str(job['id'])},client=client)
    if not result['ok']:
        failure=result['failure'];fail_current(c,job,failure['error']['errorCode'],rejected=failure['status']=='REJECTED');return
    payload=result['transcription']
    if payload['transcriptionId']!=str(tid) or payload['submissionId']!=str(sid):raise ContractError('transcription identity mismatch')
    images=persist_images(result['pageImages'],payload['pages'])
    with c.transaction():
        sub=lock_submission(c,owner,sid)
        locked_job(c,owner,job['id'],job['lease_token'],'TRANSCRIPTION')
        vid=save_transcription(c,owner,payload,contract_version=AI,job_id=job['id'],lease_token=job['lease_token'])
        for page,key,mime,size,sha in images:
            c.execute('INSERT INTO public.transcription_page_images(owner_id,submission_id,transcription_id,page_no,storage_key,mime_type,byte_size,sha256) '
                      'VALUES(%s,%s,%s,%s,%s,%s,%s,%s)',(owner,sid,tid,page,key,mime,size,sha))
        from learning_ai import enqueue_classification
        enqueue_classification(c,job,vid,payload=result.get('learningContext'),client=client,provenance=result.get('learningContextMeta'))
        finish_job(c,job['id'],owner=owner)
        if not needs_check(payload):
            ver=c.execute('SELECT * FROM public.transcription_versions WHERE id=%s AND owner_id=%s',(vid,owner)).fetchone()
            queue_job(c,owner,sub,job['pipeline_request_id'],'EVALUATION',ver)

def generate_feedback(c,job,tr,item_index,adapter,client,settings):
    """평가 저장 후 선택적으로 첨삭한다. 첨삭 실패는 이미 저장한 평가를 보존한다."""
    if not settings.feedback_enabled:return
    with c.transaction():locked_job(c,job['owner_id'],job['id'],job['lease_token'],'EVALUATION')
    source=feedback_source(c,job['owner_id'],job['id'],item_index)
    if not source:raise ContractError('feedback evaluation source unavailable')
    from learner_model import observe_evaluation
    observe_evaluation(c, job['owner_id'], source['id'])
    if feedback_exists(c,job['owner_id'],source['id']):return
    try:
        from learner_model import feedback_snapshot
        learner_store, learner_params = feedback_snapshot(c, job['owner_id'], source['id'])
        learner_kwargs = ({'learner_store':learner_store,'learner_id':str(job['owner_id']),
                           'learner_params':learner_params} if learner_store else {})
        bank=settings.feedback_bank or Path(__file__).parent/'data/feedback_empty_bank.json'
        result=adapter.run_feedback(tr,[{'itemIndex':item_index,'evaluation':source['api_payload'],'rawOutput':source['raw_output']}],
                                    answer_keys=None,client=client,bank_path=str(bank),
                                    mapping_db=str(settings.feedback_mapping_db) if settings.feedback_mapping_db else None,
                                    **learner_kwargs)
        if result.get('contractVersion')!=FEEDBACK or len(result.get('results',[]))!=1:
            raise ContractError('unsupported feedback response')
        r=result['results'][0]
        if isinstance(r.get('itemIndex'),bool) or r.get('itemIndex')!=item_index or r.get('evaluationId')!=str(source['id']):
            raise ContractError('feedback evaluation identity mismatch')
        if r.get('status') not in ('COMPLETED','SKIPPED'):
            raise ContractError('invalid feedback adapter status')
        payload=r.get('feedback')
        if payload is not None and r.get('needsReview')!=payload.get('needsReview'):
            raise ContractError('feedback review flag mismatch')
        if r['status']=='COMPLETED' and r.get('mode')!=('mock' if settings.mock else 'live'):
            raise ContractError('feedback AI mode mismatch')
        save_feedback(c,job,source,status=r['status'],payload=payload,mode=r.get('mode'))
    except Exception as error:
        log.warning('feedback unavailable job=%s item=%s type=%s',job['id'],item_index,type(error).__name__)
        try:save_feedback(c,job,source,status='FAILED')
        except Exception:
            log.warning('feedback failure not saved job=%s item=%s',job['id'],item_index)


def evaluate(c,job,adapter,client,settings):
    owner,sid=job['owner_id'],job['submission_id']
    ver=c.execute('SELECT api_payload FROM public.transcription_versions WHERE owner_id=%s AND id=%s',
                  (owner,job['transcription_version_id'])).fetchone()
    if not ver:raise ContractError('pinned transcription unavailable')
    tr=ver['api_payload']
    if needs_check(tr):raise ContractError('unresolved student confirmation')
    sub=c.execute('SELECT s.artifact_type,u.code AS unit_code FROM public.artifact_submissions s '
                  'JOIN public.learning_sessions ls ON ls.id=s.session_id AND ls.owner_id=s.owner_id '
                  'LEFT JOIN public.learning_units u ON u.id=ls.unit_id WHERE s.owner_id=%s AND s.id=%s',(owner,sid)).fetchone()
    if not sub:raise ContractError('session unavailable')
    from learning_ai import enqueue_classification
    with c.transaction():
        locked_job(c,owner,job['id'],job['lease_token'],'EVALUATION')
        enqueue_classification(c,job,job['transcription_version_id'],client=client)
    learning_payload,learning_evaluation_id,learning_provenance=None,None,None
    previous={x['itemIndex']:x for x in read_latest_item_attempts(c,owner,job['id'])}
    for idx in range(len(tr['items'])):
        item=previous.get(idx)
        if item:
            if item['status']=='COMPLETED':
                generate_feedback(c,job,tr,idx,adapter,client,settings)
                continue
            fail_current(c,job);return
        # 늦게 돌아온 이전 워커는 다음 AI 호출도 시작하지 않는다.
        with c.transaction():locked_job(c,owner,job['id'],job['lease_token'],'EVALUATION')
        result=adapter.run_evaluation(tr,answer_keys=None,sub_type=sub['artifact_type'],unit_code=sub['unit_code'],
                                     meta={'jobId':str(job['id']),'attempt':1},client=client,only_items=[idx])
        items=result['results']
        if len(items)!=1 or items[0]['itemIndex']!=idx or items[0]['attemptNo']!=1:raise ContractError('adapter item identity mismatch')
        r=items[0]
        if r['status']!=r['evaluation']['status']:raise ContractError('adapter status mismatch')
        if r['status']!='COMPLETED':
            # 실패 JSON 저장·문항 재시도는 후속 범위. 실행 점유만 안전하게 닫는다.
            fail_current(c,job);return
        save_item_attempt(c,owner,job['id'],job['lease_token'],item_index=idx,attempt_no=1,payload=r['evaluation'],raw_output=r.get('rawOutput'))
        if result.get('learningContext') is not None and learning_payload is None:
            learning_payload=result['learningContext']
            learning_provenance=result.get('learningContextMeta')
            from uuid import UUID
            learning_evaluation_id=UUID(r['evaluation']['evaluationId'])
        generate_feedback(c,job,tr,idx,adapter,client,settings)
    with c.transaction():
        locked_job(c,owner,job['id'],job['lease_token'],'EVALUATION')
        items=read_latest_item_attempts(c,owner,job['id'])
        if len(items)!=len(tr['items']) or not items:raise ContractError('incomplete item outcomes')
        if learning_payload is not None:
            enqueue_classification(c,job,job['transcription_version_id'],payload=learning_payload,
                                   client=client,evaluation_id=learning_evaluation_id,provenance=learning_provenance)
        finish_job(c,job['id'],owner=owner)

def run_once(settings=None,adapter=None,client=None,connection_factory=connect_db,*,use_heartbeat=True):
    settings=settings or worker_settings()
    if not settings.enabled:raise DatabaseConfigurationError('AI_WORKER_ENABLED must be true')
    adapter=adapter or load_adapter(settings.repo)
    client=client or make_worker_client(adapter,settings)
    with connection_factory() as c:
        job=claim_next(c,settings)
        if not job:
            from learning_ai import run_learning_once
            if run_learning_once(c,client,settings,connection_factory=connection_factory,use_heartbeat=use_heartbeat):
                return True
            from recall_bank_worker import run_recall_once
            return run_recall_once(c,client,settings,connection_factory=connection_factory,use_heartbeat=use_heartbeat)
        with heartbeat(job,settings,connection_factory,enabled=use_heartbeat):
            try:
                if job['attempt_count']>settings.max_job_claims:fail_current(c,job,'WORKER_RETRY_LIMIT')
                elif job['job_kind']=='TRANSCRIPTION':transcribe(c,job,adapter,client)
                else:evaluate(c,job,adapter,client,settings)
            except Exception as error:
                # 원본 문항/공급자 응답/키를 로그나 공개 오류로 복사하지 않는다.
                log.error('job failed id=%s type=%s',job['id'],type(error).__name__)
                try:fail_current(c,job)
                except Exception:log.warning('job failure not saved id=%s (lease or database unavailable)',job['id'])
    return True

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--once',action='store_true');args=parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    settings=worker_settings();adapter=load_adapter(settings.repo)
    if not settings.enabled:raise SystemExit('AI_WORKER_ENABLED must be true')
    client=make_worker_client(adapter,settings)
    while True:
        worked=run_once(settings,adapter,client)
        if args.once:break
        if not worked:time.sleep(2)

if __name__=='__main__':main()
