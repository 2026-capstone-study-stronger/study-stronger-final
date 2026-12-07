"""Opt-in development endpoint; validates ID tokens without creating users."""
from datetime import datetime, timezone

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from auth_verifier import (
    AuthConfigurationError, IdentityProviderUnavailable, InvalidIdentityToken,
    Provider, auth_env, provider_readiness, verify_identity_token,
)

router = APIRouter(prefix='/dev/auth', tags=['인증 검증 · 개발용'])


class TokenProbe(BaseModel):
    model_config = ConfigDict(extra='forbid')
    provider: Provider
    idToken: SecretStr = Field(min_length=1, max_length=16384)
    expectedNonce: str | None = Field(default=None, min_length=1, max_length=256)


@router.get('/providers')
def providers():
    """Configuration presence only; never returns client secrets or credentials."""
    return provider_readiness()


@router.post('/verify')
def verify_probe(body: TokenProbe):
    """ID-token diagnostics only. A nonce supplied here is not server-bound login state."""
    if auth_env('AUTH_DEV_ROUTES_ENABLED', 'false').lower() != 'true':
        return JSONResponse(status_code=404, content={
            'errorCode': 'AUTH_DEV_ENDPOINT_DISABLED', 'message': '인증 검증용 경로가 비활성 상태입니다.'})
    try:
        identity = verify_identity_token(body.provider, body.idToken.get_secret_value(), body.expectedNonce)
    except AuthConfigurationError as error:
        return JSONResponse(status_code=503, content={'errorCode': 'AUTH_CONFIG_REQUIRED', 'message': str(error)})
    except IdentityProviderUnavailable:
        return JSONResponse(status_code=503, content={
            'errorCode': 'AUTH_PROVIDER_UNAVAILABLE', 'message': '인증 제공자 공개키 조회에 실패했습니다.'})
    except InvalidIdentityToken:
        return JSONResponse(status_code=401, content={
            'errorCode': 'UNAUTHORIZED', 'message': 'ID 토큰이 올바르지 않거나 만료됐습니다.'})
    return {
        'status': 'verified', 'provider': identity.provider.value,
        'providerSubject': identity.subject,
        'expiresAt': datetime.fromtimestamp(identity.expires_at, timezone.utc).isoformat(),
        'nonceChecked': identity.nonce_checked,
        'scope': 'ID_TOKEN_VERIFICATION_ONLY',
    }
