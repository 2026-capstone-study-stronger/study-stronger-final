"""Service sessions. Provider tokens never authorize learning API requests.

Opaque, random access/refresh tokens are stored only as SHA-256 digests. All
authorization reads the session and user from PostgreSQL, including logout and
guest expiry; there is no development-user fallback.
"""
import hashlib
import json
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, Request, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from auth_verifier import auth_env
from database import DatabaseConfigurationError, connect_db
from source_storage import fail
from math_grades import public_math_grades


def integer_setting(name, default, low=1, high=31_536_000):
    try:
        value = int(auth_env(name, str(default)))
        if not low <= value <= high:
            raise ValueError
        return value
    except ValueError:
        raise DatabaseConfigurationError(f'{name} 설정 범위를 확인하세요.') from None


@dataclass(frozen=True)
class SessionSettings:
    access_seconds: int
    member_seconds: int
    guest_seconds: int
    ticket_seconds: int
    attempt_seconds: int
    guest_enabled: bool


def session_settings():
    enabled = auth_env('GUEST_LOGIN_ENABLED', 'false').lower()
    if enabled not in ('true', 'false'):
        raise DatabaseConfigurationError('GUEST_LOGIN_ENABLED는 true 또는 false여야 합니다.')
    return SessionSettings(
        integer_setting('AUTH_ACCESS_SECONDS', 900, 60, 3600),
        integer_setting('AUTH_REFRESH_SECONDS', 30 * 86400, 60),
        integer_setting('AUTH_GUEST_SECONDS', 7 * 86400, 60),
        integer_setting('AUTH_REGISTRATION_SECONDS', 600, 60, 1800),
        integer_setting('AUTH_ATTEMPT_SECONDS', 300, 60, 600), enabled == 'true')


def new_token(kind):
    return f'ss{kind}_' + secrets.token_urlsafe(32)


