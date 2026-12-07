BEGIN;
SET LOCAL lock_timeout='5s';
ALTER TABLE public.assessment_runs ADD COLUMN IF NOT EXISTS review_task_id uuid;
ALTER TABLE public.assessment_runs ADD COLUMN IF NOT EXISTS source_submission_id uuid;
DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM pg_constraint WHERE conname='fk_run_review_20261115'
               AND conrelid='public.assessment_runs'::regclass) THEN
  ALTER TABLE public.assessment_runs ADD CONSTRAINT fk_run_review_20261115
   FOREIGN KEY(owner_id,review_task_id) REFERENCES public.review_tasks(owner_id,id);
 END IF;
END $$;
DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM pg_constraint WHERE conname='fk_run_submission_20261115'
               AND conrelid='public.assessment_runs'::regclass) THEN
  ALTER TABLE public.assessment_runs ADD CONSTRAINT fk_run_submission_20261115
   FOREIGN KEY(owner_id,source_submission_id) REFERENCES public.artifact_submissions(owner_id,id);
 END IF;
END $$;
CREATE INDEX IF NOT EXISTS ix_run_review_20261115 ON public.assessment_runs(owner_id,review_task_id)
 WHERE review_task_id IS NOT NULL;
COMMIT;
