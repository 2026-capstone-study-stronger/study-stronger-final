"""Optional Host/IP/CORS boundary. User authentication lives in service_auth."""

import ipaddress
import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from dotenv import dotenv_values
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from database import DatabaseConfigurationError
from local_study_config import PROJECT_DIR

MODE_KEY = 'STUDY_ACCESS_MODE'
DEFAULT_HOSTS = ('localhost', '127.0.0.1', '::1', '10.0.2.2')
DEFAULT_CLIENTS = ('127.0.0.0/8', '::1/128')
METHODS = ('GET', 'POST', 'PATCH', 'HEAD')
REQUEST_HEADERS = ('Authorization', 'Content-Type', 'X-Study-Local', 'X-Study-Token')
PUBLIC_PATHS = ('/health', '/docs', '/docs/oauth2-redirect', '/openapi.json', '/redoc')


def api_path(path):
    return path == '/api/v1' or path.startswith('/api/v1/')


def loopback(host):
    if host == 'localhost':
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def normalize_host(host):
    """Host allowlist is exact: no wildcard, URL, port, credentials or suffix match."""
    host = host.strip().lower()
    if not host or any(c in host for c in ('*', '/', '@', '?', '#', '%', '\\')):
        raise ValueError('invalid host')
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if re.fullmatch(r'(?=.{1,253}$)[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?', host) is None:
            raise ValueError('invalid host') from None
        if host == '0.0.0.0' or any(not part or len(part) > 63 or part.startswith('-') or part.endswith('-') for part in host.split('.')):
            raise ValueError('invalid host')
        return host
    if address.is_unspecified or address.is_multicast:
        raise ValueError('invalid host')
    return str(address)


def parse_authority(value, scheme='http'):
    parsed = urlsplit(scheme + '://' + value)
    if (not value or parsed.username is not None or parsed.password is not None
            or parsed.path or parsed.query or parsed.fragment or not parsed.hostname):
        raise ValueError('invalid authority')
    host = normalize_host(parsed.hostname)
    port = parsed.port if parsed.port is not None else (443 if scheme == 'https' else 80)
    if not 1 <= port <= 65535:
        raise ValueError('invalid port')
    return host, port


def parse_origin(value):
    parsed = urlsplit(value)
    if parsed.scheme not in ('http', 'https') or parsed.path or parsed.query or parsed.fragment:
        raise ValueError('invalid origin')
    host, port = parse_authority(parsed.netloc, parsed.scheme)
    return parsed.scheme, host, port


@dataclass(frozen=True)
class IntegrationSettings:
    mode: str = 'local'
    allowed_hosts: tuple[str, ...] = DEFAULT_HOSTS
    allowed_origins: tuple[str, ...] = ()
    allowed_clients: tuple = ()
    token: str = field(default='', repr=False)


