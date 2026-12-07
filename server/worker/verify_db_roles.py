"""Read effective role/table ACLs. No row data, passwords, DDL, or writes."""
import json
import sys

import psycopg

from database import DatabaseConfigurationError, connect_db, database_error_message

TABLES = ('users', 'auth_identities', 'user_consents', 'subjects',
          'learning_units', 'concepts', 'file_assets')
PRIVILEGED_FLAGS = ('rolsuper', 'rolcreatedb', 'rolcreaterole', 'rolreplication', 'rolbypassrls')


def inspect_db_roles(connection):
    """Accept an already-open connection so integration tests can use an isolated DB."""
    with connection.transaction():
        connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        info = connection.execute(
            "SELECT current_database() AS database, current_user AS username, "
            "current_setting('server_version') AS server_version, "
            "pg_get_userbyid(datdba) AS database_owner FROM pg_database WHERE datname = current_database()"
        ).fetchone()
        rows = connection.execute(
            'SELECT oid, rolname, rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls '
            'FROM pg_roles WHERE rolname IN (%s, %s)', ('study_rpg_app', 'study_rpg_owner')
        ).fetchall()
        roles = {row['rolname']: row for row in rows}
        app = roles.get('study_rpg_app')
        owner = roles.get('study_rpg_owner')
        memberships = connection.execute(
            "SELECT r.rolname AS member, parent.rolname AS parent_role "
            "FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member "
            "JOIN pg_roles parent ON parent.oid = m.roleid "
            "WHERE r.rolname IN ('study_rpg_app', 'study_rpg_owner') ORDER BY r.rolname, parent.rolname"
        ).fetchall()
        schema = connection.execute(
            "SELECT pg_get_userbyid(nspowner) AS owner, has_schema_privilege(oid, 'USAGE') AS can_use, "
            "has_schema_privilege(oid, 'CREATE') AS can_create FROM pg_namespace WHERE nspname = 'public'"
        ).fetchone()
        database = connection.execute(
            "SELECT has_database_privilege(current_database(), 'CONNECT') AS can_connect, "
            "has_database_privilege(current_database(), 'CREATE') AS can_create, "
            "has_database_privilege(current_database(), 'TEMPORARY') AS can_create_temporary"
        ).fetchone()
        tables = connection.execute(
            "SELECT c.relname AS table_name, pg_get_userbyid(c.relowner) AS owner, "
            "c.relkind = 'r' AND NOT c.relrowsecurity AS ordinary_table_without_rls, "
            "has_table_privilege(c.oid, 'SELECT') AS can_select, "
            "has_any_column_privilege(c.oid, 'INSERT') AS can_insert, "
            "has_any_column_privilege(c.oid, 'UPDATE') AS can_update, "
            "has_table_privilege(c.oid, 'DELETE') AS can_delete, "
            "has_table_privilege(c.oid, 'TRUNCATE') AS can_truncate, "
            "has_any_column_privilege(c.oid, 'REFERENCES') AS can_reference, "
            "has_table_privilege(c.oid, 'TRIGGER') AS can_create_trigger, "
            "CASE WHEN current_setting('server_version_num')::integer >= 170000 "
            "THEN has_table_privilege(c.oid, 'MAINTAIN') ELSE false END AS can_maintain "
            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relname = ANY(%s) ORDER BY c.relname", (list(TABLES),)
        ).fetchall()
        owned_objects = connection.execute(
            "SELECT c.relname AS object_name FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relowner = (SELECT oid FROM pg_roles WHERE rolname = current_user) "
            "AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f') ORDER BY c.relname"
        ).fetchall()
        missing = sorted(set(TABLES) - {row['table_name'] for row in tables})
        checks = {
            'correct_database_and_app_role': info['database'] == 'study_rpg' and info['username'] == 'study_rpg_app',
            'app_role_unprivileged': bool(app and app['rolcanlogin'] and not any(app[k] for k in PRIVILEGED_FLAGS)),
            'owner_role_unprivileged_nologin': bool(owner and not owner['rolcanlogin'] and not any(owner[k] for k in PRIVILEGED_FLAGS)),
            'no_app_or_owner_parent_memberships': not memberships,
            'database_owned_by_owner_role': info['database_owner'] == 'study_rpg_owner',
            'database_connect_only': database['can_connect'] and not database['can_create'] and not database['can_create_temporary'],
            'public_schema_usage_only': bool(schema and schema['owner'] == 'study_rpg_owner' and schema['can_use'] and not schema['can_create']),
            'all_foundation_tables_present': not missing,
            'all_foundation_tables_owned_by_owner_role': bool(tables) and all(r['owner'] == 'study_rpg_owner' for r in tables),
            'all_foundation_tables_select_only': bool(tables) and all(
                r['ordinary_table_without_rls'] and r['can_select'] and not any(
                    r[k] for k in ('can_insert', 'can_update', 'can_delete', 'can_truncate',
                                   'can_reference', 'can_create_trigger', 'can_maintain')) for r in tables),
            'app_owns_no_public_relations': not owned_objects,
        }
        return {'status': 'ok' if all(checks.values()) else 'needs_setup',
                'scope': 'FOUNDATION_SELECT_ONLY', 'connection': info, 'checks': checks,
                'missingTables': missing, 'memberships': memberships,
                'appOwnedPublicObjects': owned_objects, 'tables': tables}


def main():
    try:
        with connect_db() as connection:
            report = inspect_db_roles(connection)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report['status'] == 'ok' else 2
    except (DatabaseConfigurationError, psycopg.Error) as error:
        message = str(error) if isinstance(error, DatabaseConfigurationError) else database_error_message(error)
        print(message, file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
