"""/api/v1 학습 API. 개발 사용자 범위에서 별도 AI 워커와 연결한다."""
from service_auth import CurrentUser
from datetime import date
from dataclasses import replace
from io import BytesIO
from typing import Annotated,Literal
from uuid import UUID,uuid4,uuid5
from fastapi import APIRouter,Depends,File,Form,Query,Response,UploadFile
from fastapi.responses import FileResponse
from pydantic import Field,model_validator
from psycopg.types.json import Jsonb
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError
import catalog
import local_study
from database import connect_db
from local_study import StrictModel,ready_asset,request_lock,NAMESPACE
from local_study_config import local_study_settings, PDF_RANGE_MAX_SOURCE_PAGES, PDF_RANGE_MAX_SOURCE_BYTES
from source_storage import fail,inspect_source,verified_path
from prototype_contracts import digest
from prototype_storage import read_transcription,read_evaluation
from prototype_reporting import calendar_data,statistics_data
from worker_config import require_worker,worker_settings,load_adapter
from ai_workflow import request_evaluation,workflow_status,workflow_result,confirm,NS
from worker_images import verified_image
from learning_history import date_range
from integration_access import integration_settings

router=APIRouter(prefix='/api/v1',tags=['학습 v1'])

SUBMISSION_MAX_PAGES = 20


def pdf_range_limits(settings):
    return {
        'maxSourcePages': PDF_RANGE_MAX_SOURCE_PAGES,
        'maxSourceBytes': min(PDF_RANGE_MAX_SOURCE_BYTES, settings.max_upload_bytes),
        'maxRangePages': min(SUBMISSION_MAX_PAGES, settings.max_pdf_pages),
        'maxSubmissionPages': SUBMISSION_MAX_PAGES,
    }

def file_v1(data):
    return {**data,'contentUrl':f"/api/v1/files/{data['fileId']}/content"}

def upload_file_v1(file:Annotated[UploadFile,File()],clientUploadId:Annotated[UUID,Form()],user:CurrentUser):
    return file_v1(local_study.upload_source(file,clientUploadId,user))

@router.post('/files/textbook')
def upload_textbook(file: Annotated[UploadFile, File()], clientUploadId: Annotated[UUID, Form()], user: CurrentUser):
    settings = local_study_settings()
    limits = pdf_range_limits(settings)
    source_limits = replace(settings, max_upload_bytes=limits['maxSourceBytes'],
                            max_pdf_pages=limits['maxSourcePages'])
    return file_v1(local_study.store_source(file, clientUploadId, user, source_limits, pdf_only=True))

@router.post('/files/pdf-range', response_class=Response, responses={
    200: {'content': {'application/pdf': {'schema': {'type': 'string', 'format': 'binary'}}}}
})
def extract_pdf_range(
    file: Annotated[UploadFile, File()],
    user: CurrentUser,
    firstPage: Annotated[int | None, Form(ge=1, le=PDF_RANGE_MAX_SOURCE_PAGES)] = None,
    lastPage: Annotated[int | None, Form(ge=1, le=PDF_RANGE_MAX_SOURCE_PAGES)] = None,
    pages: Annotated[list[int] | None, Form(max_length=SUBMISSION_MAX_PAGES)] = None,
):
    """Extract one inclusive range or repeated page numbers in source order."""
    limits = pdf_range_limits(local_study_settings())
    max_bytes = limits['maxSourceBytes']
    max_pages = limits['maxRangePages']

    if pages is None:
        if firstPage is None or lastPage is None or firstPage > lastPage:
            fail(422, 'INVALID_PDF_RANGE', '올바른 시작·끝 쪽을 입력해주세요.')
        selected = list(range(firstPage, lastPage + 1))
    else:
        if firstPage is not None or lastPage is not None:
            fail(422, 'INVALID_PDF_RANGE', '시작·끝 쪽 또는 개별 쪽 목록 중 하나를 사용해주세요.')
        if not pages or len(set(pages)) != len(pages) or min(pages) < 1:
            fail(422, 'INVALID_PDF_RANGE', '중복 없이 1쪽부터 개별 쪽을 선택해주세요.')
        selected = sorted(pages)
    if len(selected) > max_pages:
        fail(422, 'INVALID_PDF_RANGE', f'최대 {max_pages}쪽까지 선택할 수 있어요.')

    data = file.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        fail(413, 'UPLOAD_SIZE_LIMIT', '파일 크기가 업로드 한도를 초과합니다.')
    if not data.startswith(b'%PDF-'):
        fail(415, 'INVALID_SOURCE', '정상적인 PDF를 선택해주세요.')
    try:
        reader = PdfReader(BytesIO(data), strict=True)
        if reader.is_encrypted:
            fail(415, 'ENCRYPTED_PDF', '암호를 해제한 PDF를 선택해주세요.')
        page_count = len(reader.pages)
        if not 1 <= page_count <= PDF_RANGE_MAX_SOURCE_PAGES:
            fail(413, 'PDF_PAGE_LIMIT', f'원본 PDF는 최대 {PDF_RANGE_MAX_SOURCE_PAGES}쪽까지 가능합니다.')
        if selected[-1] > page_count:
            fail(422, 'INVALID_PDF_RANGE', '원본 페이지 안에서 시작·끝 쪽을 선택해주세요.')
        writer = PdfWriter()
        writer.append(reader, pages=[page - 1 for page in selected], import_outline=False)
        output = BytesIO()
        writer.write(output)
        if output.tell() > max_bytes:
            fail(413, 'UPLOAD_SIZE_LIMIT', '선택한 페이지의 PDF 크기가 업로드 한도를 초과합니다.')
    except (PyPdfError, OSError, ValueError, IndexError, KeyError, TypeError, RecursionError, OverflowError):
        fail(415, 'INVALID_SOURCE', 'PDF를 읽거나 선택한 구간을 저장할 수 없습니다.')
    return Response(output.getvalue(), media_type='application/pdf', headers={
        'Cache-Control': 'private, no-store',
        'X-Content-Type-Options': 'nosniff',
    })


