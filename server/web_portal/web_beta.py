"""Invite-only browser accounts and authorization for the Lightsail test app."""

import base64
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
import hmac
import ipaddress
import logging
import os
from pathlib import Path
import re
from threading import BoundedSemaphore
from urllib.parse import urlsplit
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
import psycopg
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StrictBool, ValidationError, field_validator
from starlette.concurrency import run_in_threadpool

from database import DatabaseConfigurationError, connect_db
from integration_access import parse_origin
from service_auth import consume_quota, new_token, now_at, token_hash, usable_user, valid_token

COOKIE_NAME = '__Host-study_beta'
SESSION_SECONDS = 8 * 60 * 60
NOTICE_VERSION = '2026-11-beta-1'
INVITE_PATTERN = r'[A-Za-z0-9_-]{24}'
STATIC = Path(__file__).resolve().parent / 'static' / 'web_beta'
LOGGER = logging.getLogger(__name__)
PASSWORDS = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
PASSWORD_SLOTS = BoundedSemaphore(4)
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@dataclass(frozen=True)
class Settings:
    origin: str
    host: str
    key: bytes = field(repr=False)


@lru_cache(maxsize=1)
def settings():
    origin = os.environ.get('WEB_BETA_ORIGIN', '')
    try:
        scheme, host, port = parse_origin(origin)
        if scheme != 'https' or port != 443 or origin != 'https://' + host:
            raise ValueError('expected an HTTPS origin')
        key = bytes.fromhex(Path(os.environ['WEB_BETA_KEY_FILE']).read_text().strip())
        if len(key) != 32:
            raise ValueError('expected a 32-byte key')
    except (ValueError, OSError, KeyError):
        raise DatabaseConfigurationError('Web beta origin or session key is invalid.') from None
    return Settings(origin, host, key)


def reject(status, code, message, headers=None):
    raise HTTPException(status, detail={'errorCode': code, 'message': message}, headers=headers)


@app.exception_handler(HTTPException)
async def request_error(request, error):
    return JSONResponse(error.detail, status_code=error.status_code, headers=error.headers)


@app.exception_handler(psycopg.Error)
@app.exception_handler(DatabaseConfigurationError)
async def unavailable(request, error):
    LOGGER.warning('Web beta configuration or database unavailable (%s).', getattr(error, 'sqlstate', None))
    return JSONResponse({'errorCode': 'BETA_UNAVAILABLE', 'message': '잠시 뒤 다시 시도해 주세요.'}, status_code=503)


def browser_request(request, method=None):
    if request.headers.getlist('host') != [settings().host]:
        reject(403, 'ORIGIN_NOT_ALLOWED', '테스트 웹 주소에서 다시 접속해 주세요.')
    if method is None:
        return
    origin = request.headers.getlist('origin')
    safe = method in ('GET', 'HEAD')
    if (origin and origin != [settings().origin]) or (not safe and not origin):
        reject(403, 'ORIGIN_NOT_ALLOWED', '테스트 웹 주소에서 다시 접속해 주세요.')


def proxy_peer(request):
    # Caddy overwrites this header and Uvicorn preserves the socket peer.
    try:
        if not request.client or not ipaddress.ip_address(request.client.host).is_loopback:
            raise ValueError('expected local proxy')
        value, = request.headers.getlist('x-study-beta-peer')
        address = ipaddress.ip_address(value)
    except ValueError:
        reject(403, 'PROXY_REQUIRED', '테스트 웹 주소에서 다시 접속해 주세요.')
    if isinstance(address, ipaddress.IPv6Address):
        address = address.ipv4_mapped or ipaddress.IPv6Network((address, 64), strict=False).network_address
    return str(address)


class LoginBody(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)

    username: str = Field(min_length=3, max_length=32, pattern=r'^[A-Za-z0-9][A-Za-z0-9_-]{2,31}$')
    password: SecretStr = Field(min_length=1, max_length=128)

    @field_validator('username')
    @classmethod
    def canonical_username(cls, value):
        return value.lower()


class SignupBody(LoginBody):
    password: SecretStr = Field(min_length=12, max_length=128)
    inviteCode: SecretStr = Field(min_length=24, max_length=24)
    nickname: str = Field(min_length=1, max_length=40)
    noticeVersion: str = Field(max_length=32)
    accepted: StrictBool

    @field_validator('nickname')
    @classmethod
    def clean_nickname(cls, value):
        value = value.strip()
        if not value or any(ord(char) < 32 for char in value):
            raise ValueError('invalid nickname')
        return value


