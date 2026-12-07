"""006의 테이블/개발 사용자/권한/저장 원본을 읽기 전용으로 확인한다."""

import json
import sys

from database import DatabaseConfigurationError, connect_db, database_error_message
from local_study_config import DEV_NICKNAME, DEV_USER_ID, local_study_settings
from source_storage import verified_path
import psycopg
from fastapi import HTTPException

TABLES = ['users', 'auth_identities', 'user_consents', 'subjects', 'learning_units',
          'concepts', 'file_assets', 'learning_sessions', 'artifact_submissions', 'submission_files']


def verify():
    settings = local_study_settings()
    checks = []
    with connect_db() as connection, connection.transaction():
        connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        info = connection.execute('SELECT current_database() AS database, current_user AS username').fetchone()
        if info != {'database': 'study_rpg', 'username': 'study_rpg_app'}:
            raise ValueError('study_rpg DB에 study_rpg_app으로 연결하세요.')
        tables = connection.execute(
            "SELECT c.relname AS name, pg_get_userbyid(c.relowner) AS owner FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'r'"
        ).fetchall()
        found = {t['name']: t['owner'] for t in tables}
        if not set(TABLES).issubset(found):
            raise ValueError('006_pdf_submissions.sql을 postgres 관리자 연결에서 먼저 실행하세요.')
        if any(found[name] != 'study_rpg_owner' for name in TABLES):
            raise ValueError('PDF 기능에 필요한 10개 테이블의 소유권 분리 상태를 확인하세요.')
        checks.append('PDF 기능의 10개 테이블과 study_rpg_owner 소유권 확인')
        user = connection.execute('SELECT nickname, status, role FROM public.users WHERE id = %s', (DEV_USER_ID,)).fetchone()
        if user != {'nickname': DEV_NICKNAME, 'status': 'PENDING', 'role': 'LEARNER'}:
            raise ValueError('006 로컬 PENDING 개발 사용자를 확인하세요.')
        checks.append('가입 처리와 분리된 PENDING 개발 사용자 확인')
        permissions = [
            ('file_assets', 'storage_key', 'INSERT'), ('file_assets', 'status', 'UPDATE'),
            ('artifact_submissions', 'client_request_id', 'INSERT'),
            ('submission_files', 'selected_pages', 'INSERT'),
            ('learning_sessions', 'client_start_id', 'INSERT'), ('learning_sessions', 'timer_status', 'UPDATE'),
        ]
        for table, column, privilege in permissions:
            ok = connection.execute('SELECT has_column_privilege(current_user, %s, %s, %s) AS allowed',
                                    (f'public.{table}', column, privilege)).fetchone()['allowed']
            if not ok:
                raise ValueError('006의 파일·제출·타이머 쓰기 권한을 확인하세요.')
        forbidden = connection.execute(
            "SELECT has_schema_privilege(current_user, 'public', 'CREATE') "
            "OR has_database_privilege(current_user, current_database(), 'CREATE,TEMPORARY') AS allowed"
        ).fetchone()['allowed']
        for table in TABLES:
            forbidden |= connection.execute('SELECT has_table_privilege(current_user, %s, %s) AS allowed',
                                            (f'public.{table}', 'DELETE,TRUNCATE')).fetchone()['allowed']
        auth_installed = connection.execute("SELECT to_regclass('public.auth_sessions') AS name").fetchone()['name'] is not None
        read_only_tables = ('subjects', 'learning_units', 'concepts') if auth_installed else (
            'users', 'auth_identities', 'user_consents', 'subjects', 'learning_units', 'concepts')
        for table in read_only_tables:
            forbidden |= connection.execute('SELECT has_any_column_privilege(current_user, %s, %s) AS allowed',
                                            (f'public.{table}', 'INSERT,UPDATE')).fetchone()['allowed']
        if auth_installed:
            for column in ('role','age_group','age_checked_at'):
                forbidden |= connection.execute('SELECT has_column_privilege(current_user,%s,%s,%s) AS allowed',
                                                ('public.users',column,'INSERT,UPDATE')).fetchone()['allowed']
        for table in ('artifact_submissions', 'submission_files'):
            forbidden |= connection.execute('SELECT has_any_column_privilege(current_user, %s, %s) AS allowed',
                                            (f'public.{table}', 'UPDATE')).fetchone()['allowed']
        for table in ('notebooks', 'notebook_pages', 'page_revisions'):
            if table in found:
                forbidden |= connection.execute('SELECT has_table_privilege(current_user, %s, %s) OR '
                                                'has_any_column_privilege(current_user, %s, %s) AS allowed',
                                                (f'public.{table}', 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE',
                                                 f'public.{table}', 'INSERT,UPDATE')).fetchone()['allowed']
        if forbidden:
            raise ValueError('앱 계정의 불필요한 DDL·삭제·인증/사전/필기 쓰기 권한을 확인하세요.')
        checks.append('필요한 컬럼 쓰기와 DDL·삭제 차단 확인')
        assets = connection.execute(
            "SELECT * FROM public.file_assets WHERE owner_id = %s AND visibility = 'PRIVATE' "
            "AND status = 'READY' AND asset_kind IN ('SOURCE_PDF', 'SOURCE_IMAGE')", (DEV_USER_ID,)
        ).fetchall()
        for asset in assets:
            verified_path(settings, asset)
        counts = {}
        for table in ('file_assets', 'learning_sessions', 'artifact_submissions', 'submission_files'):
            counts[table] = connection.execute(f'SELECT count(*) AS count FROM public.{table} WHERE owner_id = %s',
                                               (DEV_USER_ID,)).fetchone()['count']
    return {'status': 'ok', **info, 'scope': 'LOCAL_DEVELOPMENT_ONLY', 'localStudyEnabled': settings.enabled,
            'checks': checks, 'localDataCounts': counts, 'verifiedReadySourceFiles': len(assets), 'gradingAvailable': False,
            'url': 'http://127.0.0.1:8000/dev/study'}


if __name__ == '__main__':
    try:
        result = verify()
    except psycopg.Error as error:
        result = {'status': 'error', 'message': database_error_message(error)}
    except (DatabaseConfigurationError, ValueError) as error:
        result = {'status': 'error', 'message': str(error)}
    except HTTPException as error:
        result = {'status': 'error', 'message': error.detail['message']}
    except OSError:
        result = {'status': 'error', 'message': '저장 원본과 파일 저장소 권한을 확인하세요.'}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result['status'] == 'ok' else 1)
