-- Schema-only test foundation (pre-006 shape); contains no user records or credentials.
-- Captured columns/constraints from the original server; full 006–013 DDL runs on top.
CREATE FUNCTION public.study_rpg_touch_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN NEW.updated_at = now(); RETURN NEW; END; $$;
SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

SET default_tablespace = '';

SET default_table_access_method = heap;


CREATE TABLE public.auth_identities (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    user_id uuid NOT NULL,
    provider character varying(24) NOT NULL,
    provider_subject character varying(256) NOT NULL,
    verified_at timestamp with time zone,
    last_login_at timestamp with time zone,
    CONSTRAINT ck_auth_identities_provider CHECK ((length(btrim((provider)::text)) > 0)),
    CONSTRAINT ck_auth_identities_subject CHECK ((length(btrim((provider_subject)::text)) > 0))
);



COMMENT ON TABLE public.auth_identities IS 'v5.1: 인증 제공자 subject 매핑. 제공자 계약은 별도 결정; 자체 비밀번호/refresh token 구현 제외.';



CREATE TABLE public.concepts (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    unit_id uuid NOT NULL,
    code character varying(64) NOT NULL,
    name character varying(120) NOT NULL,
    description text,
    is_active boolean DEFAULT true NOT NULL,
    CONSTRAINT ck_concepts_code CHECK ((length(btrim((code)::text)) > 0)),
    CONSTRAINT ck_concepts_name CHECK ((length(btrim((name)::text)) > 0))
);



COMMENT ON TABLE public.concepts IS 'v5.1: code 전역 UNIQUE. 외부 conceptId는 code 문자열, 내부 FK는 id UUID.';



CREATE TABLE public.file_assets (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    owner_id uuid,
    visibility character varying(24) NOT NULL,
    asset_kind character varying(24) NOT NULL,
    storage_key text NOT NULL,
    mime_type character varying(100) NOT NULL,
    byte_size bigint NOT NULL,
    sha256 character(64) NOT NULL,
    page_count integer,
    status character varying(24) DEFAULT 'UPLOADING'::character varying NOT NULL,
    client_upload_id uuid,
    upload_expires_at timestamp with time zone,
    verified_at timestamp with time zone,
    CONSTRAINT ck_file_assets_kind CHECK (((asset_kind)::text = ANY (ARRAY[('SOURCE_PDF'::character varying)::text, ('SOURCE_IMAGE'::character varying)::text, ('NOTE_STROKES'::character varying)::text, ('RENDER_IMAGE'::character varying)::text, ('QUESTION_ASSET'::character varying)::text]))),
    CONSTRAINT ck_file_assets_mime CHECK ((length(btrim((mime_type)::text)) > 0)),
    CONSTRAINT ck_file_assets_page_count CHECK (((page_count IS NULL) OR (page_count > 0))),
    CONSTRAINT ck_file_assets_ready_verified CHECK ((((status)::text <> 'READY'::text) OR (verified_at IS NOT NULL))),
    CONSTRAINT ck_file_assets_sha256 CHECK ((sha256 ~ '^[0-9A-Fa-f]{64}$'::text)),
    CONSTRAINT ck_file_assets_size CHECK ((byte_size > 0)),
    CONSTRAINT ck_file_assets_status CHECK (((status)::text = ANY (ARRAY[('UPLOADING'::character varying)::text, ('READY'::character varying)::text, ('FAILED'::character varying)::text, ('DELETING'::character varying)::text, ('DELETED'::character varying)::text]))),
    CONSTRAINT ck_file_assets_storage_key CHECK ((length(btrim(storage_key)) > 0)),
    CONSTRAINT ck_file_assets_visibility_owner CHECK (((((visibility)::text = 'PRIVATE'::text) AND (owner_id IS NOT NULL)) OR (((visibility)::text = 'SHARED'::text) AND (owner_id IS NULL))))
);



COMMENT ON TABLE public.file_assets IS '파일 메타데이터만 저장. PDF/이미지/필기 JSON 실제 바이트는 별도 파일 저장소에 보관.';



COMMENT ON COLUMN public.file_assets.asset_kind IS 'v5.1 7장에 정의된 자산 용도. READY 전환은 실제 바이트 검증 후 서버가 수행.';



