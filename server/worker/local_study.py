"""Authenticated source files/timers, with opt-in local diagnostic aliases."""

import ipaddress
import os
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4, uuid5
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, File, Form, Header, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException

from database import DatabaseConfigurationError, connect_db
from local_study_config import PROJECT_DIR, local_study_settings
from service_auth import CurrentUser, guest_usage
from source_storage import fail, source_path, stage_source, verified_path

def document_local_header(x_study_local: Annotated[str, Header(description='로컬 개발 확인용 값 1. 인증 토큰이 아님.')] = '1'):
    # 실제 검사와 외부 요청 차단은 body를 읽기 전 LocalStudyGuard에서 수행한다.
    return x_study_local


router = APIRouter(tags=['로컬 개발용 파일·학습 세션'], dependencies=[Depends(document_local_header)])
LOCAL_PREFIXES = ('/dev/study', '/dev/files', '/dev/submissions', '/dev/sessions', '/dev/jobs',
                  '/dev/questions', '/dev/question-runs', '/dev/calendar', '/dev/history', '/dev/recalls', '/dev/reviews',
                  '/dev/curriculum')
NAMESPACE = UUID('c0e569c5-d12b-4cfa-a269-465b990d362d')


def study_path(path):
    return any(path == prefix or path.startswith(prefix + '/') for prefix in LOCAL_PREFIXES)


