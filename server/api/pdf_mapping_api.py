"""Account-scoped mapping API; no PDF parser or OCR on the request path."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, Response
from pydantic import Field, model_validator

from database import connect_db
from local_study import StrictModel, ready_asset, request_lock
from local_study_config import PDF_RANGE_MAX_SOURCE_BYTES, PDF_RANGE_MAX_SOURCE_PAGES, local_study_settings
from pdf_page_mapping import MAX_BOOK_PAGE, VERSION, convert_range, effective_pages, page_row
from service_auth import CurrentUser
from source_storage import fail

router = APIRouter(prefix='/api/v1/files/{file_id}/page-mapping', tags=['교재 쪽수'])
Book = Annotated[int, Field(strict=True, ge=1, le=MAX_BOOK_PAGE)]
KEY = 'owner_id=%s AND file_id=%s AND sha256=%s AND algorithm_version=%s'
SUMMARY = 'status, error_code, created_at, updated_at'


class BookRange(StrictModel):
    firstBookPage: Book
    lastBookPage: Book


class Anchor(StrictModel):
    pdfPage: Annotated[int, Field(strict=True, ge=1)]
    # null removes a correction; [] confirms an unnumbered sheet.
    bookPages: list[Book] | None = Field(max_length=2)

    @model_validator(mode='after')
    def distinct(self):
        if self.bookPages and self.bookPages != sorted(set(self.bookPages)):
            raise ValueError('bookPages must be distinct and ordered')
        return self


class Corrections(StrictModel):
    anchors: list[Anchor] = Field(min_length=1, max_length=PDF_RANGE_MAX_SOURCE_PAGES)


def asset_key(c, owner, file_id):
    asset = ready_asset(c, file_id, owner=owner)
    if asset['asset_kind'] != 'SOURCE_PDF':
        fail(400, 'PDF_REQUIRED', 'PDF 파일을 선택하세요.')
    return asset, (owner, file_id, asset['sha256'].strip(), VERSION)


def summary(asset, job):
    return {'fileId': asset['id'], 'algorithmVersion': VERSION, 'pageCount': asset['page_count'],
            'status': job['status'] if job else 'NOT_REQUESTED', 'errorCode': job and job['error_code'],
            'createdAt': job and job['created_at'], 'updatedAt': job and job['updated_at']}


@router.post('/analyze')
def enqueue(file_id: UUID, user: CurrentUser, response: Response, retryFailed: bool = False):
    with connect_db() as c, c.transaction():
        asset, key = asset_key(c, user['id'], file_id)
        if (asset['byte_size'] > min(local_study_settings().max_upload_bytes, PDF_RANGE_MAX_SOURCE_BYTES)
                or asset['page_count'] > PDF_RANGE_MAX_SOURCE_PAGES):
            fail(413, 'MAPPING_SOURCE_LIMIT', '교재 분석 파일 한도를 초과했습니다.')
        c.execute('INSERT INTO public.pdf_mapping_jobs(owner_id,file_id,sha256,algorithm_version) '
                  'VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING', key)
        if retryFailed:
            c.execute(f"UPDATE public.pdf_mapping_jobs SET status='QUEUED',error_code=NULL,attempts=0,"
                      f"updated_at=now() WHERE {KEY} AND status='FAILED'", key)
        job = c.execute(f'SELECT {SUMMARY} FROM public.pdf_mapping_jobs WHERE {KEY}', key).fetchone()
        if job['status'] in ('QUEUED', 'RUNNING'):
            response.status_code = 202
        return summary(asset, job)


@router.get('/status')
def status(file_id: UUID, user: CurrentUser):
    with connect_db() as c:
        asset, key = asset_key(c, user['id'], file_id)
        job = c.execute(f'SELECT {SUMMARY} FROM public.pdf_mapping_jobs WHERE {KEY}', key).fetchone()
        return summary(asset, job)


def mapping(file_id, owner):
    with connect_db() as c, c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        asset, key = asset_key(c, owner, file_id)
        job = c.execute(f'SELECT {SUMMARY}, result FROM public.pdf_mapping_jobs WHERE {KEY}', key).fetchone()
        if not job or job['status'] not in ('READY', 'FAILED'):
            fail(409, 'MAPPING_NOT_READY', '분석 상태를 먼저 확인하세요.')
        corrections = c.execute('SELECT pdf_page,book_pages FROM public.pdf_mapping_anchors '
                                'WHERE owner_id=%s AND file_id=%s', key[:2]).fetchall()
    if job['result'] is None:
        auto = [page_row(i, reason='ANALYSIS_FAILED') for i in range(1, asset['page_count'] + 1)]
        warnings = [job['error_code']]
    else:
        auto, warnings = job['result']['pages'], job['result']['warnings']
    pages = effective_pages(auto, {r['pdf_page']: r['book_pages'] for r in corrections})
    return {**summary(asset, job), 'pages': pages, 'warnings': warnings}


@router.get('')
def results(file_id: UUID, user: CurrentUser):
    return mapping(file_id, user['id'])


@router.post('/range')
def book_range(file_id: UUID, body: BookRange, user: CurrentUser):
    if body.firstBookPage > body.lastBookPage:
        fail(400, 'INVALID_BOOK_RANGE', '시작 쪽수는 끝 쪽수 이하여야 합니다.')
    return convert_range(mapping(file_id, user['id'])['pages'], body.firstBookPage, body.lastBookPage)


@router.get('/book/{book_page}')
def lookup_book(file_id: UUID, book_page: Annotated[int, Path(ge=1, le=MAX_BOOK_PAGE)], user: CurrentUser):
    result = convert_range(mapping(file_id, user['id'])['pages'], book_page, book_page)
    if not result['pdfPages']:
        fail(404, 'BOOK_PAGE_NOT_FOUND', '매핑된 책 쪽수가 없습니다.')
    return result


@router.get('/pdf/{pdf_page}')
def lookup_pdf(file_id: UUID, pdf_page: Annotated[int, Path(ge=1)], user: CurrentUser):
    pages = mapping(file_id, user['id'])['pages']
    if pdf_page > len(pages):
        fail(404, 'PDF_PAGE_NOT_FOUND', 'PDF 범위를 벗어났습니다.')
    return pages[pdf_page - 1]


@router.patch('/anchors')
def correct(file_id: UUID, body: Corrections, user: CurrentUser):
    with connect_db() as c, c.transaction():
        asset, key = asset_key(c, user['id'], file_id)
        indices = [a.pdfPage for a in body.anchors]
        if max(indices) > asset['page_count'] or len(set(indices)) != len(indices):
            fail(400, 'INVALID_ANCHORS', 'PDF 범위 안의 서로 다른 기준점을 선택하세요.')
        request_lock(c, 'pdf-anchors', file_id, owner=user['id'])
        for a in body.anchors:
            if a.bookPages is None:
                c.execute('DELETE FROM public.pdf_mapping_anchors WHERE owner_id=%s AND file_id=%s '
                          'AND pdf_page=%s', (*key[:2], a.pdfPage))
            else:
                c.execute('INSERT INTO public.pdf_mapping_anchors(owner_id,file_id,pdf_page,book_pages) '
                          'VALUES (%s,%s,%s,%s) ON CONFLICT (owner_id,file_id,pdf_page) DO UPDATE SET '
                          'book_pages=excluded.book_pages, updated_at=now()', (*key[:2], a.pdfPage, a.bookPages))
    return {'fileId': file_id, 'updatedPdfPages': indices}
