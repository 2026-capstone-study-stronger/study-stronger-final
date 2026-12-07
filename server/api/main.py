"""DB 명세 MVP v5.1에 맞춘 로컬 구현 1단계. Python 3.10 이상."""

import psycopg
from fastapi import FastAPI, Request, APIRouter
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler

from catalog import router as catalog_router
from auth_probe import router as auth_probe_router
from auth_api import router as auth_router
from local_study import router as local_study_router, LocalStudyGuard
from integration_access import IntegrationAccessMiddleware
from pdf_submissions import router as submission_router
from pdf_mapping_api import router as pdf_mapping_router
from processing import router as processing_router
from question_bank import router as question_bank_router
from curriculum_api import router as curriculum_router
from learning_history import router as history_router
from retention import router as retention_router
from learner_api import router as learner_router

from recall_bank_api import router as recall_bank_router

from database import (
    DatabaseConfigurationError,
    database_error_message,
    get_database_info,
    get_subjects,
)

app = FastAPI(
    title='공부해야 강해짐 - v5.1 기반 구현',
    version='0.10.0',
    description=(
        '사전 조회, 로컬 파일·타이머·PDF 제출, 처리 요청·상태, 문제은행 정답 판정과 기록·캘린더를 제공합니다. '
        'AI 전사·학생 확인·문항별 평가를 별도 워커에서 처리합니다. '
        '소셜 회원가입·서비스 세션과 독립 게스트로 개인 학습 데이터를 분리하고 독립 평가의 과목별 Rating을 제공합니다.'
    ),
)

app.include_router(catalog_router)
app.include_router(auth_probe_router)
app.include_router(auth_router)
app.include_router(local_study_router)
app.include_router(submission_router)
app.include_router(pdf_mapping_router)
app.include_router(processing_router)
app.include_router(question_bank_router)
app.include_router(history_router)
app.include_router(curriculum_router)
app.include_router(retention_router)
app.include_router(learner_router)

app.include_router(recall_bank_router)
from prototype_api import router as prototype_router
app.include_router(prototype_router)
# Keep the opt-in local diagnostic URLs, and expose authenticated app contracts
# for processing jobs, question runs, retention and the shared curriculum.
account_routes = APIRouter(prefix='/api/v1')
for source in (processing_router, question_bank_router, retention_router, curriculum_router):
    for route in source.routes:
        account_routes.add_api_route(route.path.removeprefix('/dev'), route.endpoint,
                                     methods=list(route.methods), tags=['학습 기록·복습'])
app.include_router(account_routes)
from learning_link_api import router as learning_link_router
app.include_router(learning_link_router)
app.add_middleware(LocalStudyGuard)
app.add_middleware(IntegrationAccessMiddleware)


@app.exception_handler(OSError)
async def storage_error_handler(request: Request, error: OSError):
    return JSONResponse(status_code=503, content={
        'errorCode': 'STORAGE_UNAVAILABLE', 'message': '파일 저장소를 읽거나 쓸 수 없습니다. 저장 경로와 권한을 확인하세요.'})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, error: RequestValidationError):
    if request.url.path.startswith('/api/v1/'):
        return JSONResponse(status_code=400,content={'errorCode':'INVALID_REQUEST','message':'요청 필드·UUID·날짜·형식을 확인하세요.'})
    if request.url.path.startswith('/dev/auth/'):
        # Validation errors may contain the rejected input: never echo auth tokens.
        return JSONResponse(status_code=422, content={
            'errorCode': 'INVALID_REQUEST', 'message': '인증 검증 요청의 형식을 확인하세요.'})
    return await request_validation_exception_handler(request, error)


@app.exception_handler(DatabaseConfigurationError)
async def configuration_error_handler(request: Request, error: DatabaseConfigurationError):
    return JSONResponse(
        status_code=503,
        content={'errorCode': 'DATABASE_CONFIG_INVALID', 'message': str(error)},
    )


@app.exception_handler(psycopg.Error)
async def postgres_error_handler(request: Request, error: psycopg.Error):
    # 원본 DB 오류나 접속 문자열/비밀번호를 응답에 노출하지 않는다.
    return JSONResponse(
        status_code=503,
        content={'errorCode': 'DATABASE_UNAVAILABLE', 'message': database_error_message(error)},
    )


@app.get('/health', tags=['연결 확인'])
def health():
    """FastAPI 프로세스가 응답하는지 확인한다. DB 연결은 /health/db에서 확인한다."""
    return {'status': 'ok', 'service': 'study-rpg-backend'}


@app.get('/health/db', tags=['연결 확인'])
def database_health():
    """실제 DB에 접속하여 현재 DB 이름과 사용자 이름을 조회한다."""
    return get_database_info()


@app.get('/dev/subjects', tags=['개발용 조회'])
def subjects_probe():
    """public.subjects에 저장된 활성 과목을 실제 조회한다."""
    return {'items': get_subjects()}

from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.exception_handlers import http_exception_handler

@app.exception_handler(StarletteHTTPException)
async def api_http_error(request, error):
    if request.url.path.startswith('/api/v1/'):
        code=error.status_code
        detail=error.detail if isinstance(error.detail,dict) else {'errorCode':'HTTP_ERROR','message':str(error.detail)}
        if code==422:code=400
        return JSONResponse(status_code=code,content=detail,headers=error.headers)
    return await http_exception_handler(request,error)
