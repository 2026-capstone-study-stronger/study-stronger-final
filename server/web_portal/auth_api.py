"""Social proof -> one-use signup ticket -> service account/session APIs."""
import secrets
from datetime import date, timedelta
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StrictBool, field_validator, model_validator

from auth_verifier import (AuthConfigurationError, IdentityProviderUnavailable, InvalidIdentityToken,
                           Provider, allowed_audiences, verify_identity_token)
from database import connect_db
from math_grades import MathGradesPatch, save_math_grades
from service_auth import (CurrentUser, OptionalUser, issue_session, new_token, now_at,
                          public_quota, session_settings, signup_policy, token_hash,
                          token_response, unauthorized, usable_user, user_public, valid_token)
from source_storage import fail


def private_response(response: Response):
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Pragma'] = 'no-cache'


router = APIRouter(prefix='/api/v1', tags=['회원가입·로그인'], dependencies=[Depends(private_response)])


class AuthBody(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class AttemptBody(AuthBody):
    provider: Provider


class SocialBody(AttemptBody):
    idToken: SecretStr = Field(min_length=1, max_length=16384)
    loginAttemptToken: SecretStr = Field(min_length=1, max_length=128)


class Consent(AuthBody):
    purposeCode: str = Field(min_length=1, max_length=64)
    noticeVersion: str = Field(min_length=1, max_length=64)
    accepted: StrictBool


MATH_GRADE_FIELDS = ('mathGrade', 'mathGradeScale', 'mathExamType', 'mathExamDate')


class MathGradeBody(AuthBody):
    mathGrade: int | None = Field(default=None, strict=True, ge=1, le=9,
                                 description='선택 입력 실제 수학 등급. 1등급이 가장 높으며 NULL은 미입력입니다.')
    mathGradeScale: Literal[5, 9] | None = Field(default=None, description='성적의 원래 등급체계. 자동 환산하지 않습니다.')
    mathExamType: Literal['SCHOOL', 'MOCK', 'CSAT'] | None = Field(
        default=None, description='내신 SCHOOL(5/9), 모의고사 MOCK(9), 수능 CSAT(9).')
    mathExamDate: date | None = Field(default=None, description='선택 입력 시험일. 모르면 NULL로 둡니다.')

    @field_validator('mathGradeScale', mode='before')
    @classmethod
    def strict_scale(cls, value):
        if value is not None and type(value) is not int:
            raise ValueError('grade scale must be an integer')
        return value

    @field_validator('mathExamDate', mode='before')
    @classmethod
    def exam_date_format(cls, value):
        if value is not None and not isinstance(value, str) and type(value) is not date:
            raise ValueError('exam date must be an ISO date')
        return value

    @model_validator(mode='after')
    def consistent_grade(self):
        if self.mathGrade is None:
            if any(value is not None for value in (self.mathGradeScale, self.mathExamType, self.mathExamDate)):
                raise ValueError('grade metadata requires a grade')
        else:
            if self.mathGradeScale is None or self.mathExamType is None:
                raise ValueError('grade requires its original scale and exam type')
            if self.mathGrade > self.mathGradeScale:
                raise ValueError('grade exceeds its scale')
            if self.mathExamType in ('MOCK', 'CSAT') and self.mathGradeScale != 9:
                raise ValueError('mock and CSAT results use the 9-grade scale')
        return self


class MathGradesBody(MathGradeBody):
    mathGrades: MathGradesPatch = Field(default_factory=MathGradesPatch,
        description='시험 종류별 최신 성적. 생략한 종류는 유지하고 명시한 null 종류만 삭제합니다.')

    @model_validator(mode='after')
    def one_grade_format(self):
        if 'mathGrades' in self.model_fields_set and self.model_fields_set.intersection(MATH_GRADE_FIELDS):
            raise ValueError('use either mathGrades or the legacy math grade fields')
        return self


class SignupBody(MathGradesBody):
    registrationToken: SecretStr = Field(min_length=1, max_length=128)
    nickname: str = Field(min_length=1, max_length=40)
    timezone: str = Field(default='Asia/Seoul', min_length=1, max_length=64)
    consents: list[Consent] = Field(default_factory=list, max_length=20)

    @field_validator('timezone')
    @classmethod
    def valid_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError):
            raise ValueError('IANA timezone required') from None
        return value


class RefreshBody(AuthBody):
    refreshToken: SecretStr = Field(min_length=1, max_length=128)


class GuestBody(AuthBody):
    timezone: str = Field(default='Asia/Seoul', min_length=1, max_length=64)

    _valid_timezone = field_validator('timezone')(SignupBody.valid_timezone.__func__)


def identity_lock(c, provider, subject):
    c.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',
              (f'auth-identity:{provider}:{subject}',))


