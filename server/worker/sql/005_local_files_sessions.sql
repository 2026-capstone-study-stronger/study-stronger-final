-- 005: 기존 7개 기반 테이블 → 파일 저장/노트/학습 타이머 11개 테이블.
-- postgres 관리자 계정으로 study_rpg DB에서 최초 1회만 실행.
-- 004를 아직 안 했어도 이 파일 하나로 소유권 분리까지 처리한다.
-- 004 적용을 이미 마쳤다면 그대로 실행 가능. 적용 후 004/005를 다시 실행하지 않는다.
-- 기존 교육과정/인증 행은 보존. node_kind는 변경하지 않는다.
-- 로컬 PENDING 개발 사용자 1명만 추가하며 가입/로그인/동의 승인 처리를 하지 않는다.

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

-- 미활성 평가/회상 테이블을 참조하는 recall_basis_submission_id는 해당 단계에서 추가.

DO $dev_user_check$
BEGIN
    IF EXISTS (SELECT 1 FROM public.users WHERE id = 'fe4e68be-075e-4bf8-9f22-7c471c95b001'
        AND (nickname <> '로컬 학습 개발용' OR status <> 'PENDING' OR role <> 'LEARNER')) THEN
        RAISE EXCEPTION 'DEV_USER_ID_CONFLICT: reserved local user id is already in use';
    END IF;
END;
$dev_user_check$;

INSERT INTO public.users(id, nickname, status, role, age_group, timezone)
VALUES ('fe4e68be-075e-4bf8-9f22-7c471c95b001', '로컬 학습 개발용', 'PENDING', 'LEARNER', 'UNKNOWN', 'Asia/Seoul')
ON CONFLICT (id) DO NOTHING;

ALTER TABLE public.learning_units ADD CONSTRAINT uq_learning_units_subject_id_id UNIQUE(subject_id, id);

CREATE TABLE public.notebooks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT now(),
    owner_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    unit_id uuid NOT NULL REFERENCES public.learning_units(id) ON DELETE RESTRICT,
    title varchar(160) NOT NULL CHECK (length(btrim(title)) > 0),
    status varchar(24) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'ARCHIVED')),
    updated_at timestamptz NOT NULL DEFAULT now(),
    last_opened_at timestamptz,
    CONSTRAINT uq_notebooks_owner_id_id UNIQUE(owner_id, id),
    CONSTRAINT uq_notebooks_id_unit_id UNIQUE(id, unit_id)
);
CREATE INDEX ix_notebooks_owner_updated ON public.notebooks(owner_id, updated_at DESC);

CREATE TABLE public.learning_sessions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT now(),
    owner_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    notebook_id uuid REFERENCES public.notebooks(id) ON DELETE RESTRICT,
    unit_id uuid REFERENCES public.learning_units(id) ON DELETE RESTRICT,
    timer_status varchar(24) NOT NULL DEFAULT 'CREATED'
        CHECK (timer_status IN ('CREATED', 'IN_PROGRESS', 'PAUSED', 'FINISHED')),
    started_at timestamptz,
    ended_at timestamptz,
    active_seconds integer NOT NULL DEFAULT 0 CHECK(active_seconds >= 0),
    client_start_id uuid,
    updated_at timestamptz NOT NULL DEFAULT now(),
    timezone_snapshot varchar(64) NOT NULL,
    session_kind varchar(24) NOT NULL CHECK(session_kind IN ('NOTEBOOK_STUDY', 'FILE_STUDY', 'TEXT_STUDY')),
    subject_id uuid NOT NULL REFERENCES public.subjects(id) ON DELETE RESTRICT,
    workflow_status varchar(24) NOT NULL DEFAULT 'IN_PROGRESS' CHECK(workflow_status IN ('IN_PROGRESS', 'COMPLETED')),
    active_segment_started_at timestamptz,
    CONSTRAINT uq_learning_sessions_owner_client_start UNIQUE(owner_id, client_start_id),
    CONSTRAINT uq_learning_sessions_notebook_id_id UNIQUE(notebook_id, id),
    CONSTRAINT uq_learning_sessions_owner_id_id UNIQUE(owner_id, id),
    CONSTRAINT fk_learning_sessions_owner_notebook FOREIGN KEY(owner_id, notebook_id)
        REFERENCES public.notebooks(owner_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_learning_sessions_notebook_unit FOREIGN KEY(notebook_id, unit_id)
        REFERENCES public.notebooks(id, unit_id) ON DELETE RESTRICT,
    CONSTRAINT fk_learning_sessions_subject_unit FOREIGN KEY(subject_id, unit_id)
        REFERENCES public.learning_units(subject_id, id) ON DELETE RESTRICT,
    CONSTRAINT ck_learning_sessions_notebook CHECK
        (session_kind <> 'NOTEBOOK_STUDY' OR (notebook_id IS NOT NULL AND unit_id IS NOT NULL)),
    CONSTRAINT ck_learning_sessions_timer CHECK (
        (timer_status = 'CREATED' AND started_at IS NULL AND ended_at IS NULL
            AND active_segment_started_at IS NULL AND active_seconds = 0)
        OR (timer_status = 'IN_PROGRESS' AND started_at IS NOT NULL AND ended_at IS NULL
            AND active_segment_started_at IS NOT NULL)
        OR (timer_status = 'PAUSED' AND started_at IS NOT NULL AND ended_at IS NULL
            AND active_segment_started_at IS NULL)
        OR (timer_status = 'FINISHED' AND started_at IS NOT NULL AND ended_at IS NOT NULL
            AND active_segment_started_at IS NULL)
    )
);
CREATE INDEX ix_learning_sessions_owner_created ON public.learning_sessions(owner_id, created_at DESC);

