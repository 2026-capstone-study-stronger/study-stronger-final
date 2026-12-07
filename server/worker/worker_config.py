"""API와 별도 프로세스 워커가 공유하는 명시적 설정. 비밀 값은 repr에 포함하지 않는다."""
import importlib
import os
import sys
from dataclasses import dataclass,field
from functools import lru_cache
from pathlib import Path
from dotenv import dotenv_values
from database import DatabaseConfigurationError
from worker_runtime import MeteredClient
from worker_page_control import provider_slot

AI_REVISION='a473397d728efa12cce96f533b0a32e6006efb35'

@dataclass(frozen=True)
class WorkerSettings:
    enabled: bool
    repo: Path
    mock: bool
    key: str=field(repr=False)
    model: str|None=None
    lease_seconds: int=300
    max_job_claims: int=3
    workspace_id: str|None=field(default=None,repr=False)
    feedback_enabled: bool=False
    feedback_bank: Path|None=None
    feedback_mapping_db: Path|None=None
    poll_interval_ms: int=250
    transcription_concurrency: int=2
    api_concurrency: int=4
    transcription_jobs: int=2
    render_dpi: int=150
    request_seconds: int=90
    total_seconds: int=300
    transcription_retries: int=1
    review_pages: int=2
    review_model: str|None=None
    grading_votes_enabled: bool=False

def worker_settings():
    project_dir=Path(__file__).resolve().parent
    values=dotenv_values(project_dir/'.env',interpolate=False)
    def val(k,d=''):return os.environ.get(k,values.get(k) or d)
    def integer(k,d,low,high):
        try:n=int(val(k,str(d)))
        except ValueError:raise DatabaseConfigurationError(f'invalid {k}') from None
        if not low<=n<=high:raise DatabaseConfigurationError(f'invalid {k}')
        return n
    def path(k):
        value=val(k)
        if not value:return None
        p=Path(value)
        return (p if p.is_absolute() else project_dir/p).resolve()
    enabled=val('AI_WORKER_ENABLED','false')
    if enabled not in ('true','false'):raise DatabaseConfigurationError('invalid AI_WORKER_ENABLED')
    mock=val('AI_MOCK','0')
    if mock not in ('0','1'):raise DatabaseConfigurationError('invalid AI_MOCK')
    feedback=val('AI_FEEDBACK_ENABLED','false')
    if feedback not in ('true','false'):raise DatabaseConfigurationError('invalid AI_FEEDBACK_ENABLED')
    grading_votes=val('AI_GRADING_VOTES_ENABLED','false')
    if grading_votes not in ('true','false'):raise DatabaseConfigurationError('invalid AI_GRADING_VOTES_ENABLED')
    bank,mapping=path('AI_FEEDBACK_BANK_PATH'),path('AI_FEEDBACK_MAPPING_DB')
    if mapping and not bank:raise DatabaseConfigurationError('AI_FEEDBACK_MAPPING_DB requires AI_FEEDBACK_BANK_PATH')
    repo=Path(val('AI_REPO_PATH','../ai'))
    if not repo.is_absolute():repo=project_dir/repo
    return WorkerSettings(enabled=enabled=='true',repo=repo.resolve(),mock=mock=='1',
                          key=val('ANTHROPIC_API_KEY'),model=val('AI_MODEL') or None,
                          lease_seconds=integer('AI_LEASE_SECONDS',300,30,3600),
                          max_job_claims=integer('AI_MAX_JOB_CLAIMS',3,1,10),
                          workspace_id=val('ANTHROPIC_WORKSPACE_ID') or None,
                          feedback_enabled=feedback=='true',feedback_bank=bank,feedback_mapping_db=mapping,
                          poll_interval_ms=integer('AI_POLL_INTERVAL_MS',250,50,10000),
                          transcription_concurrency=integer('AI_TRANSCRIPTION_CONCURRENCY',2,1,4),
                          api_concurrency=integer('AI_GLOBAL_API_CONCURRENCY',4,1,32),
                          transcription_jobs=integer('AI_TRANSCRIPTION_JOBS',2,1,8),
                          render_dpi=integer('AI_TRANSCRIPTION_DPI',150,100,300),
                          request_seconds=integer('AI_TRANSCRIPTION_REQUEST_SECONDS',90,1,300),
                          total_seconds=integer('AI_TRANSCRIPTION_TOTAL_SECONDS',300,1,1800),
                          transcription_retries=integer('AI_TRANSCRIPTION_RETRIES',1,0,3),
                          review_pages=integer('AI_TRANSCRIPTION_REVIEW_PAGES',2,0,20),
                          review_model=val('AI_TRANSCRIPTION_REVIEW_MODEL') or None,
                          grading_votes_enabled=grading_votes=='true')

def make_worker_client(adapter,settings):
    """.env 비밀 값을 명시적으로 전달한다. 공급자 호출은 이 함수가 하지 않는다."""
    client=adapter.make_client(key=settings.key,mock=settings.mock,**({'model':settings.model} if settings.model else {}))
    if settings.workspace_id is not None:
        # 고정된 AI 모듈의 AIClient는 이 속성을 HTTP 요청 헤더에 사용한다.
        client.workspace_id=settings.workspace_id
    client.transcription_concurrency = settings.transcription_concurrency
    options = getattr(adapter, 'TranscriptionOptions', None)
    if options is not None:
        client.transcription_options = options(
            request_seconds=settings.request_seconds, total_seconds=settings.total_seconds,
            retries=settings.transcription_retries, review_pages=settings.review_pages,
            review_model=settings.review_model, dpi=settings.render_dpi)
    remaining = getattr(adapter, 'request_remaining', lambda: None)
    return MeteredClient(client, slot=lambda: provider_slot(
        settings.api_concurrency, remaining, timeout=settings.request_seconds))

@lru_cache
def load_adapter(repo):
    directory=Path(repo)/'12_코드'/'pipeline'
    if not (directory/'worker_adapter.py').is_file():raise DatabaseConfigurationError('check the integrated ai/ directory or AI_REPO_PATH')
    sys.path.insert(0,str(directory))
    try:
        module=importlib.import_module('worker_adapter')
        transcription=importlib.import_module('transcribe')
    except ImportError:
        raise DatabaseConfigurationError('install requirements-worker.txt and check AI_REPO_PATH') from None
    if Path(module.__file__).resolve().parent!=directory.resolve():raise DatabaseConfigurationError('conflicting AI adapter import')
    if Path(transcription.__file__).resolve().parent!=directory.resolve():raise DatabaseConfigurationError('conflicting AI transcription import')
    if module.CONTRACT_VERSION!='AI_20261027':raise DatabaseConfigurationError('unsupported AI contract version')
    # Each selected page gets its own model output budget, as in the 69d8cc6 integration.
    transcription.CHUNK = 1
    return module

def require_worker():
    from source_storage import fail
    settings=worker_settings()
    if not settings.enabled:fail(503,'AI_NOT_CONFIGURED','AI_WORKER_ENABLED 설정과 워커 실행 상태를 확인하세요.')
    if not settings.mock and not settings.key:fail(503,'AI_NOT_CONFIGURED','서버 AI 인증 설정을 확인하세요.')
    load_adapter(settings.repo)
    return settings
