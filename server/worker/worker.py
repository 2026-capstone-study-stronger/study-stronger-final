"""python worker.py [--once]. API와 별도 실행; 외부 AI 호출 중 DB 트랜잭션을 유지하지 않는다."""
import argparse
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from uuid import UUID, uuid4, uuid5
from pathlib import Path

from database import connect_db,DatabaseConfigurationError
from local_study_config import local_study_settings
from processing_storage import locked_job,finish_job
from prototype_contracts import AI,ContractError
from prototype_storage import save_transcription,lock_submission
from source_storage import read_verified_source
from ai_workflow import NS,needs_check,queue_job
from worker_config import AI_REVISION,worker_settings,load_adapter,make_worker_client
from worker_page_control import PageCheckpoint
from worker_evaluation_storage import evaluation_id_for_attempt,read_latest_item_attempts,save_item_attempt
from evaluation_errors import FAILURE_MESSAGES
from worker_images import persist_images
from feedback_contracts import FEEDBACK
from feedback_storage import feedback_source,feedback_exists,save_feedback
from worker_runtime import emit_timing,timed_stage

log=logging.getLogger(__name__)

MAX_ITEMS_PER_SUBMISSION = 4
MAX_RUNNING_EVALUATIONS = 2

def claim_next(c, settings):
    if not 1 <= settings.lease_seconds <= 3600:
        raise ValueError('invalid lease_seconds')
    started = time.perf_counter()
    with c.transaction():
        # A separate statement gives the capacity check a fresh snapshot once
        # the lock is granted. Candidate selection and lease update share one query.
        c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", ('ai-evaluation-capacity',))
        row = c.execute(
            """
            WITH candidate AS (
                SELECT id,owner_id FROM public.processing_jobs
                WHERE pipeline_version=%s AND
                      (status='QUEUED' OR (status='RUNNING' AND lease_expires_at<=clock_timestamp()))
                      AND (job_kind<>'EVALUATION' OR (
                          SELECT count(*) FROM public.processing_jobs
                          WHERE pipeline_version=%s AND job_kind='EVALUATION'
                                AND status='RUNNING' AND lease_expires_at>clock_timestamp()
                      )<%s)
                      AND (job_kind<>'TRANSCRIPTION' OR (
                          SELECT count(*) FROM public.processing_jobs
                          WHERE pipeline_version=%s AND job_kind='TRANSCRIPTION'
                                AND status='RUNNING' AND lease_expires_at>clock_timestamp()
                      )<%s)
                ORDER BY created_at,id LIMIT 1 FOR UPDATE SKIP LOCKED
            )
            UPDATE public.processing_jobs AS j SET
                status='RUNNING',attempt_count=j.attempt_count+1,lease_token=%s,
                lease_expires_at=clock_timestamp()+(%s*interval '1 second'),
                started_at=COALESCE(j.started_at,clock_timestamp()),updated_at=clock_timestamp()
            FROM candidate WHERE j.id=candidate.id AND j.owner_id=candidate.owner_id
            RETURNING j.*,clock_timestamp() AS claimed_at
            """,
            (AI, AI, MAX_RUNNING_EVALUATIONS, AI, settings.transcription_jobs, uuid4(), settings.lease_seconds),
        ).fetchone()
    if row:
        emit_timing('queue_claim', time.perf_counter()-started, job=row)
    return row


@contextmanager
def heartbeat(job,settings,connection_factory=connect_db,enabled=True):
    stop=threading.Event()
    lost=threading.Event()
    def renew():
        while not stop.wait(settings.lease_seconds/3):
            try:
                with connection_factory() as c:
                    row=c.execute("UPDATE public.processing_jobs SET lease_expires_at=clock_timestamp()+(%s*interval '1 second'),updated_at=clock_timestamp() "
                                  "WHERE id=%s AND owner_id=%s AND status='RUNNING' AND lease_token=%s AND lease_expires_at>clock_timestamp() RETURNING id",
                                  (settings.lease_seconds,job['id'],job['owner_id'],job['lease_token'])).fetchone()
                    if not row:
                        lost.set()
                        return
            except Exception:
                # 이후 저장의 locked_job이 만료/탈취된 lease를 반드시 거부한다.
                log.warning('heartbeat unavailable job=%s',job['id'])
                if job['job_kind']=='TRANSCRIPTION':
                    lost.set()
                    return
    thread=threading.Thread(target=renew,daemon=True) if enabled else None
    if thread:thread.start()
    try:yield lost
    finally:
        stop.set()
        if thread:thread.join(timeout=6)

