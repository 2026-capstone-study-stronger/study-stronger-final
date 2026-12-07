-- 007: 006 이후 처리 상태·문제은행·평가/회상/복습 저장 기반.
-- postgres 관리자 연결의 study_rpg에서 전체를 최초 1회 실행한다.
-- 기존 테이블/행을 삭제하거나 인증·교육과정·EXP·Rating 정책을 변경하지 않는다.
BEGIN;
SET LOCAL search_path = pg_catalog, public;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';
DO $guard$
DECLARE t text;
BEGIN
  IF current_database() <> 'study_rpg' OR NOT (SELECT rolsuper FROM pg_roles WHERE rolname=current_user) THEN
    RAISE EXCEPTION 'ADMIN_REQUIRED: connect to study_rpg with postgres';
  END IF;
  FOREACH t IN ARRAY ARRAY['users','subjects','learning_units','concepts','file_assets',
                          'learning_sessions','artifact_submissions','submission_files'] LOOP
    IF to_regclass('public.'||t) IS NULL THEN RAISE EXCEPTION 'MISSING_006_TABLE: %',t; END IF;
  END LOOP;
  IF to_regclass('public.processing_jobs') IS NOT NULL OR to_regclass('public.questions') IS NOT NULL
     OR to_regclass('public.evaluation_results') IS NOT NULL THEN
    RAISE EXCEPTION 'ALREADY_APPLIED_OR_SCHEMA_CHANGED: inspect existing feature tables';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='study_rpg_owner' AND NOT rolcanlogin)
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='study_rpg_app' AND NOT rolsuper) THEN
    RAISE EXCEPTION 'MISSING_006_ROLES';
  END IF;
END $guard$;

CREATE TABLE public.rubric_versions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), created_at timestamptz NOT NULL DEFAULT now(),
  code varchar(64) NOT NULL, version_no integer NOT NULL CHECK(version_no>0),
  status varchar(24) NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','ACTIVE','RETIRED')),
  score_scale varchar(32) NOT NULL DEFAULT 'RUBRIC_3_LEVEL_V1' CHECK(score_scale='RUBRIC_3_LEVEL_V1'),
  criteria jsonb NOT NULL CHECK(jsonb_typeof(criteria)='array'),
  UNIQUE(code,version_no)
);

CREATE TABLE public.processing_jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), created_at timestamptz NOT NULL DEFAULT now(),
  owner_id uuid NOT NULL REFERENCES public.users(id), submission_id uuid NOT NULL,
  job_kind varchar(24) NOT NULL CHECK(job_kind IN ('TRANSCRIPTION','EVALUATION')),
  client_request_id uuid NOT NULL, input_sha256 char(64) NOT NULL CHECK(input_sha256 ~ '^[0-9a-f]{64}$'),
  rubric_version_id uuid REFERENCES public.rubric_versions(id),
  transcription_id uuid,
  status varchar(32) NOT NULL DEFAULT 'WAITING_INTEGRATION'
    CHECK(status IN ('WAITING_INTEGRATION','QUEUED','RUNNING','SUCCEEDED','FAILED','CANCELLED')),
  attempt_count integer NOT NULL DEFAULT 0 CHECK(attempt_count>=0),
  lease_token uuid, lease_expires_at timestamptz, started_at timestamptz, finished_at timestamptz,
  error_code varchar(64), updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(owner_id,client_request_id), UNIQUE(owner_id,id), UNIQUE(owner_id,submission_id,id),
  FOREIGN KEY(owner_id,submission_id) REFERENCES public.artifact_submissions(owner_id,id),
  CHECK((status='RUNNING')=(lease_token IS NOT NULL AND lease_expires_at IS NOT NULL)),
  CHECK((status IN ('SUCCEEDED','FAILED','CANCELLED'))=(finished_at IS NOT NULL)),
  CHECK(job_kind='EVALUATION' OR rubric_version_id IS NULL)
);
CREATE UNIQUE INDEX uq_processing_active_target ON public.processing_jobs(owner_id,submission_id,job_kind)
  WHERE status IN ('WAITING_INTEGRATION','QUEUED','RUNNING');
CREATE INDEX ix_processing_submission ON public.processing_jobs(owner_id,submission_id,created_at DESC);
CREATE INDEX ix_processing_queue ON public.processing_jobs(created_at) WHERE status='QUEUED';