def loopback(host):
    if host == 'localhost':
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class LocalStudyGuard:
    """파싱 전에 로컬 범위와 바이트 한도 검사. X-Study-Local은 인증 토큰이 아니다."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or not (scope['path'].startswith('/dev/') or scope['path'].startswith('/api/v1/')):
            return await self.app(scope, receive, send)

        async def reject(status, code, message):
            response = JSONResponse(status_code=status, content={'errorCode': code, 'message': message})
            await response(scope, receive, send)

        try:
            settings = local_study_settings()
        except DatabaseConfigurationError:
            return await reject(503, 'LOCAL_CONFIG_INVALID', '로컬 학습 설정을 확인하세요.')
        api = scope['path'].startswith('/api/v1/')
        auth_diagnostic = scope['path'].startswith('/dev/auth/')
        from auth_verifier import auth_env
        enabled = auth_env('AUTH_DEV_ROUTES_ENABLED', 'false').lower() == 'true' if auth_diagnostic else settings.enabled
        if not api and not enabled:
            return await reject(404, 'LOCAL_STUDY_DISABLED', '로컬 학습 기능이 꺼져 있습니다.')
        headers = {k.decode('latin1').lower(): v.decode('latin1') for k, v in scope['headers']}
        host = headers.get('host', '')
        try:
            parsed_host = urlsplit('http://' + host)
            host_name = parsed_host.hostname or ''
            port = parsed_host.port or 80
        except ValueError:
            return await reject(403, 'LOCAL_ONLY', 'localhost에서만 사용하는 개발 기능입니다.')
        peer = (scope.get('client') or ('', 0))[0]
        if not api and (not loopback(peer) or not loopback(host_name)):
            return await reject(403, 'LOCAL_ONLY', 'localhost에서만 사용하는 개발 기능입니다.')
        origin = headers.get('origin')
        if origin and not api:
            try:
                parsed = urlsplit(origin)
                if parsed.scheme != 'http' or parsed.hostname != host_name or (parsed.port or 80) != port:
                    return await reject(403, 'LOCAL_ONLY', '같은 로컬 주소에서 요청하세요.')
            except ValueError:
                return await reject(403, 'LOCAL_ONLY', '같은 로컬 주소에서 요청하세요.')
        ui_page = scope['path'] == '/dev/study' and scope['method'] == 'GET'
        if not api and not auth_diagnostic and not ui_page and headers.get('x-study-local') != '1':
            return await reject(403, 'LOCAL_HEADER_REQUIRED', 'X-Study-Local: 1 헤더가 필요합니다.')
        # CORS/선택적 네트워크 경계는 바깥 middleware, 개인 인증은 CurrentUser가 검사한다.
        upload = scope['method'] == 'POST' and scope['path'] in (
            '/dev/files', '/api/v1/files', '/api/v1/files/pdf-range', '/api/v1/files/textbook',
        )
        limit = settings.max_upload_bytes + 1024 * 1024 if upload else 128 * 1024
        try:
            length = int(headers.get('content-length', '0'))
            if length < 0:
                return await reject(400, 'INVALID_REQUEST', '요청 크기를 확인하세요.')
            if length > limit:
                return await reject(413, 'UPLOAD_SIZE_LIMIT', '요청 크기가 로컬 한도를 초과합니다.')
        except ValueError:
            return await reject(400, 'INVALID_REQUEST', '요청 크기를 확인하세요.')
        received = 0

        async def bounded_receive():
            nonlocal received
            message = await receive()
            if message['type'] == 'http.request':
                received += len(message.get('body', b''))
                if received > limit:
                    raise HTTPException(413, detail={'errorCode': 'UPLOAD_SIZE_LIMIT', 'message': '요청 크기가 로컬 한도를 초과합니다.'})
            return message

        async def private_send(message):
            if message['type'] == 'http.response.start':
                headers = list(message.get('headers', []))
                if not any(key.lower() == b'cache-control' for key, _ in headers):
                    headers.append((b'cache-control', b'private, no-store'))
                message = {**message, 'headers': headers}
            await send(message)

        await self.app(scope, bounded_receive, private_send)


def request_lock(connection, category: str, client_id: UUID, *, owner):
    connection.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))',
                       (f'{owner}:{category}:{client_id}',))


def file_public(row):
    return {
        'fileId': row['id'], 'assetKind': row['asset_kind'], 'mimeType': row['mime_type'],
        'byteSize': row['byte_size'], 'sha256': row['sha256'].strip(), 'pageCount': row['page_count'],
        'status': row['status'], 'createdAt': row['created_at'], 'verifiedAt': row['verified_at'],
        'clientUploadId': row['client_upload_id'], 'contentUrl': f"/dev/files/{row['id']}/content",
    }


def ready_asset(connection, file_id: UUID, lock=False, *, owner):
    row = connection.execute(
        'SELECT * FROM public.file_assets WHERE id = %s AND owner_id = %s '
        "AND visibility = 'PRIVATE' AND asset_kind IN ('SOURCE_PDF', 'SOURCE_IMAGE') AND status = 'READY'"
        + (' FOR SHARE' if lock else ''), (file_id, owner)
    ).fetchone()
    if not row:
        fail(404, 'FILE_NOT_FOUND', '사용 가능한 저장 파일이 없습니다.')
    return row


@router.get('/dev/study', response_class=HTMLResponse, include_in_schema=False)
def study_page():
    return HTMLResponse((PROJECT_DIR / 'static' / 'account_study.html').read_text(encoding='utf-8'),
                        headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                                 'Content-Security-Policy': "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})


@router.get('/dev/study/config')
def study_config(user: CurrentUser):
    settings = local_study_settings()
    return {'scope': 'LOCAL_DEVELOPMENT_ONLY', 'userStatus': user['status'],
            'maxUploadBytes': settings.max_upload_bytes, 'maxPdfPages': settings.max_pdf_pages,
            'maxImagePixels': settings.max_image_pixels,
            'submissionInputMethods': ['PDF'], 'gradingAvailable': False,
            'acceptedMimeTypes': ['application/pdf', 'image/png', 'image/jpeg']}


@router.post('/dev/files')
def upload_source(file: Annotated[UploadFile, File()], clientUploadId: Annotated[UUID, Form()], user: CurrentUser):
    return store_source(file, clientUploadId, user, local_study_settings())


def store_source(file, clientUploadId, user, settings, *, pdf_only=False):
    tmp_path, size, digest, info = stage_source(file.file, file.filename, file.content_type, settings)
    try:
        if pdf_only and info.asset_kind != 'SOURCE_PDF':
            fail(415, 'PDF_REQUIRED', '교재는 PDF 파일이어야 합니다.')
        with connect_db() as connection, connection.transaction():
            request_lock(connection, 'upload', clientUploadId, owner=user['id'])
            previous = connection.execute(
                'SELECT * FROM public.file_assets WHERE owner_id = %s AND client_upload_id = %s FOR UPDATE',
                (user['id'], clientUploadId)
            ).fetchone()
            if previous:
                if previous['sha256'].strip() != digest or previous['mime_type'] != info.mime_type:
                    fail(409, 'UPLOAD_REQUEST_CONFLICT', '같은 업로드 요청 ID에 다른 파일을 사용할 수 없습니다.')
                if previous['status'] != 'READY' or previous['visibility'] != 'PRIVATE':
                    fail(409, 'UPLOAD_NOT_READY', '기존 업로드의 상태를 확인하세요.')
                verified_path(settings, previous)
                return {**file_public(previous), 'reused': True}

            guest_usage(connection, user['id'], 'UPLOADS')
            guest_usage(connection, user['id'], 'UPLOAD_BYTES', size)

            # 결정적 ID: DB commit 응답이 끊긴 경우 같은 요청으로 안전하게 재시도 가능.
            file_id = uuid5(NAMESPACE, f"{user['id']}:upload:{clientUploadId}")
            key = f'assets/{file_id.hex[:2]}/{file_id}.{info.extension}'
            destination = source_path(settings, key)
            destination.parent.mkdir(parents=True, exist_ok=True)
            connection.execute(
                'INSERT INTO public.file_assets(id, owner_id, visibility, asset_kind, storage_key, mime_type, '
                'byte_size, sha256, page_count, status, client_upload_id, upload_expires_at) '
                "VALUES (%s, %s, 'PRIVATE', %s, %s, %s, %s, %s, %s, 'UPLOADING', %s, now() + interval '1 hour')",
                (file_id, user['id'], info.asset_kind, key, info.mime_type, size, digest, info.page_count, clientUploadId)
            )
            if destination.exists():
                # 앞선 트랜잭션이 rollback되어 원본만 남은 경우 같은 내용만 회수한다.
                verified_path(settings, {'storage_key': key, 'byte_size': size, 'sha256': digest})
            else:
                os.replace(tmp_path, destination)
            result = connection.execute(
                "UPDATE public.file_assets SET status = 'READY', verified_at = clock_timestamp(), upload_expires_at = NULL "
                'WHERE id = %s AND owner_id = %s RETURNING *', (file_id, user['id'])
            ).fetchone()
        return {**file_public(result), 'reused': False}
    finally:
        tmp_path.unlink(missing_ok=True)
        # commit의 성공 여부를 모르는 실패에서도 최종 원본을 삭제하지 않는다.
        # 같은 clientUploadId로 재시도하면 동일 hash의 고아 파일을 회수한다.


@router.get('/dev/files')
def list_sources(user: CurrentUser, limit: Annotated[int, Query(ge=1, le=100)] = 50,
                 offset: Annotated[int, Query(ge=0)] = 0):
    with connect_db() as connection:
        rows = connection.execute(
            'SELECT f.* FROM public.file_assets f WHERE f.owner_id = %s AND f.visibility = \'PRIVATE\' '
            "AND f.status = 'READY' AND f.asset_kind IN ('SOURCE_PDF', 'SOURCE_IMAGE') "
            'ORDER BY f.created_at DESC, f.id LIMIT %s OFFSET %s', (user['id'], limit + 1, offset)
        ).fetchall()
    return {'items': [file_public(r) for r in rows[:limit]], 'hasMore': len(rows) > limit}


@router.get('/dev/files/{file_id}')
def get_source(file_id: UUID, user: CurrentUser):
    with connect_db() as connection:
        return file_public(ready_asset(connection, file_id, owner=user['id']))


@router.get('/dev/files/{file_id}/content')
def get_source_content(file_id: UUID, user: CurrentUser):
    with connect_db() as connection:
        asset = ready_asset(connection, file_id, owner=user['id'])
    path = verified_path(local_study_settings(), asset)
    return FileResponse(path, media_type=asset['mime_type'], filename=f'{file_id}{path.suffix}',
                        headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
                                 'Cross-Origin-Resource-Policy': 'same-origin'})


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class SessionCreate(StrictModel):
    clientRequestId: UUID
    sessionKind: Literal['FILE_STUDY'] = 'FILE_STUDY'
    subjectId: UUID
    unitId: UUID | None = None


def server_now(connection) -> datetime:
    return connection.execute('SELECT clock_timestamp() AS now').fetchone()['now']


def seconds_at(row, now):
    elapsed = 0
    if row['timer_status'] == 'IN_PROGRESS':
        elapsed = max(0, int((now - row['active_segment_started_at']).total_seconds()))
    return row['active_seconds'] + elapsed


def session_public(row, now):
    return {'sessionId': row['id'], 'sessionKind': row['session_kind'],
            'unitId': row['unit_id'], 'subjectId': row['subject_id'], 'timerStatus': row['timer_status'],
            'workflowStatus': row['workflow_status'], 'activeSeconds': seconds_at(row, now),
            'startedAt': row['started_at'], 'endedAt': row['ended_at'], 'createdAt': row['created_at'],
            'activeSegmentStartedAt': row['active_segment_started_at'], 'timezoneSnapshot': row['timezone_snapshot'],
            'clientRequestId': row['client_start_id'], 'serverNow': now}


@router.post('/dev/sessions')
def create_session(body: SessionCreate, user: CurrentUser):
    with connect_db() as connection, connection.transaction():
        request_lock(connection, 'session', body.clientRequestId, owner=user['id'])
        previous = connection.execute('SELECT * FROM public.learning_sessions WHERE owner_id = %s '
                                      'AND client_start_id = %s FOR UPDATE', (user['id'], body.clientRequestId)).fetchone()
        if previous:
            matches = (previous['session_kind'] == body.sessionKind
                       and previous['subject_id'] == body.subjectId and previous['unit_id'] == body.unitId)
            if not matches:
                fail(409, 'SESSION_REQUEST_CONFLICT', '같은 세션 요청 ID에 다른 학습 대상을 사용할 수 없습니다.')
            return {**session_public(previous, server_now(connection)), 'reused': True}
        subject_id, unit_id = body.subjectId, body.unitId
        if unit_id and not connection.execute('SELECT id FROM public.learning_units WHERE id = %s '
                                              'AND subject_id = %s AND is_active', (unit_id, subject_id)).fetchone():
            fail(422, 'INVALID_UNIT', '과목에 속하는 활성 단원을 선택하세요.')
        if not connection.execute("SELECT id FROM public.subjects WHERE id = %s AND is_active AND code = 'MATH'",
                                  (subject_id,)).fetchone():
            fail(422, 'INVALID_SUBJECT', '등록된 활성 수학 과목을 선택하세요.')
        try:
            ZoneInfo(user['timezone'])
        except (ZoneInfoNotFoundError, ValueError):
            fail(503, 'INVALID_TIMEZONE', '개발 사용자의 시간대 설정을 확인하세요.')
        result = connection.execute(
            'INSERT INTO public.learning_sessions(id, owner_id, unit_id, client_start_id, '
            'timezone_snapshot, session_kind, subject_id) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING *',
            (uuid4(), user['id'], unit_id, body.clientRequestId, user['timezone'], body.sessionKind, subject_id)
        ).fetchone()
        return {**session_public(result, server_now(connection)), 'reused': False}


@router.get('/dev/sessions')
def list_sessions(user: CurrentUser, limit: Annotated[int, Query(ge=1, le=100)] = 50,
                  offset: Annotated[int, Query(ge=0)] = 0):
    with connect_db() as connection:
        rows = connection.execute('SELECT s.*, clock_timestamp() AS server_now FROM public.learning_sessions s '
                                  "WHERE owner_id = %s AND session_kind = 'FILE_STUDY' ORDER BY created_at DESC, id LIMIT %s OFFSET %s",
                                  (user['id'], limit + 1, offset)).fetchall()
    return {'items': [session_public(r, r['server_now']) for r in rows[:limit]], 'hasMore': len(rows) > limit}


@router.get('/dev/sessions/{session_id}')
def get_session(session_id: UUID, user: CurrentUser):
    with connect_db() as connection:
        row = connection.execute('SELECT s.*, clock_timestamp() AS server_now FROM public.learning_sessions s '
                                 "WHERE id = %s AND owner_id = %s AND session_kind = 'FILE_STUDY'", (session_id, user['id'])).fetchone()
        if not row:
            fail(404, 'SESSION_NOT_FOUND', '학습 세션이 없습니다.')
        return session_public(row, row['server_now'])


def timer_action(session_id, action, user):
    with connect_db() as connection, connection.transaction():
        row = connection.execute("SELECT * FROM public.learning_sessions WHERE id = %s AND owner_id = %s AND session_kind = 'FILE_STUDY' FOR UPDATE",
                                 (session_id, user['id'])).fetchone()
        if not row:
            fail(404, 'SESSION_NOT_FOUND', '학습 세션이 없습니다.')
        now = server_now(connection)  # 잠금을 얻은 뒤의 서버 시각. 클라이언트 시간은 받지 않는다.
        state = row['timer_status']
        target = {'start': 'IN_PROGRESS', 'pause': 'PAUSED', 'resume': 'IN_PROGRESS', 'finish': 'FINISHED'}[action]
        allowed = {'start': ('CREATED',), 'pause': ('IN_PROGRESS',), 'resume': ('PAUSED',),
                   'finish': ('IN_PROGRESS', 'PAUSED')}[action]
        if state == target:
            return session_public(row, now)  # 같은 상태로 재요청해도 구간을 리셋하거나 중복 합산하지 않는다.
        if state not in allowed:
            fail(409, 'INVALID_TIMER_TRANSITION', f'{state} 상태에서 {action}을 수행할 수 없습니다.')
        seconds = seconds_at(row, now)
        segment = now if target == 'IN_PROGRESS' else None
        started = now if action == 'start' else row['started_at']
        ended = now if action == 'finish' else None
        if action == 'start':
            try:
                ZoneInfo(user['timezone'])
            except (ZoneInfoNotFoundError, ValueError):
                fail(503, 'INVALID_TIMEZONE', '개발 사용자의 시간대 설정을 확인하세요.')
            row['timezone_snapshot'] = user['timezone']
        row = connection.execute(
            'UPDATE public.learning_sessions SET timer_status = %s, active_seconds = %s, '
            'active_segment_started_at = %s, started_at = %s, ended_at = %s, updated_at = %s, timezone_snapshot = %s '
            'WHERE id = %s AND owner_id = %s RETURNING *',
            (target, seconds, segment, started, ended, now, row['timezone_snapshot'], session_id, user['id'])
        ).fetchone()
        return session_public(row, now)


@router.post('/dev/sessions/{session_id}/start')
def start_session(session_id: UUID, user: CurrentUser):
    return timer_action(session_id, 'start', user)


@router.post('/dev/sessions/{session_id}/pause')
def pause_session(session_id: UUID, user: CurrentUser):
    return timer_action(session_id, 'pause', user)


@router.post('/dev/sessions/{session_id}/resume')
def resume_session(session_id: UUID, user: CurrentUser):
    return timer_action(session_id, 'resume', user)


@router.post('/dev/sessions/{session_id}/finish')
def finish_session(session_id: UUID, user: CurrentUser):
    return timer_action(session_id, 'finish', user)