def identity_user(c, provider, subject):
    return c.execute('SELECT u.* FROM public.auth_identities i JOIN public.users u ON u.id=i.user_id '
                     'WHERE i.provider=%s AND i.provider_subject=%s FOR UPDATE OF u',
                     (provider, subject)).fetchone()


@router.get('/auth/policy')
def policy():
    return {'consents': signup_policy()}


@router.post('/auth/attempts', status_code=201)
def login_attempt(body: AttemptBody, request: Request, user: OptionalUser):
    settings = session_settings()
    try:
        allowed_audiences(body.provider)
    except AuthConfigurationError:
        fail(503, 'AUTH_CONFIG_REQUIRED', '제공자의 앱 등록 값을 설정하세요.')
    token, nonce = new_token('l'), secrets.token_urlsafe(32)
    with connect_db() as c, c.transaction():
        public_quota(c, request, 'auth')
        expiry = now_at(c) + timedelta(seconds=settings.attempt_seconds)
        guest = user if user and user['account_type'] == 'GUEST' else None
        c.execute('INSERT INTO public.auth_login_attempts(token_hash,provider,nonce,guest_user_id,guest_session_id,expires_at) '
                  'VALUES(%s,%s,%s,%s,%s,%s)',
                  (token_hash(token), body.provider.value, nonce, guest['id'] if guest else None,
                   guest['session_id'] if guest else None, expiry))
    return {'loginAttemptToken': token, 'nonce': nonce, 'expiresIn': settings.attempt_seconds, 'expiresAt': expiry}


@router.post('/auth/social')
def social(body: SocialBody, user: OptionalUser):
    token = body.loginAttemptToken.get_secret_value()
    if not valid_token(token, 'l'):
        unauthorized('LOGIN_ATTEMPT_INVALID')
    hashed = token_hash(token)
    with connect_db() as c:
        attempt = c.execute('SELECT *,clock_timestamp() AS server_now FROM public.auth_login_attempts '
                            'WHERE token_hash=%s', (hashed,)).fetchone()
    if (not attempt or attempt['used_at'] is not None or attempt['expires_at'] <= attempt['server_now']
            or attempt['provider'] != body.provider.value):
        unauthorized('LOGIN_ATTEMPT_INVALID')
    require_guest_binding(attempt, user)
    try:
        identity = verify_identity_token(body.provider, body.idToken.get_secret_value(), attempt['nonce'])
    except AuthConfigurationError:
        fail(503, 'AUTH_CONFIG_REQUIRED', '제공자의 앱 등록 값을 설정하세요.')
    except IdentityProviderUnavailable:
        fail(503, 'AUTH_PROVIDER_UNAVAILABLE', '인증 제공자 공개키 조회에 실패했습니다.')
    except InvalidIdentityToken:
        unauthorized('INVALID_PROVIDER_TOKEN')
    settings = session_settings()
    with connect_db() as c, c.transaction():
        current = c.execute('SELECT * FROM public.auth_login_attempts WHERE token_hash=%s FOR UPDATE', (hashed,)).fetchone()
        now = now_at(c)
        if current['used_at'] is not None or current['expires_at'] <= now:
            unauthorized('LOGIN_ATTEMPT_INVALID')
        identity_lock(c, identity.provider.value, identity.subject)
        member = identity_user(c, identity.provider.value, identity.subject)
        if member and member['status'] in ('DISABLED', 'DELETION_REQUESTED'):
            unauthorized('ACCOUNT_UNAVAILABLE')
        c.execute('UPDATE public.auth_login_attempts SET used_at=clock_timestamp() WHERE token_hash=%s', (hashed,))
        if member and usable_user(member, now):
            c.execute('UPDATE public.auth_identities SET last_login_at=clock_timestamp() WHERE provider=%s AND provider_subject=%s',
                      (identity.provider.value, identity.subject))
            # An existing member login never merges guest data or adds a new identity to it.
            return issue_session(c, member, settings)
        registration = new_token('u')
        expiry = now + timedelta(seconds=settings.ticket_seconds)
        c.execute('INSERT INTO public.auth_registration_tickets(token_hash,provider,provider_subject,guest_user_id,guest_session_id,expires_at) '
                  'VALUES(%s,%s,%s,%s,%s,%s)', (token_hash(registration), identity.provider.value, identity.subject,
                  attempt['guest_user_id'], attempt['guest_session_id'], expiry))
        return {'needsSignup': True, 'registrationToken': registration,
                'registrationExpiresIn': settings.ticket_seconds, 'registrationExpiresAt': expiry}


def require_guest_binding(row, user):
    if row['guest_user_id'] is None and user and user['account_type'] == 'GUEST':
        unauthorized('GUEST_BINDING_REQUIRED')
    if row['guest_user_id'] is not None and (
            not user or user['account_type'] != 'GUEST' or row['guest_user_id'] != user['id']
            or row['guest_session_id'] != user['session_id']):
        unauthorized('GUEST_BINDING_REQUIRED')


