-- 006: 노트/필기 없이 PDF 저장·재사용·학습 타이머·불변 제출 사본.
-- postgres 관리자 연결의 study_rpg Query Tool에서 전체를 최초 1회 실행한다.
-- 기존 7개 기반 테이블(004 적용 유무 무관) 또는 005의 11개 테이블을 지원한다.
-- 005 미적용 상태면 005를 거치지 않고 이 파일만 실행한다.
-- 005가 이미 적용되어 있으면 기존 노트/페이지/필기/세션/원본 행을 보존한다.
-- node_kind, 교육과정, 회원가입, AI/OCR/루브릭/EXP 정책은 변경하지 않는다.
-- 이관은 접수 저장까지만 만든다. 실제 채점 작업/결과는 AI 연동 단계에서 추가한다.

BEGIN;
SET LOCAL search_path = pg_catalog, public;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';

DO $guard$
DECLARE
    expected_names text[] := ARRAY['users', 'auth_identities', 'user_consents',
                                  'subjects', 'learning_units', 'concepts', 'file_assets'];
    legacy_names text[] := ARRAY['notebooks', 'notebook_pages', 'page_revisions', 'learning_sessions'];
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

    IF to_regclass('public.artifact_submissions') IS NOT NULL
       OR to_regclass('public.submission_files') IS NOT NULL THEN
        RAISE EXCEPTION 'SUBMISSIONS_ALREADY_PRESENT: do not rerun 006; inspect migration state first';
    END IF;
    IF to_regclass('public.learning_sessions') IS NOT NULL THEN
        expected_names := expected_names || legacy_names;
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
        RAISE EXCEPTION 'ADDITIONAL_PUBLIC_OBJECTS: only the 7 foundation tables or the 11-table 005 stage are supported';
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

-- 평가/회상/필기 관련 신규 테이블은 생성하지 않는다.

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

DO $subject_pair$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.learning_units'::regclass
                   AND conname = 'uq_learning_units_subject_id_id') THEN
        ALTER TABLE public.learning_units ADD CONSTRAINT uq_learning_units_subject_id_id UNIQUE(subject_id, id);
    END IF;
END;
$subject_pair$;

-- 005가 없을 때만 생성한다. 노트 테이블 및 가짜 노트/단원을 만들지 않는다.
CREATE TABLE IF NOT EXISTS public.learning_sessions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT now(),
    owner_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    unit_id uuid REFERENCES public.learning_units(id) ON DELETE RESTRICT,
    timer_status varchar(24) NOT NULL DEFAULT 'CREATED'
        CHECK(timer_status IN ('CREATED', 'IN_PROGRESS', 'PAUSED', 'FINISHED')),
    started_at timestamptz,
    ended_at timestamptz,
    active_seconds integer NOT NULL DEFAULT 0 CHECK(active_seconds >= 0),
    client_start_id uuid,
    updated_at timestamptz NOT NULL DEFAULT now(),
    timezone_snapshot varchar(64) NOT NULL,
    session_kind varchar(24) NOT NULL CHECK(session_kind = 'FILE_STUDY'),
    subject_id uuid NOT NULL REFERENCES public.subjects(id) ON DELETE RESTRICT,
    workflow_status varchar(24) NOT NULL DEFAULT 'IN_PROGRESS' CHECK(workflow_status IN ('IN_PROGRESS', 'COMPLETED')),
    active_segment_started_at timestamptz,
    CONSTRAINT uq_learning_sessions_owner_client_start UNIQUE(owner_id, client_start_id),
    CONSTRAINT uq_learning_sessions_owner_id_id UNIQUE(owner_id, id),
    CONSTRAINT fk_learning_sessions_subject_unit FOREIGN KEY(subject_id, unit_id)
        REFERENCES public.learning_units(subject_id, id) ON DELETE RESTRICT,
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
CREATE INDEX IF NOT EXISTS ix_learning_sessions_owner_created ON public.learning_sessions(owner_id, created_at DESC);

ALTER TABLE public.file_assets ADD CONSTRAINT uq_file_assets_owner_id_id UNIQUE(owner_id, id);

CREATE TABLE public.artifact_submissions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT now(),
    owner_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    session_id uuid NOT NULL,
    submission_kind varchar(24) NOT NULL CHECK(submission_kind = 'LEARNING'),
    artifact_type varchar(24) NOT NULL CHECK(artifact_type IN ('CONCEPT_NOTE', 'PROBLEM_SOLVING', 'MIXED')),
    client_request_id uuid NOT NULL,
    content_sha256 char(64) NOT NULL CHECK(content_sha256 ~ '^[0-9a-f]{64}$'),
    previous_submission_id uuid,
    submitted_at timestamptz NOT NULL,
    input_method varchar(24) NOT NULL CHECK(input_method = 'PDF'),
    evaluation_context jsonb NOT NULL DEFAULT '{}'::jsonb CHECK(jsonb_typeof(evaluation_context) = 'object'),
    CONSTRAINT uq_artifact_submissions_owner_request UNIQUE(owner_id, client_request_id),
    CONSTRAINT uq_artifact_submissions_owner_id_id UNIQUE(owner_id, id),
    CONSTRAINT uq_artifact_submissions_owner_session_id UNIQUE(owner_id, session_id, id),
    CONSTRAINT fk_artifact_submissions_owner_session FOREIGN KEY(owner_id, session_id)
        REFERENCES public.learning_sessions(owner_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_artifact_submissions_previous FOREIGN KEY(owner_id, session_id, previous_submission_id)
        REFERENCES public.artifact_submissions(owner_id, session_id, id) ON DELETE RESTRICT,
    CONSTRAINT ck_artifact_submissions_previous CHECK(previous_submission_id IS DISTINCT FROM id)
);
CREATE INDEX ix_artifact_submissions_owner_submitted ON public.artifact_submissions(owner_id, submitted_at DESC);
CREATE INDEX ix_artifact_submissions_session ON public.artifact_submissions(session_id, submitted_at DESC);

