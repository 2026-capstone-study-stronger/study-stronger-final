"""실제 DB 컬럼/제약/인덱스/행 수 확인. 사용자 행이나 비밀번호는 출력하지 않는다."""

import json
import sys

import psycopg
from psycopg import sql

from database import DatabaseConfigurationError, connect_db, database_error_message

TABLES = ('users', 'auth_identities', 'user_consents', 'subjects', 'learning_units', 'concepts', 'file_assets')
EXPECTED_COLUMNS = {
    'users': {'id','created_at','nickname','status','timezone','character_config','updated_at','deletion_requested_at','role','age_group','age_checked_at'},
    'auth_identities': {'id','created_at','user_id','provider','provider_subject','verified_at','last_login_at'},
    'user_consents': {'id','created_at','user_id','purpose_code','notice_version','actor_type','status','verification_method','verification_reference','consented_at','verified_at','withdrawn_at'},
    'subjects': {'id','created_at','code','name','is_active'},
    'learning_units': {'id','created_at','code','name','parent_unit_id','sort_order','is_active','subject_id'},
    'concepts': {'id','created_at','unit_id','code','name','description','is_active'},
    'file_assets': {'id','created_at','owner_id','visibility','asset_kind','storage_key','mime_type','byte_size','sha256','page_count','status','client_upload_id','upload_expires_at','verified_at'},
}


def inspect_schema():
    with connect_db() as connection:
        with connection.transaction():
            connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            info = connection.execute(
                'SELECT current_database() AS database, current_user AS username, '
                'current_setting(\'server_version\') AS server_version'
            ).fetchone()
            columns = connection.execute(
                'SELECT table_name, column_name, data_type, is_nullable, column_default '
                'FROM information_schema.columns WHERE table_schema = \'public\' '
                'AND table_name = ANY(%s) ORDER BY table_name, ordinal_position', (list(TABLES),)
            ).fetchall()
            constraints = connection.execute(
                'SELECT t.relname AS table_name, c.conname AS name, '
                'pg_get_constraintdef(c.oid) AS definition, c.convalidated AS validated '
                'FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid '
                'JOIN pg_namespace n ON n.oid = t.relnamespace '
                'WHERE n.nspname = \'public\' AND t.relname = ANY(%s) '
                'ORDER BY t.relname, c.conname', (list(TABLES),)
            ).fetchall()
            indexes = connection.execute(
                'SELECT tablename AS table_name, indexname AS name, indexdef AS definition '
                'FROM pg_indexes WHERE schemaname = \'public\' AND tablename = ANY(%s) '
                'ORDER BY tablename, indexname', (list(TABLES),)
            ).fetchall()
            present = {row['table_name'] for row in columns}
            counts = {}
            for table in TABLES:
                if table in present:
                    counts[table] = connection.execute(
                        sql.SQL('SELECT count(*) AS count FROM public.{}').format(sql.Identifier(table))
                    ).fetchone()['count']
            mismatches = {}
            for table, expected in EXPECTED_COLUMNS.items():
                actual = {r['column_name'] for r in columns if r['table_name'] == table}
                if actual != expected:
                    mismatches[table] = {'missing': sorted(expected - actual), 'extra': sorted(actual - expected)}
            return {'connection': info, 'row_counts': counts,
                    'v5_1_foundation_columns_match': not mismatches,
                    'column_differences': mismatches, 'columns': columns,
                    'constraints': constraints, 'indexes': indexes}


def main():
    try:
        print(json.dumps(inspect_schema(), ensure_ascii=False, indent=2, default=str))
    except (DatabaseConfigurationError, psycopg.Error) as error:
        message = str(error) if isinstance(error, DatabaseConfigurationError) else database_error_message(error)
        print(message, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