def check_consents(body):
    expected = {value['purposeCode']: value for value in signup_policy()}
    incoming = {value.purposeCode: value for value in body.consents}
    if len(incoming) != len(body.consents) or set(incoming) - set(expected):
        fail(400, 'INVALID_CONSENTS', '동의 항목을 확인하세요.')
    for code, item in expected.items():
        consent = incoming.get(code)
        if consent and consent.noticeVersion != item['noticeVersion']:
            fail(400, 'CONSENT_VERSION_MISMATCH', '최신 고지 버전을 확인하세요.')
        if item['required'] and (not consent or not consent.accepted):
            fail(400, 'REQUIRED_CONSENT_MISSING', '필수 동의 항목을 확인하세요.')


@router.post('/auth/signup', status_code=201)
def signup(body: SignupBody, user: OptionalUser):
    check_consents(body)
    token = body.registrationToken.get_secret_value()
    if not valid_token(token, 'u'):
        unauthorized('REGISTRATION_TOKEN_INVALID')
    hashed = token_hash(token)
    with connect_db() as c, c.transaction():
        ticket = c.execute('SELECT * FROM public.auth_registration_tickets WHERE token_hash=%s', (hashed,)).fetchone()
        if not ticket:
            unauthorized('REGISTRATION_TOKEN_INVALID')
        identity_lock(c, ticket['provider'], ticket['provider_subject'])
        ticket = c.execute('SELECT * FROM public.auth_registration_tickets WHERE token_hash=%s FOR UPDATE', (hashed,)).fetchone()
        now = now_at(c)
        if ticket['used_at'] is not None or ticket['expires_at'] <= now:
            unauthorized('REGISTRATION_TOKEN_INVALID')
        require_guest_binding(ticket, user)
        member = identity_user(c, ticket['provider'], ticket['provider_subject'])
        if member and member['status'] in ('DISABLED', 'DELETION_REQUESTED'):
            unauthorized('ACCOUNT_UNAVAILABLE')
        if member and member['signup_completed_at'] is not None:
            fail(409, 'IDENTITY_ALREADY_REGISTERED', '이미 가입한 계정입니다. 소셜 로그인을 다시 진행하세요.')
        if member and ticket['guest_user_id'] is not None and member['id'] != ticket['guest_user_id']:
            fail(409, 'IDENTITY_ALREADY_LINKED', '이미 연결된 계정은 게스트 기록과 자동 병합하지 않습니다.')
        if not member and ticket['guest_user_id'] is not None:
            member = c.execute('SELECT * FROM public.users WHERE id=%s FOR UPDATE', (user['id'],)).fetchone()
            active = c.execute('SELECT id FROM public.auth_sessions WHERE id=%s AND user_id=%s '
                               'AND revoked_at IS NULL AND expires_at>clock_timestamp() '
                               'AND access_expires_at>clock_timestamp()', (user['session_id'], user['id'])).fetchone()
            if not active or not usable_user(member, now) or member['account_type'] != 'GUEST':
                unauthorized('GUEST_BINDING_REQUIRED')
        uid = member['id'] if member else uuid4()
        if member:
            member = c.execute("UPDATE public.users SET nickname=%s,timezone=%s,status='ACTIVE',account_type='MEMBER',"
                               'signup_completed_at=clock_timestamp(),guest_expires_at=NULL WHERE id=%s RETURNING *',
                               (body.nickname, body.timezone, uid)).fetchone()
            c.execute("UPDATE public.auth_sessions SET revoked_at=clock_timestamp(),revoke_reason='SIGNUP_COMPLETED' "
                      'WHERE user_id=%s AND revoked_at IS NULL', (uid,))
        else:
            member = c.execute('INSERT INTO public.users(id,nickname,status,timezone,account_type,signup_completed_at) '
                               "VALUES(%s,%s,'ACTIVE',%s,'MEMBER',clock_timestamp()) RETURNING *",
                               (uid, body.nickname, body.timezone)).fetchone()
        if body.model_fields_set.intersection((*MATH_GRADE_FIELDS, 'mathGrades')):
            member = save_math_grades(c, uid, body)
        if not c.execute('SELECT id FROM public.auth_identities WHERE provider=%s AND provider_subject=%s',
                         (ticket['provider'], ticket['provider_subject'])).fetchone():
            c.execute('INSERT INTO public.auth_identities(user_id,provider,provider_subject,verified_at,last_login_at) '
                      'VALUES(%s,%s,%s,clock_timestamp(),clock_timestamp())',
                      (uid, ticket['provider'], ticket['provider_subject']))
        for consent in body.consents:
            c.execute('INSERT INTO public.user_consents(user_id,purpose_code,notice_version,actor_type,status,'
                      'verification_method,verification_reference,consented_at,verified_at) '
                      "VALUES(%s,%s,%s,'SELF',%s,'SELF_ATTESTATION',%s,%s,%s)",
                      (uid, consent.purposeCode, consent.noticeVersion, 'VERIFIED' if consent.accepted else 'REJECTED',
                       'signup:' + hashed[:32], now if consent.accepted else None, now if consent.accepted else None))
        c.execute('UPDATE public.auth_registration_tickets SET used_at=clock_timestamp() WHERE token_hash=%s', (hashed,))
        return issue_session(c, member)


