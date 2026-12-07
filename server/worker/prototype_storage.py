"""검증된 외부 결과의 트랜잭션 저장. AI 호출/채점/등급/보상 계산 없음.

서버 내부에서만 호출한다. 공개 HTTP 결과 쓰기 API는 제공하지 않는다.
모든 함수는 caller의 connection을 사용하며 transaction/savepoint로 원자성을 보장한다.
"""
import copy
from datetime import date
from uuid import UUID,uuid4
from psycopg.types.json import Jsonb
from prototype_contracts import AI,W4,ContractError,digest,validate,public_evaluation,public_recall


def uid(x):return UUID(str(x))

def lock_submission(c,owner,sid):
    c.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(str(owner)+':submission-job:'+str(sid),))
    row=c.execute('SELECT * FROM public.artifact_submissions WHERE owner_id=%s AND id=%s',(owner,uid(sid))).fetchone()
    if not row:raise ContractError('submission not found for owner')
    return row

def concept(c,code):
    r=c.execute('SELECT id FROM public.concepts WHERE code=%s',(code,)).fetchone()
    if not r:raise ContractError('unmapped concept: '+code)
    return r['id']

def received_job(c,owner,sub,kind):
    """실제로 외부에서 받은 완료 결과의 provenance 기록. 작업 실행/재시도는 하지 않는다."""
    if c.execute("SELECT id FROM public.processing_jobs WHERE owner_id=%s AND submission_id=%s AND job_kind=%s "
                 "AND status IN ('WAITING_INTEGRATION','QUEUED','RUNNING')",(owner,sub['id'],kind)).fetchone():
        raise ContractError('active job exists: finish/cancel it through its worker contract before import')
    return c.execute("INSERT INTO public.processing_jobs(owner_id,submission_id,job_kind,client_request_id,input_sha256,status,finished_at) "
                     "VALUES(%s,%s,%s,%s,%s,'SUCCEEDED',clock_timestamp()) RETURNING id",
                     (owner,sub['id'],kind,uuid4(),sub['content_sha256'])).fetchone()['id']