CREATE TABLE public.submission_files (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT now(),
    owner_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    submission_id uuid NOT NULL,
    file_asset_id uuid NOT NULL,
    file_order integer NOT NULL CHECK(file_order >= 1),
    selected_pages jsonb NOT NULL CHECK(jsonb_typeof(selected_pages) = 'array' AND jsonb_array_length(selected_pages) > 0),
    CONSTRAINT uq_submission_files_order UNIQUE(submission_id, file_order),
    CONSTRAINT uq_submission_files_asset UNIQUE(submission_id, file_asset_id),
    CONSTRAINT fk_submission_files_owner_submission FOREIGN KEY(owner_id, submission_id)
        REFERENCES public.artifact_submissions(owner_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_submission_files_owner_asset FOREIGN KEY(owner_id, file_asset_id)
        REFERENCES public.file_assets(owner_id, id) ON DELETE RESTRICT
);
CREATE INDEX ix_submission_files_asset ON public.submission_files(file_asset_id);

-- 005의 테이블이 있으면 삭제하지 않고 접근 권한만 정리한다.
-- 새 기능 테이블은 필요한 컬럼 쓰기만 허용하고 접수 사본은 UPDATE/DELETE를 허용하지 않는다.
DO $feature_acl$
DECLARE t text; columns text;
BEGIN
    FOREACH t IN ARRAY ARRAY['learning_sessions', 'artifact_submissions', 'submission_files',
                            'notebooks', 'notebook_pages', 'page_revisions'] LOOP
        IF to_regclass(format('public.%I', t)) IS NULL THEN CONTINUE; END IF;
        EXECUTE format('ALTER TABLE public.%I OWNER TO study_rpg_owner', t);
        EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM PUBLIC, study_rpg_app', t);
        SELECT string_agg(quote_ident(a.attname), ', ' ORDER BY a.attnum) INTO columns
        FROM pg_attribute a WHERE a.attrelid = to_regclass(format('public.%I', t)) AND a.attnum > 0 AND NOT a.attisdropped;
        EXECUTE format('REVOKE ALL PRIVILEGES (%s) ON TABLE public.%I FROM PUBLIC, study_rpg_app', columns, t);
        IF t IN ('learning_sessions', 'artifact_submissions', 'submission_files') THEN
            EXECUTE format('GRANT SELECT ON TABLE public.%I TO study_rpg_app', t);
        END IF;
    END LOOP;
END;
$feature_acl$;

GRANT INSERT(id, owner_id, visibility, asset_kind, storage_key, mime_type, byte_size,
    sha256, page_count, status, client_upload_id, upload_expires_at) ON public.file_assets TO study_rpg_app;
GRANT UPDATE(status, verified_at, upload_expires_at) ON public.file_assets TO study_rpg_app;
GRANT INSERT(id, owner_id, unit_id, client_start_id, timezone_snapshot, session_kind, subject_id)
    ON public.learning_sessions TO study_rpg_app;
GRANT UPDATE(timer_status, started_at, ended_at, active_seconds, active_segment_started_at, updated_at, timezone_snapshot)
    ON public.learning_sessions TO study_rpg_app;
GRANT INSERT(id, owner_id, session_id, submission_kind, artifact_type, client_request_id,
    content_sha256, previous_submission_id, submitted_at, input_method) ON public.artifact_submissions TO study_rpg_app;
GRANT INSERT(id, owner_id, submission_id, file_asset_id, file_order, selected_pages)
    ON public.submission_files TO study_rpg_app;

DO $final_check$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['users', 'auth_identities', 'user_consents', 'subjects', 'learning_units', 'concepts',
                            'file_assets', 'learning_sessions', 'artifact_submissions', 'submission_files'] LOOP
        IF NOT has_table_privilege('study_rpg_app', format('public.%I', t), 'SELECT')
           OR has_table_privilege('study_rpg_app', format('public.%I', t), 'DELETE,TRUNCATE,REFERENCES,TRIGGER') THEN
            RAISE EXCEPTION 'FEATURE_PERMISSIONS_UNEXPECTED: %', t;
        END IF;
    END LOOP;
    FOREACH t IN ARRAY ARRAY['artifact_submissions', 'submission_files'] LOOP
        IF has_any_column_privilege('study_rpg_app', format('public.%I', t), 'UPDATE') THEN
            RAISE EXCEPTION 'IMMUTABLE_SUBMISSION_UPDATE_ALLOWED: %', t;
        END IF;
    END LOOP;
END;
$final_check$;

COMMENT ON TABLE public.artifact_submissions IS 'v5.1 단계 구현: LEARNING/PDF의 불변 접수 사본. AI/OCR/논리 대상/문항/공식 평가/보상 FK는 해당 단계에서 추가. 접수만으로 채점 성공이나 보상을 만들지 않음.';
COMMENT ON TABLE public.submission_files IS 'PDF 전체 문서 제출. selected_pages는 접수 당시 1부터 page_count까지 실제 번호 배열. READY 본인 원본의 바이트/페이지를 서버가 검증하고 연결하며 복사하지 않음.';
COMMIT;

SELECT 'ok' AS status, 'PDF_SUBMISSIONS_LOCAL' AS scope,
       (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r') AS actual_table_count,
       'AI_NOT_CONNECTED' AS grading;

