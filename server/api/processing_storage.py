"""신뢰된 AI 어댑터용 저장 함수. HTTP 클라이언트는 결과/점수를 확정할 수 없다.

실제 AI 호출/전사 블록 계약/루브릭 판정/EXP 환산은 구현하지 않는다.
"""
from typing import Literal
from uuid import UUID, uuid4
from functools import wraps

from pydantic import Field, model_validator
from psycopg.types.json import Jsonb

from feature_common import payload_hash
from local_study import StrictModel
from source_storage import fail


def atomic(function):
    @wraps(function)
    def wrapped(connection,*args,**kwargs):
        with connection.transaction():
            return function(connection,*args,**kwargs)
    return wrapped


class RubricItem(StrictModel):
    criterionCode: str = Field(min_length=1, max_length=64, pattern=r'^[A-Z][A-Z0-9_]*$')
    level: Literal['MET', 'PARTIALLY_MET', 'NOT_MET']
    rationale: str = Field(min_length=1, max_length=10000)
    evidenceBlockIds: list[str] = Field(default_factory=list, max_length=100)


class EvaluationPayload(StrictModel):
    schemaVersion: Literal['RUBRIC_3_LEVEL_V1'] = 'RUBRIC_3_LEVEL_V1'
    rubricVersionId: UUID
    transcriptionId: UUID | None = None
    status: Literal['ASSESSED', 'NEEDS_REVIEW', 'UNASSESSABLE']
    scoreBreakdown: list[RubricItem] = Field(default_factory=list, max_length=100)
    feedback: dict = Field(default_factory=dict)
    rawOutput: dict = Field(default_factory=dict)

    @model_validator(mode='after')
    def valid_items(self):
        codes = [x.criterionCode for x in self.scoreBreakdown]
        if len(codes) != len(set(codes)):
            raise ValueError('평가 항목은 중복될 수 없습니다.')
        if self.status == 'ASSESSED' and not codes:
            raise ValueError('평가 완료에는 실제 항목 결과가 필요합니다.')
        if self.status == 'UNASSESSABLE' and codes:
            raise ValueError('평가 불가를 미충족 항목으로 저장하지 않습니다.')
        return self


def job_public(row):
    return {'jobId': row['id'], 'submissionId': row['submission_id'], 'jobKind': row['job_kind'],
            'status': row['status'], 'attemptCount': row['attempt_count'], 'createdAt': row['created_at'],
            'startedAt': row['started_at'], 'finishedAt': row['finished_at'], 'errorCode': row['error_code'],
            'rubricVersionId':row['rubric_version_id'],'transcriptionId':row['transcription_id']}


def latest_job(connection, owner_id, submission_id,job_kind=None):
    condition='AND job_kind=%s ' if job_kind else ''
    params=(owner_id,submission_id,job_kind) if job_kind else (owner_id,submission_id)
    return connection.execute('SELECT * FROM public.processing_jobs WHERE owner_id=%s AND submission_id=%s '
                              +condition+'ORDER BY created_at DESC,id DESC LIMIT 1',params).fetchone()


def evaluation_public(row):
    if row.get('contract_version') == 'W4_20261026':
        from prototype_contracts import public_evaluation
        return public_evaluation(row['api_payload'])
    return {'evaluationId': row['id'], 'submissionId': row['submission_id'], 'jobId': row['job_id'],
            'rubricVersionId': row['rubric_version_id'], 'transcriptionId': row['transcription_id'],
            'status': row['status'], 'scoreScale': row['score_scale'], 'scoreBreakdown': row['score_breakdown'],
            'feedback': row['feedback'], 'normalizedScore': None, 'expStatus': 'NOT_CONFIGURED',
            'completedAt': row['completed_at']}


def latest_evaluation(connection, owner_id, submission_id):
    return connection.execute('SELECT * FROM public.evaluation_results WHERE owner_id=%s AND submission_id=%s '
                              'ORDER BY completed_at DESC,id DESC LIMIT 1', (owner_id, submission_id)).fetchone()