def fail_current(c,job,code='WORKER_ERROR',*,rejected=False):
    messages=FAILURE_MESSAGES
    if code not in messages:code='WORKER_ERROR'
    with c.transaction():
        locked_job(c,job['owner_id'],job['id'],job['lease_token'],job['job_kind'])
        c.execute("UPDATE public.processing_jobs SET status='FAILED',stage=%s,error_code=%s,error_message=%s,"
                  'lease_token=NULL,lease_expires_at=NULL,finished_at=clock_timestamp(),updated_at=clock_timestamp() WHERE id=%s AND owner_id=%s',
                  ('REJECTED' if rejected else None,code,messages.get(code,'AI 처리에 실패했습니다. 서버 작업 설정을 확인하세요.'),job['id'],job['owner_id']))

def transcribe(c,job,adapter,client,*,cancel=None):
    owner,sid=job['owner_id'],job['submission_id'];settings=local_study_settings()
    rows=c.execute('SELECT f.*,sf.selected_pages FROM public.submission_files sf JOIN public.file_assets f '
                   'ON f.id=sf.file_asset_id AND f.owner_id=sf.owner_id WHERE sf.owner_id=%s AND sf.submission_id=%s ORDER BY sf.file_order',
                   (owner,sid)).fetchall()
    if not rows or any(x['status']!='READY' for x in rows):raise ContractError('source files unavailable')
    with timed_stage('source_read',job=job):
        files=[{'fileId':str(x['id']),'mimeType':x['mime_type'],'content':read_verified_source(settings,x),'pages':x['selected_pages']} for x in rows]
    tid=uuid5(NS,f'transcription:{job["id"]}')
    meta = {'submissionId':str(sid),'transcriptionId':str(tid),'evaluationId':str(job['id'])}
    checkpoint = None
    if hasattr(adapter, 'TranscriptionOptions'):
        checkpoint = PageCheckpoint(c, job, AI_REVISION)
        meta.update(cancel=cancel, checkpoint=checkpoint)
    with timed_stage('transcription_adapter',job=job):
        result=adapter.run_transcription(files,meta,client=client)
    if not result['ok']:
        failure=result['failure'];fail_current(c,job,failure['error']['errorCode'],rejected=failure['status']=='REJECTED');return
    payload=result['transcription']
    metrics=result.get('metrics',{})
    for stage in ('load_s','render_s','preprocess_s','parallel_s','merge_s'):
        if stage in metrics:emit_timing('transcription_'+stage[:-2],metrics[stage],job=job)
    for page in metrics.get('pages',[]):
        emit_timing('transcription_page',page['seconds'],job=job,page=page['page'],attempts=page['attempts'],
                    reviewed=page['reviewed'],qualitySeconds=page['quality_s'],outcome=page['status'])
    if payload['transcriptionId']!=str(tid) or payload['submissionId']!=str(sid):raise ContractError('transcription identity mismatch')
    with timed_stage('page_image_save',job=job):
        images=persist_images(result['pageImages'],payload['pages'])
    with timed_stage('transcription_save',job=job),c.transaction():
        sub=lock_submission(c,owner,sid)
        locked_job(c,owner,job['id'],job['lease_token'],'TRANSCRIPTION')
        vid=save_transcription(c,owner,payload,contract_version=AI,job_id=job['id'],lease_token=job['lease_token'])
        for page,key,mime,size,sha in images:
            c.execute('INSERT INTO public.transcription_page_images(owner_id,submission_id,transcription_id,page_no,storage_key,mime_type,byte_size,sha256) '
                      'VALUES(%s,%s,%s,%s,%s,%s,%s,%s)',(owner,sid,tid,page,key,mime,size,sha))
        from learning_ai import enqueue_classification
        enqueue_classification(c,job,vid,payload=result.get('learningContext'),client=client,provenance=result.get('learningContextMeta'))
        finish_job(c,job['id'],owner=owner)
        if checkpoint is not None:
            checkpoint.clear()
        if not needs_check(payload):
            ver=c.execute('SELECT * FROM public.transcription_versions WHERE id=%s AND owner_id=%s',(vid,owner)).fetchone()
            queue_job(c,owner,sub,job['pipeline_request_id'],'EVALUATION',ver)

