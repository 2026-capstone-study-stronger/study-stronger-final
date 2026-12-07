-- 기존 001(6개 테이블) → 첨부 DB 명세 MVP v5.1 4.1~4.7.
-- 최초 1회 적용. 성공 후 재실행하면 제약/테이블 중복으로 중단된다.
-- 기존 행/UUID는 보존. subject_code는 subjects.code와 동일함을 검사 후 제거.
-- password_hash에 값이 있으면 삭제하지 않고 전체 이관을 중단한다.
-- 신규 설치용 001이 아니다. 적용 전 pgAdmin으로 study_rpg 백업을 권장한다.

BEGIN;
SET LOCAL search_path TO pg_catalog, public;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';

DO $guard$
DECLARE required_name text;
BEGIN
    IF current_database() <> 'study_rpg' THEN
        RAISE EXCEPTION 'WRONG_DATABASE: connect to study_rpg';
    END IF;
    FOREACH required_name IN ARRAY ARRAY[
        'users', 'auth_identities', 'subjects', 'learning_units', 'concepts', 'file_assets'
    ] LOOP
        IF to_regclass('public.' || required_name) IS NULL THEN
            RAISE EXCEPTION 'MISSING_BASE_TABLE: %', required_name;
        END IF;
    END LOOP;
    IF to_regclass('public.user_consents') IS NOT NULL THEN
        RAISE EXCEPTION 'ALREADY_APPLIED_OR_SCHEMA_CHANGED: user_consents exists';
    END IF;
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'learning_units'
          AND column_name = 'node_kind'
    ) THEN
        RAISE EXCEPTION 'UNEXPECTED_NODE_KIND: inspect the actual schema before migration';
    END IF;
END;
$guard$;

-- 검사와 변경 사이에 다른 접속이 데이터를 바꾸지 않도록 기반 테이블을 잠근다.
LOCK TABLE public.users, public.auth_identities, public.subjects,
    public.learning_units, public.concepts, public.file_assets
    IN ACCESS EXCLUSIVE MODE;

DO $data_check$
BEGIN
    IF EXISTS (
        SELECT 1 FROM public.learning_units u
        LEFT JOIN public.subjects s ON s.id = u.subject_id
        WHERE s.id IS NULL OR u.subject_code IS DISTINCT FROM s.code
    ) THEN
        RAISE EXCEPTION 'SUBJECT_CODE_MISMATCH: no data was converted';
    END IF;
    IF EXISTS (SELECT 1 FROM public.auth_identities WHERE password_hash IS NOT NULL) THEN
        RAISE EXCEPTION 'PASSWORD_HASH_HAS_DATA: preserve existing authentication before migration';
    END IF;
    IF EXISTS (
        SELECT 1 FROM public.learning_units child
        JOIN public.learning_units parent ON parent.id = child.parent_unit_id
        WHERE child.subject_id <> parent.subject_id
    ) THEN
        RAISE EXCEPTION 'CROSS_SUBJECT_PARENT: fix the curriculum data first';
    END IF;
    IF EXISTS (
        WITH RECURSIVE ancestry AS (
            SELECT id, parent_unit_id, ARRAY[id] AS visited, false AS cycle
            FROM public.learning_units
            UNION ALL
            SELECT parent.id, parent.parent_unit_id,
                   a.visited || parent.id, parent.id = ANY(a.visited)
            FROM ancestry a
            JOIN public.learning_units parent ON parent.id = a.parent_unit_id
            WHERE NOT a.cycle
        ) SELECT 1 FROM ancestry WHERE cycle
    ) THEN
        RAISE EXCEPTION 'UNIT_PARENT_CYCLE: fix the curriculum data first';
    END IF;
END;
$data_check$;

ALTER TABLE public.users DROP CONSTRAINT ck_users_status;
ALTER TABLE public.users ADD CONSTRAINT ck_users_status
    CHECK (status IN ('PENDING', 'ACTIVE', 'DISABLED', 'DELETION_REQUESTED'));
COMMENT ON COLUMN public.users.status IS 'v5.1: PENDING/ACTIVE/DISABLED/DELETION_REQUESTED. ACTIVE 전환은 인증·동의 확인 후 서버가 수행.';

