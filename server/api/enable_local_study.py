"""기존 .env의 DB/로그인 값을 보존하고 로컬 학습 기능만 켠다. CMD에서 실행."""

import os
import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    path = ROOT / '.env'
    if not path.is_file():
        raise SystemExit('기존 DB 설정이 있는 .env가 필요합니다. .env.example로 덮어쓰지 마세요.')
    original = path.read_text(encoding='utf-8-sig')
    updated = re.sub(r'^\s*(?:export\s+)?LOCAL_STUDY_ENABLED\s*=.*$', 'LOCAL_STUDY_ENABLED=true',
                     original, flags=re.MULTILINE)
    if not re.search(r'^LOCAL_STUDY_ENABLED=true$', updated, flags=re.MULTILINE):
        updated = updated.rstrip() + '\nLOCAL_STUDY_ENABLED=true\n'
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=ROOT, delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(updated)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    print('LOCAL_STUDY_ENABLED=true 설정 완료. 기존 DB·Google·Kakao 설정은 보존했습니다.')
    print('서버는 --host 127.0.0.1로 실행하세요. 화면: http://127.0.0.1:8000/dev/study')


if __name__ == '__main__':
    main()
