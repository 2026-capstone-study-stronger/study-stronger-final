-- 008 · 2026-10-26 · W4 JSON 계약에 맞춘 프로토타입 저장 기반
-- study_rpg 관리자 연결에서 007 이후 최초 1회 실행. 기존 행/테이블은 삭제하지 않는다.
-- AI 호출, 채점/등급 산출, EXP 지급, Rating 계산은 수행하지 않는다.
BEGIN;
SET LOCAL search_path=pg_catalog,public;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='60s';
DO $guard$
BEGIN
 IF current_database()<>'study_rpg' OR NOT (SELECT rolsuper FROM pg_roles WHERE rolname=current_user) THEN
  RAISE EXCEPTION 'ADMIN_REQUIRED: use postgres on study_rpg';
 END IF;
 IF to_regclass('public.evaluation_results') IS NULL OR to_regclass('public.review_tasks') IS NULL THEN
  RAISE EXCEPTION 'MISSING_007: apply 007 first';
 END IF;
 IF to_regclass('public.transcription_versions') IS NOT NULL THEN
  RAISE EXCEPTION 'ALREADY_APPLIED_OR_CONFLICT: inspect 008 state; no changes made';
 END IF;
END $guard$;

ALTER TABLE public.learning_sessions ADD COLUMN title varchar(150), ADD COLUMN memo text;
-- 타이머 구간은 실제 시작/정지 시각만 저장한다. 기존 누적 시간을 임의 구간으로 복원하지 않는다.
CREATE TABLE public.session_activity_segments (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_id uuid NOT NULL,
 session_id uuid NOT NULL, started_at timestamptz NOT NULL, ended_at timestamptz,
 created_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY(owner_id,session_id) REFERENCES public.learning_sessions(owner_id,id),
 CHECK(ended_at IS NULL OR ended_at>=started_at), UNIQUE(session_id,started_at)
);
CREATE UNIQUE INDEX uq_session_one_open_segment ON public.session_activity_segments(session_id) WHERE ended_at IS NULL;
CREATE INDEX ix_session_segments_owner_time ON public.session_activity_segments(owner_id,started_at);
-- 이관 시 실행 중인 구간의 시작 시각은 기존 컬럼에서 정확히 복원 가능하다.
INSERT INTO public.session_activity_segments(owner_id,session_id,started_at)
 SELECT owner_id,id,active_segment_started_at FROM public.learning_sessions
 WHERE timer_status='IN_PROGRESS' AND active_segment_started_at IS NOT NULL;
CREATE FUNCTION public.record_session_segment() RETURNS trigger LANGUAGE plpgsql
 SECURITY DEFINER SET search_path=pg_catalog,public AS $fn$
BEGIN
 IF NEW.timer_status=OLD.timer_status THEN RETURN NEW; END IF;
 IF OLD.timer_status='IN_PROGRESS' THEN
  UPDATE public.session_activity_segments SET ended_at=NEW.updated_at
   WHERE session_id=NEW.id AND ended_at IS NULL;
 END IF;
 IF NEW.timer_status='IN_PROGRESS' THEN
  INSERT INTO public.session_activity_segments(owner_id,session_id,started_at)
   VALUES(NEW.owner_id,NEW.id,NEW.active_segment_started_at);
 END IF;
 RETURN NEW;
END $fn$;
ALTER FUNCTION public.record_session_segment() OWNER TO study_rpg_owner;
REVOKE ALL ON FUNCTION public.record_session_segment() FROM PUBLIC;
CREATE TRIGGER trg_record_session_segment AFTER UPDATE OF timer_status ON public.learning_sessions
 FOR EACH ROW EXECUTE FUNCTION public.record_session_segment();

-- 이미지와 여러 PDF 파일을 동일한 제출로 저장한다. TEXT는 제외.
DO $checks$ DECLARE r record; BEGIN
 FOR r IN SELECT conname FROM pg_constraint WHERE conrelid='public.artifact_submissions'::regclass
  AND contype='c' AND pg_get_constraintdef(oid) LIKE '%input_method%' LOOP
  EXECUTE format('ALTER TABLE public.artifact_submissions DROP CONSTRAINT %I',r.conname);
 END LOOP;