@atomic
def activate_job(connection, owner_id, job_id):
    """AI 어댑터 준비 후 신뢰된 서버 코드가 명시적으로 활성화한다."""
    row = connection.execute('SELECT * FROM public.processing_jobs WHERE owner_id=%s AND id=%s FOR UPDATE',
                             (owner_id, job_id)).fetchone()
    if not row:
        fail(404, 'JOB_NOT_FOUND', '처리 작업이 없습니다.')
    if row['status'] == 'QUEUED':
        return row
    if row['status'] != 'WAITING_INTEGRATION':
        fail(409, 'INVALID_JOB_TRANSITION', '연동 대기 작업만 활성화할 수 있습니다.')
    if row['job_kind'] == 'EVALUATION' and not row['rubric_version_id']:
        fail(409, 'RUBRIC_REQUIRED', '확정한 루브릭 버전으로 새 작업을 요청하세요.')
    return connection.execute("UPDATE public.processing_jobs SET status='QUEUED',updated_at=clock_timestamp() "
                              'WHERE id=%s AND owner_id=%s RETURNING *', (job_id,owner_id)).fetchone()


@atomic
def claim_job(connection, owner_id, job_id, lease_seconds=300):
    """호출자는 transaction 안에서 사용. AI 호출은 이 트랜잭션 commit 후 수행한다."""
    if not 1 <= lease_seconds <= 3600:
        raise ValueError('lease_seconds must be 1..3600')
    row = connection.execute('SELECT * FROM public.processing_jobs '
                             'WHERE owner_id=%s AND id=%s FOR UPDATE', (owner_id, job_id)).fetchone()
    if not row:
        fail(404, 'JOB_NOT_FOUND', '처리 작업이 없습니다.')
    checked_at=connection.execute('SELECT clock_timestamp() AS now').fetchone()['now']
    expired = row['status'] == 'RUNNING' and row['lease_expires_at'] <= checked_at
    if row['status'] != 'QUEUED' and not expired:
        fail(409, 'JOB_NOT_CLAIMABLE', '대기 중이거나 점유가 만료된 작업만 가져올 수 있습니다.')
    return connection.execute("UPDATE public.processing_jobs SET status='RUNNING',attempt_count=attempt_count+1, "
                              'lease_token=%s,lease_expires_at=clock_timestamp()+(%s*interval \'1 second\'), '
                              'started_at=COALESCE(started_at,clock_timestamp()),updated_at=clock_timestamp() '
                              'WHERE id=%s AND owner_id=%s RETURNING *', (uuid4(), lease_seconds, job_id,owner_id)).fetchone()


def locked_job(connection, owner_id, job_id, lease_token, kind):
    row = connection.execute('SELECT * FROM public.processing_jobs '
                             'WHERE owner_id=%s AND id=%s FOR UPDATE', (owner_id, job_id)).fetchone()
    if not row:
        fail(404, 'JOB_NOT_FOUND', '처리 작업이 없습니다.')
    checked_at=connection.execute('SELECT clock_timestamp() AS now').fetchone()['now']
    if (row['job_kind'] != kind or row['status'] != 'RUNNING' or row['lease_token'] != lease_token
            or row['lease_expires_at'] <= checked_at):
        fail(409, 'STALE_JOB_LEASE', '현재 실행 권한이 없는 작업 결과입니다.')
    return row


def finish_job(connection, job_id, *, owner):
    connection.execute("UPDATE public.processing_jobs SET status='SUCCEEDED',lease_token=NULL,lease_expires_at=NULL, "
                       'finished_at=clock_timestamp(),updated_at=clock_timestamp() WHERE id=%s AND owner_id=%s', (job_id,owner))


@atomic
def store_transcription(connection, owner_id, job_id, lease_token, schema_version, raw_output):
    """전사 원본을 보존한다. 상세 JSON 검증은 확정될 AI 어댑터 책임이다."""
    if not schema_version or len(schema_version)>64 or not isinstance(raw_output, dict):
        raise ValueError('전사 schema_version과 object 응답이 필요합니다.')
    digest=payload_hash({'schema':schema_version,'output':raw_output})
    connection.execute('SELECT id FROM public.processing_jobs WHERE owner_id=%s AND id=%s FOR UPDATE',(owner_id,job_id))
    old=connection.execute('SELECT * FROM public.transcriptions WHERE owner_id=%s AND job_id=%s',
                           (owner_id,job_id)).fetchone()
    if old:
        if old['payload_sha256']!=digest: fail(409,'RESULT_CONFLICT','이미 저장된 전사 결과와 다릅니다.')
        return old
    job = locked_job(connection, owner_id, job_id, lease_token, 'TRANSCRIPTION')
    # 제출은 UPDATE 권한이 없는 불변 테이블이다. 별도 advisory lock으로 버전 번호를 직렬화한다.
    connection.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',
                       (f"{owner_id}:transcription-version:{job['submission_id']}",))
    version = connection.execute('SELECT COALESCE(max(version_no),0)+1 AS n FROM public.transcriptions '
                                  'WHERE owner_id=%s AND submission_id=%s', (owner_id,job['submission_id'])).fetchone()['n']
    row = connection.execute('INSERT INTO public.transcriptions(owner_id,submission_id,job_id,version_no, '
                              'schema_version,raw_output,payload_sha256) VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING *',
                              (owner_id,job['submission_id'],job_id,version,schema_version,Jsonb(raw_output),
                               digest)).fetchone()
    finish_job(connection,job_id,owner=owner_id)
    return row