ALTER TABLE public.auth_identities DROP COLUMN password_hash RESTRICT;
COMMENT ON TABLE public.auth_identities IS 'v5.1: 인증 제공자 subject 매핑. 제공자 계약은 별도 결정; 자체 비밀번호/refresh token 구현 제외.';

-- 이미 과목별 코드의 중복이 있으면 UNIQUE 추가에서 전체 ROLLBACK된다.
ALTER TABLE public.learning_units ADD CONSTRAINT uq_learning_units_subject_id_code
    UNIQUE (subject_id, code);
ALTER TABLE public.learning_units DROP CONSTRAINT fk_learning_units_subject_pair;
ALTER TABLE public.learning_units DROP CONSTRAINT uq_learning_units_subject_code;
ALTER TABLE public.learning_units DROP COLUMN subject_code RESTRICT;
ALTER TABLE public.subjects DROP CONSTRAINT uq_subjects_id_code RESTRICT;
COMMENT ON TABLE public.learning_units IS 'v5.1: 실제 단원만 저장. subject_id 사용; 부모 과목 일치/순환 없음은 등록 트랜잭션에서 검사. node_kind/종합 범위 노드 없음.';

ALTER TABLE public.concepts DROP CONSTRAINT uq_concepts_unit_code RESTRICT;
CREATE INDEX ix_concepts_unit ON public.concepts(unit_id);
COMMENT ON TABLE public.concepts IS 'v5.1: code 전역 UNIQUE. 외부 conceptId는 code 문자열, 내부 FK는 id UUID.';

ALTER TABLE public.file_assets DROP CONSTRAINT ck_file_assets_kind;
ALTER TABLE public.file_assets ADD CONSTRAINT ck_file_assets_kind CHECK (
    asset_kind IN ('SOURCE_PDF', 'SOURCE_IMAGE', 'NOTE_STROKES', 'RENDER_IMAGE', 'QUESTION_ASSET')
);
ALTER TABLE public.file_assets DROP CONSTRAINT ck_file_assets_status;
ALTER TABLE public.file_assets ADD CONSTRAINT ck_file_assets_status
    CHECK (status IN ('UPLOADING', 'READY', 'FAILED', 'DELETING', 'DELETED'));
COMMENT ON COLUMN public.file_assets.asset_kind IS 'v5.1 7장에 정의된 자산 용도. READY 전환은 실제 바이트 검증 후 서버가 수행.';
COMMENT ON COLUMN public.file_assets.status IS 'v5.1: UPLOADING/READY/FAILED/DELETING/DELETED. READY 자산 자동 삭제는 미활성.';

CREATE TABLE public.user_consents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT now(),
    user_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    purpose_code varchar(64) NOT NULL,
    notice_version varchar(64) NOT NULL,
    actor_type varchar(24) NOT NULL,
    status varchar(24) NOT NULL,
    verification_method varchar(64),
    verification_reference varchar(160),
    consented_at timestamptz,
    verified_at timestamptz,
    withdrawn_at timestamptz,
    CONSTRAINT ck_user_consents_purpose CHECK (length(btrim(purpose_code)) > 0),
    CONSTRAINT ck_user_consents_notice CHECK (length(btrim(notice_version)) > 0),
    CONSTRAINT ck_user_consents_actor CHECK (actor_type IN ('SELF', 'GUARDIAN')),
    CONSTRAINT ck_user_consents_status CHECK (status IN ('PENDING', 'VERIFIED', 'WITHDRAWN', 'REJECTED'))
);
CREATE INDEX ix_user_consents_user_purpose_notice
    ON public.user_consents(user_id, purpose_code, notice_version);
COMMENT ON TABLE public.user_consents IS 'v5.1: 동의 목적·고지 버전·확인 주체·철회 이력. 인증/동의 UI는 아직 구현하지 않음.';

COMMIT;

-- 기대 결과: 기본 7개 테이블. learning_units에 subject_code/node_kind 없음.
SELECT table_name FROM information_schema.tables
WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
  AND table_name IN ('users', 'auth_identities', 'user_consents', 'subjects',
                    'learning_units', 'concepts', 'file_assets')
ORDER BY table_name;
SELECT id, code, name FROM public.subjects WHERE code = 'MATH';