END $checks$;
ALTER TABLE public.artifact_submissions ADD CONSTRAINT ck_submission_input_008
 CHECK(input_method IN ('PDF','CAMERA','GALLERY'));
CREATE TABLE public.submission_pages (
 owner_id uuid NOT NULL, submission_id uuid NOT NULL, page_no integer NOT NULL CHECK(page_no BETWEEN 1 AND 20),
 file_asset_id uuid NOT NULL, page_in_file integer NOT NULL CHECK(page_in_file>0),
 mime_type varchar(100) NOT NULL CHECK(mime_type IN ('application/pdf','image/jpeg','image/png')),
 PRIMARY KEY(submission_id,page_no), UNIQUE(owner_id,submission_id,page_no),
 UNIQUE(submission_id,file_asset_id,page_in_file),
 FOREIGN KEY(owner_id,submission_id) REFERENCES public.artifact_submissions(owner_id,id),
 FOREIGN KEY(owner_id,file_asset_id) REFERENCES public.file_assets(owner_id,id),
 FOREIGN KEY(submission_id,file_asset_id) REFERENCES public.submission_files(submission_id,file_asset_id)
);
-- 기존 PDF 제출도 원래 파일 순서/선택 쪽 번호 그대로 페이지 매니페스트를 만든다.
INSERT INTO public.submission_pages(owner_id,submission_id,page_no,file_asset_id,page_in_file,mime_type)
 SELECT sf.owner_id,sf.submission_id,row_number() OVER(PARTITION BY sf.submission_id ORDER BY sf.file_order,p.ord),
 sf.file_asset_id,p.value::integer,f.mime_type
 FROM public.submission_files sf JOIN public.file_assets f ON f.id=sf.file_asset_id
 CROSS JOIN LATERAL jsonb_array_elements_text(sf.selected_pages) WITH ORDINALITY p(value,ord);

-- 기존 /dev 제출과 v1 제출 모두 페이지 매니페스트를 원자적으로 기록한다.
CREATE FUNCTION public.record_submission_pages() RETURNS trigger LANGUAGE plpgsql
 SECURITY DEFINER SET search_path=pg_catalog,public AS $fn$
DECLARE offset_no integer; asset record; p integer; seen integer[] := '{}';
BEGIN
 PERFORM 1 FROM public.artifact_submissions WHERE owner_id=NEW.owner_id AND id=NEW.submission_id FOR UPDATE;
 SELECT * INTO STRICT asset FROM public.file_assets WHERE owner_id=NEW.owner_id AND id=NEW.file_asset_id;
 IF asset.status<>'READY' THEN RAISE EXCEPTION 'FILE_NOT_READY'; END IF;
 SELECT COALESCE(max(page_no),0) INTO offset_no FROM public.submission_pages WHERE submission_id=NEW.submission_id;
 FOR p IN SELECT value::integer FROM jsonb_array_elements_text(NEW.selected_pages) LOOP
  IF p<1 OR p>COALESCE(asset.page_count,1) OR p=ANY(seen) THEN RAISE EXCEPTION 'INVALID_SELECTED_PAGE'; END IF;
  IF asset.mime_type<>'application/pdf' AND p<>1 THEN RAISE EXCEPTION 'INVALID_IMAGE_PAGE'; END IF;
  seen:=array_append(seen,p);offset_no:=offset_no+1;
  INSERT INTO public.submission_pages(owner_id,submission_id,page_no,file_asset_id,page_in_file,mime_type)
   VALUES(NEW.owner_id,NEW.submission_id,offset_no,NEW.file_asset_id,p,asset.mime_type);
 END LOOP;
 RETURN NEW;
END $fn$;
ALTER FUNCTION public.record_submission_pages() OWNER TO study_rpg_owner;
REVOKE ALL ON FUNCTION public.record_submission_pages() FROM PUBLIC;
CREATE TRIGGER trg_record_submission_pages AFTER INSERT ON public.submission_files
 FOR EACH ROW EXECUTE FUNCTION public.record_submission_pages();