COMMENT ON COLUMN public.file_assets.status IS 'v5.1: UPLOADING/READY/FAILED/DELETING/DELETED. READY 자산 자동 삭제는 미활성.';



CREATE TABLE public.learning_units (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    code character varying(64) NOT NULL,
    name character varying(120) NOT NULL,
    parent_unit_id uuid,
    sort_order integer DEFAULT 0 NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    subject_id uuid NOT NULL,
    CONSTRAINT ck_learning_units_code CHECK ((length(btrim((code)::text)) > 0)),
    CONSTRAINT ck_learning_units_name CHECK ((length(btrim((name)::text)) > 0)),
    CONSTRAINT ck_learning_units_parent_self CHECK (((parent_unit_id IS NULL) OR (parent_unit_id <> id)))
);



COMMENT ON TABLE public.learning_units IS 'v5.1: 실제 단원만 저장. subject_id 사용; 부모 과목 일치/순환 없음은 등록 트랜잭션에서 검사. node_kind/종합 범위 노드 없음.';



CREATE TABLE public.subjects (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    code character varying(24) NOT NULL,
    name character varying(100) NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    CONSTRAINT ck_subjects_code CHECK ((length(btrim((code)::text)) > 0)),
    CONSTRAINT ck_subjects_name CHECK ((length(btrim((name)::text)) > 0))
);



COMMENT ON TABLE public.subjects IS '과목 사전. API subjectId는 id UUID.';



CREATE TABLE public.user_consents (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    user_id uuid NOT NULL,
    purpose_code character varying(64) NOT NULL,
    notice_version character varying(64) NOT NULL,
    actor_type character varying(24) NOT NULL,
    status character varying(24) NOT NULL,
    verification_method character varying(64),
    verification_reference character varying(160),
    consented_at timestamp with time zone,
    verified_at timestamp with time zone,
    withdrawn_at timestamp with time zone,
    CONSTRAINT ck_user_consents_actor CHECK (((actor_type)::text = ANY (ARRAY[('SELF'::character varying)::text, ('GUARDIAN'::character varying)::text]))),
    CONSTRAINT ck_user_consents_notice CHECK ((length(btrim((notice_version)::text)) > 0)),
    CONSTRAINT ck_user_consents_purpose CHECK ((length(btrim((purpose_code)::text)) > 0)),
    CONSTRAINT ck_user_consents_status CHECK (((status)::text = ANY (ARRAY[('PENDING'::character varying)::text, ('VERIFIED'::character varying)::text, ('WITHDRAWN'::character varying)::text, ('REJECTED'::character varying)::text])))
);



COMMENT ON TABLE public.user_consents IS 'v5.1: 동의 목적·고지 버전·확인 주체·철회 이력. 인증/동의 UI는 아직 구현하지 않음.';



CREATE TABLE public.users (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    nickname character varying(40) NOT NULL,
    status character varying(24) DEFAULT 'PENDING'::character varying NOT NULL,
    timezone character varying(64) DEFAULT 'Asia/Seoul'::character varying NOT NULL,
    character_config jsonb DEFAULT '{}'::jsonb NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    deletion_requested_at timestamp with time zone,
    role character varying(24) DEFAULT 'LEARNER'::character varying NOT NULL,
    age_group character varying(24) DEFAULT 'UNKNOWN'::character varying NOT NULL,
    age_checked_at timestamp with time zone,
    CONSTRAINT ck_users_age_group CHECK (((age_group)::text = ANY (ARRAY[('UNDER_14'::character varying)::text, ('AGE_14_PLUS'::character varying)::text, ('UNKNOWN'::character varying)::text]))),
    CONSTRAINT ck_users_character_config CHECK ((jsonb_typeof(character_config) = 'object'::text)),
    CONSTRAINT ck_users_nickname CHECK ((length(btrim((nickname)::text)) > 0)),
    CONSTRAINT ck_users_role CHECK (((role)::text = ANY (ARRAY[('LEARNER'::character varying)::text, ('OPERATOR'::character varying)::text]))),
    CONSTRAINT ck_users_status CHECK (((status)::text = ANY (ARRAY[('PENDING'::character varying)::text, ('ACTIVE'::character varying)::text, ('DISABLED'::character varying)::text, ('DELETION_REQUESTED'::character varying)::text]))),
    CONSTRAINT ck_users_timezone CHECK ((length(btrim((timezone)::text)) > 0))
);