def generate_feedback(c,job,tr,item_index,adapter,client,settings,*,database_lock=None,prepared_feedback=None):
    """평가 저장 후 선택적으로 첨삭한다. 첨삭 실패는 이미 저장한 평가를 보존한다."""
    if not settings.feedback_enabled:return
    guard = database_lock if database_lock is not None else nullcontext()
    with guard:
        with c.transaction():locked_job(c,job['owner_id'],job['id'],job['lease_token'],'EVALUATION')
        source=feedback_source(c,job['owner_id'],job['id'],item_index)
        if not source:raise ContractError('feedback evaluation source unavailable')
        from learner_model import observe_evaluation
        observe_evaluation(c, job['owner_id'], source['id'])
        if feedback_exists(c,job['owner_id'],source['id']):return
    try:
        result = prepared_feedback
        if result is None:
            from learner_model import feedback_snapshot
            with guard:
                learner_store, learner_params = feedback_snapshot(c, job['owner_id'], source['id'])
            learner_kwargs = ({'learner_store':learner_store,'learner_id':str(job['owner_id']),
                               'learner_params':learner_params} if learner_store else {})
            bank=settings.feedback_bank or Path(__file__).parent/'data/feedback_empty_bank.json'
            with timed_stage('feedback_adapter',job=job,item_index=item_index):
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
        with guard:
            save_feedback(c,job,source,status=r['status'],payload=payload,mode=r.get('mode'))
    except Exception as error:
        log.warning('feedback unavailable job=%s item=%s type=%s',job['id'],item_index,type(error).__name__)
        try:
            with guard:save_feedback(c,job,source,status='FAILED')
        except Exception:
            log.warning('feedback failure not saved job=%s item=%s',job['id'],item_index)


def invalid_item_result(job, item_index):
    return {
        'submissionId': str(job['submission_id']),
        'evaluationId': str(evaluation_id_for_attempt(job['id'], item_index, 1)),
        'status': 'FAILED',
        'evaluation': None,
        'error': {'errorCode': 'LLM_OUTPUT_INVALID', 'message': FAILURE_MESSAGES['LLM_OUTPUT_INVALID']},
    }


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
    previous={x['itemIndex']:x for x in read_latest_item_attempts(c,owner,job['id'])}
    # Psycopg connections share transaction state across threads. Keep all
    # access to this connection serialized, including BKT observations.
    database_lock = threading.Lock()

    def evaluate_item(idx):
        item = previous.get(idx)
        if item is not None:
            if item['status'] == 'COMPLETED':
                generate_feedback(c,job,tr,idx,adapter,client,settings,database_lock=database_lock)
            return None

        with database_lock, c.transaction():
            locked_job(c,owner,job['id'],job['lease_token'],'EVALUATION')
        prepared_feedback = None
        evaluation_kwargs = dict(answer_keys=None, sub_type=sub['artifact_type'], unit_code=sub['unit_code'],
                                 meta={'jobId': str(job['id']), 'attempt': 1}, client=client, only_items=[idx])
        try:
            with timed_stage('evaluation_adapter', job=job, item_index=idx):
                result = None
                vote = getattr(adapter, 'run_evaluation_and_feedback', None)
                if callable(vote) and settings.feedback_enabled and settings.grading_votes_enabled:
                    try:
                        from learner_model import feedback_snapshot
                        with database_lock:
                            learner_store, learner_params = feedback_snapshot(c, owner)
                        bank = settings.feedback_bank or Path(__file__).parent / 'data/feedback_empty_bank.json'
                        voted = vote(tr, **evaluation_kwargs, bank_path=str(bank),
                                     mapping_db=str(settings.feedback_mapping_db) if settings.feedback_mapping_db else None,
                                     learner_store=learner_store, learner_id=str(owner), learner_params=learner_params)
                        result = voted['evaluation']
                        prepared_feedback = voted['feedback']
                    except Exception as error:
                        log.warning('grading vote unavailable job=%s item=%s type=%s',
                                    job['id'], idx, type(error).__name__)
                if result is None:
                    result = adapter.run_evaluation(tr, **evaluation_kwargs)
            items=result['results']
            if len(items)!=1 or type(items[0]['itemIndex']) is not int or items[0]['itemIndex']!=idx:
                raise ContractError('adapter item identity mismatch')
            item=items[0]
            if type(item['attemptNo']) is not int or item['attemptNo']!=1:
                raise ContractError('adapter attempt identity mismatch')
            payload=item['evaluation']
            if item['status']!=payload['status']:
                raise ContractError('adapter status mismatch')
            raw_output=item.get('rawOutput') if payload['status']=='COMPLETED' else None
        except Exception as error:
            log.warning('evaluation unavailable job=%s item=%s type=%s',job['id'],idx,type(error).__name__)
            result, payload, raw_output = {}, invalid_item_result(job,idx), None

        with database_lock, timed_stage('evaluation_save',job=job,item_index=idx):
            try:
                save_item_attempt(c,owner,job['id'],job['lease_token'],item_index=idx,attempt_no=1,
                                  payload=payload,raw_output=raw_output)
            except ContractError:
                # The invalid payload was rejected before commit. Save a public
                # failure for this item using the expected job/item identity.
                payload=invalid_item_result(job,idx)
                save_item_attempt(c,owner,job['id'],job['lease_token'],item_index=idx,attempt_no=1,payload=payload)

        if payload['status']!='COMPLETED':
            log.warning('evaluation outcome job=%s item=%s status=%s code=%s',
                        job['id'],idx,payload['status'],payload['error']['errorCode'])
            return None

        generate_feedback(c,job,tr,idx,adapter,client,settings,database_lock=database_lock,
                          prepared_feedback=prepared_feedback)
        if result.get('learningContext') is not None:
            return result['learningContext'], UUID(payload['evaluationId']), result.get('learningContextMeta')
        return None

    # Each thread commits its item before requesting feedback so polling readers
    # can see the result while other items are still running.
    with ThreadPoolExecutor(max_workers=MAX_ITEMS_PER_SUBMISSION) as pool:
        classifications = list(pool.map(evaluate_item, range(len(tr['items']))))
    classification = next((value for value in classifications if value is not None), None)
    with c.transaction():
        locked_job(c,owner,job['id'],job['lease_token'],'EVALUATION')
        items=read_latest_item_attempts(c,owner,job['id'])
        if len(items)!=len(tr['items']) or not items:raise ContractError('incomplete item outcomes')
        if classification is not None:
            payload, evaluation_id, provenance = classification
            enqueue_classification(c,job,job['transcription_version_id'],payload=payload,
                                   client=client,evaluation_id=evaluation_id,provenance=provenance)
        finish_job(c,job['id'],owner=owner)