-- transcriptions는 기존 작업별 결과 원본을 유지하고, W4 전사 ID의 버전들은 별도 저장한다.
CREATE TABLE public.transcription_versions (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), created_at timestamptz NOT NULL DEFAULT now(),
 owner_id uuid NOT NULL, submission_id uuid NOT NULL, transcription_id uuid NOT NULL,
 version_no integer NOT NULL CHECK(version_no>0),
 source_kind varchar(32) NOT NULL CHECK(source_kind IN ('OCR','USER_EDIT','VERIFIED_CORRECTION')),
 status varchar(24) NOT NULL CHECK(status IN ('QUEUED','PROCESSING','COMPLETED','FAILED')),
 quality_flags jsonb NOT NULL DEFAULT '[]' CHECK(jsonb_typeof(quality_flags)='array'),
 low_confidence_count integer NOT NULL CHECK(low_confidence_count>=0),
 api_payload jsonb NOT NULL CHECK(jsonb_typeof(api_payload)='object'),
 payload_sha256 char(64) NOT NULL CHECK(payload_sha256 ~ '^[0-9a-f]{64}$'),
 UNIQUE(transcription_id,version_no), UNIQUE(owner_id,submission_id,id), UNIQUE(owner_id,id),
 FOREIGN KEY(owner_id,submission_id,transcription_id) REFERENCES public.transcriptions(owner_id,submission_id,id)
);
CREATE TABLE public.transcription_pages (
 owner_id uuid NOT NULL, submission_id uuid NOT NULL, version_id uuid NOT NULL, page_no integer NOT NULL,
 -- image_url은 서명 URL을 영구 식별자로 사용하지 않으며, 원본 payload에 수신값을 보존한다.
 PRIMARY KEY(version_id,page_no),
 FOREIGN KEY(owner_id,submission_id,version_id) REFERENCES public.transcription_versions(owner_id,submission_id,id),
 FOREIGN KEY(owner_id,submission_id,page_no) REFERENCES public.submission_pages(owner_id,submission_id,page_no)
);
CREATE TABLE public.transcription_blocks (
 owner_id uuid NOT NULL, version_id uuid NOT NULL, block_key varchar(64) NOT NULL CHECK(block_key ~ '^p[0-9]+-b[0-9]+$'),
 page_no integer NOT NULL, item_index integer NOT NULL CHECK(item_index>=0), item_label text,
 block_kind varchar(16) NOT NULL CHECK(block_kind IN ('PRINTED','STUDENT')),
 content text NOT NULL, low_confidence boolean NOT NULL DEFAULT false, edited boolean NOT NULL DEFAULT false,
 PRIMARY KEY(version_id,block_key),
 FOREIGN KEY(owner_id,version_id) REFERENCES public.transcription_versions(owner_id,id),
 FOREIGN KEY(version_id,page_no) REFERENCES public.transcription_pages(version_id,page_no),
 CHECK(split_part(substring(block_key FROM 2),'-',1)::integer=page_no)
);
CREATE TABLE public.transcription_confirmations (
 owner_id uuid NOT NULL, version_id uuid PRIMARY KEY, confirmed_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY(owner_id,version_id) REFERENCES public.transcription_versions(owner_id,id)
);

ALTER TABLE public.processing_jobs ADD COLUMN stage varchar(32), ADD COLUMN error_message text;
ALTER TABLE public.evaluation_results
 ADD COLUMN contract_version varchar(32) NOT NULL DEFAULT 'LEGACY_007',
 ADD COLUMN api_payload jsonb,
 ADD COLUMN transcription_version_id uuid,
 ADD COLUMN score_value numeric(6,4), ADD COLUMN grade char(1), ADD COLUMN grade_capped boolean,
 ADD COLUMN feedback_text text, ADD COLUMN next_direction text,
 ADD COLUMN evaluator_version varchar(128), ADD COLUMN rubric_version varchar(128),
 ADD COLUMN method varchar(16), ADD COLUMN is_provisional boolean,
 ADD COLUMN model_identifier text, ADD COLUMN uncertainty jsonb;
