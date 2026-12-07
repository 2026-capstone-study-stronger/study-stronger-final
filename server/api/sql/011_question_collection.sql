-- Prototype integration branch. Apply once as administrator after 010; no question activation.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';
DO $$ BEGIN
  IF NOT (SELECT rolsuper FROM pg_roles WHERE rolname=current_user) THEN
    RAISE EXCEPTION 'ADMIN_REQUIRED';
  END IF;
END $$;

-- Keep the existing PRIVATE/owner constraint unchanged. A disabled, isolated
-- archive identity owns collection files; it has no login identity or app user.
INSERT INTO public.users(id,nickname,status,role,age_group,timezone)
VALUES('02ebe03c-5ea9-59a7-b4fb-394133e6c2f7','기출 보관 전용','DISABLED','LEARNER','UNKNOWN','Asia/Seoul')
ON CONFLICT(id) DO NOTHING;
DO $archive_owner$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM public.users WHERE id='02ebe03c-5ea9-59a7-b4fb-394133e6c2f7'
               AND nickname='기출 보관 전용' AND status='DISABLED' AND role='LEARNER') THEN
  RAISE EXCEPTION 'COLLECTION_OWNER_CONFLICT';
 END IF;
END;
$archive_owner$;

ALTER TABLE public.question_versions
 ADD COLUMN import_payload jsonb CHECK(jsonb_typeof(import_payload)='object'),
 ADD COLUMN collection_provenance jsonb NOT NULL DEFAULT '{}'::jsonb CHECK(jsonb_typeof(collection_provenance)='object'),
 ADD COLUMN review jsonb NOT NULL DEFAULT '{}'::jsonb CHECK(jsonb_typeof(review)='object'),
 ADD COLUMN correct_rate_source text,
 ADD COLUMN correct_rate_source_url text,
 ADD COLUMN ai_difficulty_estimate jsonb,
 ADD COLUMN type_code varchar(128),
 ADD COLUMN type_name_raw text,
 ADD COLUMN misconception_ids jsonb NOT NULL DEFAULT '[]'::jsonb CHECK(jsonb_typeof(misconception_ids)='array'),
 ADD COLUMN content_mode varchar(24) NOT NULL DEFAULT 'TEXT' CHECK(content_mode IN ('TEXT','TEXT_WITH_IMAGE','IMAGE_PRIMARY')),
 ADD COLUMN text_transcription_pending boolean NOT NULL DEFAULT false,
 ADD COLUMN explanation_origin varchar(64),
 ADD COLUMN delivery_ready boolean NOT NULL DEFAULT true;

CREATE TABLE public.question_version_assets (
 question_version_id uuid NOT NULL REFERENCES public.question_versions(id),
 position_no integer NOT NULL CHECK(position_no>0),
 file_asset_id uuid NOT NULL REFERENCES public.file_assets(id),
 role varchar(24) NOT NULL CHECK(role IN ('PROMPT','EXPLANATION','QUESTION_SOURCE','EXPLANATION_SOURCE')),
 original_path text NOT NULL,
 provenance jsonb NOT NULL DEFAULT '{}'::jsonb CHECK(jsonb_typeof(provenance)='object'),
 PRIMARY KEY(question_version_id,role,position_no)
);
CREATE INDEX ix_question_version_assets_file ON public.question_version_assets(file_asset_id);
CREATE TABLE public.question_collection_batches (
 input_sha256 char(64) PRIMARY KEY CHECK(input_sha256 ~ '^[0-9a-f]{64}$'),
 inventory_sha256 char(64) NOT NULL CHECK(inventory_sha256 ~ '^[0-9a-f]{64}$'),
 manifest jsonb NOT NULL CHECK(jsonb_typeof(manifest)='object'),
 created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.question_collection_batches OWNER TO study_rpg_owner;
REVOKE ALL ON public.question_collection_batches FROM PUBLIC,study_rpg_app;
ALTER TABLE public.question_version_assets OWNER TO study_rpg_owner;
REVOKE ALL ON public.question_version_assets FROM PUBLIC,study_rpg_app;
GRANT SELECT ON public.question_version_assets TO study_rpg_app;
COMMENT ON COLUMN public.question_versions.import_payload IS 'Immutable v0.3 input including review/status/assets. New contents require a new version.';
COMMENT ON COLUMN public.question_versions.delivery_ready IS 'Separate from source ACTIVE: image/transcription/reference review does not automatically publish a question.';
COMMENT ON TABLE public.question_version_assets IS 'Ordered many-to-many assets; shared explanation pages and original PDF provenance preserved.';
COMMIT;