@atomic
def store_evaluation(connection, owner_id, job_id, lease_token, payload: EvaluationPayload):
    data=payload.model_dump(mode='json')
    digest=payload_hash(data)
    connection.execute('SELECT id FROM public.processing_jobs WHERE owner_id=%s AND id=%s FOR UPDATE',(owner_id,job_id))
    old=connection.execute('SELECT * FROM public.evaluation_results WHERE owner_id=%s AND job_id=%s',
                           (owner_id,job_id)).fetchone()
    if old:
        if old['payload_sha256']!=digest: fail(409,'RESULT_CONFLICT','이미 저장된 평가 결과와 다릅니다.')
        return evaluation_public(old)
    job = locked_job(connection, owner_id, job_id, lease_token, 'EVALUATION')
    if job['rubric_version_id'] != payload.rubricVersionId:
        fail(422, 'RUBRIC_MISMATCH', '요청에 고정한 루브릭과 결과가 다릅니다.')
    if job['transcription_id'] != payload.transcriptionId:
        fail(422, 'TRANSCRIPTION_MISMATCH', '요청에 고정한 전사 버전과 결과가 다릅니다.')
    rubric = connection.execute('SELECT * FROM public.rubric_versions WHERE id=%s',
                                (payload.rubricVersionId,)).fetchone()
    allowed = {item['criterionCode'] for item in rubric['criteria']}
    actual = {item.criterionCode for item in payload.scoreBreakdown}
    if not actual <= allowed or (payload.status == 'ASSESSED' and actual != allowed):
        fail(422, 'CRITERIA_MISMATCH', '루브릭의 평가 항목과 결과가 일치하지 않습니다.')
    if payload.transcriptionId and not connection.execute(
            'SELECT id FROM public.transcriptions WHERE owner_id=%s AND submission_id=%s AND id=%s',
            (owner_id,job['submission_id'],payload.transcriptionId)).fetchone():
        fail(422, 'TRANSCRIPTION_MISMATCH', '같은 제출의 전사 버전만 연결할 수 있습니다.')
    row = connection.execute('INSERT INTO public.evaluation_results(owner_id,submission_id,job_id,rubric_version_id, '
                              'transcription_id,status,score_scale,score_breakdown,feedback,raw_output,payload_sha256) '
                              'VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *',
                              (owner_id,job['submission_id'],job_id,payload.rubricVersionId,payload.transcriptionId,
                               payload.status,payload.schemaVersion,Jsonb(data['scoreBreakdown']),Jsonb(payload.feedback),
                               Jsonb(payload.rawOutput),digest)).fetchone()
    finish_job(connection,job_id,owner=owner_id)
    return evaluation_public(row)


@atomic
def fail_job(connection,owner_id,job_id,lease_token,error_code):
    """네트워크 오류 본문 대신 정해진 코드만 보존. 재실행은 새 요청으로 기록한다."""
    import re
    if not re.fullmatch(r'[A-Z][A-Z0-9_]{0,63}',error_code): raise ValueError('Invalid error code')
    row=connection.execute('SELECT job_kind FROM public.processing_jobs WHERE owner_id=%s AND id=%s',
                            (owner_id,job_id)).fetchone()
    if not row: fail(404,'JOB_NOT_FOUND','처리 작업이 없습니다.')
    locked_job(connection,owner_id,job_id,lease_token,row['job_kind'])
    return connection.execute("UPDATE public.processing_jobs SET status='FAILED',error_code=%s,lease_token=NULL,lease_expires_at=NULL, "
                               'finished_at=clock_timestamp(),updated_at=clock_timestamp() WHERE id=%s AND owner_id=%s RETURNING *',
                               (error_code,job_id,owner_id)).fetchone()