ALTER TABLE public.evaluation_results ALTER COLUMN rubric_version_id DROP NOT NULL;
DO $checks$ DECLARE r record; BEGIN
 FOR r IN SELECT conname FROM pg_constraint WHERE conrelid='public.evaluation_results'::regclass AND contype='c' LOOP
  EXECUTE format('ALTER TABLE public.evaluation_results DROP CONSTRAINT %I',r.conname);
 END LOOP;
END $checks$;
ALTER TABLE public.evaluation_results
 ADD CONSTRAINT fk_eval_transcription_version_008 FOREIGN KEY(owner_id,submission_id,transcription_version_id)
  REFERENCES public.transcription_versions(owner_id,submission_id,id),
 ADD CONSTRAINT uq_eval_owner_version_008 UNIQUE(owner_id,id,transcription_version_id),
 ADD CONSTRAINT ck_eval_payload_008 CHECK(jsonb_typeof(raw_output)='object' AND jsonb_typeof(feedback)='object'
  AND payload_sha256 ~ '^[0-9a-f]{64}$' AND jsonb_typeof(score_breakdown)='array'),
 ADD CONSTRAINT ck_eval_contract_008 CHECK(
  (contract_version='LEGACY_007' AND api_payload IS NULL AND rubric_version_id IS NOT NULL
   AND status IN ('ASSESSED','NEEDS_REVIEW','UNASSESSABLE') AND score_scale='RUBRIC_3_LEVEL_V1'
   AND normalized_score IS NULL AND public.valid_rubric_breakdown(score_breakdown)
   AND (status<>'ASSESSED' OR jsonb_array_length(score_breakdown)>0)
   AND (status<>'UNASSESSABLE' OR jsonb_array_length(score_breakdown)=0)) OR
  (contract_version='W4_20261026' AND api_payload IS NOT NULL AND jsonb_typeof(api_payload)='object'
   AND transcription_version_id IS NOT NULL AND transcription_id IS NOT NULL
   AND status IN ('VALID','NEEDS_REVIEW','INVALID') AND score_scale='SCORE_1_5'
   AND score_value IS NOT NULL AND score_value BETWEEN 1 AND 5 AND grade IS NOT NULL AND grade IN ('A','B','C')
   AND normalized_score IS NOT NULL AND normalized_score BETWEEN 0 AND 1
   AND feedback_text IS NOT NULL AND next_direction IS NOT NULL
   AND method IS NOT NULL AND method IN ('llm','rule') AND evaluator_version IS NOT NULL AND rubric_version IS NOT NULL));
