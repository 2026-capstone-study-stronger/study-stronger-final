"""노트/필기 없이 READY PDF를 고정된 제출 사본으로 접수한다.

실제 AI 작업은 아직 연결되지 않았다. 접수만으로 QUEUED/COMPLETED나 점수를 만들지 않는다.
"""
from service_auth import CurrentUser

import hashlib
import json
from typing import Annotated, Literal
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, Query
from pydantic import Field, model_validator
from psycopg.types.json import Jsonb

from database import connect_db
from local_study import NAMESPACE, StrictModel, document_local_header, ready_asset, request_lock
from local_study_config import local_study_settings
from source_storage import fail, inspect_source, verified_path
from processing_storage import latest_job, latest_evaluation, job_public, evaluation_public

router = APIRouter(tags=['로컬 개발용 PDF 제출'], dependencies=[Depends(document_local_header)])


class SubmissionFile(StrictModel):
    fileId: UUID


class SubmissionCreate(StrictModel):
    clientRequestId: UUID
    sessionId: UUID
    artifactType: Literal['CONCEPT_NOTE', 'PROBLEM_SOLVING', 'MIXED'] = 'PROBLEM_SOLVING'
    files: list[SubmissionFile] = Field(min_length=1, max_length=10)
    previousSubmissionId: UUID | None = None

    @model_validator(mode='after')
    def unique_files(self):
        if len({item.fileId for item in self.files}) != len(self.files):
            raise ValueError('같은 PDF를 한 제출 안에 두 번 넣을 수 없습니다.')
        return self


def submission_row(connection, submission_id, *, owner):
    row = connection.execute('SELECT * FROM public.artifact_submissions WHERE id = %s AND owner_id = %s',
                             (submission_id, owner)).fetchone()
    if not row:
        fail(404, 'SUBMISSION_NOT_FOUND', '제출 기록이 없습니다.')
    return row


def submitted_files(connection, submission_id, *, owner):
    return connection.execute(
        'SELECT sf.file_order, sf.file_asset_id, sf.selected_pages, f.sha256, f.mime_type, f.byte_size, f.page_count '
        'FROM public.submission_files sf JOIN public.file_assets f ON f.id = sf.file_asset_id AND f.owner_id = sf.owner_id '
        'WHERE sf.submission_id = %s AND sf.owner_id = %s ORDER BY sf.file_order',
        (submission_id, owner)
    ).fetchall()


def submission_public(row, files, connection=None):
    result = {
        'submissionId': row['id'], 'sessionId': row['session_id'], 'submissionKind': row['submission_kind'],
        'artifactType': row['artifact_type'], 'inputMethod': row['input_method'],
        'clientRequestId': row['client_request_id'], 'contentSha256': row['content_sha256'].strip(),
        'submittedAt': row['submitted_at'], 'previousSubmissionId': row['previous_submission_id'],
        'submissionStatus': 'SUBMITTED', 'gradingStatus': 'NOT_CONFIGURED', 'evaluation': None,
        'files': [{'fileId': f['file_asset_id'], 'fileOrder': f['file_order'], 'selectedPages': f['selected_pages'],
                   'sha256': f['sha256'].strip(), 'mimeType': f['mime_type'], 'byteSize': f['byte_size'],
                   'pageCount': f['page_count'], 'contentUrl': f"/dev/files/{f['file_asset_id']}/content"} for f in files]
    }
    if connection is not None:
        job = latest_job(connection, row['owner_id'], row['id'])
        grading_job = latest_job(connection, row['owner_id'], row['id'],'EVALUATION')
        evaluation = latest_evaluation(connection, row['owner_id'], row['id'])
        result['processingStatus'] = job['status'] if job else 'NOT_REQUESTED'
        result['gradingStatus'] = grading_job['status'] if grading_job else 'NOT_CONFIGURED'
        result['evaluation'] = evaluation_public(evaluation) if evaluation else None
    return result