def save_transcription(c,owner,payload,*,contract_version=W4,job_id=None,lease_token=None):
    """01 전체 JSON과 버전·블록을 저장한다. AI 역할·좌표·확인 필드도 보존한다."""
    validate('transcription',payload,contract_version=contract_version)
    if payload['transcriptionStatus']!='COMPLETED':raise ContractError('only completed transcription snapshots use this importer')
    with c.transaction():
        sub=lock_submission(c,owner,payload['submissionId']);tid=uid(payload['transcriptionId'])
        old=c.execute('SELECT * FROM public.transcription_versions WHERE owner_id=%s AND transcription_id=%s AND version_no=%s',
                      (owner,tid,payload['version'])).fetchone()
        if old:
            if old['payload_sha256'].strip()!=digest(payload):raise ContractError('VERSION_CONFLICT')
            return old['id']
        manifest=c.execute('SELECT page_no,file_asset_id,page_in_file,mime_type FROM public.submission_pages WHERE owner_id=%s AND submission_id=%s ORDER BY page_no',
                           (owner,sub['id'])).fetchall()
        wanted=[(r['page_no'],str(r['file_asset_id']),r['page_in_file'],r['mime_type']) for r in manifest]
        supplied=[(p['page'],str(uid(p['fileId'])),p['pageInFile'],p['mimeType']) for p in payload['pages']]
        if wanted!=supplied or not wanted:raise ContractError('transcription pages do not match submitted files')
        parent=c.execute('SELECT * FROM public.transcriptions WHERE owner_id=%s AND submission_id=%s AND id=%s',
                         (owner,sub['id'],tid)).fetchone()
        if parent:
            latest=c.execute('SELECT max(version_no) AS n FROM public.transcription_versions WHERE owner_id=%s AND transcription_id=%s',(owner,tid)).fetchone()['n']
            if payload['version']!=(latest or 0)+1:raise ContractError('VERSION_CONFLICT: next consecutive version required')
        else:
            if payload['version']!=1:raise ContractError('first transcription version must be 1')
            if job_id is None:
                job=received_job(c,owner,sub,'TRANSCRIPTION')
            else:
                from processing_storage import locked_job
                row=locked_job(c,owner,job_id,lease_token,'TRANSCRIPTION')
                if row['submission_id']!=sub['id']:raise ContractError('job submission mismatch')
                job=job_id
            version=c.execute('SELECT COALESCE(max(version_no),0)+1 AS n FROM public.transcriptions WHERE owner_id=%s AND submission_id=%s',(owner,sub['id'])).fetchone()['n']
            c.execute('INSERT INTO public.transcriptions(id,owner_id,submission_id,job_id,version_no,schema_version,raw_output,payload_sha256) '
                      'VALUES(%s,%s,%s,%s,%s,%s,%s,%s)',(tid,owner,sub['id'],job,version,contract_version,Jsonb(payload),digest(payload)))
        low=sum(b['lowConfidence'] for item in payload['items'] for b in item['studentBlocks'])
        vid=c.execute('INSERT INTO public.transcription_versions(owner_id,submission_id,transcription_id,version_no,source_kind,status,quality_flags,'
                      'low_confidence_count,api_payload,payload_sha256) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id',
                      (owner,sub['id'],tid,payload['version'],payload.get('sourceKind','OCR'),payload['transcriptionStatus'],Jsonb(payload['qualityFlags']),low,Jsonb(payload),digest(payload))).fetchone()['id']
        for p in payload['pages']:
            c.execute('INSERT INTO public.transcription_pages(owner_id,submission_id,version_id,page_no) VALUES(%s,%s,%s,%s)',(owner,sub['id'],vid,p['page']))
        for i,item in enumerate(payload['items']):
            for group,kind in [('printedBlocks','PRINTED'),('studentBlocks','STUDENT')]:
                for b in item[group]:
                    c.execute('INSERT INTO public.transcription_blocks(owner_id,version_id,block_key,page_no,item_index,item_label,block_kind,content,low_confidence,edited) '
                              'VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',(owner,vid,b['blockId'],b['page'],i,item['itemLabel'],kind,b['content'],b.get('lowConfidence',False),b.get('edited',False)))
                    if contract_version==AI:
                        c.execute('UPDATE public.transcription_blocks SET role=%s,role_evidence=%s,bbox=%s WHERE owner_id=%s AND version_id=%s AND block_key=%s',
                                  (b.get('role'),b.get('roleEvidence'),Jsonb(b['bbox']) if b.get('bbox') is not None else None,owner,vid,b['blockId']))
        if contract_version==AI:
            c.execute('UPDATE public.transcription_versions SET check_items=%s,final_selection=%s WHERE id=%s AND owner_id=%s',
                      (Jsonb(payload.get('checkItems',[])),Jsonb(payload.get('finalSelection',[])),vid,owner))
        if payload.get('confirmed'):confirm_transcription(c,owner,vid)
        return vid


def confirm_transcription(c,owner,version_id):
    with c.transaction():
        if not c.execute("SELECT id FROM public.transcription_versions WHERE owner_id=%s AND id=%s AND status='COMPLETED'",(owner,version_id)).fetchone():
            raise ContractError('completed transcription not found')
        c.execute('INSERT INTO public.transcription_confirmations(owner_id,version_id) VALUES(%s,%s) ON CONFLICT(version_id) DO NOTHING',(owner,version_id))


def read_transcription(c,owner,sid):
    """본인의 최신 OCR 사본 안 최신 수정 버전과 확인 필드를 반환한다."""
    row=c.execute('SELECT v.*,EXISTS(SELECT 1 FROM public.transcription_confirmations x WHERE x.version_id=v.id AND x.owner_id=v.owner_id) AS confirmed '
                  ',t.schema_version FROM public.transcription_versions v JOIN public.transcriptions t '
                  'ON t.id=v.transcription_id AND t.owner_id=v.owner_id WHERE v.owner_id=%s AND v.submission_id=%s '
                  'ORDER BY t.version_no DESC,v.version_no DESC LIMIT 1',(owner,uid(sid))).fetchone()
    if not row:return None
    p=copy.deepcopy(row['api_payload']);p['confirmed']=row['confirmed']
    # 확인 화면의 bbox와 같은 이미지. 원본 PDF URL로 대체하지 않는다.
    ai=row['schema_version']==AI
    if ai:
        p['checkItems']=copy.deepcopy(row['check_items'])
        p['finalSelection']=copy.deepcopy(row['final_selection'])
    for page in p['pages']:
        page.pop('imageUrl',None)
        if ai:
            page['imageUrl']=f'/api/v1/submissions/{sid}/pages/{page["page"]}/image'
        elif page['mimeType'].startswith('image/'):
            page['imageUrl']='/api/v1/files/'+page['fileId']+'/content'
    return p