CREATE TABLE public.evaluation_job_outcomes (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),owner_id uuid NOT NULL,submission_id uuid NOT NULL,
 job_id uuid NOT NULL UNIQUE,evaluation_id uuid NOT NULL UNIQUE,result_id uuid,
 status varchar(24) NOT NULL CHECK(status IN ('COMPLETED','REJECTED','FAILED')),
 received_at timestamptz NOT NULL DEFAULT now(),api_payload jsonb NOT NULL CHECK(jsonb_typeof(api_payload)='object'),
 payload_sha256 char(64) NOT NULL CHECK(payload_sha256 ~ '^[0-9a-f]{64}$'),
 FOREIGN KEY(owner_id,submission_id,job_id) REFERENCES public.processing_jobs(owner_id,submission_id,id),
 FOREIGN KEY(owner_id,result_id) REFERENCES public.evaluation_results(owner_id,id),
 CHECK((status='COMPLETED')=(result_id IS NOT NULL)), CHECK(result_id IS NULL OR result_id=evaluation_id)
);
CREATE TABLE public.evaluation_criteria (
 owner_id uuid NOT NULL, evaluation_id uuid NOT NULL, criterion_id varchar(64) NOT NULL,
 label text NOT NULL, score integer NOT NULL CHECK(score BETWEEN 1 AND 5),
 level varchar(16) NOT NULL CHECK(level IN ('충족','부분충족','미충족')),
 grade char(1) NOT NULL CHECK(grade IN ('A','B','C')), in_overall boolean,
 rationale text NOT NULL, evidence_block_ids jsonb NOT NULL CHECK(jsonb_typeof(evidence_block_ids)='array'),
 PRIMARY KEY(evaluation_id,criterion_id),
 FOREIGN KEY(owner_id,evaluation_id) REFERENCES public.evaluation_results(owner_id,id),
 CHECK(criterion_id IN ('CONCEPT_UNDERSTANDING','SOLUTION_PROCESS','FINAL_ANSWER','EXPLANATION_ACCURACY'))
);
CREATE TABLE public.evaluation_errors (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_id uuid NOT NULL, evaluation_id uuid NOT NULL,
 error_no integer NOT NULL CHECK(error_no>0), error_type varchar(32) NOT NULL
 CHECK(error_type IN ('CALCULATION_ERROR','CONCEPT_ERROR','REASONING_ERROR','OTHER')),
 description text NOT NULL,item_label text,concept_id uuid REFERENCES public.concepts(id),
 evidence_block_ids jsonb NOT NULL CHECK(jsonb_typeof(evidence_block_ids)='array'),
 UNIQUE(evaluation_id,error_no), FOREIGN KEY(owner_id,evaluation_id) REFERENCES public.evaluation_results(owner_id,id)
);
CREATE TABLE public.evaluation_result_concepts (
 owner_id uuid NOT NULL, evaluation_id uuid NOT NULL, concept_id uuid NOT NULL REFERENCES public.concepts(id),
 name_snapshot text NOT NULL, reason text NOT NULL, priority integer NOT NULL CHECK(priority>0),
 mastery_score numeric(6,5) CHECK(mastery_score BETWEEN 0 AND 1),
 PRIMARY KEY(evaluation_id,concept_id), UNIQUE(evaluation_id,priority),
 FOREIGN KEY(owner_id,evaluation_id) REFERENCES public.evaluation_results(owner_id,id)
);
CREATE INDEX ix_eval_concepts_concept ON public.evaluation_result_concepts(owner_id,concept_id);
CREATE TABLE public.evaluation_evidence (
 owner_id uuid NOT NULL, evaluation_id uuid NOT NULL, version_id uuid NOT NULL, block_key varchar(64) NOT NULL,
 PRIMARY KEY(evaluation_id,block_key),
 FOREIGN KEY(owner_id,evaluation_id,version_id) REFERENCES public.evaluation_results(owner_id,id,transcription_version_id),
 FOREIGN KEY(version_id,block_key) REFERENCES public.transcription_blocks(version_id,block_key)
);
CREATE TABLE public.evaluation_recommendations (
 owner_id uuid NOT NULL,evaluation_id uuid NOT NULL,question_id uuid NOT NULL REFERENCES public.questions(id),
 position_no integer NOT NULL CHECK(position_no>0), PRIMARY KEY(evaluation_id,question_id),
 UNIQUE(evaluation_id,position_no),FOREIGN KEY(owner_id,evaluation_id) REFERENCES public.evaluation_results(owner_id,id)
);

-- 회상/복습도 최신 JSON의 값을 손실 없이 보관할 수 있도록 추가한다. 자동 생성/채점은 없음.
ALTER TABLE public.recall_attempts ADD COLUMN session_id uuid, ADD COLUMN set_no integer CHECK(set_no BETWEEN 1 AND 2),
 ADD COLUMN activity_date date, ADD COLUMN contract_version varchar(32) NOT NULL DEFAULT 'LEGACY_007',
 ADD COLUMN api_payload jsonb, ADD COLUMN result_payload jsonb,
 ADD COLUMN answered_count integer CHECK(answered_count>=0),ADD COLUMN correct_count integer CHECK(correct_count>=0),
 ADD CONSTRAINT fk_recall_session_submission_008 FOREIGN KEY(owner_id,session_id,submission_id)
 REFERENCES public.artifact_submissions(owner_id,session_id,id),
 ADD CONSTRAINT ck_recall_counts_008 CHECK(correct_count<=answered_count);