def run_background(c,client,settings,connection_factory,use_heartbeat):
    from learning_ai import run_learning_once
    if run_learning_once(c,client,settings,connection_factory=connection_factory,use_heartbeat=use_heartbeat):
        return True
    from recall_bank_worker import run_recall_once
    return run_recall_once(c,client,settings,connection_factory=connection_factory,use_heartbeat=use_heartbeat)


def run_once(settings=None,adapter=None,client=None,connection_factory=connect_db,*,use_heartbeat=True,
             queue='all',connection=None):
    settings=settings or worker_settings()
    if not settings.enabled:raise DatabaseConfigurationError('AI_WORKER_ENABLED must be true')
    if queue not in ('all','pipeline','background'):raise ValueError('invalid worker queue')
    adapter=adapter or load_adapter(settings.repo)
    client=client or make_worker_client(adapter,settings)
    # A supplied autocommit connection belongs to the loop, not to this job.
    with (nullcontext(connection) if connection is not None else connection_factory()) as c:
        if queue=='background':
            return run_background(c,client,settings,connection_factory,use_heartbeat)
        job=claim_next(c,settings)
        if not job:
            if queue=='pipeline':return False
            return run_background(c,client,settings,connection_factory,use_heartbeat)
        claimed_at=job.get('claimed_at') or job.get('started_at')
        if job.get('created_at') and claimed_at:
            emit_timing('queue_wait',max(0,(claimed_at-job['created_at']).total_seconds()),job=job)
        with heartbeat(job,settings,connection_factory,enabled=use_heartbeat) as lost:
            try:
                with timed_stage('job',job=job):
                    if job['attempt_count']>settings.max_job_claims:fail_current(c,job,'WORKER_RETRY_LIMIT')
                    elif job['job_kind']=='TRANSCRIPTION':transcribe(c,job,adapter,client,cancel=lost)
                    else:evaluate(c,job,adapter,client,settings)
            except Exception as error:
                log.error('job failed id=%s type=%s',job['id'],type(error).__name__)
                try:fail_current(c,job)
                except Exception:log.warning('job failure not saved id=%s (lease or database unavailable)',job['id'])
    return True


def serve(settings,adapter,client,*,queue='all',once=False,connection_factory=connect_db,sleep=time.sleep):
    # Reuse a healthy connection for polling and successive jobs. connect_db uses
    # autocommit; explicit job transactions end before any provider call or sleep.
    # Connection errors still exit to the existing process supervisor for restart.
    with connection_factory() as c:
        while True:
            worked=run_once(settings,adapter,client,connection_factory,queue=queue,connection=c)
            if once:return
            if not worked:sleep(settings.poll_interval_ms/1000)


def main():
    import os
    os.environ.setdefault('OPENCV_FOR_THREADS_NUM','1')
    parser=argparse.ArgumentParser()
    parser.add_argument('--once',action='store_true')
    parser.add_argument('--queue',choices=('all','pipeline','background'),default='all',
                        help='pipeline: submissions only; background: classification/recall; all: legacy combined mode')
    args=parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    settings=worker_settings();adapter=load_adapter(settings.repo)
    if not settings.enabled:raise SystemExit('AI_WORKER_ENABLED must be true')
    client=make_worker_client(adapter,settings)
    serve(settings,adapter,client,queue=args.queue,once=args.once)

if __name__=='__main__':main()