def list_files_v1(user:CurrentUser,limit:Annotated[int,Query(ge=1,le=100)]=50,
                  offset:Annotated[int,Query(ge=0)]=0):
    result=local_study.list_sources(user,limit,offset)
    return {**result,'items':[file_v1(row) for row in result['items']]}

def get_file_v1(file_id:UUID,user:CurrentUser):
    return file_v1(local_study.get_source(file_id,user))

@router.get('/connection',tags=['연결 확인'])
def connection():
    """접속 키·IP·Host·CORS 확인. DB와 AI에는 접속하지 않는다."""
    ai=worker_settings()
    return {'status':'ok','apiVersion':'0.10.0','accessMode':integration_settings().mode,
            'userScope':'AUTHENTICATED_ACCOUNT','pdfRangeAvailable':True,
            'pdfPageSelectionAvailable':True,'pdfPageMappingAvailable':True,'pdfRangeLimits':pdf_range_limits(local_study_settings()),
            'aiEvaluationAvailable':bool(ai.enabled and (ai.mock or ai.key))}

# 10/2 문서에서 구체 body가 없던 파일/세션은 기존 저장 계약을 그대로 사용한다.
router.add_api_route('/subjects',catalog.list_subjects,methods=['GET'],response_model=catalog.SubjectList)
router.add_api_route('/subjects/{subject_id}/units',catalog.list_units,methods=['GET'],response_model=catalog.UnitList)
router.add_api_route('/units/{unit_id}/concepts',catalog.list_concepts,methods=['GET'],response_model=catalog.ConceptList)
router.add_api_route('/files',upload_file_v1,methods=['POST'])
router.add_api_route('/files',list_files_v1,methods=['GET'])
router.add_api_route('/files/{file_id}',get_file_v1,methods=['GET'])
router.add_api_route('/files/{file_id}/content',local_study.get_source_content,methods=['GET'])
router.add_api_route('/sessions',local_study.create_session,methods=['POST'])
router.add_api_route('/sessions',local_study.list_sessions,methods=['GET'])
router.add_api_route('/sessions/{session_id}',local_study.get_session,methods=['GET'])
for action in ['start','pause','resume','finish']:
    router.add_api_route('/sessions/{session_id}/'+action,getattr(local_study,action+'_session'),methods=['POST'])

class SubmissionCreateV1(StrictModel):
    clientRequestId: UUID
    sessionId: UUID
    type: Literal['CONCEPT_NOTE','PROBLEM_SOLVING','MIXED']
    inputMethod: Literal['PDF','CAMERA','GALLERY']
    fileIds: list[UUID]=Field(min_length=1,max_length=SUBMISSION_MAX_PAGES)
    previousSubmissionId: UUID|None=None
    @model_validator(mode='after')
    def unique(self):
        if len(self.fileIds)!=len(set(self.fileIds)):raise ValueError('duplicate fileId')
        return self