CREATE UNIQUE INDEX uq_recall_day_set_008 ON public.recall_attempts(owner_id,activity_date,set_no) WHERE contract_version='W4_20261026';
ALTER TABLE public.recall_answers ADD COLUMN expected_points jsonb,ADD COLUMN input_seconds integer CHECK(input_seconds>=0),
 ADD COLUMN verdict varchar(16) CHECK(verdict IN ('CORRECT','PARTIAL','INCORRECT','BLANK')),
 ADD COLUMN covered_points jsonb,ADD COLUMN missing_points jsonb;
CREATE TABLE public.recall_missing_concepts (
 owner_id uuid NOT NULL,recall_id uuid NOT NULL,concept_id uuid NOT NULL REFERENCES public.concepts(id),
 PRIMARY KEY(recall_id,concept_id), FOREIGN KEY(owner_id,recall_id) REFERENCES public.recall_attempts(owner_id,id)
);
ALTER TABLE public.review_tasks ADD COLUMN origin varchar(24) CHECK(origin IN ('EVAL_WEAK','RECALL_MISSING','STUDIED_TODAY')),
 ADD COLUMN cycle_no integer CHECK(cycle_no>=1), ADD COLUMN source_recall_id uuid,
 ADD COLUMN next_due_date date,ADD COLUMN api_payload jsonb,
 ADD CONSTRAINT fk_review_recall_008 FOREIGN KEY(owner_id,source_recall_id) REFERENCES public.recall_attempts(owner_id,id);
ALTER TABLE public.assessment_runs ADD COLUMN purpose varchar(16) NOT NULL DEFAULT 'PRACTICE'
 CHECK(purpose IN ('PRACTICE','REVIEW','TEST')), ADD COLUMN total_seconds integer CHECK(total_seconds>=0);
CREATE TABLE public.review_task_runs (
 owner_id uuid NOT NULL,review_id uuid NOT NULL,run_id uuid NOT NULL,
 PRIMARY KEY(review_id,run_id),UNIQUE(run_id),
 FOREIGN KEY(owner_id,review_id) REFERENCES public.review_tasks(owner_id,id),
 FOREIGN KEY(owner_id,run_id) REFERENCES public.assessment_runs(owner_id,id)
);
CREATE TABLE public.assessment_answer_batches (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),owner_id uuid NOT NULL,run_id uuid NOT NULL,
 client_request_id uuid NOT NULL,received_at timestamptz NOT NULL DEFAULT now(),
 payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object'),payload_sha256 char(64) NOT NULL,
 UNIQUE(owner_id,client_request_id),UNIQUE(run_id),UNIQUE(owner_id,id),
 FOREIGN KEY(owner_id,run_id) REFERENCES public.assessment_runs(owner_id,id)
);
ALTER TABLE public.assessment_answer_revisions ADD COLUMN batch_id uuid,ADD COLUMN choice_no integer CHECK(choice_no BETWEEN 1 AND 5),
 ADD COLUMN answer_seconds integer CHECK(answer_seconds>=0),
 ADD CONSTRAINT fk_answer_batch_008 FOREIGN KEY(owner_id,batch_id) REFERENCES public.assessment_answer_batches(owner_id,id);
ALTER TABLE public.questions ADD COLUMN exam_source varchar(24)
 CHECK(exam_source IN ('KICE','EDU_OFFICE','OTHER_PAST','AI_GENERATED'));
ALTER TABLE public.question_versions ADD COLUMN source_correct_rate numeric(6,5) CHECK(source_correct_rate BETWEEN 0 AND 1);