-- 전사 세부 페이지/블록 계약은 팀원 합의 뒤 확장. 지금은 버전과 원본 응답만 보존한다.
CREATE TABLE public.transcriptions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), created_at timestamptz NOT NULL DEFAULT now(),
  owner_id uuid NOT NULL REFERENCES public.users(id), submission_id uuid NOT NULL,
  job_id uuid NOT NULL UNIQUE, version_no integer NOT NULL CHECK(version_no>0),
  schema_version varchar(64) NOT NULL, raw_output jsonb NOT NULL CHECK(jsonb_typeof(raw_output)='object'),
  payload_sha256 char(64) NOT NULL CHECK(payload_sha256 ~ '^[0-9a-f]{64}$'),
  UNIQUE(submission_id,version_no), UNIQUE(owner_id,submission_id,id),
  FOREIGN KEY(owner_id,submission_id,job_id) REFERENCES public.processing_jobs(owner_id,submission_id,id)
);
ALTER TABLE public.processing_jobs ADD CONSTRAINT fk_job_transcription
  FOREIGN KEY(owner_id,submission_id,transcription_id) REFERENCES public.transcriptions(owner_id,submission_id,id);

CREATE FUNCTION public.valid_rubric_breakdown(payload jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog AS $valid$
 SELECT CASE WHEN jsonb_typeof(payload)='array' THEN
   NOT EXISTS (SELECT 1 FROM jsonb_array_elements(payload) AS a(item) WHERE NOT COALESCE(
     jsonb_typeof(item)='object' AND jsonb_typeof(item->'criterionCode')='string'
     AND (item->>'criterionCode') ~ '^[A-Z][A-Z0-9_]*$'
     AND jsonb_typeof(item->'level')='string' AND item->>'level' IN ('MET','PARTIALLY_MET','NOT_MET')
     AND jsonb_typeof(item->'rationale')='string' AND length(btrim(item->>'rationale'))>0
     AND jsonb_typeof(item->'evidenceBlockIds')='array'
     AND NOT jsonb_path_exists(item->'evidenceBlockIds','$[*] ? (@.type() != "string")'),false))
   AND (SELECT count(*)=count(DISTINCT item->>'criterionCode') FROM jsonb_array_elements(payload) AS a(item))
 ELSE false END
$valid$;
ALTER FUNCTION public.valid_rubric_breakdown(jsonb) OWNER TO study_rpg_owner;
REVOKE ALL ON FUNCTION public.valid_rubric_breakdown(jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.valid_rubric_breakdown(jsonb) TO study_rpg_app;

CREATE TABLE public.evaluation_results (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), created_at timestamptz NOT NULL DEFAULT now(),
  owner_id uuid NOT NULL REFERENCES public.users(id), submission_id uuid NOT NULL,
  job_id uuid NOT NULL UNIQUE, rubric_version_id uuid NOT NULL REFERENCES public.rubric_versions(id),
  transcription_id uuid,
  status varchar(24) NOT NULL CHECK(status IN ('ASSESSED','NEEDS_REVIEW','UNASSESSABLE')),
  score_scale varchar(32) NOT NULL CHECK(score_scale='RUBRIC_3_LEVEL_V1'),
  score_breakdown jsonb NOT NULL CHECK(public.valid_rubric_breakdown(score_breakdown)),
  feedback jsonb NOT NULL CHECK(jsonb_typeof(feedback)='object'),
  raw_output jsonb NOT NULL CHECK(jsonb_typeof(raw_output)='object'),
  payload_sha256 char(64) NOT NULL CHECK(payload_sha256 ~ '^[0-9a-f]{64}$'),
  normalized_score numeric(6,5), completed_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(owner_id,id),
  FOREIGN KEY(owner_id,submission_id,job_id) REFERENCES public.processing_jobs(owner_id,submission_id,id),
  FOREIGN KEY(owner_id,submission_id,transcription_id) REFERENCES public.transcriptions(owner_id,submission_id,id),
  -- EXP 환산 규칙 미확정. 가짜 점수나 과거 (score-1)/4를 저장하지 않는다.
  CHECK(normalized_score IS NULL),
  CHECK(status<>'ASSESSED' OR jsonb_array_length(score_breakdown)>0),
  CHECK(status<>'UNASSESSABLE' OR jsonb_array_length(score_breakdown)=0)
);
CREATE INDEX ix_evaluation_owner_time ON public.evaluation_results(owner_id,completed_at DESC);

CREATE TABLE public.policy_versions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),created_at timestamptz NOT NULL DEFAULT now(),
  policy_type varchar(16) NOT NULL CHECK(policy_type IN ('EXP','LEVEL','REVIEW')),
  version_no integer NOT NULL CHECK(version_no>0),
  status varchar(16) NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','ACTIVE','RETIRED')),
  parameters jsonb NOT NULL CHECK(jsonb_typeof(parameters)='object'),UNIQUE(policy_type,version_no)
);
CREATE TABLE public.exp_ledger (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),created_at timestamptz NOT NULL DEFAULT now(),
  owner_id uuid NOT NULL REFERENCES public.users(id),event_key varchar(200) NOT NULL,
  evaluation_result_id uuid,policy_version_id uuid NOT NULL REFERENCES public.policy_versions(id),
  calculated_exp integer NOT NULL CHECK(calculated_exp>=0),granted_exp integer NOT NULL CHECK(granted_exp>=0),
  calculation_inputs jsonb NOT NULL CHECK(jsonb_typeof(calculation_inputs)='object'),reward_date date NOT NULL,
  UNIQUE(owner_id,event_key),CHECK(granted_exp<=calculated_exp),
  FOREIGN KEY(owner_id,evaluation_result_id) REFERENCES public.evaluation_results(owner_id,id)
);
CREATE TABLE public.user_growth (
  owner_id uuid PRIMARY KEY REFERENCES public.users(id),total_exp bigint NOT NULL DEFAULT 0 CHECK(total_exp>=0),
  level_no integer CHECK(level_no>0),level_policy_id uuid REFERENCES public.policy_versions(id),
  updated_at timestamptz NOT NULL DEFAULT now(),CHECK((level_no IS NULL)=(level_policy_id IS NULL))
);

