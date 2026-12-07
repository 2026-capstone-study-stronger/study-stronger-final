"""기존 .env를 보존하며 통합 개발 설정과 Flutter dart-define 파일을 만든다."""

import argparse
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values

from database import DatabaseConfigurationError
from integration_access import DEFAULT_HOSTS, DEFAULT_CLIENTS, integration_settings, normalize_host, parse_origin

ROOT = Path(__file__).resolve().parent


def atomic_write(path, text):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as stream:
            tmp=Path(stream.name)
            stream.write(text);stream.flush();os.fsync(stream.fileno())
        os.chmod(tmp,0o600)
        os.replace(tmp,path)
    finally:
        if tmp is not None:tmp.unlink(missing_ok=True)


def configure(root, api_base_url, clients=(), origins=(), rotate_token=False):
    path = root/'.env'
    if not path.is_file():
        raise ValueError('기존 DB 설정이 있는 .env가 필요합니다. .env.example로 덮어쓰지 마세요.')
    parsed=urlsplit(api_base_url)
    if parsed.path != '/api/v1' or parsed.query or parsed.fragment:
        raise ValueError('API 주소는 http(s)://서버주소:포트/api/v1 형식으로 입력하세요. 끝에 /는 붙이지 않습니다.')
    origin=parsed.scheme+'://'+parsed.netloc
    parse_origin(origin)
    host=normalize_host(parsed.hostname or '')
    original=path.read_text(encoding='utf-8-sig')
    old=dotenv_values(path,interpolate=False)
    if rotate_token:
        raise ValueError('공유 개발 키는 더 이상 로그인에 사용하지 않습니다. 서비스 세션으로 로그인하세요.')
    updates={
        'LOCAL_STUDY_ENABLED':'true',
        'STUDY_ACCESS_MODE':'integration',
        'STUDY_ALLOWED_HOSTS':','.join(dict.fromkeys((*DEFAULT_HOSTS,host))),
        'STUDY_ALLOWED_CLIENTS':','.join(dict.fromkeys((*DEFAULT_CLIENTS,*clients))),
        'STUDY_ALLOWED_ORIGINS':','.join(dict.fromkeys((origin,'http://localhost:5173','http://127.0.0.1:5173',*origins))),
    }
    # Validate all values before writing a backup or changing .env.
    integration_settings(updates,environment={})
    updated=original
    for key,value in updates.items():
        pattern=rf'^\s*(?:export\s+)?{re.escape(key)}\s*=.*$'
        if re.search(pattern,updated,flags=re.MULTILINE):
            updated=re.sub(pattern,lambda _:key+'='+value,updated,flags=re.MULTILINE)
        else:updated=updated.rstrip()+'\n'+key+'='+value+'\n'
    backup_dir=root/'backups';backup_dir.mkdir(exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')
    backup=backup_dir/('env_before_flutter_'+stamp+'.env')
    atomic_write(backup,original)
    atomic_write(path,updated)
    dart_file=root/'flutter_dev.json'
    atomic_write(dart_file,json.dumps({'API_BASE_URL':api_base_url},indent=2)+'\n')
    return {'apiBaseUrl':api_base_url,'backup':str(backup),'dartDefineFile':str(dart_file)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--api-base-url',default='http://10.0.2.2:8000/api/v1')
    parser.add_argument('--client',action='append',default=[],help='허용 접속 IP 또는 정확한 CIDR. 여러 번 사용 가능.')
    parser.add_argument('--origin',action='append',default=[],help='추가 Flutter Web Origin. 경로와 끝 / 없이 입력.')
    parser.add_argument('--rotate-token',action='store_true',help='폐기된 옵션. 서비스 세션으로 로그인하세요.')
    args=parser.parse_args()
    try:
        result=configure(ROOT,args.api_base_url,args.client,args.origin,args.rotate_token)
    except (ValueError,OSError) as error:
        raise SystemExit(str(error)) from None
    print('통합 개발 설정 완료. DB·Google·Kakao 값은 보존하고 기존 .env를 backups에 보관했습니다.')
    print('API 주소: '+result['apiBaseUrl'])
    print('Flutter 프로젝트에 flutter_dev.json을 개인적으로 복사한 뒤 --dart-define-from-file=flutter_dev.json으로 실행하세요.')
    print('flutter_dev.json에는 API 주소만 들어 있습니다. 각 사용자는 소셜 로그인 또는 독립 게스트로 서비스 토큰을 발급받아야 합니다.')
    print('서버 재시작: python run_server.py --host 0.0.0.0 --port 8000')
    print('Lightsail의 HTTPS 프록시 뒤에서는 --host 127.0.0.1을 사용하세요. README_FLUTTER.md를 확인하세요.')


if __name__=='__main__':
    try:
        main()
    except DatabaseConfigurationError as error:
        raise SystemExit(str(error)) from None
