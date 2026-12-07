"""로컬/통합 개발 설정을 검사한 뒤 Uvicorn을 실행한다."""

import argparse
import ipaddress

from database import DatabaseConfigurationError
from integration_access import integration_settings
from local_study_config import local_study_settings


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host',default='127.0.0.1')
    parser.add_argument('--port',type=int,default=8000)
    parser.add_argument('--reload',action='store_true')
    args=parser.parse_args()
    settings=integration_settings()
    local_study_settings()
    try:local=ipaddress.ip_address(args.host).is_loopback
    except ValueError:local=args.host=='localhost'
    if settings.mode=='local' and not local:
        parser.error('local 모드는 127.0.0.1에 바인딩하세요. 먼저 configure_flutter_dev.py로 통합 개발을 설정할 수 있습니다.')
    if not 1<=args.port<=65535:parser.error('포트는 1~65535 범위여야 합니다.')
    import uvicorn
    # ASGI client IP is the actual TCP peer. No X-Forwarded-For trust by default.
    uvicorn.run('main:app',host=args.host,port=args.port,reload=args.reload,proxy_headers=False)


if __name__=='__main__':
    try:main()
    except DatabaseConfigurationError as error:raise SystemExit(str(error)) from None
