-- 현재 7개 기반 테이블만 있는 study_rpg 전용. postgres 관리자 연결에서 실행.
-- 앱은 현재 조회 단계이므로 SELECT만 부여한다. 쓰기 API 이관에서 필요한 DML을 추가한다.
-- 데이터/컬럼/UUID/비밀번호는 바꾸지 않는다. 소유권/ACL만 한 트랜잭션으로 변경한다.
-- REASSIGN OWNED, 전체 테이블 자동 GRANT, 새 테이블 자동 쓰기 GRANT를 사용하지 않는다.

BEGIN;
SET LOCAL search_path = pg_catalog, public;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';

DO $guard$
DECLARE
    expected_names text[] := ARRAY['users', 'auth_identities', 'user_consents',
                                  'subjects', 'learning_units', 'concepts', 'file_assets'];
    role_row record;
    table_name text;
    table_row record;
BEGIN
    IF current_database() <> 'study_rpg' THEN
        RAISE EXCEPTION 'WRONG_DATABASE: connect to study_rpg as postgres';
    END IF;
    IF NOT (SELECT rolsuper FROM pg_roles WHERE rolname = current_user) THEN
        RAISE EXCEPTION 'ADMIN_REQUIRED: use a postgres superuser connection, not study_rpg_app';
    END IF;
    SELECT * INTO role_row FROM pg_roles WHERE rolname = 'study_rpg_app';
    IF NOT FOUND OR NOT role_row.rolcanlogin THEN
        RAISE EXCEPTION 'APP_ROLE_REQUIRED: existing study_rpg_app LOGIN role is required';
    END IF;
    IF role_row.rolsuper OR role_row.rolcreatedb OR role_row.rolcreaterole
       OR role_row.rolreplication OR role_row.rolbypassrls THEN
        RAISE EXCEPTION 'APP_ROLE_PRIVILEGED: inspect role flags before changing this database';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_auth_members WHERE member = role_row.oid) THEN
        RAISE EXCEPTION 'APP_ROLE_MEMBERSHIPS: inspect existing memberships; no memberships were removed';
    END IF;

    SELECT * INTO role_row FROM pg_roles WHERE rolname = 'study_rpg_owner';
    IF FOUND THEN
        IF role_row.rolcanlogin OR role_row.rolsuper OR role_row.rolcreatedb
           OR role_row.rolcreaterole OR role_row.rolreplication OR role_row.rolbypassrls
           OR EXISTS (SELECT 1 FROM pg_auth_members WHERE member = role_row.oid) THEN
            RAISE EXCEPTION 'OWNER_ROLE_UNEXPECTED: existing study_rpg_owner must be an unprivileged NOLOGIN role';
        END IF;
    END IF;

    FOREACH table_name IN ARRAY expected_names LOOP
        SELECT c.relkind, c.relrowsecurity, pg_get_userbyid(c.relowner) AS owner_name
        INTO table_row FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relname = table_name;
        IF NOT FOUND OR table_row.relkind <> 'r' OR table_row.relrowsecurity THEN
            RAISE EXCEPTION 'FOUNDATION_TABLE_UNEXPECTED: % is missing or is not an ordinary table without RLS', table_name;
        END IF;
        IF table_row.owner_name NOT IN ('study_rpg_app', 'study_rpg_owner', current_user) THEN
            RAISE EXCEPTION 'TABLE_OWNER_UNEXPECTED: inspect owner of % before migration', table_name;
        END IF;
    END LOOP;
    IF EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
          AND NOT (c.relname = ANY(expected_names))
    ) THEN
        RAISE EXCEPTION 'ADDITIONAL_PUBLIC_OBJECTS: this migration covers the seven foundation tables only';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
        JOIN pg_roles r ON r.oid = p.proowner
        WHERE n.nspname = 'public' AND r.rolname = 'study_rpg_app'
          AND NOT (p.proname = 'study_rpg_touch_updated_at' AND p.pronargs = 0
                   AND p.prorettype = 'trigger'::regtype AND NOT p.prosecdef)
    ) THEN
        RAISE EXCEPTION 'APP_OWNED_FUNCTIONS: inspect functions before separating roles';
    END IF;
END;
$guard$;

DO $owner_role$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'study_rpg_owner') THEN
        CREATE ROLE study_rpg_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS;
    END IF;
END;
$owner_role$;