def submission_response(c,row):
    pages=c.execute('SELECT page_no AS page,file_asset_id AS "fileId",page_in_file AS "pageInFile",mime_type AS "mimeType" '
                    'FROM public.submission_pages WHERE owner_id=%s AND submission_id=%s ORDER BY page_no',(row['owner_id'],row['id'])).fetchall()
    files=c.execute('SELECT file_asset_id FROM public.submission_files WHERE owner_id=%s AND submission_id=%s ORDER BY file_order',(row['owner_id'],row['id'])).fetchall()
    return {'submissionId':row['id'],'sessionId':row['session_id'],'clientRequestId':row['client_request_id'],
            'previousSubmissionId':row['previous_submission_id'],
            'type':row['artifact_type'],'inputMethod':row['input_method'],'fileIds':[x['file_asset_id'] for x in files],
            'pages':pages,'submissionStatus':'SUBMITTED','createdAt':row['created_at'],'submittedAt':row['submitted_at']}

def owned_submission(c,sid,owner):
    r=c.execute('SELECT * FROM public.artifact_submissions WHERE owner_id=%s AND id=%s',(owner,sid)).fetchone()
    if not r:fail(404,'SUBMISSION_NOT_FOUND','제출 기록이 없습니다.')
    return r

@router.post('/submissions',status_code=201)
def submit(body:SubmissionCreateV1,user:CurrentUser,response:Response):
    settings=local_study_settings()
    with connect_db() as c,c.transaction():
        request_lock(c,'submission',body.clientRequestId,owner=user['id'])
        old=c.execute('SELECT * FROM public.artifact_submissions WHERE owner_id=%s AND client_request_id=%s',(user['id'],body.clientRequestId)).fetchone()
        if old:
            data=submission_response(c,old)
            if (old['session_id'],old['artifact_type'],old['input_method'],data['fileIds'],old['previous_submission_id'])!=(body.sessionId,body.type,body.inputMethod,body.fileIds,body.previousSubmissionId):
                fail(409,'IDEMPOTENCY_CONFLICT','같은 요청 ID에 다른 제출을 저장할 수 없습니다.')
            response.status_code=200;return data
        if not c.execute("SELECT id FROM public.learning_sessions WHERE owner_id=%s AND id=%s AND session_kind='FILE_STUDY' FOR SHARE",(user['id'],body.sessionId)).fetchone():
            fail(404,'SESSION_NOT_FOUND','학습 세션이 없습니다.')
        if body.previousSubmissionId:
            request_lock(c,'submission-replace',body.previousSubmissionId,owner=user['id'])
            previous=owned_submission(c,body.previousSubmissionId,user['id'])
            if (previous['session_id'],previous['artifact_type'])!=(body.sessionId,body.type):
                fail(400,'PREVIOUS_SUBMISSION_MISMATCH','같은 세션과 학습 유형의 제출만 교체할 수 있습니다.')
            if c.execute('SELECT id FROM public.artifact_submissions WHERE owner_id=%s AND previous_submission_id=%s',
                         (user['id'],body.previousSubmissionId)).fetchone():
                fail(409,'SUBMISSION_ALREADY_REPLACED','이미 교체한 제출입니다. 현재 제출을 선택하세요.')
        assets={}
        for fid in sorted(body.fileIds,key=str):
            a=ready_asset(c,fid,lock=True,owner=user['id']);info=inspect_source(verified_path(settings,a),settings)
            if a['mime_type']!=info.mime_type or a['page_count']!=info.page_count:fail(503,'SOURCE_METADATA_MISMATCH','원본 파일 정보를 확인하세요.')
            if body.inputMethod in ('CAMERA','GALLERY') and info.mime_type=='application/pdf':fail(400,'INVALID_REQUEST','PDF 포함 제출은 inputMethod=PDF를 사용하세요.')
            assets[fid]=(a,list(range(1,(info.page_count or 1)+1)))
        if sum(len(p) for _,p in assets.values()) > SUBMISSION_MAX_PAGES:
            fail(413, 'SUBMISSION_PAGE_LIMIT', f'한 제출은 최대 {SUBMISSION_MAX_PAGES}쪽입니다.')
        manifest=[{'sha256':assets[f][0]['sha256'].strip(),'pages':assets[f][1]} for f in body.fileIds]
        sid=uuid5(NAMESPACE,f"{user['id']}:submission:{body.clientRequestId}")
        row=c.execute('INSERT INTO public.artifact_submissions(id,owner_id,session_id,submission_kind,artifact_type,client_request_id,content_sha256,submitted_at,input_method,previous_submission_id) '
                      "VALUES(%s,%s,%s,'LEARNING',%s,%s,%s,clock_timestamp(),%s,%s) RETURNING *",
                      (sid,user['id'],body.sessionId,body.type,body.clientRequestId,digest(manifest),body.inputMethod,body.previousSubmissionId)).fetchone()
        for i,fid in enumerate(body.fileIds,1):
            c.execute('INSERT INTO public.submission_files(id,owner_id,submission_id,file_asset_id,file_order,selected_pages) VALUES(%s,%s,%s,%s,%s,%s)',
                      (uuid4(),user['id'],sid,fid,i,Jsonb(assets[fid][1])))
        return submission_response(c,row)