-- 기록/캘린더/통계는 원본에서 집계하며 중복 저장 테이블을 만들지 않는다.
CREATE VIEW public.v_learning_history AS
 SELECT owner_id,id AS record_id,'SESSION'::text AS kind,COALESCE(started_at,created_at) AS occurred_at,
 timer_status::text AS status,id AS session_id FROM public.learning_sessions
 UNION ALL SELECT owner_id,id,'SUBMISSION',submitted_at,'SUBMITTED',session_id FROM public.artifact_submissions
 UNION ALL SELECT e.owner_id,e.id,'EVALUATION',e.completed_at,e.status,s.session_id FROM public.evaluation_results e
 JOIN public.artifact_submissions s ON s.id=e.submission_id AND s.owner_id=e.owner_id
 UNION ALL SELECT owner_id,id,'QUESTION_RUN',submitted_at,status,NULL::uuid FROM public.assessment_runs WHERE submitted_at IS NOT NULL
 UNION ALL SELECT owner_id,id,'RECALL',submitted_at,status,session_id FROM public.recall_attempts WHERE submitted_at IS NOT NULL
 UNION ALL SELECT owner_id,id,'REVIEW',due_at,status,NULL::uuid FROM public.review_tasks;
CREATE VIEW public.v_evaluation_statistics AS
 SELECT e.owner_id,s.session_id,l.subject_id,l.unit_id,e.id AS evaluation_id,e.submission_id,e.completed_at,
 e.created_at AS recorded_at,e.status,e.score_scale,e.score_value,e.grade,e.normalized_score,e.is_provisional,e.rubric_version,e.contract_version
 FROM public.evaluation_results e JOIN public.artifact_submissions s ON s.id=e.submission_id AND s.owner_id=e.owner_id
 JOIN public.learning_sessions l ON l.id=s.session_id AND l.owner_id=e.owner_id;

DO $acl$ DECLARE t text; BEGIN
 FOREACH t IN ARRAY ARRAY['session_activity_segments','submission_pages','transcription_versions','transcription_pages',
 'transcription_blocks','transcription_confirmations','evaluation_criteria','evaluation_errors','evaluation_result_concepts',
 'evaluation_evidence','evaluation_job_outcomes','evaluation_recommendations','recall_missing_concepts','review_task_runs','assessment_answer_batches'] LOOP
  EXECUTE format('ALTER TABLE public.%I OWNER TO study_rpg_owner',t);
  EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC,study_rpg_app',t);
  EXECUTE format('GRANT SELECT,INSERT ON TABLE public.%I TO study_rpg_app',t);
 END LOOP;
END $acl$;
-- 타이머 구간은 서버 트리거만 기록한다.
REVOKE INSERT ON public.session_activity_segments FROM study_rpg_app;
GRANT UPDATE(ended_at) ON public.session_activity_segments TO study_rpg_owner;
GRANT UPDATE(title,memo) ON public.learning_sessions TO study_rpg_app;
GRANT UPDATE(stage,error_message) ON public.processing_jobs TO study_rpg_app;
GRANT UPDATE(api_payload,next_due_date) ON public.review_tasks TO study_rpg_app;
GRANT UPDATE(api_payload,result_payload,answered_count,correct_count) ON public.recall_attempts TO study_rpg_app;
GRANT UPDATE(expected_points,input_seconds,verdict,covered_points,missing_points) ON public.recall_answers TO study_rpg_app;
ALTER VIEW public.v_learning_history OWNER TO study_rpg_owner;
ALTER VIEW public.v_evaluation_statistics OWNER TO study_rpg_owner;
REVOKE ALL ON public.v_learning_history,public.v_evaluation_statistics FROM PUBLIC;
GRANT SELECT ON public.v_learning_history,public.v_evaluation_statistics TO study_rpg_app;
COMMENT ON TABLE public.transcription_versions IS 'W4 전사 JSON 불변 버전; confirmed는 별도 확인 이력. 원본 JSON과 블록/페이지 저장.';
COMMENT ON TABLE public.evaluation_results IS '007 결과 보존 + W4 점수/등급/상세피드백 저장. 점수·EXP·Rating을 계산하지 않음.';
COMMENT ON VIEW public.v_evaluation_statistics IS '점수 비교는 score_scale/rubric_version 별로 수행. 미평가를 0점으로 처리하지 않음.';
COMMIT;