CREATE TABLE public.recall_attempts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), created_at timestamptz NOT NULL DEFAULT now(),
  owner_id uuid NOT NULL REFERENCES public.users(id), submission_id uuid NOT NULL,
  transcription_id uuid, client_request_id uuid NOT NULL,
  status varchar(32) NOT NULL DEFAULT 'READY' CHECK(status IN ('READY','SUBMITTED','EVALUATED')),
  submitted_at timestamptz, accuracy numeric(6,5) CHECK(accuracy BETWEEN 0 AND 1),
  UNIQUE(owner_id,client_request_id), UNIQUE(owner_id,id),
  FOREIGN KEY(owner_id,submission_id) REFERENCES public.artifact_submissions(owner_id,id),
  FOREIGN KEY(owner_id,submission_id,transcription_id) REFERENCES public.transcriptions(owner_id,submission_id,id),
  CHECK((status='READY')=(submitted_at IS NULL)),
  CHECK(status='EVALUATED' OR accuracy IS NULL)
);
CREATE TABLE public.recall_answers (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), created_at timestamptz NOT NULL DEFAULT now(),
  owner_id uuid NOT NULL, recall_id uuid NOT NULL, question_no integer NOT NULL CHECK(question_no>0),
  question_text text NOT NULL, concept_id uuid REFERENCES public.concepts(id),
  answer_text text, is_correct boolean, feedback text,
  UNIQUE(recall_id,question_no), FOREIGN KEY(owner_id,recall_id) REFERENCES public.recall_attempts(owner_id,id)
);
CREATE TABLE public.review_tasks (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), created_at timestamptz NOT NULL DEFAULT now(),
  owner_id uuid NOT NULL REFERENCES public.users(id), concept_id uuid NOT NULL REFERENCES public.concepts(id),
  source_result_id uuid, previous_task_id uuid, policy_version varchar(64) NOT NULL,
  stage_index integer NOT NULL CHECK(stage_index>=0), due_at timestamptz NOT NULL,
  status varchar(24) NOT NULL DEFAULT 'SCHEDULED' CHECK(status IN ('SCHEDULED','COMPLETED','CANCELLED')),
  completed_at timestamptz,
  UNIQUE(owner_id,id), FOREIGN KEY(owner_id,source_result_id) REFERENCES public.evaluation_results(owner_id,id),
  FOREIGN KEY(owner_id,previous_task_id) REFERENCES public.review_tasks(owner_id,id),
  CHECK((status='COMPLETED')=(completed_at IS NOT NULL))
);
CREATE INDEX ix_reviews_due ON public.review_tasks(owner_id,due_at) WHERE status='SCHEDULED';