COMMENT ON TABLE public.users IS '앱 사용자. DB 접속 계정 study_rpg_app과 별개인 서비스 계정 데이터.';



COMMENT ON COLUMN public.users.status IS 'v5.1: PENDING/ACTIVE/DISABLED/DELETION_REQUESTED. ACTIVE 전환은 인증·동의 확인 후 서버가 수행.';



COMMENT ON COLUMN public.users.timezone IS 'IANA 시간대. 유효한 시간대 이름인지는 API에서 검증.';



COMMENT ON COLUMN public.users.role IS '운영자 권한 변경은 서버 관리 절차에서만 허용.';



ALTER TABLE ONLY public.auth_identities
    ADD CONSTRAINT auth_identities_pkey PRIMARY KEY (id);



ALTER TABLE ONLY public.concepts
    ADD CONSTRAINT concepts_pkey PRIMARY KEY (id);



ALTER TABLE ONLY public.file_assets
    ADD CONSTRAINT file_assets_pkey PRIMARY KEY (id);



ALTER TABLE ONLY public.learning_units
    ADD CONSTRAINT learning_units_pkey PRIMARY KEY (id);



ALTER TABLE ONLY public.subjects
    ADD CONSTRAINT subjects_pkey PRIMARY KEY (id);



ALTER TABLE ONLY public.auth_identities
    ADD CONSTRAINT uq_auth_identities_provider_subject UNIQUE (provider, provider_subject);



ALTER TABLE ONLY public.concepts
    ADD CONSTRAINT uq_concepts_code UNIQUE (code);







ALTER TABLE ONLY public.file_assets
    ADD CONSTRAINT uq_file_assets_storage_key UNIQUE (storage_key);



ALTER TABLE ONLY public.learning_units
    ADD CONSTRAINT uq_learning_units_subject_id_code UNIQUE (subject_id, code);



ALTER TABLE ONLY public.learning_units
    ADD CONSTRAINT uq_learning_units_subject_id_id UNIQUE (subject_id, id);



ALTER TABLE ONLY public.subjects
    ADD CONSTRAINT uq_subjects_code UNIQUE (code);



ALTER TABLE ONLY public.user_consents
    ADD CONSTRAINT user_consents_pkey PRIMARY KEY (id);



ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);



CREATE INDEX ix_auth_identities_user ON public.auth_identities USING btree (user_id);



CREATE INDEX ix_concepts_unit ON public.concepts USING btree (unit_id);



CREATE INDEX ix_file_assets_owner_created ON public.file_assets USING btree (owner_id, created_at DESC);



CREATE INDEX ix_learning_units_parent ON public.learning_units USING btree (parent_unit_id);



CREATE INDEX ix_learning_units_subject ON public.learning_units USING btree (subject_id);



CREATE INDEX ix_user_consents_user_purpose_notice ON public.user_consents USING btree (user_id, purpose_code, notice_version);



CREATE UNIQUE INDEX ux_file_assets_owner_upload ON public.file_assets USING btree (owner_id, client_upload_id) WHERE ((owner_id IS NOT NULL) AND (client_upload_id IS NOT NULL));



CREATE TRIGGER trg_users_updated_at BEFORE UPDATE ON public.users FOR EACH ROW EXECUTE FUNCTION public.study_rpg_touch_updated_at();



ALTER TABLE ONLY public.auth_identities
    ADD CONSTRAINT auth_identities_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE RESTRICT;



ALTER TABLE ONLY public.concepts
    ADD CONSTRAINT concepts_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES public.learning_units(id) ON DELETE RESTRICT;



ALTER TABLE ONLY public.file_assets
    ADD CONSTRAINT file_assets_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES public.users(id) ON DELETE RESTRICT;



ALTER TABLE ONLY public.learning_units
    ADD CONSTRAINT learning_units_parent_unit_id_fkey FOREIGN KEY (parent_unit_id) REFERENCES public.learning_units(id) ON DELETE RESTRICT;



ALTER TABLE ONLY public.learning_units
    ADD CONSTRAINT learning_units_subject_id_fkey FOREIGN KEY (subject_id) REFERENCES public.subjects(id) ON DELETE RESTRICT;



ALTER TABLE ONLY public.user_consents
    ADD CONSTRAINT user_consents_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE RESTRICT;
