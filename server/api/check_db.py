"""HTTP 서버 실행 전 터미널에서 PostgreSQL 접속을 확인한다."""

import json
import sys

import psycopg

from database import (
    DatabaseConfigurationError,
    database_error_message,
    get_database_info,
    get_subjects,
)


def main() -> int:
    try:
        info = get_database_info()
        subjects = get_subjects()
    except DatabaseConfigurationError as error:
        print(str(error), file=sys.stderr)
        return 1
    except psycopg.Error as error:
        print(database_error_message(error), file=sys.stderr)
        return 1
    print(json.dumps(info, ensure_ascii=False, indent=2))
    print(json.dumps({'items': subjects}, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
