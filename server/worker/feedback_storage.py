"""평가에 종속된 첨삭 저장. 모든 쓰기는 현재 평가 워커 lease를 검사한다."""
from uuid import uuid5

from psycopg.types.json import Jsonb
from feedback_contracts import FEEDBACK, validate_feedback
from processing_storage import locked_job
from prototype_contracts import AI, ContractError, digest
from prototype_storage import uid


def feedback_source(c, owner, job_id, item_index):
    return c.execute(
        'SELECT id,item_index,api_payload,raw_output,transcription_version_id FROM public.evaluation_results '
        'WHERE owner_id=%s AND job_id=%s AND item_index=%s AND contract_version=%s '
        'ORDER BY attempt_no DESC LIMIT 1', (owner, job_id, item_index, AI)).fetchone()


def feedback_exists(c, owner, evaluation_id):
    return c.execute('SELECT id FROM public.feedback_results WHERE owner_id=%s AND evaluation_id=%s AND version=1',
                     (owner, evaluation_id)).fetchone() is not None


def save_feedback(c, job, source, *, status, payload=None, mode=None):
    owner, jid, eid = map(uid, (job['owner_id'], job['id'], source['id']))
    if status not in ('COMPLETED', 'SKIPPED', 'FAILED'):
        raise ContractError('invalid feedback status')
    if mode not in (None, 'mock', 'live') or (status == 'COMPLETED') != (payload is not None):
        raise ContractError('invalid feedback payload or mode')
    if status != 'COMPLETED' and mode is not None:
        raise ContractError('unfinished feedback cannot have an AI mode')
    if status == 'COMPLETED' and mode is None:
        raise ContractError('completed feedback requires an AI mode')
    with c.transaction():
        current = locked_job(c, owner, jid, job['lease_token'], 'EVALUATION')
        actual = feedback_source(c, owner, jid, source['item_index'])
        if not actual or actual['id'] != eid or actual['transcription_version_id'] != current['transcription_version_id']:
            raise ContractError('feedback evaluation does not match the leased job')
        if payload is not None:
            ver = c.execute('SELECT api_payload FROM public.transcription_versions WHERE owner_id=%s AND id=%s',
                            (owner, current['transcription_version_id'])).fetchone()
            validate_feedback(payload, actual['api_payload']['evaluation'], ver['api_payload']['items'][actual['item_index']])
        sha = digest({'status': status, 'payload': payload, 'mode': mode})
        old = c.execute('SELECT payload_sha256 FROM public.feedback_results WHERE owner_id=%s AND evaluation_id=%s AND version=1',
                        (owner, eid)).fetchone()
        if old:
            if old['payload_sha256'].strip() != sha:
                raise ContractError('FEEDBACK_CONFLICT: same version has different content')
            return
        c.execute(
            'INSERT INTO public.feedback_results(id,owner_id,evaluation_id,item_index,version,contract_version,status,'
            'needs_review,payload,ai_mode,payload_sha256,error_code) VALUES(%s,%s,%s,%s,1,%s,%s,%s,%s,%s,%s,%s)',
            (uuid5(eid, 'feedback:1'), owner, eid, source['item_index'], FEEDBACK, status,
             payload['needsReview'] if payload is not None else False,
             Jsonb(payload) if payload is not None else None, mode, sha,
             'FEEDBACK_UNAVAILABLE' if status == 'FAILED' else None))
        if payload is not None:
            from learner_model import record_feedback
            record_feedback(c,owner,uuid5(eid,'feedback:1'),payload)


def attach_feedback(c, owner, job_id, items):
    """조회 중 새 AI 호출 없이, 각 평가 ID에 속한 최신 첨삭만 붙인다."""
    rows = c.execute(
        'SELECT DISTINCT ON (f.evaluation_id) f.* FROM public.feedback_results f '
        'JOIN public.evaluation_results e ON e.owner_id=f.owner_id AND e.id=f.evaluation_id '
        'WHERE f.owner_id=%s AND e.job_id=%s ORDER BY f.evaluation_id,f.version DESC',
        (owner, job_id)).fetchall()
    by_id = {str(r['evaluation_id']): r for r in rows}
    for item in items:
        row = by_id.get(item['result'].get('evaluationId'))
        item['detailedFeedback'] = ({'contractVersion': row['contract_version'], 'version': row['version'],
                                    'status': row['status'], 'needsReview': row['needs_review'],
                                    'mode': row['ai_mode'], 'payload': row['payload'], 'errorCode': row['error_code']}
                                   if row else None)
    return items