CREATE TABLE public.notebook_pages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT now(),
    owner_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    notebook_id uuid NOT NULL REFERENCES public.notebooks(id) ON DELETE RESTRICT,
    page_order integer NOT NULL CHECK(page_order >= 1),
    background_asset_id uuid REFERENCES public.file_assets(id) ON DELETE RESTRICT,
    source_page_no integer CHECK(source_page_no >= 1),
    canvas_width integer NOT NULL CHECK(canvas_width > 0),
    canvas_height integer NOT NULL CHECK(canvas_height > 0),
    head_revision_id uuid,
    lock_version integer NOT NULL DEFAULT 0 CHECK(lock_version >= 0),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_notebook_pages_order UNIQUE(notebook_id, page_order),
    CONSTRAINT uq_notebook_pages_notebook_id_id UNIQUE(notebook_id, id),
    CONSTRAINT uq_notebook_pages_owner_id_id UNIQUE(owner_id, id),
    CONSTRAINT fk_notebook_pages_owner_notebook FOREIGN KEY(owner_id, notebook_id)
        REFERENCES public.notebooks(owner_id, id) ON DELETE RESTRICT,
    CONSTRAINT ck_notebook_pages_source CHECK(background_asset_id IS NOT NULL OR source_page_no IS NULL)
);
CREATE INDEX ix_notebook_pages_asset ON public.notebook_pages(background_asset_id);

-- head_revision_id 복합 FK의 대상. 필기 저장 API/INSERT 권한은 아직 제공하지 않는다.
CREATE TABLE public.page_revisions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT now(),
    owner_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    page_id uuid NOT NULL REFERENCES public.notebook_pages(id) ON DELETE RESTRICT,
    revision_no integer NOT NULL CHECK(revision_no >= 1),
    base_revision_id uuid,
    strokes_asset_id uuid NOT NULL REFERENCES public.file_assets(id) ON DELETE RESTRICT,
    payload_sha256 char(64) NOT NULL CHECK(payload_sha256 ~ '^[0-9a-f]{64}$'),
    client_save_id uuid NOT NULL,
    session_id uuid REFERENCES public.learning_sessions(id) ON DELETE RESTRICT,
    CONSTRAINT uq_page_revisions_no UNIQUE(page_id, revision_no),
    CONSTRAINT uq_page_revisions_client_save UNIQUE(owner_id, client_save_id),
    CONSTRAINT uq_page_revisions_page_id_id UNIQUE(page_id, id),
    CONSTRAINT uq_page_revisions_owner_id_id UNIQUE(owner_id, id),
    CONSTRAINT fk_page_revisions_owner_page FOREIGN KEY(owner_id, page_id)
        REFERENCES public.notebook_pages(owner_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_page_revisions_owner_session FOREIGN KEY(owner_id, session_id)
        REFERENCES public.learning_sessions(owner_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_page_revisions_base FOREIGN KEY(page_id, base_revision_id)
        REFERENCES public.page_revisions(page_id, id) ON DELETE RESTRICT
);
ALTER TABLE public.notebook_pages ADD CONSTRAINT fk_notebook_pages_head
    FOREIGN KEY(id, head_revision_id) REFERENCES public.page_revisions(page_id, id) ON DELETE RESTRICT;

DO $feature_owners$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['notebooks', 'notebook_pages', 'page_revisions', 'learning_sessions'] LOOP
        EXECUTE format('ALTER TABLE public.%I OWNER TO study_rpg_owner', t);
        EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM PUBLIC, study_rpg_app', t);
        EXECUTE format('GRANT SELECT ON TABLE public.%I TO study_rpg_app', t);
    END LOOP;
END;
$feature_owners$;

-- 필요한 컬럼에만 쓰기를 부여. 원본 메타데이터/소유자/노트 소속은 생성 후 변경 불가.
GRANT INSERT(id, owner_id, visibility, asset_kind, storage_key, mime_type, byte_size,
    sha256, page_count, status, client_upload_id, upload_expires_at) ON public.file_assets TO study_rpg_app;
GRANT UPDATE(status, verified_at, upload_expires_at) ON public.file_assets TO study_rpg_app;
GRANT INSERT(id, owner_id, unit_id, title) ON public.notebooks TO study_rpg_app;
GRANT UPDATE(updated_at, last_opened_at) ON public.notebooks TO study_rpg_app;
GRANT INSERT(id, owner_id, notebook_id, page_order, background_asset_id, source_page_no,
    canvas_width, canvas_height) ON public.notebook_pages TO study_rpg_app;
GRANT INSERT(id, owner_id, notebook_id, unit_id, client_start_id, timezone_snapshot,
    session_kind, subject_id) ON public.learning_sessions TO study_rpg_app;
GRANT UPDATE(timer_status, started_at, ended_at, active_seconds, updated_at,
    timezone_snapshot, active_segment_started_at) ON public.learning_sessions TO study_rpg_app;

COMMENT ON TABLE public.notebooks IS 'v5.1: 실제 단원의 노트. 파일은 페이지 배경으로 참조하고 여러 학습 세션에서 재사용.';
COMMENT ON TABLE public.page_revisions IS 'v5.1: 필기 버전 FK 기반만 생성. 필기 저장 API 및 앱 쓰기 권한은 미활성.';
COMMENT ON TABLE public.learning_sessions IS 'v5.1: 타이머만 활성. recall_basis_submission_id는 사본/회상 이관에서 FK와 함께 추가. 타이머 종료는 workflow 완료가 아님.';

COMMIT;

SELECT 'ok' AS status, 11 AS expected_foundation_and_study_tables,
    'LOCAL_DEVELOPMENT_ONLY' AS scope, 'PENDING' AS local_user_status;