@router.post('/auth/guest', status_code=201)
def guest(request: Request, body: GuestBody | None = None):
    settings = session_settings()
    if not settings.guest_enabled:
        fail(403, 'GUEST_LOGIN_DISABLED', '게스트 체험이 비활성 상태입니다.')
    body = body or GuestBody()
    with connect_db() as c, c.transaction():
        public_quota(c, request, 'guest')
        uid = uuid4()
        expiry = now_at(c) + timedelta(seconds=settings.guest_seconds)
        user = c.execute('INSERT INTO public.users(id,nickname,status,timezone,account_type,guest_expires_at) '
                         "VALUES(%s,'게스트','ACTIVE',%s,'GUEST',%s) RETURNING *", (uid, body.timezone, expiry)).fetchone()
        return issue_session(c, user, settings)


@router.post('/auth/refresh')
def refresh(body: RefreshBody):
    token = body.refreshToken.get_secret_value()
    if not valid_token(token, 'r'):
        unauthorized('INVALID_REFRESH_TOKEN')
    hashed = token_hash(token)
    result, failure = None, 'SESSION_EXPIRED_OR_REVOKED'
    with connect_db() as c, c.transaction():
        rt = c.execute('SELECT session_id FROM public.auth_refresh_tokens WHERE token_hash=%s', (hashed,)).fetchone()
        if not rt:
            unauthorized('INVALID_REFRESH_TOKEN')
        # Lock the entire session first, so simultaneous rotations serialize across tokens.
        session = c.execute('SELECT * FROM public.auth_sessions WHERE id=%s FOR UPDATE', (rt['session_id'],)).fetchone()
        rt = c.execute('SELECT * FROM public.auth_refresh_tokens WHERE token_hash=%s FOR UPDATE', (hashed,)).fetchone()
        now = now_at(c)
        user = c.execute('SELECT * FROM public.users WHERE id=%s', (session['user_id'],)).fetchone()
        if rt['used_at'] is not None:
            c.execute("UPDATE public.auth_sessions SET revoked_at=COALESCE(revoked_at,clock_timestamp()),"
                      "revoke_reason=COALESCE(revoke_reason,'REFRESH_REUSE') WHERE id=%s", (session['id'],))
            failure = 'REFRESH_TOKEN_REUSED'
        elif (session['revoked_at'] is None and session['expires_at'] > now and rt['expires_at'] > now
              and usable_user(user, now)):
            access, replacement = new_token('a'), new_token('r')
            expiry = min(session['expires_at'], now + timedelta(seconds=session_settings().access_seconds))
            c.execute('UPDATE public.auth_refresh_tokens SET used_at=clock_timestamp() WHERE token_hash=%s', (hashed,))
            c.execute('INSERT INTO public.auth_refresh_tokens(token_hash,session_id,expires_at) VALUES(%s,%s,%s)',
                      (token_hash(replacement), session['id'], session['expires_at']))
            c.execute('UPDATE public.auth_sessions SET access_token_hash=%s,access_expires_at=%s,rotated_at=clock_timestamp() '
                      'WHERE id=%s', (token_hash(access), expiry, session['id']))
            result = token_response(user, access, replacement, expiry, session['expires_at'], now)
    # Reuse revocation must COMMIT before returning 401, rather than be rolled back by an exception.
    if result is None:
        unauthorized(failure)
    return result


@router.post('/auth/logout', status_code=204)
def logout(user: CurrentUser):
    with connect_db() as c:
        c.execute("UPDATE public.auth_sessions SET revoked_at=clock_timestamp(),revoke_reason='LOGOUT' "
                  'WHERE id=%s AND user_id=%s AND revoked_at IS NULL', (user['session_id'], user['id']))


@router.get('/me')
def me(user: CurrentUser):
    return user_public(user)


@router.patch('/me')
def update_math_grade(body: MathGradesBody, user: CurrentUser):
    """mathGrades에 수정할 시험 종류만 보냅니다. 각 종류의 null은 해당 성적만 삭제하고 생략은 유지합니다."""
    if not body.model_fields_set:
        return user_public(user)
    with connect_db() as c, c.transaction():
        updated = save_math_grades(c, user['id'], body)
        if updated is None:
            unauthorized()
    return user_public(updated)
