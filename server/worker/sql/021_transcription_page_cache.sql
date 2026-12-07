-- Optional until the new worker is enabled. Private, intermediate readings, never a completed 01.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='30s';
CREATE TABLE public.transcription_page_cache (
    owner_id uuid NOT NULL,
    submission_id uuid NOT NULL,
    input_sha256 char(64) NOT NULL,
    ai_revision char(40) NOT NULL,
    profile char(64) NOT NULL,
    page_no smallint NOT NULL CHECK (page_no BETWEEN 1 AND 20),
    reading jsonb NOT NULL CHECK (jsonb_typeof(reading)='object'),
    PRIMARY KEY(owner_id,submission_id,input_sha256,ai_revision,profile,page_no),
    FOREIGN KEY(owner_id,submission_id) REFERENCES public.artifact_submissions(owner_id,id) ON DELETE CASCADE
);
ALTER TABLE public.transcription_page_cache OWNER TO study_rpg_owner;
REVOKE ALL ON public.transcription_page_cache FROM PUBLIC,study_rpg_app;
GRANT SELECT,INSERT,DELETE ON public.transcription_page_cache TO study_rpg_app;
COMMIT;
