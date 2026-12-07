"""처리 요청/상태/취소 API. 결과 확정용 공개 HTTP 경로는 제공하지 않는다."""
from service_auth import CurrentUser,guest_usage
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends

from database import connect_db
from local_study import StrictModel, document_local_header, request_lock
from processing_storage import job_public
from source_storage import fail

router = APIRouter(tags=['로컬 개발용 처리 상태'], dependencies=[Depends(document_local_header)])


class JobCreate(StrictModel):
    clientRequestId: UUID
    jobKind: Literal['TRANSCRIPTION','EVALUATION']
    rubricVersionId: UUID | None = None
    transcriptionId: UUID | None = None


@router.post('/dev/submissions/{submission_id}/jobs')
def create_job(submission_id: UUID, body: JobCreate, user: CurrentUser):
    with connect_db() as c, c.transaction():
        request_lock(c,'job',body.clientRequestId,owner=user['id'])
        request_lock(c,'submission-job',submission_id,owner=user['id'])
        submission = c.execute('SELECT * FROM public.artifact_submissions WHERE owner_id=%s AND id=%s',
                               (user['id'],submission_id)).fetchone()
        if not submission:
            fail(404,'SUBMISSION_NOT_FOUND','제출 기록이 없습니다.')
        old = c.execute('SELECT * FROM public.processing_jobs WHERE owner_id=%s AND client_request_id=%s',
                         (user['id'],body.clientRequestId)).fetchone()
        if old:
            if (old['submission_id'],old['job_kind'],old['rubric_version_id'],old['transcription_id']) != (submission_id,body.jobKind,body.rubricVersionId,body.transcriptionId):
                fail(409,'JOB_REQUEST_CONFLICT','같은 요청 ID에 다른 작업을 사용할 수 없습니다.')
            return {**job_public(old),'reused':True}
        if body.rubricVersionId:
            if body.jobKind != 'EVALUATION' or not c.execute("SELECT id FROM public.rubric_versions WHERE id=%s AND status='ACTIVE'",
                                                            (body.rubricVersionId,)).fetchone():
                fail(422,'INVALID_RUBRIC','평가 작업에는 실제 활성 루브릭 버전을 선택하세요.')
        if body.transcriptionId:
            if body.jobKind != 'EVALUATION' or not c.execute(
                'SELECT id FROM public.transcriptions WHERE owner_id=%s AND submission_id=%s AND id=%s',
                (user['id'],submission_id,body.transcriptionId)).fetchone():
                fail(404,'TRANSCRIPTION_NOT_FOUND','같은 제출의 전사 버전을 선택하세요.')
        if c.execute("SELECT id FROM public.processing_jobs WHERE owner_id=%s AND submission_id=%s AND job_kind=%s "
                     "AND status IN ('WAITING_INTEGRATION','QUEUED','RUNNING')",(user['id'],submission_id,body.jobKind)).fetchone():
            fail(409,'JOB_ALREADY_ACTIVE','같은 제출의 작업이 대기 또는 진행 중입니다.')
        guest_usage(c,user['id'],'AI_REQUESTS')
        row = c.execute('INSERT INTO public.processing_jobs(id,owner_id,submission_id,job_kind,client_request_id,input_sha256, '
                         'rubric_version_id,transcription_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *',
                         (uuid4(),user['id'],submission_id,body.jobKind,body.clientRequestId,
                          submission['content_sha256'],body.rubricVersionId,body.transcriptionId)).fetchone()
    return {**job_public(row),'reused':False}


@router.get('/dev/jobs/{job_id}')
def get_job(job_id: UUID,user: CurrentUser):
    with connect_db() as c:
        row = c.execute('SELECT * FROM public.processing_jobs WHERE owner_id=%s AND id=%s',(user['id'],job_id)).fetchone()
        if not row: fail(404,'JOB_NOT_FOUND','처리 작업이 없습니다.')
        return job_public(row)


@router.post('/dev/jobs/{job_id}/cancel')
def cancel_job(job_id: UUID,user: CurrentUser):
    with connect_db() as c,c.transaction():
        row = c.execute('SELECT * FROM public.processing_jobs WHERE owner_id=%s AND id=%s FOR UPDATE',
                         (user['id'],job_id)).fetchone()
        if not row: fail(404,'JOB_NOT_FOUND','처리 작업이 없습니다.')
        if row['status']=='CANCELLED': return job_public(row)
        if row['status'] in ('SUCCEEDED','FAILED'): fail(409,'JOB_ALREADY_FINISHED','이미 종료한 작업입니다.')
        return job_public(c.execute("UPDATE public.processing_jobs SET status='CANCELLED',lease_token=NULL,lease_expires_at=NULL, "
                                     'finished_at=clock_timestamp(),updated_at=clock_timestamp() WHERE id=%s AND owner_id=%s RETURNING *',
                                     (job_id,user['id'])).fetchone())