@router.get('/submissions')
def submissions(user:CurrentUser,limit:Annotated[int,Query(ge=1,le=100)]=20,offset:Annotated[int,Query(ge=0)]=0):
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        total=c.execute('SELECT count(*) AS n FROM public.artifact_submissions WHERE owner_id=%s',(user['id'],)).fetchone()['n']
        rows=c.execute('SELECT * FROM public.artifact_submissions WHERE owner_id=%s ORDER BY created_at DESC,id DESC LIMIT %s OFFSET %s',(user['id'],limit,offset)).fetchall()
        return {'items':[submission_response(c,r) for r in rows],'total':total,'limit':limit,'offset':offset}

@router.get('/submissions/{submission_id}')
def submission(submission_id:UUID,user:CurrentUser):
    with connect_db() as c,c.transaction():return submission_response(c,owned_submission(c,submission_id,user['id']))

@router.get('/submissions/{submission_id}/transcription')
def transcription(submission_id:UUID,user:CurrentUser):
    with connect_db() as c,c.transaction():
        owned_submission(c,submission_id,user['id']);data=read_transcription(c,user['id'],submission_id)
        if data is None:fail(409,'TRANSCRIPTION_NOT_READY','저장된 전사 결과가 없습니다.')
        return data

@router.get('/submissions/{submission_id}/result')
@router.get('/submissions/{submission_id}/evaluation',include_in_schema=False)
def evaluation(submission_id:UUID,user:CurrentUser):
    with connect_db() as c,c.transaction():
        owned_submission(c,submission_id,user['id']);data=workflow_result(c,user['id'],submission_id) or read_evaluation(c,user['id'],submission_id)
        if data is None:fail(409,'RESULT_NOT_READY','저장된 평가 결과가 없습니다.')
        return data

class EvaluateRequest(StrictModel):
    clientRequestId: UUID

class TranscriptionEdit(StrictModel):
    blockId: str=Field(pattern=r'^p[0-9]+-b[0-9]+$')
    lineIndex: int|None=Field(default=None,ge=0,strict=True)
    content: str=Field(min_length=1,max_length=20000)

class FinalAnswer(StrictModel):
    itemIndex: int=Field(ge=0,strict=True)
    finalAnswer: str=Field(min_length=1,max_length=256)

class ConfirmationRequest(StrictModel):
    version: int=Field(ge=1,strict=True)
    edits: list[TranscriptionEdit]=Field(default_factory=list,max_length=100)
    answers: list[FinalAnswer]=Field(default_factory=list,max_length=100)
    @model_validator(mode='after')
    def unique(self):
        if len({(x.blockId,x.lineIndex) for x in self.edits})!=len(self.edits):raise ValueError('duplicate edit')
        if len({x.itemIndex for x in self.answers})!=len(self.answers):raise ValueError('duplicate itemIndex')
        return self

@router.post('/submissions/{submission_id}/evaluate',status_code=202)
def evaluate(submission_id:UUID,user:CurrentUser,body:EvaluateRequest|None=None):
    with connect_db() as c,c.transaction():
        owned_submission(c,submission_id,user['id'])
        require_worker()
        request_id=body.clientRequestId if body else uuid5(NS,f'initial:{user["id"]}:{submission_id}')
        return request_evaluation(c,user['id'],submission_id,request_id)

@router.post('/submissions/{submission_id}/transcription/confirm',status_code=202)
def confirm_transcription_v1(submission_id:UUID,body:ConfirmationRequest,user:CurrentUser):
    with connect_db() as c,c.transaction():
        owned_submission(c,submission_id,user['id'])
        settings=require_worker()
        return confirm(c,user['id'],submission_id,body.model_dump(mode='json'),load_adapter(settings.repo))