-- 001이 만든 users 수정 시각 trigger 함수도 정확한 본문을 확인하고 함께 이관한다.
DO $known_function$
DECLARE f record;
BEGIN
    SELECT p.*, pg_get_userbyid(p.proowner) AS owner_name, l.lanname INTO f
    FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
    JOIN pg_language l ON l.oid = p.prolang
    WHERE n.nspname = 'public' AND p.proname = 'study_rpg_touch_updated_at' AND p.pronargs = 0;
    IF FOUND THEN
        IF f.owner_name NOT IN ('study_rpg_app', 'study_rpg_owner', current_user)
           OR f.prorettype <> 'trigger'::regtype OR f.prosecdef OR f.lanname <> 'plpgsql'
           OR f.proconfig IS NOT NULL
           OR regexp_replace(lower(f.prosrc), '[[:space:]]', '', 'g')
              <> 'beginnew.updated_at=now();returnnew;end;' THEN
            RAISE EXCEPTION 'TOUCH_FUNCTION_CHANGED: inspect existing trigger function before migration';
        END IF;
        ALTER FUNCTION public.study_rpg_touch_updated_at() OWNER TO study_rpg_owner;
        REVOKE ALL PRIVILEGES ON FUNCTION public.study_rpg_touch_updated_at() FROM PUBLIC, study_rpg_app;
    END IF;
END;
$known_function$;

ALTER DATABASE study_rpg OWNER TO study_rpg_owner;
ALTER SCHEMA public OWNER TO study_rpg_owner;
REVOKE CREATE, TEMPORARY ON DATABASE study_rpg FROM PUBLIC, study_rpg_app;
GRANT CONNECT ON DATABASE study_rpg TO study_rpg_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC, study_rpg_app;
GRANT USAGE ON SCHEMA public TO study_rpg_app;

DO $table_acl$
DECLARE
    table_name text;
    column_names text;
BEGIN
    FOREACH table_name IN ARRAY ARRAY['users', 'auth_identities', 'user_consents',
                                    'subjects', 'learning_units', 'concepts', 'file_assets'] LOOP
        EXECUTE format('ALTER TABLE public.%I OWNER TO study_rpg_owner', table_name);
        EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM PUBLIC, study_rpg_app', table_name);
        -- 테이블 단위 REVOKE는 기존 컬럼 단위 GRANT를 제거하지 않으므로 함께 정리한다.
        SELECT string_agg(quote_ident(a.attname), ', ' ORDER BY a.attnum)
        INTO column_names FROM pg_attribute a
        WHERE a.attrelid = to_regclass(format('public.%I', table_name))
          AND a.attnum > 0 AND NOT a.attisdropped;
        EXECUTE format('REVOKE ALL PRIVILEGES (%s) ON TABLE public.%I FROM PUBLIC, study_rpg_app',
                       column_names, table_name);
        EXECUTE format('GRANT SELECT ON TABLE public.%I TO study_rpg_app', table_name);
    END LOOP;
END;
$table_acl$;

DO $postcheck$
DECLARE
    table_name text;
    table_id regclass;
BEGIN
    IF has_database_privilege('study_rpg_app', 'study_rpg', 'CREATE')
       OR has_database_privilege('study_rpg_app', 'study_rpg', 'TEMPORARY')
       OR has_schema_privilege('study_rpg_app', 'public', 'CREATE') THEN
        RAISE EXCEPTION 'UNEXPECTED_EFFECTIVE_CREATE_PRIVILEGES: no changes will be committed';
    END IF;
    FOREACH table_name IN ARRAY ARRAY['users', 'auth_identities', 'user_consents',
                                    'subjects', 'learning_units', 'concepts', 'file_assets'] LOOP
        table_id := to_regclass(format('public.%I', table_name));
        IF NOT has_table_privilege('study_rpg_app', table_id, 'SELECT')
           OR has_table_privilege('study_rpg_app', table_id, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
           OR has_any_column_privilege('study_rpg_app', table_id, 'INSERT,UPDATE,REFERENCES') THEN
            RAISE EXCEPTION 'UNEXPECTED_EFFECTIVE_TABLE_PRIVILEGES: %', table_name;
        END IF;
        IF current_setting('server_version_num')::integer >= 170000 THEN
            IF has_table_privilege('study_rpg_app', table_id, 'MAINTAIN') THEN
                RAISE EXCEPTION 'UNEXPECTED_MAINTAIN_PRIVILEGE: %', table_name;
            END IF;
        END IF;
    END LOOP;
END;
$postcheck$;

COMMIT;

SELECT 'ok' AS status, current_database() AS database, current_user AS executed_by,
       'study_rpg_owner' AS owner_role, 'study_rpg_app' AS app_role;