@router.post('/dev/submissions')
def create_submission(body: SubmissionCreate, user: CurrentUser):
    with connect_db() as connection, connection.transaction():
        request_lock(connection, 'submission', body.clientRequestId, owner=user['id'])
        previous = connection.execute(
            'SELECT * FROM public.artifact_submissions WHERE owner_id = %s AND client_request_id = %s',
            (user['id'], body.clientRequestId)
        ).fetchone()
        if previous:
            files = submitted_files(connection, previous['id'], owner=user['id'])
            if (previous['session_id'] != body.sessionId or previous['artifact_type'] != body.artifactType
                    or previous['previous_submission_id'] != body.previousSubmissionId
                    or [f['file_asset_id'] for f in files] != [item.fileId for item in body.files]):
                fail(409, 'SUBMISSION_REQUEST_CONFLICT', '같은 제출 요청 ID에 다른 내용을 사용할 수 없습니다.')
            return {**submission_public(previous, files, connection), 'reused': True}

        session = connection.execute(
            "SELECT id FROM public.learning_sessions WHERE id = %s AND owner_id = %s AND session_kind = 'FILE_STUDY' FOR SHARE",
            (body.sessionId, user['id'])
        ).fetchone()
        if not session:
            fail(404, 'SESSION_NOT_FOUND', 'PDF를 제출할 학습 세션이 없습니다.')
        if body.previousSubmissionId:
            old = submission_row(connection, body.previousSubmissionId, owner=user['id'])
            if old['session_id'] != body.sessionId or old['artifact_type'] != body.artifactType:
                fail(422, 'PREVIOUS_SUBMISSION_MISMATCH', '수정 전 제출은 같은 세션·학습 유형이어야 합니다.')

        settings = local_study_settings()
        assets = {}
        # 여러 PDF가 겹치는 동시 제출도 동일 순서로 잠근다.
        for item in sorted(body.files, key=lambda x: str(x.fileId)):
            asset = ready_asset(connection, item.fileId, lock=True, owner=user['id'])
            if asset['asset_kind'] != 'SOURCE_PDF':
                fail(422, 'PDF_REQUIRED', '채점 제출에는 PDF를 선택하세요. 이미지는 저장·다운로드만 지원합니다.')
            info = inspect_source(verified_path(settings, asset), settings)
            if info.asset_kind != 'SOURCE_PDF' or info.page_count != asset['page_count']:
                fail(503, 'SOURCE_METADATA_MISMATCH', '저장 PDF의 페이지 정보를 확인하세요.')
            assets[item.fileId] = (asset, list(range(1, info.page_count + 1)))
        if sum(len(pages) for _, pages in assets.values()) > min(settings.max_pdf_pages, 20):
            fail(413, 'SUBMISSION_PAGE_LIMIT', '제출한 PDF의 총 페이지 수가 로컬 한도를 초과합니다.')
        # UUID가 아닌 실제 바이트·페이지·순서의 해시. 전체 PDF 제출 계약의 버전은 로컬 개발용이다.
        manifest = {'contract': 'PDF_FULL_DOCUMENT_V1', 'files': [
            {'sha256': assets[item.fileId][0]['sha256'].strip(), 'pages': assets[item.fileId][1]}
            for item in body.files]}
        digest = hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        submission_id = uuid5(NAMESPACE, f'{user["id"]}:submission:{body.clientRequestId}')
        row = connection.execute(
            'INSERT INTO public.artifact_submissions(id, owner_id, session_id, submission_kind, artifact_type, '
            'client_request_id, content_sha256, previous_submission_id, submitted_at, input_method) '
            "VALUES (%s, %s, %s, 'LEARNING', %s, %s, %s, %s, clock_timestamp(), 'PDF') RETURNING *",
            (submission_id, user['id'], body.sessionId, body.artifactType, body.clientRequestId,
             digest, body.previousSubmissionId)
        ).fetchone()
        for order, item in enumerate(body.files, start=1):
            connection.execute(
                'INSERT INTO public.submission_files(id, owner_id, submission_id, file_asset_id, file_order, selected_pages) '
                'VALUES (%s, %s, %s, %s, %s, %s)',
                (uuid5(NAMESPACE, f'{submission_id}:file:{order}'), user['id'], submission_id,
                 item.fileId, order, Jsonb(assets[item.fileId][1]))
            )
        return {**submission_public(row, submitted_files(connection, submission_id, owner=user['id']), connection), 'reused': False}


