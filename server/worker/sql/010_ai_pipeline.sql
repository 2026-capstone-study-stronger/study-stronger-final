-- 009 뒤 study_rpg_owner로 실행. 기존 007/008 개발 작업은 pipeline_version=NULL로 보존.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='30s';
ALTER TABLE public.processing_jobs
 ADD COLUMN pipeline_version varchar(32) CHECK(pipeline_version IS NULL OR pipeline_version='AI_20261027'),
 ADD COLUMN pipeline_request_id uuid;
CREATE TABLE public.ai_pipeline_requests (
 owner_id uuid NOT NULL REFERENCES public.users(id),
 request_id uuid NOT NULL, submission_id uuid NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(owner_id,request_id), UNIQUE(owner_id,submission_id,request_id),
 FOREIGN KEY(owner_id,submission_id) REFERENCES public.artifact_submissions(owner_id,id)
);
ALTER TABLE public.processing_jobs ADD CONSTRAINT fk_pipeline_request_010
 FOREIGN KEY(owner_id,submission_id,pipeline_request_id)
 REFERENCES public.ai_pipeline_requests(owner_id,submission_id,request_id);
ALTER TABLE public.processing_jobs ADD CONSTRAINT ck_pipeline_request_010
 CHECK((pipeline_version IS NULL)=(pipeline_request_id IS NULL));
ALTER TABLE public.processing_jobs ADD CONSTRAINT ck_pipeline_input_010
 CHECK(pipeline_version IS NULL OR job_kind='TRANSCRIPTION' OR transcription_version_id IS NOT NULL);
CREATE UNIQUE INDEX uq_pipeline_job_010 ON public.processing_jobs(owner_id,pipeline_request_id,job_kind)
 WHERE pipeline_version IS NOT NULL;
CREATE INDEX ix_ai_worker_queue_010 ON public.processing_jobs(created_at,id)
 WHERE pipeline_version='AI_20261027' AND status IN ('QUEUED','RUNNING');
ALTER TABLE public.transcription_versions ADD COLUMN confirmation_sha256 char(64)
 CHECK(confirmation_sha256 IS NULL OR confirmation_sha256 ~ '^[0-9a-f]{64}$');
CREATE TABLE public.transcription_page_images (
 owner_id uuid NOT NULL,submission_id uuid NOT NULL,transcription_id uuid NOT NULL,page_no integer NOT NULL,
 storage_key text NOT NULL,mime_type text NOT NULL CHECK(mime_type IN ('image/jpeg','image/png')),
 byte_size bigint NOT NULL CHECK(byte_size>0),sha256 char(64) NOT NULL CHECK(sha256 ~ '^[0-9a-f]{64}$'),
 PRIMARY KEY(transcription_id,page_no),
 FOREIGN KEY(owner_id,submission_id,transcription_id) REFERENCES public.transcriptions(owner_id,submission_id,id),
 FOREIGN KEY(owner_id,submission_id,page_no) REFERENCES public.submission_pages(owner_id,submission_id,page_no)
);
ALTER TABLE public.ai_pipeline_requests OWNER TO study_rpg_owner;
ALTER TABLE public.transcription_page_images OWNER TO study_rpg_owner;
REVOKE ALL ON public.ai_pipeline_requests,public.transcription_page_images FROM PUBLIC,study_rpg_app;
GRANT SELECT,INSERT ON public.ai_pipeline_requests,public.transcription_page_images TO study_rpg_app;
GRANT UPDATE(role,role_evidence,bbox) ON public.transcription_blocks TO study_rpg_app;
GRANT UPDATE(check_items,final_selection,confirmation_sha256) ON public.transcription_versions TO study_rpg_app;
COMMIT;
