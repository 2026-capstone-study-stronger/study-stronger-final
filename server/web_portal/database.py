"""기존 PostgreSQL에 연결한다. 테이블 생성/변경/초기 데이터 삽입은 수행하지 않는다."""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg
from dotenv import dotenv_values
from psycopg.rows import dict_row


class DatabaseConfigurationError(RuntimeError):
    """로컬 DB 설정이 없거나 잘못되었을 때 발생한다."""


@dataclass(frozen=True)
class DatabaseSettings:
    host: str
    port: int
    name: str
    user: str
    password: str = field(repr=False)


def get_settings() -> DatabaseSettings:
    # 작업 폴더와 상관없이 이 파일 옆 .env를 읽는다.
    # interpolation=False: 비밀번호의 ${...} 등을 다른 환경변수로 치환하지 않는다.
    values = dotenv_values(Path(__file__).with_name('.env'), interpolate=False)

    def value(key: str, default: str = '') -> str:
        return os.environ.get(key, values.get(key) or default)

    password = value('DB_PASSWORD')
    if not password or password == 'YOUR_DB_PASSWORD':
        raise DatabaseConfigurationError(
            '.env 파일의 DB_PASSWORD에 study_rpg_app 비밀번호를 설정해 주세요.'
        )
    try:
        port = int(value('DB_PORT', '5432'))
    except ValueError as error:
        raise DatabaseConfigurationError('DB_PORT에는 포트 번호를 입력해 주세요.') from error
    if not 1 <= port <= 65535:
        raise DatabaseConfigurationError('DB_PORT는 1~65535 범위여야 합니다.')

    settings = DatabaseSettings(
        host=value('DB_HOST', 'localhost'),
        port=port,
        name=value('DB_NAME', 'study_rpg'),
        user=value('DB_USER', 'study_rpg_app'),
        password=password,
    )
    if not all((settings.host.strip(), settings.name.strip(), settings.user.strip())):
        raise DatabaseConfigurationError('DB_HOST, DB_NAME, DB_USER를 확인해 주세요.')
    return settings


def connect_db() -> psycopg.Connection:
    settings = get_settings()
    # URL 문자열을 조립하지 않으므로 비밀번호의 @, #, : 등을 URL 인코딩할 필요가 없다.
    # 최초 연결 확인용: 요청마다 열고 with 블록이 끝나면 닫는다.
    # 기능 구현 단계에서 트랜잭션 및 연결 풀을 별도로 구성한다.
    return psycopg.connect(
        host=settings.host,
        port=settings.port,
        dbname=settings.name,
        user=settings.user,
        password=settings.password,
        connect_timeout=5,
        options='-c statement_timeout=5000',
        row_factory=dict_row,
        autocommit=True,
    )


def get_database_info() -> dict[str, Any]:
    with connect_db() as connection:
        row = connection.execute(
            'SELECT current_database() AS database, current_user AS username'
        ).fetchone()
        if row is None:
            raise RuntimeError('DB 접속 확인 결과가 없습니다.')
        return {'status': 'ok', **row}


def get_subjects() -> list[dict[str, Any]]:
    with connect_db() as connection:
        return connection.execute(
            'SELECT id, code, name FROM public.subjects '
            'WHERE is_active = true ORDER BY code'
        ).fetchall()


def database_error_message(error: psycopg.Error) -> str:
    if error.sqlstate == '28P01':
        return 'DB 인증에 실패했습니다. .env의 DB_USER와 DB_PASSWORD를 확인해 주세요.'
    if error.sqlstate == '3D000':
        return 'DB가 없습니다. .env의 DB_NAME을 확인해 주세요.'
    if error.sqlstate == '42501':
        return 'DB 권한이 없습니다. 접속 계정과 현재 단계의 이관·권한을 확인해 주세요.'
    if error.sqlstate == '42P01':
        return '필요한 테이블이 없습니다. study_rpg DB의 기반 테이블과 이관 상태를 확인해 주세요.'
    return 'DB 작업에 실패했습니다. PostgreSQL 실행 상태와 현재 단계의 이관·설정을 확인해 주세요.'