def integration_settings(values=None, environment=None):
    if values is None:
        values = dotenv_values(PROJECT_DIR / '.env', interpolate=False)
    if environment is None:
        environment = os.environ

    def value(key, default=''):
        return environment.get(key, values.get(key) or default)

    mode = value(MODE_KEY, 'local').strip().lower()
    if mode not in ('local', 'integration'):
        raise DatabaseConfigurationError('STUDY_ACCESS_MODE는 local 또는 integration이어야 합니다.')
    if mode == 'local':
        origins = tuple(x.strip() for x in value('STUDY_ALLOWED_ORIGINS', 'http://localhost:5173,http://127.0.0.1:5173').split(',') if x.strip())
        try:
            for origin in origins:
                parse_origin(origin)
        except ValueError:
            raise DatabaseConfigurationError('STUDY_ALLOWED_ORIGINS 설정을 확인하세요.') from None
        return IntegrationSettings(allowed_origins=origins)

    def items(key, default=''):
        result = value(key, default).split(',')
        if any(not x.strip() for x in result):
            raise ValueError('empty allowlist entry')
        return tuple(dict.fromkeys(x.strip() for x in result))

    try:
        hosts = tuple(normalize_host(x) for x in items('STUDY_ALLOWED_HOSTS', ','.join(DEFAULT_HOSTS)))
        raw_origins = value('STUDY_ALLOWED_ORIGINS').strip()
        origins = items('STUDY_ALLOWED_ORIGINS') if raw_origins else ()
        for origin in origins:
            parse_origin(origin)
        clients = tuple(ipaddress.ip_network(x, strict=True) for x in items('STUDY_ALLOWED_CLIENTS', ','.join(DEFAULT_CLIENTS)))
        # No accidental Internet-wide allowlist; a reverse proxy can use loopback.
        if any(n.prefixlen == 0 or n.is_multicast for n in clients):
            raise ValueError('overbroad client network')
        token = value('STUDY_INTEGRATION_TOKEN')
    except (ValueError, TypeError):
        raise DatabaseConfigurationError('통합 개발의 허용 Host·Origin·접속 IP 설정을 확인하세요.') from None
    return IntegrationSettings(mode, hosts, origins, clients, token)


class IntegrationAccessMiddleware:
    """IP/Host -> CORS -> API. Shared development headers confer no authority."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)

        async def reject(status, code, message):
            return await JSONResponse({'errorCode': code, 'message': message}, status_code=status)(scope, receive, send)

        try:
            settings = integration_settings()
        except DatabaseConfigurationError:
            return await reject(503, 'INTEGRATION_CONFIG_INVALID', '통합 개발 접속 설정을 확인하세요.')

        pairs = scope['headers']
        names = [key.lower() for key, _ in pairs]
        if any(names.count(key) > 1 for key in (b'host', b'origin', b'authorization', b'x-study-token', b'x-study-local', b'content-length')):
            return await reject(400, 'INVALID_REQUEST', '중복 요청 헤더를 확인하세요.')
        headers = {key.decode('latin1').lower(): value.decode('latin1') for key, value in pairs}
        try:
            host, port = parse_authority(headers.get('host', ''), scope.get('scheme', 'http'))
            peer = ipaddress.ip_address((scope.get('client') or ('', 0))[0]) if settings.mode == 'integration' else None
            if isinstance(peer, ipaddress.IPv6Address) and peer.ipv4_mapped:
                peer = peer.ipv4_mapped
        except ValueError:
            return await reject(403, 'NETWORK_NOT_ALLOWED', '허용한 서버 주소와 접속 IP로 요청하세요.')
        if settings.mode == 'integration' and (host not in settings.allowed_hosts or not any(peer.version == n.version and peer in n for n in settings.allowed_clients)):
            return await reject(403, 'NETWORK_NOT_ALLOWED', '허용한 서버 주소와 접속 IP로 요청하세요.')

        path = scope['path']
        if not api_path(path):
            if settings.mode == 'integration' and path not in PUBLIC_PATHS and not (peer.is_loopback and loopback(host)):
                return await reject(403, 'LOCAL_ONLY', '이 개발 진단 경로는 서버 로컬에서만 사용하세요.')
            return await self.app(scope, receive, send)

        origin = headers.get('origin')
        if origin:
            try:
                same_origin = parse_origin(origin) == (scope.get('scheme', 'http'), host, port)
            except ValueError:
                same_origin = False
            if not same_origin and origin not in settings.allowed_origins:
                return await reject(403, 'ORIGIN_NOT_ALLOWED', '허용한 Flutter Web 주소에서 요청하세요.')
        # Preflight carries header names, never access-token values.
        cors = CORSMiddleware(self.app, allow_origins=list(settings.allowed_origins),
                              allow_methods=list(METHODS), allow_headers=list(REQUEST_HEADERS),
                              expose_headers=['Content-Disposition'], allow_credentials=False, max_age=600)
        return await cors(scope, receive, send)