CREATE TABLE public.questions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), created_at timestamptz NOT NULL DEFAULT now(),
  source_key varchar(160) NOT NULL UNIQUE, source_type varchar(24) NOT NULL
    CHECK(source_type IN ('OFFICIAL','AI_PREGENERATED','AUTHORED','TEST_FIXTURE')),
  source_metadata jsonb NOT NULL DEFAULT '{}'::jsonb CHECK(jsonb_typeof(source_metadata)='object'),
  status varchar(24) NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','ACTIVE','RETIRED'))
);
CREATE TABLE public.question_versions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), created_at timestamptz NOT NULL DEFAULT now(),
  question_id uuid NOT NULL REFERENCES public.questions(id), version_no integer NOT NULL CHECK(version_no>0),
  subject_id uuid NOT NULL REFERENCES public.subjects(id), unit_id uuid,
  format varchar(24) NOT NULL CHECK(format IN ('INTEGER','CHOICE')),
  prompt_text text NOT NULL CHECK(length(trim(prompt_text))>0),
  choices jsonb NOT NULL DEFAULT '[]'::jsonb CHECK(jsonb_typeof(choices)='array'),
  answer_spec jsonb NOT NULL CHECK(jsonb_typeof(answer_spec)='object'), explanation text,
  payload_sha256 char(64) NOT NULL CHECK(payload_sha256 ~ '^[0-9a-f]{64}$'),
  UNIQUE(question_id,version_no), UNIQUE(question_id,id),
  FOREIGN KEY(subject_id,unit_id) REFERENCES public.learning_units(subject_id,id)
);
CREATE TABLE public.question_version_concepts (
  question_version_id uuid NOT NULL REFERENCES public.question_versions(id),
  concept_id uuid NOT NULL REFERENCES public.concepts(id), PRIMARY KEY(question_version_id,concept_id)
);
CREATE INDEX ix_questions_subject_unit ON public.question_versions(subject_id,unit_id);
CREATE TABLE public.assessment_runs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), created_at timestamptz NOT NULL DEFAULT now(),
  owner_id uuid NOT NULL REFERENCES public.users(id), client_request_id uuid NOT NULL,
  status varchar(24) NOT NULL DEFAULT 'IN_PROGRESS' CHECK(status IN ('IN_PROGRESS','COMPLETED')),
  started_at timestamptz NOT NULL DEFAULT now(), submitted_at timestamptz, answer_sha256 char(64),
  UNIQUE(owner_id,client_request_id), UNIQUE(owner_id,id),
  CHECK((status='COMPLETED')=(submitted_at IS NOT NULL AND answer_sha256 IS NOT NULL))
);
CREATE TABLE public.assessment_items (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), created_at timestamptz NOT NULL DEFAULT now(),
  owner_id uuid NOT NULL, run_id uuid NOT NULL, question_id uuid NOT NULL, question_version_id uuid NOT NULL,
  position_no integer NOT NULL CHECK(position_no>0), is_correct boolean, graded_at timestamptz,
  UNIQUE(run_id,position_no), UNIQUE(run_id,question_id), UNIQUE(owner_id,id),
  FOREIGN KEY(owner_id,run_id) REFERENCES public.assessment_runs(owner_id,id),
  FOREIGN KEY(question_id,question_version_id) REFERENCES public.question_versions(question_id,id),
  CHECK((is_correct IS NULL)=(graded_at IS NULL))
);
CREATE TABLE public.assessment_answer_revisions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), created_at timestamptz NOT NULL DEFAULT now(),
  owner_id uuid NOT NULL, assessment_item_id uuid NOT NULL UNIQUE,
  answer_text varchar(256) NOT NULL, canonical_answer varchar(256) NOT NULL,
  received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  FOREIGN KEY(owner_id,assessment_item_id) REFERENCES public.assessment_items(owner_id,id)
);
CREATE INDEX ix_runs_owner_submitted ON public.assessment_runs(owner_id,submitted_at DESC);

-- 새 테이블에만 권한 설정. 기존 006의 불변 입력/권한을 유지한다.
DO $acl$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['rubric_versions','processing_jobs','transcriptions','evaluation_results',
    'policy_versions','exp_ledger','user_growth',
    'recall_attempts','recall_answers','review_tasks','questions','question_versions','question_version_concepts',
    'assessment_runs','assessment_items','assessment_answer_revisions'] LOOP
    EXECUTE format('ALTER TABLE public.%I OWNER TO study_rpg_owner',t);
    EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC,study_rpg_app',t);
    EXECUTE format('GRANT SELECT ON TABLE public.%I TO study_rpg_app',t);
  END LOOP;
END $acl$;
GRANT INSERT ON public.processing_jobs,public.transcriptions,public.evaluation_results,
 public.recall_attempts,public.recall_answers,public.review_tasks,public.assessment_runs,
 public.assessment_items,public.assessment_answer_revisions TO study_rpg_app;
GRANT UPDATE(status,attempt_count,lease_token,lease_expires_at,started_at,finished_at,error_code,updated_at)
 ON public.processing_jobs TO study_rpg_app;
GRANT UPDATE(status,submitted_at,answer_sha256) ON public.assessment_runs TO study_rpg_app;
GRANT UPDATE(is_correct,graded_at) ON public.assessment_items TO study_rpg_app;
GRANT UPDATE(status,submitted_at,accuracy) ON public.recall_attempts TO study_rpg_app;
GRANT UPDATE(answer_text,is_correct,feedback) ON public.recall_answers TO study_rpg_app;
GRANT UPDATE(status,completed_at) ON public.review_tasks TO study_rpg_app;
COMMENT ON TABLE public.evaluation_results IS '3단계 평가 저장. EXP 환산/평가 알고리즘은 별도. 원본/확정 결과 UPDATE 불가.';
COMMENT ON TABLE public.questions IS '관리자 사전 등록 문항. 앱은 조회/답안 제출만 가능. Rating 미구현.';
COMMIT;