def token_hash(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def valid_token(token, kind):
    return isinstance(token, str) and re.fullmatch(r'ss' + kind + r'_[A-Za-z0-9_-]{43}', token) is not None


def now_at(c):
    return c.execute('SELECT clock_timestamp() AS now').fetchone()['now']


def unauthorized(code='UNAUTHORIZED'):
    raise HTTPException(401, detail={'errorCode': code, 'message': '로그인 상태를 확인하고 다시 인증하세요.'},
                        headers={'WWW-Authenticate': 'Bearer'})


def usable_user(user, now):
    return bool(user and user['status'] == 'ACTIVE' and (
        (user['account_type'] == 'MEMBER' and user['signup_completed_at'] is not None)
        or (user['account_type'] == 'GUEST' and user['guest_expires_at'] is not None
            and user['guest_expires_at'] > now)))


def user_public(user):
    return {'userId': user['id'], 'nickname': user['nickname'], 'timezone': user['timezone'],
            'status': user['status'], 'role': user['role'],
            'isGuest': user['account_type'] == 'GUEST',
            'signupCompleted': user['signup_completed_at'] is not None,
            'guestExpiresAt': user['guest_expires_at'],
            'mathGrade': user['math_grade'], 'mathGradeScale': user['math_grade_scale'],
            'mathExamType': user['math_exam_type'], 'mathExamDate': user['math_exam_date'],
            'mathGrades': public_math_grades(user)}


bearer = HTTPBearer(auto_error=False, scheme_name='ServiceAccessToken',
                    description='우리 서버의 accessToken. Google/Kakao 원본 토큰과 개발 키는 사용할 수 없습니다.')


def optional_current_user(request: Request,
                          credential: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    supplied = request.headers.getlist('authorization')
    if not supplied:
        return None
    if len(supplied) != 1 or credential is None or credential.scheme.lower() != 'bearer':
        unauthorized()
    token = credential.credentials
    if not valid_token(token, 'a'):
        unauthorized()
    with connect_db() as c:
        user = c.execute(
            'SELECT u.*,s.id AS session_id,s.expires_at AS session_expires_at,s.revoked_at,'
            's.access_expires_at,clock_timestamp() AS server_now '
            'FROM public.auth_sessions s JOIN public.users u ON u.id=s.user_id '
            'WHERE s.access_token_hash=%s', (token_hash(token),)).fetchone()
    if (not user or user['revoked_at'] is not None or user['session_expires_at'] <= user['server_now']
            or user['access_expires_at'] <= user['server_now'] or not usable_user(user, user['server_now'])):
        unauthorized('SESSION_EXPIRED_OR_REVOKED')
    return user


def get_current_user(user: Annotated[dict | None, Depends(optional_current_user)]):
    if user is None:
        unauthorized()
    return user


CurrentUser = Annotated[dict, Depends(get_current_user)]
OptionalUser = Annotated[dict | None, Depends(optional_current_user)]


def issue_session(c, user, settings=None):
    settings = settings or session_settings()
    now = now_at(c)
    if not usable_user(user, now):
        unauthorized('ACCOUNT_UNAVAILABLE')
    expiry = (user['guest_expires_at'] if user['account_type'] == 'GUEST'
              else now + timedelta(seconds=settings.member_seconds))
    access_expiry = min(expiry, now + timedelta(seconds=settings.access_seconds))
    access, refresh = new_token('a'), new_token('r')
    session = c.execute(
        'INSERT INTO public.auth_sessions(user_id,access_token_hash,access_expires_at,expires_at) '
        'VALUES(%s,%s,%s,%s) RETURNING id',
        (user['id'], token_hash(access), access_expiry, expiry)).fetchone()
    c.execute('INSERT INTO public.auth_refresh_tokens(token_hash,session_id,expires_at) VALUES(%s,%s,%s)',
              (token_hash(refresh), session['id'], expiry))
    return token_response(user, access, refresh, access_expiry, expiry, now)


def token_response(user, access, refresh, access_expiry, expiry, now):
    return {'needsSignup': False, 'accessToken': access, 'refreshToken': refresh, 'tokenType': 'Bearer',
            'expiresIn': max(0, int((access_expiry - now).total_seconds())),
            'accessExpiresAt': access_expiry,
            'refreshExpiresIn': max(0, int((expiry - now).total_seconds())),
            'refreshExpiresAt': expiry, 'user': user_public(user)}


def consume_quota(c, bucket, amount, limit, *, period='day'):
    """Atomic shared DB counter. Caller transaction rolls it back with failed work."""
    if period not in ('day', 'hour') or amount < 1:
        raise ValueError('invalid quota operation')
    row = c.execute(
        'INSERT INTO public.auth_usage_counters(bucket_key,window_start,used) '
        "SELECT %s,date_trunc(%s,clock_timestamp() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC',%s WHERE %s<=%s "
        'ON CONFLICT(bucket_key,window_start) DO UPDATE SET used=auth_usage_counters.used+EXCLUDED.used '
        'WHERE auth_usage_counters.used+EXCLUDED.used<=%s RETURNING used',
        (bucket, period, amount, amount, limit, limit)).fetchone()
    if not row:
        fail(429, 'USAGE_LIMIT_EXCEEDED', '체험 사용 한도에 도달했습니다. 다음 사용 기간에 다시 시도하세요.')


def guest_usage(c, owner, kind, amount=1):
    user = c.execute('SELECT * FROM public.users WHERE id=%s FOR SHARE', (owner,)).fetchone()
    if not user:
        unauthorized()
    if user['account_type'] != 'GUEST':
        return
    if not usable_user(user, now_at(c)):
        unauthorized('ACCOUNT_UNAVAILABLE')
    limits = {'UPLOADS': ('GUEST_UPLOADS_PER_DAY', 20),
              'UPLOAD_BYTES': ('GUEST_UPLOAD_BYTES_PER_DAY', 100 * 1024 * 1024),
              'AI_REQUESTS': ('GUEST_AI_REQUESTS_PER_DAY', 10)}
    name, default = limits[kind]
    consume_quota(c, f'guest:{owner}:{kind}', amount,
                  integer_setting(name, default, high=10_000_000_000))


def public_quota(c, request, operation):
    # Never trust client-supplied forwarded/device headers as an identity or quota key.
    peer = request.client.host if request.client else 'unknown'
    default = 10 if operation == 'guest' else 60
    prefix = 'GUEST_CREATIONS' if operation == 'guest' else 'AUTH_ATTEMPTS'
    consume_quota(c, f'{operation}:global', 1,
                  integer_setting(prefix + '_PER_HOUR_GLOBAL', 1000), period='hour')
    consume_quota(c, f'{operation}:peer:{token_hash(peer)}', 1,
                  integer_setting(prefix + '_PER_HOUR_IP', default), period='hour')


def signup_policy():
    """Only operator-approved notice metadata. No invented terms or age verification."""
    raw = auth_env('AUTH_SIGNUP_CONSENTS_JSON')
    try:
        values = json.loads(raw)
        if not isinstance(values, list) or len(values) > 20:
            raise ValueError
        seen = set()
        for value in values:
            if not isinstance(value, dict) or set(value) != {'purposeCode', 'noticeVersion', 'required', 'noticeUrl'}:
                raise ValueError
            if type(value['required']) is not bool:
                raise ValueError
            for key in ('purposeCode', 'noticeVersion'):
                if not isinstance(value[key], str) or not 1 <= len(value[key].strip()) <= 64 or value[key] != value[key].strip():
                    raise ValueError
            if not isinstance(value['noticeUrl'], str) or not value['noticeUrl'].startswith('https://') or len(value['noticeUrl']) > 2048:
                raise ValueError
            notice = urlsplit(value['noticeUrl'])
            if not notice.hostname or notice.username is not None or notice.password is not None:
                raise ValueError
            if value['purposeCode'] in seen:
                raise ValueError
            seen.add(value['purposeCode'])
        return values
    except (ValueError, TypeError):
        fail(503, 'SIGNUP_POLICY_NOT_CONFIGURED', '승인된 서비스 동의 항목·버전·고지 주소를 설정하세요.')
