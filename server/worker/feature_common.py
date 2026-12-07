"""공통 직렬화. 사용자 입력을 SQL 문자열/실행 코드로 사용하지 않는다."""
import hashlib
import json


def payload_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(',', ':'), default=str).encode()).hexdigest()