@router.get('/dev/submissions')
def list_submissions(user: CurrentUser, sessionId: UUID | None = None,
                     limit: Annotated[int, Query(ge=1, le=100)] = 50,
                     offset: Annotated[int, Query(ge=0)] = 0):
    with connect_db() as connection, connection.transaction():
        connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        condition = 'AND session_id = %s' if sessionId else ''
        params = (user['id'], sessionId, limit + 1, offset) if sessionId else (user['id'], limit + 1, offset)
        rows = connection.execute(f'SELECT * FROM public.artifact_submissions WHERE owner_id = %s {condition} '
                                  'ORDER BY submitted_at DESC, id LIMIT %s OFFSET %s', params).fetchall()
        items = [submission_public(r, submitted_files(connection, r['id'], owner=user['id']), connection) for r in rows[:limit]]
    return {'items': items, 'hasMore': len(rows) > limit}


@router.get('/dev/submissions/{submission_id}')
def get_submission(submission_id: UUID, user: CurrentUser):
    with connect_db() as connection, connection.transaction():
        connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        return submission_public(submission_row(connection, submission_id, owner=user['id']), submitted_files(connection, submission_id, owner=user['id']), connection)


@router.get('/dev/submissions/{submission_id}/status')
def get_submission_status(submission_id: UUID, user: CurrentUser):
    with connect_db() as connection, connection.transaction():
        connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        row = submission_row(connection, submission_id, owner=user['id'])
        job = latest_job(connection, user['id'], submission_id)
        grading_job = latest_job(connection, user['id'], submission_id,'EVALUATION')
        result = latest_evaluation(connection, user['id'], submission_id)
    return {'submissionId': row['id'], 'submissionStatus': 'SUBMITTED',
            'processingStatus':job['status'] if job else 'NOT_REQUESTED',
            'gradingStatus': grading_job['status'] if grading_job else 'NOT_CONFIGURED',
            'job': job_public(job) if job else None,
            'evaluation': evaluation_public(result) if result else None,
            'message': '저장된 실제 처리 상태입니다. 새 요청은 AI 어댑터 연결 전까지 WAITING_INTEGRATION입니다.'}


@router.get('/dev/submissions/{submission_id}/result')
def get_submission_result(submission_id: UUID, user: CurrentUser):
    with connect_db() as connection, connection.transaction():
        connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        submission_row(connection, submission_id, owner=user['id'])
        result = latest_evaluation(connection, user['id'], submission_id)
        if result:
            return evaluation_public(result)
        job = latest_job(connection, user['id'], submission_id)
        if job:
            fail(409, 'RESULT_NOT_READY', '아직 확정한 평가 결과가 없습니다. 상태 조회로 진행 상황을 확인하세요.')
    fail(503, 'AI_GRADING_NOT_CONNECTED', 'PDF 제출은 저장되었습니다. 실제 채점 결과는 AI 서버 연결 후 제공됩니다.')


@router.get('/dev/submissions/{submission_id}/transcription')
def get_transcription(submission_id: UUID,user: CurrentUser):
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        submission_row(c,submission_id,owner=user['id'])
        row=c.execute('SELECT * FROM public.transcriptions WHERE owner_id=%s AND submission_id=%s '
                       'ORDER BY version_no DESC LIMIT 1',(user['id'],submission_id)).fetchone()
        if not row: fail(409,'TRANSCRIPTION_NOT_READY','아직 저장된 전사 결과가 없습니다.')
        return {'transcriptionId':row['id'],'submissionId':row['submission_id'],'version':row['version_no'],
                'schemaVersion':row['schema_version'],'rawOutput':row['raw_output'],'createdAt':row['created_at']}