async def read_body(request, model):
    browser_request(request, 'POST')
    content_type = request.headers.get('content-type', '').split(';', 1)[0].strip().lower()
    if content_type != 'application/json':
        reject(415, 'JSON_REQUIRED', '요청 형식을 확인해 주세요.')
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 8192:
            reject(413, 'BODY_TOO_LARGE', '입력 길이를 확인해 주세요.')
        body.extend(chunk)
    try:
        return model.model_validate_json(body)
    except ValidationError:
        reject(400, 'INVALID_REQUEST', '아이디, 비밀번호와 입력 형식을 확인해 주세요.')


def reserve_attempt(peer, operation, username=None):
    prefix = f'web-beta:{operation}'
    # Commit counters independently so rejected credentials and failed signups still count.
    try:
        with connect_db() as connection, connection.transaction():
            consume_quota(connection, f'{prefix}:ip:{token_hash(peer)}', 1, 40, period='hour')
            if username is not None:
                consume_quota(connection, f'{prefix}:user:{token_hash(username)}', 1, 12, period='hour')
            consume_quota(connection, f'{prefix}:global', 1, 480, period='hour')
    except HTTPException as error:
        if error.status_code != 429:
            raise
        reject(429, 'AUTH_RATE_LIMIT', '시도 횟수가 많아요. 잠시 뒤 다시 시도해 주세요.',
               {'Retry-After': '3600'})


@lru_cache(maxsize=1)
def dummy_password_hash():
    return PASSWORDS.hash(new_token('p'))


def password_operation(operation, *args):
    if not PASSWORD_SLOTS.acquire(blocking=False):
        reject(429, 'AUTH_BUSY', '잠시 뒤 다시 시도해 주세요.', {'Retry-After': '2'})
    try:
        return operation(*args)
    finally:
        PASSWORD_SLOTS.release()


def access_for_cookie(cookie):
    if not valid_token(cookie, 'w'):
        return None
    digest = hmac.digest(settings().key, cookie.encode('ascii'), 'sha256')
    return 'ssa_' + base64.urlsafe_b64encode(digest).decode('ascii').rstrip('=')


def active_browser_access(request):
    access = access_for_cookie(request.cookies.get(COOKIE_NAME))
    if access is None:
        return None
    with connect_db() as connection:
        active = connection.execute(
            'SELECT 1 FROM public.auth_sessions s JOIN public.users u ON u.id=s.user_id '
            'JOIN public.web_beta_credentials w ON w.user_id=u.id '
            "WHERE s.access_token_hash=%s AND s.revoked_at IS NULL AND u.status='ACTIVE' "
            "AND u.account_type='MEMBER' AND u.signup_completed_at IS NOT NULL "
            'AND s.expires_at>statement_timestamp() AND s.access_expires_at>statement_timestamp()',
            (token_hash(access),),
        ).fetchone()
    return access if active else None


def open_browser_session(connection, user_id, status):
    cookie = new_token('w')
    expires = now_at(connection) + timedelta(seconds=SESSION_SECONDS)
    connection.execute(
        'INSERT INTO public.auth_sessions(user_id,access_token_hash,access_expires_at,expires_at) '
        'VALUES(%s,%s,%s,%s)',
        (user_id, token_hash(access_for_cookie(cookie)), expires, expires),
    )
    response = JSONResponse({'authenticated': True}, status_code=status)
    response.set_cookie(COOKIE_NAME, cookie, max_age=SESSION_SECONDS, secure=True, httponly=True,
                        samesite='strict', path='/')
    return response


def signup(peer, body):
    reserve_attempt(peer, 'signup')
    code = body.inviteCode.get_secret_value()
    if not re.fullmatch(INVITE_PATTERN, code):
        invalid_invite()
    if not body.accepted or body.noticeVersion != NOTICE_VERSION:
        reject(400, 'NOTICE_REQUIRED', '최신 테스트 이용 안내를 읽고 확인해 주세요.')
    invite_hash = token_hash(code)
    with connect_db() as connection:
        available = connection.execute(
            'SELECT 1 FROM public.web_beta_invites WHERE code_hash=%s AND redeemed_at IS NULL '
            'AND revoked_at IS NULL AND expires_at>clock_timestamp()', (invite_hash,),
        ).fetchone()
    if not available:
        invalid_invite()

    password_hash = password_operation(PASSWORDS.hash, body.password.get_secret_value())
    try:
        with connect_db() as connection, connection.transaction():
            uid = uuid4()
            connection.execute(
                'INSERT INTO public.users(id,nickname,status,timezone,account_type,signup_completed_at) '
                "VALUES(%s,%s,'ACTIVE','Asia/Seoul','MEMBER',clock_timestamp())", (uid, body.nickname),
            )
            invite = connection.execute(
                'UPDATE public.web_beta_invites SET redeemed_at=clock_timestamp(),redeemed_by=%s '
                'WHERE code_hash=%s AND redeemed_at IS NULL AND revoked_at IS NULL '
                'AND expires_at>clock_timestamp() RETURNING id', (uid, invite_hash),
            ).fetchone()
            if not invite:
                invalid_invite()
            connection.execute(
                'INSERT INTO public.web_beta_credentials(user_id,username,password_hash) VALUES(%s,%s,%s)',
                (uid, body.username, password_hash),
            )
            connection.execute(
                'INSERT INTO public.user_consents(user_id,purpose_code,notice_version,actor_type,status,'
                'verification_method,verification_reference,consented_at,verified_at) '
                "VALUES(%s,'WEB_BETA_NOTICE',%s,'SELF','VERIFIED','SELF_ATTESTATION',%s,now(),now())",
                (uid, NOTICE_VERSION, f'web-beta:{invite["id"]}'),
            )
            return open_browser_session(connection, uid, 201)
    except psycopg.errors.UniqueViolation as error:
        if error.diag.constraint_name != 'web_beta_credentials_pkey':
            raise
        reject(409, 'USERNAME_TAKEN', '이미 사용 중인 아이디예요.')


