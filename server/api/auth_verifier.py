"""Google/Kakao ID-token validation only; no app session or DB writes."""
import hmac
import os
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache
from pathlib import Path

import jwt
from dotenv import dotenv_values


class Provider(str, Enum):
    GOOGLE = 'GOOGLE'
    KAKAO = 'KAKAO'


class AuthConfigurationError(RuntimeError):
    pass


class InvalidIdentityToken(RuntimeError):
    pass


class IdentityProviderUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class ProviderDefinition:
    issuers: tuple[str, ...]
    jwks_url: str
    audience_env: str


DEFINITIONS = {
    Provider.GOOGLE: ProviderDefinition(
        ('https://accounts.google.com', 'accounts.google.com'),
        'https://www.googleapis.com/oauth2/v3/certs', 'GOOGLE_CLIENT_IDS'),
    Provider.KAKAO: ProviderDefinition(
        ('https://kauth.kakao.com',),
        'https://kauth.kakao.com/.well-known/jwks.json', 'KAKAO_CLIENT_IDS'),
}


def auth_env(key: str, default: str = '') -> str:
    values = dotenv_values(Path(__file__).with_name('.env'), interpolate=False)
    return os.environ.get(key, values.get(key) or default).strip()


def allowed_audiences(provider: Provider) -> tuple[str, ...]:
    key = DEFINITIONS[provider].audience_env
    values = tuple(dict.fromkeys(x.strip() for x in auth_env(key).split(',') if x.strip()))
    if not values or any(x.startswith('YOUR_') for x in values):
        raise AuthConfigurationError(f'.env의 {key}에 실제 앱 등록 값을 입력하세요.')
    return values


def provider_readiness() -> dict:
    result = []
    for provider in Provider:
        try:
            audiences = allowed_audiences(provider)
            ready, count = True, len(audiences)
        except AuthConfigurationError:
            ready, count = False, 0
        result.append({'provider': provider.value, 'configured': ready,
                       'clientIdCount': count, 'settingName': DEFINITIONS[provider].audience_env})
    return {'items': result,
            'verificationEndpointEnabled': auth_env('AUTH_DEV_ROUTES_ENABLED', 'false').lower() == 'true',
            'scope': 'ID_TOKEN_VERIFICATION_ONLY'}


@lru_cache(maxsize=2)
def key_client(provider: Provider) -> jwt.PyJWKClient:
    # Endpoints are hard-coded; jku/x5u/iss in an untrusted token never select a URL.
    # Expiring JWK-set cache only: no indefinitely cached individual public keys.
    return jwt.PyJWKClient(DEFINITIONS[provider].jwks_url,
                           cache_keys=False, cache_jwk_set=True, lifespan=300, timeout=5)


@dataclass(frozen=True)
class VerifiedIdentity:
    provider: Provider
    subject: str
    issuer: str
    audience: str
    expires_at: int
    nonce_checked: bool


def verify_identity_token(provider: Provider, token: str,
                          expected_nonce: str | None = None) -> VerifiedIdentity:
    """Caller must supply a trusted, login-bound expected nonce for a login flow.

    This function validates the token, but does not bind it to a browser session,
    redeem an authorization code, prevent replay, or create an app session.
    """
    audiences = allowed_audiences(provider)
    if not isinstance(token, str) or not 1 <= len(token) <= 16384:
        raise InvalidIdentityToken('ID 토큰이 올바르지 않습니다.')
    definition = DEFINITIONS[provider]
    try:
        header = jwt.get_unverified_header(token)
        kid = header.get('kid')
        if header.get('alg') != 'RS256' or not isinstance(kid, str) or not 1 <= len(kid) <= 256:
            raise InvalidIdentityToken('ID 토큰이 올바르지 않습니다.')
        signing_key = key_client(provider).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token, signing_key.key, algorithms=['RS256'],
            audience=list(audiences), issuer=list(definition.issuers), leeway=0,
            options={'require': ['iss', 'aud', 'sub', 'exp', 'iat'],
                     'verify_signature': True, 'verify_exp': True,
                     'verify_iat': True, 'verify_nbf': True,
                     'verify_aud': True, 'verify_iss': True},
        )
        subject = claims['sub']
        audience = claims['aud']
        if not isinstance(subject, str) or not 1 <= len(subject) <= 256 or not subject.strip():
            raise InvalidIdentityToken('ID 토큰이 올바르지 않습니다.')
        # Both selected providers issue a single client audience for this contract.
        if not isinstance(audience, str) or audience not in audiences:
            raise InvalidIdentityToken('ID 토큰이 올바르지 않습니다.')
        # If Google states the authorized party, require one of this app's clients.
        if 'azp' in claims and claims['azp'] not in audiences:
            raise InvalidIdentityToken('ID 토큰이 올바르지 않습니다.')
        if (any(type(claims[k]) is not int for k in ('exp', 'iat'))
                or not claims['iat'] < claims['exp'] <= 253402300799):
            raise InvalidIdentityToken('ID 토큰이 올바르지 않습니다.')
        if expected_nonce is not None:
            nonce = claims.get('nonce')
            if not isinstance(nonce, str) or not expected_nonce or not hmac.compare_digest(
                    nonce.encode('utf-8'), expected_nonce.encode('utf-8')):
                raise InvalidIdentityToken('ID 토큰이 올바르지 않습니다.')
        return VerifiedIdentity(provider, subject, claims['iss'], audience,
                                claims['exp'], expected_nonce is not None)
    except jwt.PyJWKClientConnectionError as error:
        raise IdentityProviderUnavailable('인증 제공자 공개키 조회에 실패했습니다.') from error
    except (jwt.InvalidTokenError, jwt.PyJWKClientError, jwt.PyJWKError, jwt.PyJWKSetError) as error:
        # No raw exceptions or input tokens in API errors or normal logs.
        raise InvalidIdentityToken('ID 토큰이 올바르지 않거나 만료됐습니다.') from error