@router.get('/submissions/{submission_id}/pages/{page}/image')
def page_image(submission_id:UUID,page:int,user:CurrentUser):
    with connect_db() as c:
        owned_submission(c,submission_id,user['id'])
        row=c.execute('SELECT i.* FROM public.transcription_page_images i JOIN public.transcriptions t ON t.id=i.transcription_id AND t.owner_id=i.owner_id '
                      'WHERE i.owner_id=%s AND i.submission_id=%s AND i.page_no=%s ORDER BY t.version_no DESC LIMIT 1',
                      (user['id'],submission_id,page)).fetchone()
        if not row:fail(404,'PAGE_IMAGE_NOT_FOUND','저장된 페이지 이미지가 없습니다.')
        return FileResponse(verified_image(row),media_type=row['mime_type'],headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})

@router.get('/submissions/{submission_id}/status')
def status(submission_id:UUID,user:CurrentUser):
    with connect_db() as c,c.transaction():
        owned_submission(c,submission_id,user['id'])
        pipeline=workflow_status(c,user['id'],submission_id)
        if pipeline:return pipeline
        j=c.execute("SELECT * FROM public.processing_jobs WHERE owner_id=%s AND submission_id=%s AND job_kind='EVALUATION' ORDER BY created_at DESC,id DESC LIMIT 1",
                    (user['id'],submission_id)).fetchone()
        if not j:fail(409,'EVALUATION_NOT_REQUESTED','평가 요청 또는 저장된 결과가 없습니다.')
        if j['status']=='WAITING_INTEGRATION':fail(503,'AI_NOT_CONFIGURED','평가 모듈 연결 대기 중입니다.')
        outcome=c.execute('SELECT api_payload FROM public.evaluation_job_outcomes WHERE owner_id=%s AND job_id=%s',(user['id'],j['id'])).fetchone()
        state={'QUEUED':'QUEUED','RUNNING':'PROCESSING','SUCCEEDED':'COMPLETED','FAILED':'FAILED','CANCELLED':'FAILED'}[j['status']]
        if outcome:state=outcome['api_payload']['status']
        return {'submissionId':submission_id,'jobId':j['id'],'status':state,'stage':'EVALUATING' if state=='PROCESSING' else None,
                'attemptCount':j['attempt_count'],'createdAt':j['created_at'],'startedAt':j['started_at'],'finishedAt':j['finished_at'],
                'error':outcome['api_payload'].get('error') if outcome else {'errorCode':j['error_code'] or 'EVALUATION_FAILED','message':'평가가 완료되지 않았습니다.'} if state=='FAILED' else None}

@router.get('/calendar')
def calendar(user:CurrentUser,startDate:date,endDate:date):
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        return calendar_data(c,user,startDate,endDate)

@router.get('/statistics')
def statistics(user:CurrentUser,startDate:date,endDate:date):
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        return statistics_data(c,user,startDate,endDate)

@router.get('/history')
def history(user:CurrentUser,startDate:date,endDate:date,limit:Annotated[int,Query(ge=1,le=100)]=20,offset:Annotated[int,Query(ge=0)]=0):
    begin,end=date_range(startDate,endDate,user['timezone'])
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        total=c.execute('SELECT count(*) AS n FROM public.v_learning_history WHERE owner_id=%s AND occurred_at>=%s AND occurred_at<%s',(user['id'],begin,end)).fetchone()['n']
        rows=c.execute('SELECT record_id AS "recordId",kind,occurred_at AS "occurredAt",status,session_id AS "sessionId" FROM public.v_learning_history '
                       'WHERE owner_id=%s AND occurred_at>=%s AND occurred_at<%s ORDER BY occurred_at DESC,record_id DESC LIMIT %s OFFSET %s',
                       (user['id'],begin,end,limit,offset)).fetchall()
        return {'items':rows,'total':total,'limit':limit,'offset':offset,'timezone':user['timezone']}

@router.get('/sessions/{session_id}/detail')
def session_detail(session_id:UUID,user:CurrentUser):
    session=local_study.get_session(session_id,user)
    with connect_db() as c,c.transaction():
        rows=c.execute('SELECT * FROM public.artifact_submissions WHERE owner_id=%s AND session_id=%s ORDER BY submitted_at DESC,id DESC',(user['id'],session_id)).fetchall()
        return {'session':session,'submissions':[{'submission':submission_response(c,r),'evaluationResult':workflow_result(c,user['id'],r['id']) or read_evaluation(c,user['id'],r['id'])} for r in rows]}
