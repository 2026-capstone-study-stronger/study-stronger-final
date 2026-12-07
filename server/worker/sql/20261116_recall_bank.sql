-- Additive, after 013. Compatible with the separate 014/015 deployments.
-- No existing question, recall, evaluation, reward or mastery rows are changed.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='30s';
DO $$
BEGIN
 IF to_regclass('public.auth_sessions') IS NULL THEN RAISE EXCEPTION 'MISSING_013'; END IF;
 IF to_regclass('public.recall_bank_questions') IS NOT NULL THEN RAISE EXCEPTION 'RECALL_BANK_ALREADY_INSTALLED'; END IF;
END $$;
CREATE TABLE public.recall_bank_questions (
 id text PRIMARY KEY,
 status text NOT NULL CHECK(status IN ('DRAFT','APPROVED','ACTIVE','RETIRED')),
 production_public boolean NOT NULL DEFAULT false,
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.recall_bank_versions (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 question_id text NOT NULL REFERENCES public.recall_bank_questions(id),
 version integer NOT NULL CHECK(version>0),
 subject_id uuid NOT NULL REFERENCES public.subjects(id),
 unit_id uuid NOT NULL REFERENCES public.learning_units(id),
 concept_id uuid NOT NULL REFERENCES public.concepts(id),
 question_type text NOT NULL CHECK(question_type IN ('OX','CHOICE','SHORT','ESSAY')),
 payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object'),
 payload_sha256 char(64) NOT NULL,
 source_commit char(40) NOT NULL,
 review_status text NOT NULL DEFAULT 'SELF_REVIEWED_TEACHER_PENDING',
 difficulty text CHECK(difficulty IN ('EASY','MEDIUM','HARD')),
 difficulty_source text CHECK(difficulty_source IN ('REAL','AI_ESTIMATE','TEACHER')),
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(question_id,version),
 CHECK((difficulty IS NULL)=(difficulty_source IS NULL))
);
CREATE INDEX ix_recall_bank_concept ON public.recall_bank_versions(concept_id,question_type);
CREATE TABLE public.recall_bank_attempts (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_id uuid NOT NULL REFERENCES public.users(id),
 session_id uuid NOT NULL,
 client_request_id uuid NOT NULL,
 request_sha256 char(64) NOT NULL,
 status text NOT NULL DEFAULT 'READY' CHECK(status IN ('READY','GRADING','COMPLETED','NEEDS_REVIEW')),
 selection_context jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 submitted_at timestamptz,
 UNIQUE(owner_id,id), UNIQUE(owner_id,client_request_id),
 FOREIGN KEY(owner_id,session_id) REFERENCES public.learning_sessions(owner_id,id)
);
CREATE INDEX ix_recall_bank_attempt_history ON public.recall_bank_attempts(owner_id,session_id,created_at);
CREATE TABLE public.recall_bank_items (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_id uuid NOT NULL,
 attempt_id uuid NOT NULL,
 question_no integer NOT NULL CHECK(question_no>0),
 question_version_id uuid NOT NULL REFERENCES public.recall_bank_versions(id),
 prior_user_count integer NOT NULL CHECK(prior_user_count>=0),
 prior_session_count integer NOT NULL CHECK(prior_session_count>=0),
 student_answer text,
 answered_at timestamptz,
 grading_status text NOT NULL DEFAULT 'NOT_REQUESTED'
   CHECK(grading_status IN ('NOT_REQUESTED','QUEUED','RUNNING','COMPLETED','NEEDS_REVIEW')),
 lease_token uuid,
 lease_expires_at timestamptz,
 claim_count integer NOT NULL DEFAULT 0,
 current_revision integer NOT NULL DEFAULT 0 CHECK(current_revision>=0),
 UNIQUE(owner_id,id), UNIQUE(attempt_id,question_no), UNIQUE(attempt_id,question_version_id),
 FOREIGN KEY(owner_id,attempt_id) REFERENCES public.recall_bank_attempts(owner_id,id),
 CHECK((student_answer IS NULL)=(answered_at IS NULL)),
 CHECK((grading_status='RUNNING')=(lease_token IS NOT NULL AND lease_expires_at IS NOT NULL))
);
CREATE INDEX ix_recall_bank_queue ON public.recall_bank_items(grading_status,lease_expires_at);
CREATE TABLE public.recall_bank_grades (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_id uuid NOT NULL,
 item_id uuid NOT NULL,
 revision integer NOT NULL CHECK(revision>0),
 verdict text NOT NULL CHECK(verdict IN ('CORRECT','PARTIAL','INCORRECT','BLANK','NEEDS_REVIEW')),
 score numeric CHECK(score>=0),
 max_score numeric NOT NULL CHECK(max_score>0),
 semantic_similarity numeric CHECK(semantic_similarity BETWEEN 0 AND 1),
 feedback jsonb NOT NULL,
 grading_method text NOT NULL,
 grading_model text,
 rubric_version text NOT NULL,
 grading_confidence numeric CHECK(grading_confidence BETWEEN 0 AND 1),
 needs_review boolean NOT NULL,
 result jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(owner_id,item_id,revision),
 FOREIGN KEY(owner_id,item_id) REFERENCES public.recall_bank_items(owner_id,id),
 CHECK(needs_review=(verdict='NEEDS_REVIEW')),
 CHECK((score IS NULL)=needs_review),
 CHECK(score<=max_score)
);
CREATE TABLE public.recall_bank_observations (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_id uuid NOT NULL,
 item_id uuid NOT NULL,
 concept_id uuid NOT NULL REFERENCES public.concepts(id),
 event_key text NOT NULL,
 revision integer NOT NULL,
 source text NOT NULL DEFAULT 'RECALL' CHECK(source='RECALL'),
 observation_value numeric CHECK(observation_value BETWEEN 0 AND 1),
 bkt_status text NOT NULL DEFAULT 'NOT_APPLIED' CHECK(bkt_status='NOT_APPLIED'),
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(owner_id,event_key), UNIQUE(owner_id,item_id,concept_id),
 FOREIGN KEY(owner_id,item_id,revision) REFERENCES public.recall_bank_grades(owner_id,item_id,revision)
);
COMMENT ON TABLE public.recall_bank_observations IS 'One logical answer event; regrading updates its revision, never adds another learning observation. No BKT coefficients or mastery updates.';
-- Administrator-only handoff view; never grant this cross-user export to the app.
CREATE VIEW public.v_recall_bank_observation_events AS
 SELECT o.id AS event_id,o.event_key,o.revision,o.owner_id AS user_id,a.session_id,i.attempt_id AS recall_attempt_id,
   v.question_id,v.version AS question_version,pc.code AS concept_code,v.question_type,
   i.student_answer,jsonb_build_object('questionVersionId',v.id,'correctAnswer',v.payload->'correctAnswer',
     'acceptedAnswers',v.payload->'acceptedAnswers') AS correct_answer_reference,
   g.verdict,g.score,g.max_score,g.semantic_similarity,g.feedback,g.grading_method,g.grading_model,
   g.rubric_version,v.difficulty,v.difficulty_source,g.grading_confidence,g.needs_review,
   i.answered_at,o.observation_value,o.bkt_status
 FROM public.recall_bank_observations o
 JOIN public.recall_bank_items i ON i.owner_id=o.owner_id AND i.id=o.item_id
 JOIN public.recall_bank_attempts a ON a.owner_id=i.owner_id AND a.id=i.attempt_id
 JOIN public.recall_bank_versions v ON v.id=i.question_version_id
 JOIN public.concepts pc ON pc.id=o.concept_id
 JOIN public.recall_bank_grades g ON g.owner_id=o.owner_id AND g.item_id=o.item_id AND g.revision=o.revision;
ALTER VIEW public.v_recall_bank_observation_events OWNER TO study_rpg_owner;
REVOKE ALL ON public.v_recall_bank_observation_events FROM PUBLIC,study_rpg_app;
DO $$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['recall_bank_questions','recall_bank_versions','recall_bank_attempts',
   'recall_bank_items','recall_bank_grades','recall_bank_observations'] LOOP
  EXECUTE format('ALTER TABLE public.%I OWNER TO study_rpg_owner',t);
  EXECUTE format('REVOKE ALL ON public.%I FROM PUBLIC,study_rpg_app',t);
 END LOOP;
END $$;
-- Catalog import is administrator-only; runtime can never alter answers/publication.
GRANT SELECT ON public.recall_bank_questions,public.recall_bank_versions TO study_rpg_app;
GRANT SELECT,INSERT,UPDATE ON public.recall_bank_attempts,public.recall_bank_items,public.recall_bank_observations TO study_rpg_app;
GRANT SELECT,INSERT ON public.recall_bank_grades TO study_rpg_app;
COMMIT;