def save_evaluation(c,owner,payload,raw_output=None):
    validate('evaluation',payload)
    if payload['status'] in ('REJECTED','FAILED'):
        return save_evaluation_failure(c,owner,payload)
    if payload['status']!='COMPLETED' or not payload.get('evaluation'):raise ContractError('only terminal evaluations use this importer')
    e=payload['evaluation']
    if not e.get('transcriptionId'):raise ContractError('transcriptionId required for stored result')
    if raw_output is not None:validate('llm',raw_output)
    with c.transaction():
        sub=lock_submission(c,owner,payload['submissionId']);eid=uid(payload['evaluationId']);sha=digest(payload)
        old=c.execute('SELECT id,payload_sha256 FROM public.evaluation_results WHERE owner_id=%s AND id=%s',(owner,eid)).fetchone()
        if old:
            if old['payload_sha256'].strip()!=sha:raise ContractError('IDEMPOTENCY_CONFLICT')
            from learner_model import observe_evaluation
            observe_evaluation(c, owner, eid)
            return old['id']
        ver=c.execute('SELECT * FROM public.transcription_versions WHERE owner_id=%s AND submission_id=%s AND transcription_id=%s AND version_no=%s',
                      (owner,sub['id'],uid(e['transcriptionId']),e['transcriptionVersion'])).fetchone()
        if not ver:raise ContractError('evaluation transcription version not found')
        block_ids=set()
        for part in e['criteria']+e['errors']:block_ids.update(part.get('evidenceBlockIds',[]))
        for part in e.get('uncertainty',[]):block_ids.update(part.get('blockIds',[]))
        known={r['block_key'] for r in c.execute('SELECT block_key FROM public.transcription_blocks WHERE owner_id=%s AND version_id=%s',(owner,ver['id'])).fetchall()}
        if block_ids-known:raise ContractError('unknown evidence block')
        concept_ids={code:concept(c,code) for code in {x['conceptId'] for x in e['weakConcepts']+e['errors'] if x.get('conceptId')}}
        job=received_job(c,owner,sub,'EVALUATION')
        c.execute('INSERT INTO public.evaluation_results(id,owner_id,submission_id,job_id,transcription_id,status,score_scale,score_breakdown,feedback,raw_output,payload_sha256,'
                  'normalized_score,completed_at,contract_version,api_payload,transcription_version_id,score_value,grade,grade_capped,feedback_text,next_direction,evaluator_version,rubric_version,method,is_provisional,model_identifier,uncertainty) '
                  'VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                  (eid,owner,sub['id'],job,uid(e['transcriptionId']),e['resultStatus'],e['scoreScale'],Jsonb(e['criteria']),Jsonb(e['feedbackDetail']),Jsonb(raw_output or payload),sha,
                   e['normalizedScore'],payload['completedAt'],'W4_20261026',Jsonb(payload),ver['id'],e['score'],e['grade'],e.get('gradeCapped'),e['feedback'],e['nextDirection'],e['evaluatorVersion'],e['rubricVersion'],e['method'],e.get('isProvisional'),e.get('modelIdentifier'),Jsonb(e.get('uncertainty',[]))))
        for x in e['criteria']:
            c.execute('INSERT INTO public.evaluation_criteria(owner_id,evaluation_id,criterion_id,label,score,level,grade,in_overall,rationale,evidence_block_ids) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                      (owner,eid,x['criterionId'],x['label'],x['score'],x['level'],x['grade'],x.get('inOverall'),x['rationale'],Jsonb(x.get('evidenceBlockIds',[]))))
        for i,x in enumerate(e['errors'],1):
            c.execute('INSERT INTO public.evaluation_errors(owner_id,evaluation_id,error_no,error_type,description,item_label,concept_id,evidence_block_ids) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)',
                      (owner,eid,i,x['type'],x['description'],x.get('itemLabel'),concept_ids.get(x.get('conceptId')),Jsonb(x.get('evidenceBlockIds',[]))))
        for x in e['weakConcepts']:
            c.execute('INSERT INTO public.evaluation_result_concepts(owner_id,evaluation_id,concept_id,name_snapshot,reason,priority,mastery_score) VALUES(%s,%s,%s,%s,%s,%s,%s)',
                      (owner,eid,concept_ids[x['conceptId']],x['name'],x['reason'],x['priority'],x.get('masteryScore')))
        for b in sorted(block_ids):c.execute('INSERT INTO public.evaluation_evidence(owner_id,evaluation_id,version_id,block_key) VALUES(%s,%s,%s,%s)',(owner,eid,ver['id'],b))
        for i,q in enumerate(e.get('recommendedQuestionIds',[]),1):
            c.execute('INSERT INTO public.evaluation_recommendations(owner_id,evaluation_id,question_id,position_no) VALUES(%s,%s,%s,%s)',(owner,eid,uid(q),i))
        c.execute('INSERT INTO public.evaluation_job_outcomes(owner_id,submission_id,job_id,evaluation_id,result_id,status,api_payload,payload_sha256) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)',
                  (owner,sub['id'],job,eid,eid,'COMPLETED',Jsonb(payload),sha))
        from learner_model import observe_evaluation
        observe_evaluation(c, owner, eid)
        return eid


def read_evaluation(c,owner,sid):
    r=c.execute('SELECT api_payload FROM public.evaluation_job_outcomes WHERE owner_id=%s AND submission_id=%s '
                'ORDER BY received_at DESC,id DESC LIMIT 1',(owner,uid(sid))).fetchone()
    return public_evaluation(r['api_payload']) if r else None


def save_evaluation_failure(c,owner,payload):
    if payload.get('evaluation') is not None or not payload.get('error'):
        raise ContractError('failure requires error and null evaluation')
    with c.transaction():
        sub=lock_submission(c,owner,payload['submissionId']);eid=uid(payload['evaluationId']);sha=digest(payload)
        old=c.execute('SELECT * FROM public.evaluation_job_outcomes WHERE owner_id=%s AND evaluation_id=%s',(owner,eid)).fetchone()
        if old:
            if old['payload_sha256'].strip()!=sha:raise ContractError('IDEMPOTENCY_CONFLICT')
            return eid
        job=received_job(c,owner,sub,'EVALUATION')
        c.execute("UPDATE public.processing_jobs SET status='FAILED',error_code=%s,error_message=%s WHERE id=%s AND owner_id=%s",
                  (payload['error']['errorCode'],payload['error']['message'],job,owner))
        c.execute('INSERT INTO public.evaluation_job_outcomes(owner_id,submission_id,job_id,evaluation_id,status,api_payload,payload_sha256) VALUES(%s,%s,%s,%s,%s,%s,%s)',
                  (owner,sub['id'],job,eid,payload['status'],Jsonb(payload),sha))
        return eid


def save_recall(c,owner,payload,activity_date):
    """외부 모듈의 세트/답변/완료 결과를 저장한다. 세트 내용은 첫 저장 이후 고정."""
    validate('recall',payload)
    if not payload.get('setNo'):raise ContractError('setNo required for storage')
    activity_date=date.fromisoformat(str(activity_date))
    rid=uid(payload['recallSetId']);status={'DRAFT':'READY','SUBMITTED':'SUBMITTED','EVALUATING':'SUBMITTED','COMPLETED':'EVALUATED'}[payload['status']]
    with c.transaction():
        sub=lock_submission(c,owner,payload['basisSubmissionId'])
        if str(sub['session_id'])!=payload['sessionId']:raise ContractError('recall session/submission mismatch')
        old=c.execute('SELECT * FROM public.recall_attempts WHERE owner_id=%s AND id=%s FOR UPDATE',(owner,rid)).fetchone()
        if old:
            if old['api_payload']==payload:return rid
            if old['status']=='EVALUATED':raise ContractError('recall result is immutable')
            prior=old['api_payload']
            def fixed(p):return (p['sessionId'],p['basisSubmissionId'],p['setNo'],[(x['questionNo'],x['conceptId'],x['prompt'],x.get('expectedPoints')) for x in p['questions']])
            if fixed(prior)!=fixed(payload) or old['activity_date']!=activity_date:raise ContractError('recall set conflict')
            rank={'DRAFT':0,'SUBMITTED':1,'EVALUATING':2,'COMPLETED':3}
            if rank[payload['status']]<rank[prior['status']]:raise ContractError('recall status regression')
        result=payload.get('result')
        if not old:
            c.execute('INSERT INTO public.recall_attempts(id,owner_id,submission_id,client_request_id,session_id,set_no,activity_date,contract_version,status,submitted_at,accuracy,api_payload,result_payload,answered_count,correct_count) '
                      "VALUES(%s,%s,%s,%s,%s,%s,%s,'W4_20261026',%s,CASE WHEN %s='READY' THEN NULL ELSE clock_timestamp() END,%s,%s,%s,%s,%s)",
                      (rid,owner,sub['id'],rid,sub['session_id'],payload['setNo'],activity_date,status,status,result['accuracy'] if result else None,Jsonb(payload),Jsonb(result),result['answeredCount'] if result else None,result['correctCount'] if result else None))
        else:
            c.execute("UPDATE public.recall_attempts SET status=%s,submitted_at=CASE WHEN %s='READY' THEN NULL ELSE COALESCE(submitted_at,clock_timestamp()) END,accuracy=%s,api_payload=%s,result_payload=%s,answered_count=%s,correct_count=%s WHERE id=%s AND owner_id=%s",
                      (status,status,result['accuracy'] if result else None,Jsonb(payload),Jsonb(result),result['answeredCount'] if result else None,result['correctCount'] if result else None,rid,owner))
        per={x['questionNo']:x for x in result['perQuestion']} if result else {}
        for q in payload['questions']:
            r=per.get(q['questionNo'],{})
            c.execute('INSERT INTO public.recall_answers(owner_id,recall_id,question_no,question_text,concept_id,expected_points,answer_text,input_seconds,verdict,covered_points,missing_points,feedback,is_correct) '
                      'VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(recall_id,question_no) DO UPDATE SET '
                      'answer_text=EXCLUDED.answer_text,input_seconds=EXCLUDED.input_seconds,verdict=EXCLUDED.verdict,covered_points=EXCLUDED.covered_points,missing_points=EXCLUDED.missing_points,feedback=EXCLUDED.feedback,is_correct=EXCLUDED.is_correct',
                      (owner,rid,q['questionNo'],q['prompt'],concept(c,q['conceptId']),Jsonb(q.get('expectedPoints',[])),q['answerText'],q.get('inputSec'),r.get('verdict'),Jsonb(r.get('coveredPoints',[])),Jsonb(r.get('missingPoints',[])),r.get('feedback'),r['verdict']=='CORRECT' if r else None))
        if result:
            for code in result['missingConcepts']:c.execute('INSERT INTO public.recall_missing_concepts(owner_id,recall_id,concept_id) VALUES(%s,%s,%s)',(owner,rid,concept(c,code)))
        return rid


def save_review(c,owner,payload):
    """등록된 문제 버전에 대한 외부 복습 세트/답안/결과를 보존한다. 채점하지 않는다."""
    from datetime import datetime,time
    from zoneinfo import ZoneInfo
    validate('review',payload)
    rid=uid(payload['reviewId']);run=uid(payload['runId']);result=payload.get('result');submission=payload.get('submission')
    with c.transaction():
        # 사용자 단위 잠금으로 동일 run/review의 동시 최초 등록을 직렬화한다.
        c.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',('review:'+str(owner)+':'+str(rid),))
        user=c.execute('SELECT timezone FROM public.users WHERE id=%s',(owner,)).fetchone()
        if not user:raise ContractError('owner not found')
        old=c.execute('SELECT * FROM public.review_tasks WHERE owner_id=%s AND id=%s FOR UPDATE',(owner,rid)).fetchone()
        if old and old['api_payload']==payload:return rid
        if old:
            if old['status']=='COMPLETED':raise ContractError('review result is immutable')
            prior=old['api_payload']
            if not prior:raise ContractError('legacy review requires explicit migration')
            for key in ['reviewId','runId','dueDate','cycleNo','items','origin']:
                if prior.get(key)!=payload.get(key):raise ContractError('review set conflict')
            if prior.get('submission') and prior['submission']!=submission:raise ContractError('answers are immutable')
        versions={}
        for item in payload['items']:
            v=c.execute('SELECT v.*,q.source_type,q.exam_source FROM public.question_versions v JOIN public.questions q ON q.id=v.question_id WHERE v.id=%s',
                        (uid(item['questionVersionId']),)).fetchone()
            if not v:raise ContractError('register question version before review')
            cid=concept(c,item['conceptId'])
            if not c.execute('SELECT 1 FROM public.question_version_concepts WHERE question_version_id=%s AND concept_id=%s',(v['id'],cid)).fetchone():raise ContractError('question concept mismatch')
            if v['format']!='CHOICE' or v['prompt_text']!=item['stem'] or [x['text'] for x in v['choices']]!=item['choices']:
                raise ContractError('review prompt/choices differ from registered version')
            if item.get('sourceType') is not None and v['exam_source']!=item['sourceType']:raise ContractError('review sourceType mismatch')
            versions[item['itemId']]=v
        due=datetime.combine(date.fromisoformat(payload['dueDate']),time.min,ZoneInfo(user['timezone']))
        if not old:
            c.execute('INSERT INTO public.review_tasks(id,owner_id,concept_id,policy_version,stage_index,due_at,origin,cycle_no,api_payload) '
                      "VALUES(%s,%s,%s,'W4_STORAGE_ONLY',%s,%s,%s,%s,%s)",
                      (rid,owner,concept(c,payload['items'][0]['conceptId']),payload['cycleNo']-1,due,payload.get('origin'),payload['cycleNo'],Jsonb(payload)))
            c.execute("INSERT INTO public.assessment_runs(id,owner_id,client_request_id,purpose) VALUES(%s,%s,%s,'REVIEW')",(run,owner,run))
            c.execute('INSERT INTO public.review_task_runs(owner_id,review_id,run_id) VALUES(%s,%s,%s)',(owner,rid,run))
            for pos,item in enumerate(payload['items'],1):
                v=versions[item['itemId']]
                c.execute('INSERT INTO public.assessment_items(id,owner_id,run_id,question_id,question_version_id,position_no) VALUES(%s,%s,%s,%s,%s,%s)',
                          (uid(item['itemId']),owner,run,v['question_id'],v['id'],pos))
        else:c.execute('UPDATE public.review_tasks SET api_payload=%s WHERE id=%s AND owner_id=%s',(Jsonb(payload),rid,owner))
        if submission:
            batch=c.execute('SELECT * FROM public.assessment_answer_batches WHERE owner_id=%s AND run_id=%s',(owner,run)).fetchone()
            if batch and batch['payload_sha256'].strip()!=digest(submission):raise ContractError('IDEMPOTENCY_CONFLICT')
            if not batch:
                bid=c.execute('INSERT INTO public.assessment_answer_batches(owner_id,run_id,client_request_id,payload,payload_sha256) VALUES(%s,%s,%s,%s,%s) RETURNING id',
                              (owner,run,uid(submission['clientRequestId']),Jsonb(submission),digest(submission))).fetchone()['id']
                for a in submission['answers']:
                    choice_id=versions[a['itemId']]['choices'][a['choice']-1]['id']
                    c.execute('INSERT INTO public.assessment_answer_revisions(owner_id,assessment_item_id,answer_text,canonical_answer,batch_id,choice_no,answer_seconds) VALUES(%s,%s,%s,%s,%s,%s,%s)',
                              (owner,uid(a['itemId']),str(choice_id),str(choice_id),bid,a['choice'],a.get('answerSec')))
                c.execute("UPDATE public.assessment_runs SET status='COMPLETED',submitted_at=clock_timestamp(),answer_sha256=%s WHERE id=%s AND owner_id=%s",(digest(submission),run,owner))
        if result:
            if result['correctCount']!=sum(x['isCorrect'] for x in result['results']):raise ContractError('review counts inconsistent')
            for r in result['results']:
                if not 1<=r['correctChoice']<=5:raise ContractError('invalid correctChoice')
                c.execute('UPDATE public.assessment_items SET is_correct=%s,graded_at=clock_timestamp() WHERE owner_id=%s AND id=%s',
                          (r['isCorrect'],owner,uid(r['itemId'])))
            c.execute("UPDATE public.review_tasks SET status='COMPLETED',completed_at=clock_timestamp(),next_due_date=%s WHERE id=%s AND owner_id=%s",(result['nextDueDate'],rid,owner))
        return rid