def invalid_invite():
    reject(403, 'INVITE_UNAVAILABLE', '초대 코드가 올바르지 않거나 사용 기간이 지났어요.')


def invalid_login():
    reject(401, 'INVALID_LOGIN', '아이디 또는 비밀번호를 확인해 주세요.')


def login(peer, body):
    reserve_attempt(peer, 'login', body.username)
    with connect_db() as connection:
        credential = connection.execute(
            'SELECT user_id,password_hash FROM public.web_beta_credentials WHERE username=%s', (body.username,),
        ).fetchone()
    try:
        if credential:
            hashed = credential['password_hash']
        else:
            hashed = password_operation(dummy_password_hash)
        password_operation(PASSWORDS.verify, hashed, body.password.get_secret_value())
    except (VerificationError, InvalidHashError):
        invalid_login()
    if not credential:
        invalid_login()
    with connect_db() as connection, connection.transaction():
        user = connection.execute(
            'SELECT u.* FROM public.users u JOIN public.web_beta_credentials w ON w.user_id=u.id '
            'WHERE u.id=%s AND w.password_hash=%s FOR SHARE OF u,w', (credential['user_id'], hashed),
        ).fetchone()
        if not usable_user(user, now_at(connection)):
            invalid_login()
        return open_browser_session(connection, user['id'], 200)


@app.get('/')
def home(request: Request):
    browser_request(request)
    return FileResponse(STATIC / 'index.html')


@app.get('/beta-assets/{asset}')
def asset(request: Request, asset: str):
    browser_request(request)
    if asset not in ('portal.css', 'portal.js'):
        reject(404, 'NOT_FOUND', '페이지를 찾을 수 없어요.')
    return FileResponse(STATIC / asset)


@app.get('/beta-auth/session')
def session(request: Request):
    browser_request(request, 'GET')
    return {'authenticated': active_browser_access(request) is not None, 'noticeVersion': NOTICE_VERSION}


@app.post('/beta-auth/signup')
async def signup_route(request: Request):
    body = await read_body(request, SignupBody)
    return await run_in_threadpool(signup, proxy_peer(request), body)


@app.post('/beta-auth/login')
async def login_route(request: Request):
    body = await read_body(request, LoginBody)
    return await run_in_threadpool(login, proxy_peer(request), body)


@app.post('/beta-auth/logout', status_code=204)
def logout(request: Request):
    browser_request(request, 'POST')
    access = access_for_cookie(request.cookies.get(COOKIE_NAME))
    if access:
        with connect_db() as connection:
            connection.execute(
                "UPDATE public.auth_sessions SET revoked_at=clock_timestamp(),revoke_reason='LOGOUT' "
                'WHERE access_token_hash=%s AND revoked_at IS NULL', (token_hash(access),),
            )
    response = Response(status_code=204)
    response.delete_cookie(COOKIE_NAME, path='/', secure=True, httponly=True, samesite='strict')
    return response


@app.get('/_authorize/api')
def app_api(request: Request):
    method, *others = request.headers.getlist('x-forwarded-method') or ['']
    if others or method not in ('GET', 'HEAD', 'POST', 'PATCH', 'PUT', 'DELETE'):
        reject(403, 'METHOD_NOT_ALLOWED', '요청 방식을 확인해 주세요.')
    browser_request(request, method)
    access = active_browser_access(request)
    if not access:
        reject(401, 'BETA_LOGIN_REQUIRED', '테스트 계정으로 로그인해 주세요.')
    return Response(status_code=204, headers={'Authorization': 'Bearer ' + access})


@app.get('/_authorize/app')
def app_file(request: Request):
    browser_request(request)
    if not active_browser_access(request):
        return RedirectResponse('/', status_code=303)
    return Response(status_code=204)
