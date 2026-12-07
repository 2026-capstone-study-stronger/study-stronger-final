-- Server integration of upstream learner-v0.3. No new BKT coefficients here.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='30s';
ALTER TABLE public.learner_observation_events
 ADD COLUMN source_type text CHECK(source_type IN ('SUBMISSION','BANK','REVIEW','RECALL','DIAGNOSTIC')),
 ADD COLUMN difficulty_value text CHECK(difficulty_value IN ('EASY','MEDIUM','HARD')),
 ADD COLUMN difficulty_basis text CHECK(difficulty_basis IN ('REAL','AI_ESTIMATE')),
 ADD COLUMN difficulty_rate double precision CHECK(difficulty_rate BETWEEN 0 AND 1),
 ADD COLUMN n_choices integer CHECK(n_choices BETWEEN 2 AND 100),
 ADD COLUMN learn boolean NOT NULL DEFAULT true,
 ADD CONSTRAINT ck_learner_difficulty_context CHECK((difficulty_rate IS NULL)=(difficulty_basis IS NULL));
ALTER TABLE public.learner_assessment_contexts
 ADD COLUMN difficulty_snapshot jsonb NOT NULL DEFAULT '{}'::jsonb,
 ADD COLUMN answer_format text,
 ADD COLUMN n_choices integer CHECK(n_choices BETWEEN 2 AND 100);
UPDATE public.learner_model_settings SET model_version='learner-v0.3',params_version='learner-v03-db-20261116';
UPDATE public.learner_concept_params SET params_version='learner-v03-db-20261116';
COMMENT ON TABLE public.learner_observation_events IS 'Append-only evidence for upstream bkt.observe/replay. Durable owner/source/concept dedup; original source FK, frozen format/difficulty, effective parameters and state_before. No BKT math in server.';
COMMIT;
