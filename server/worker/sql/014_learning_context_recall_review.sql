-- 014: apply ONCE as migration administrator after 013 and curriculum bootstrap.
-- No live migration at application startup; no changes to EXP/Rating or old SQL.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='30s';
DO $$ BEGIN
 IF to_regclass('public.auth_sessions') IS NULL THEN RAISE EXCEPTION 'MISSING_013'; END IF;
 IF to_regclass('public.learning_classifications') IS NOT NULL THEN RAISE EXCEPTION 'ALREADY_APPLIED_014'; END IF;
 IF NOT EXISTS(SELECT 1 FROM question_mapping.qm_metadata WHERE key='dataset_version')
    OR NOT EXISTS(SELECT 1 FROM question_mapping.qm_knowledge) THEN RAISE EXCEPTION 'CURRICULUM_NOT_INITIALIZED'; END IF;
END $$;

CREATE TABLE public.learning_link_policies (
 id text PRIMARY KEY, kind text NOT NULL CHECK(kind IN ('CLASSIFICATION','RECALL','DIFFICULTY','SELECTION')),
 active boolean NOT NULL DEFAULT false, parameters jsonb NOT NULL CHECK(jsonb_typeof(parameters)='object'),
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_learning_policy_active ON public.learning_link_policies(kind) WHERE active;
INSERT INTO public.learning_link_policies(id,kind,active,parameters) VALUES
 ('classification-v1','CLASSIFICATION',true,'{"minimumConfidence":0.70,"autoAdopt":true,"studentEvidenceRequired":true,"expertReviewed":false}'),
 ('recall-v1','RECALL',true,'{"generation":"TEMPLATE","partialCredit":0.5,"gradingPromptVersion":"recall-semantic-v1","maxQuestions":20,"types":{"CONCEPT_EXPLANATION":{"count":1,"template":"{name}의 정의, 주요 성질과 적용 조건을 자기 말로 설명하세요."},"SOLUTION_STRATEGY":{"count":1,"template":"다음 문제에서 {name}을 어떻게 사용할지, 먼저 확인할 조건과 풀이 순서를 설명하세요. 최종 계산값만 쓰지 마세요.\n\n{problem}"}}}'),
 ('difficulty-heuristic-v1','DIFFICULTY',true,'{"lambda":0.5,"easyMinimum":0.70,"mediumMinimum":0.30,"manualPriority":true,"purpose":"TEMPORARY_REVIEW_HEURISTIC_NOT_IRT","sourcePopulationCalibrated":false}'),
 ('selection-v1','SELECTION',true,'{"recentDays":14,"balanceConcepts":true,"requiredConceptsComplete":true,"allowUnknownInAll":true}');

ALTER TABLE public.concepts ADD CONSTRAINT uq_concept_unit_014 UNIQUE(unit_id,id);
ALTER TABLE public.learning_units ADD CONSTRAINT uq_unit_hierarchy_014 UNIQUE(subject_id,parent_unit_id,id);
ALTER TABLE public.learning_units ADD CONSTRAINT uq_unit_code_014 UNIQUE(id,code);
ALTER TABLE public.assessment_items ADD CONSTRAINT uq_assessment_run_item_014 UNIQUE(owner_id,run_id,id);
ALTER TABLE question_mapping.qm_concepts ADD CONSTRAINT uq_qm_concept_namespace_014 UNIQUE(namespace,code);
ALTER TABLE question_mapping.qm_concepts ADD CONSTRAINT uq_qm_concept_unit_014 UNIQUE(namespace,code,unit_code);
ALTER TABLE question_mapping.qm_knowledge ADD CONSTRAINT uq_qm_standard_014 UNIQUE(id,standard_code);
ALTER TABLE public.transcription_blocks ADD CONSTRAINT uq_transcription_block_owner_014 UNIQUE(owner_id,version_id,block_key);
ALTER TABLE public.submission_pages ADD CONSTRAINT uq_submission_page_source_014
 UNIQUE(owner_id,submission_id,page_no,file_asset_id,page_in_file);
ALTER TABLE public.evaluation_results ADD CONSTRAINT uq_evaluation_submission_014 UNIQUE(owner_id,submission_id,id);

-- Exact chapter/subunit IDs from the already-bootstrapped dataset, never name matching.
CREATE TABLE public.learning_catalog_chapters (
 code text PRIMARY KEY, unit_code text NOT NULL REFERENCES question_mapping.qm_units(code),
 UNIQUE(unit_code,code)
);
CREATE TABLE public.learning_catalog_subunits (
 code text PRIMARY KEY, chapter_code text NOT NULL, unit_code text NOT NULL,
 name text NOT NULL, payload jsonb NOT NULL, UNIQUE(chapter_code,code),
 FOREIGN KEY(unit_code,chapter_code) REFERENCES public.learning_catalog_chapters(unit_code,code)
);
CREATE TABLE public.learning_catalog_subunit_knowledge (
 subunit_code text NOT NULL REFERENCES public.learning_catalog_subunits(code),
 knowledge_id text NOT NULL REFERENCES question_mapping.qm_knowledge(id), PRIMARY KEY(subunit_code,knowledge_id)
);
INSERT INTO public.learning_catalog_chapters(code,unit_code)
 SELECT DISTINCT s->>'chapter_id',k.unit_code FROM question_mapping.qm_knowledge k
 CROSS JOIN LATERAL jsonb_array_elements(k.payload::jsonb->'subunits') s;
INSERT INTO public.learning_catalog_subunits(code,chapter_code,unit_code,name,payload)
 SELECT DISTINCT s->>'subunit_id',s->>'chapter_id',s->>'unit_code',s->>'name',s
 FROM question_mapping.qm_knowledge k CROSS JOIN LATERAL jsonb_array_elements(k.payload::jsonb->'subunits') s;
INSERT INTO public.learning_catalog_subunit_knowledge(subunit_code,knowledge_id)
 SELECT DISTINCT s->>'subunit_id',k.id FROM question_mapping.qm_knowledge k
 CROSS JOIN LATERAL jsonb_array_elements(k.payload::jsonb->'subunits') s;

CREATE TABLE public.learning_catalog_objectives (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), knowledge_id text NOT NULL,
 standard_code text NOT NULL, goal_key text NOT NULL, description text NOT NULL,
 dataset_version text NOT NULL, UNIQUE(knowledge_id,goal_key),
 FOREIGN KEY(knowledge_id,standard_code) REFERENCES question_mapping.qm_knowledge(id,standard_code)
);
INSERT INTO public.learning_catalog_objectives(knowledge_id,standard_code,goal_key,description,dataset_version)
 SELECT k.id,k.standard_code,'KNOWLEDGE',k.payload::jsonb#>>'{knowledge,learning_objective}',m.value
 FROM question_mapping.qm_knowledge k CROSS JOIN question_mapping.qm_metadata m
 WHERE m.key='dataset_version' AND k.payload::jsonb#>>'{knowledge,learning_objective}' IS NOT NULL;
INSERT INTO public.learning_catalog_objectives(knowledge_id,standard_code,goal_key,description,dataset_version)
 SELECT k.id,k.standard_code,l->>'level_id',l->>'descriptor',m.value
 FROM question_mapping.qm_knowledge k CROSS JOIN question_mapping.qm_metadata m
 CROSS JOIN LATERAL jsonb_array_elements(k.payload::jsonb#>'{unitGuide,levels}') l
 WHERE m.key='dataset_version';

CREATE TABLE public.learning_submission_states (
 owner_id uuid NOT NULL, session_id uuid NOT NULL, submission_id uuid PRIMARY KEY,
 invalidated_at timestamptz NOT NULL DEFAULT now(), reason text NOT NULL CHECK(length(btrim(reason))>0),
 FOREIGN KEY(owner_id,session_id,submission_id) REFERENCES public.artifact_submissions(owner_id,session_id,id)
);
CREATE TABLE public.learning_classifications (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_id uuid NOT NULL, session_id uuid NOT NULL,
 submission_id uuid NOT NULL, submission_version integer NOT NULL CHECK(submission_version>0),
 submission_sha256 char(64) NOT NULL, version_no integer NOT NULL CHECK(version_no>0),
 request_id uuid NOT NULL, transcription_version_id uuid NOT NULL, evaluation_result_id uuid, job_id uuid,
 policy_id text NOT NULL REFERENCES public.learning_link_policies(id),
 dataset_version text NOT NULL, model_identifier text NOT NULL, prompt_version text NOT NULL,
 status text NOT NULL DEFAULT 'PENDING'
 CHECK(status IN ('PENDING','VALIDATED','PARTIAL','NEEDS_REVIEW','INVALID','FAILED','UNAVAILABLE','SUPERSEDED')),
 can_be_current boolean NOT NULL DEFAULT true,
 raw_output jsonb, payload_sha256 char(64), errors jsonb NOT NULL DEFAULT '[]' CHECK(jsonb_typeof(errors)='array'),
 lease_token uuid, lease_expires_at timestamptz, attempt_count integer NOT NULL DEFAULT 0,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(), completed_at timestamptz,
 UNIQUE(owner_id,request_id), UNIQUE(submission_id,version_no), UNIQUE(owner_id,id),
 UNIQUE(owner_id,session_id,id), UNIQUE(owner_id,session_id,submission_id,id),
 UNIQUE(owner_id,submission_id,transcription_version_id,id),
 FOREIGN KEY(owner_id,session_id,submission_id) REFERENCES public.artifact_submissions(owner_id,session_id,id),
 FOREIGN KEY(owner_id,submission_id,transcription_version_id) REFERENCES public.transcription_versions(owner_id,submission_id,id),
 FOREIGN KEY(owner_id,submission_id,evaluation_result_id) REFERENCES public.evaluation_results(owner_id,submission_id,id),
 FOREIGN KEY(owner_id,submission_id,job_id) REFERENCES public.processing_jobs(owner_id,submission_id,id),
 CHECK((status='PENDING')=(completed_at IS NULL))
);
CREATE INDEX ix_learning_classification_current ON public.learning_classifications(owner_id,session_id,submission_id,version_no DESC);
CREATE TABLE public.learning_classification_items (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_id uuid NOT NULL, session_id uuid NOT NULL,
 classification_id uuid NOT NULL, item_no integer NOT NULL CHECK(item_no>0),
 subject_id uuid NOT NULL REFERENCES public.subjects(id), major_unit_id uuid NOT NULL, unit_id uuid NOT NULL,
 catalog_unit_code text NOT NULL, reference_chapter_code text, reference_subunit_code text,
 service_concept_id uuid, reference_concept_code text, reference_namespace text,
 observation text NOT NULL CHECK(observation IN ('STUDENT_WORK','PRINTED_PROBLEM')),
 importance text NOT NULL CHECK(importance IN ('CORE','SUPPORTING')),
 confidence numeric(6,5) NOT NULL CHECK(confidence BETWEEN 0 AND 1), rationale text NOT NULL,
 validation_status text NOT NULL CHECK(validation_status IN ('AUTO_ADOPTED','NEEDS_REVIEW')),
 expert_reviewed boolean NOT NULL DEFAULT false CHECK(NOT expert_reviewed),
 UNIQUE(classification_id,item_no), UNIQUE(owner_id,session_id,id), UNIQUE(owner_id,classification_id,id),
 FOREIGN KEY(owner_id,session_id,classification_id) REFERENCES public.learning_classifications(owner_id,session_id,id),
 FOREIGN KEY(subject_id,major_unit_id) REFERENCES public.learning_units(subject_id,id),
 FOREIGN KEY(subject_id,unit_id) REFERENCES public.learning_units(subject_id,id),
 FOREIGN KEY(subject_id,major_unit_id,unit_id) REFERENCES public.learning_units(subject_id,parent_unit_id,id),
 FOREIGN KEY(unit_id,catalog_unit_code) REFERENCES public.learning_units(id,code),
 FOREIGN KEY(catalog_unit_code,reference_chapter_code) REFERENCES public.learning_catalog_chapters(unit_code,code),
 FOREIGN KEY(reference_chapter_code,reference_subunit_code) REFERENCES public.learning_catalog_subunits(chapter_code,code),
 FOREIGN KEY(unit_id,service_concept_id) REFERENCES public.concepts(unit_id,id),
 FOREIGN KEY(reference_namespace,reference_concept_code) REFERENCES question_mapping.qm_concepts(namespace,code),
 FOREIGN KEY(reference_namespace,reference_concept_code,catalog_unit_code) REFERENCES question_mapping.qm_concepts(namespace,code,unit_code),
 CHECK(reference_subunit_code IS NULL OR reference_chapter_code IS NOT NULL),
 CHECK((service_concept_id IS NOT NULL)::integer+(reference_concept_code IS NOT NULL)::integer=1),
 CHECK((reference_concept_code IS NULL)=(reference_namespace IS NULL)),
 CHECK(reference_namespace IS NULL OR reference_namespace='REFERENCE_STAGING')
);
CREATE TABLE public.learning_item_evidence (
 owner_id uuid NOT NULL, classification_id uuid NOT NULL, learning_item_id uuid NOT NULL,
 submission_id uuid NOT NULL, transcription_version_id uuid NOT NULL,
 page_no integer NOT NULL, file_asset_id uuid NOT NULL, page_in_file integer NOT NULL,
 block_key varchar(64) NOT NULL, item_index integer NOT NULL CHECK(item_index>=0),
 PRIMARY KEY(learning_item_id,block_key),
 FOREIGN KEY(owner_id,classification_id,learning_item_id) REFERENCES public.learning_classification_items(owner_id,classification_id,id),
 FOREIGN KEY(owner_id,submission_id,transcription_version_id) REFERENCES public.transcription_versions(owner_id,submission_id,id),
 FOREIGN KEY(owner_id,submission_id,transcription_version_id,classification_id)
 REFERENCES public.learning_classifications(owner_id,submission_id,transcription_version_id,id),
 FOREIGN KEY(owner_id,transcription_version_id,block_key) REFERENCES public.transcription_blocks(owner_id,version_id,block_key),
 FOREIGN KEY(owner_id,submission_id,page_no,file_asset_id,page_in_file)
 REFERENCES public.submission_pages(owner_id,submission_id,page_no,file_asset_id,page_in_file)
);
CREATE TABLE public.learning_item_objectives (
 owner_id uuid NOT NULL, classification_id uuid NOT NULL, learning_item_id uuid NOT NULL,
 objective_id uuid NOT NULL REFERENCES public.learning_catalog_objectives(id),
 PRIMARY KEY(learning_item_id,objective_id),
 FOREIGN KEY(owner_id,classification_id,learning_item_id) REFERENCES public.learning_classification_items(owner_id,classification_id,id)
);

-- Completeness is an explicit administrator assertion, separate from mapping candidates.
CREATE TABLE question_mapping.review_scopes (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), question_version_id uuid NOT NULL UNIQUE REFERENCES public.question_versions(id),
 mapping_sha256 char(64) NOT NULL, reviewed_by text NOT NULL CHECK(length(btrim(reviewed_by))>0),
 review_note text NOT NULL CHECK(length(btrim(review_note))>0), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE question_mapping.review_scope_concepts (
 scope_id uuid NOT NULL REFERENCES question_mapping.review_scopes(id),
 concept_code text NOT NULL REFERENCES question_mapping.qm_concepts(code),
 role text NOT NULL CHECK(role IN ('PRIMARY','REQUIRED','SUPPORTING')),
 PRIMARY KEY(scope_id,concept_code)
);
CREATE TABLE question_mapping.review_difficulties (
 question_version_id uuid PRIMARY KEY REFERENCES public.question_versions(id),
 difficulty text NOT NULL CHECK(difficulty IN ('EASY','MEDIUM','HARD')),
 reviewed_by text NOT NULL CHECK(length(btrim(reviewed_by))>0), reason text NOT NULL CHECK(length(btrim(reason))>0),
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE question_mapping.asset_delivery_reviews (
 question_version_id uuid NOT NULL REFERENCES public.question_versions(id),
 file_asset_id uuid NOT NULL REFERENCES public.file_assets(id), role text NOT NULL CHECK(role IN ('PROMPT','EXPLANATION')),
 reviewed_by text NOT NULL CHECK(length(btrim(reviewed_by))>0), note text NOT NULL CHECK(length(btrim(note))>0),
 created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(question_version_id,file_asset_id)
);

ALTER TABLE public.recall_attempts
 ADD COLUMN learning_policy_id text REFERENCES public.learning_link_policies(id),
 ADD COLUMN request_sha256 char(64),
 ADD COLUMN grading_status text CHECK(grading_status IN ('NOT_REQUESTED','NOT_CONFIGURED','QUEUED','RUNNING','COMPLETED','FAILED')),
 ADD COLUMN grading_lease_token uuid, ADD COLUMN grading_lease_expires_at timestamptz,
 ADD COLUMN grading_attempts integer NOT NULL DEFAULT 0, ADD COLUMN grading_error text,
 ADD COLUMN grading_raw_output jsonb,
 ADD CONSTRAINT uq_recall_session_014 UNIQUE(owner_id,session_id,id);
CREATE TABLE public.recall_question_contexts (
 owner_id uuid NOT NULL, session_id uuid NOT NULL, recall_id uuid NOT NULL, question_no integer NOT NULL,
 learning_item_id uuid NOT NULL, question_type text NOT NULL,
 policy_id text NOT NULL REFERENCES public.learning_link_policies(id),
 source_question_version_id uuid REFERENCES public.question_versions(id),
 source_transcription_version_id uuid, source_printed_block_key varchar(64),
 source_snapshot jsonb NOT NULL, rubric jsonb NOT NULL, result jsonb,
 PRIMARY KEY(recall_id,question_no),
 FOREIGN KEY(owner_id,session_id,recall_id) REFERENCES public.recall_attempts(owner_id,session_id,id),
 FOREIGN KEY(recall_id,question_no) REFERENCES public.recall_answers(recall_id,question_no),
 FOREIGN KEY(owner_id,session_id,learning_item_id) REFERENCES public.learning_classification_items(owner_id,session_id,id),
 FOREIGN KEY(owner_id,source_transcription_version_id,source_printed_block_key)
 REFERENCES public.transcription_blocks(owner_id,version_id,block_key),
 CHECK((source_transcription_version_id IS NULL)=(source_printed_block_key IS NULL))
);

CREATE TABLE public.session_review_runs (
 owner_id uuid NOT NULL, session_id uuid NOT NULL, run_id uuid PRIMARY KEY,
 difficulty_policy_id text NOT NULL REFERENCES public.learning_link_policies(id),
 selection_policy_id text NOT NULL REFERENCES public.learning_link_policies(id),
 request_sha256 char(64) NOT NULL, requested_count integer NOT NULL CHECK(requested_count>0),
 provided_count integer NOT NULL CHECK(provided_count>0 AND provided_count<=requested_count),
 requested_difficulty text NOT NULL CHECK(requested_difficulty IN ('EASY','MEDIUM','HARD','UNKNOWN','ALL')),
 scope_snapshot jsonb NOT NULL, shortage_reasons jsonb NOT NULL,
 UNIQUE(owner_id,session_id,run_id),
 FOREIGN KEY(owner_id,session_id) REFERENCES public.learning_sessions(owner_id,id),
 FOREIGN KEY(owner_id,run_id) REFERENCES public.assessment_runs(owner_id,id)
);
CREATE TABLE public.review_item_contexts (
 owner_id uuid NOT NULL, run_id uuid NOT NULL, item_id uuid PRIMARY KEY,
 scope_id uuid NOT NULL REFERENCES question_mapping.review_scopes(id),
 matched_concepts jsonb NOT NULL, requirements_snapshot jsonb NOT NULL,
 difficulty_snapshot jsonb NOT NULL, selection_reason jsonb NOT NULL,
 FOREIGN KEY(owner_id,run_id) REFERENCES public.assessment_runs(owner_id,id),
 FOREIGN KEY(owner_id,item_id) REFERENCES public.assessment_items(owner_id,id),
 FOREIGN KEY(owner_id,run_id,item_id) REFERENCES public.assessment_items(owner_id,run_id,id),
 UNIQUE(owner_id,item_id)
);
CREATE TABLE public.review_item_learning_sources (
 owner_id uuid NOT NULL, session_id uuid NOT NULL, run_id uuid NOT NULL,
 item_id uuid NOT NULL, learning_item_id uuid NOT NULL,
 PRIMARY KEY(item_id,learning_item_id),
 FOREIGN KEY(owner_id,session_id,run_id) REFERENCES public.session_review_runs(owner_id,session_id,run_id),
 FOREIGN KEY(owner_id,item_id) REFERENCES public.review_item_contexts(owner_id,item_id),
 FOREIGN KEY(owner_id,session_id,learning_item_id) REFERENCES public.learning_classification_items(owner_id,session_id,id)
);

DO $acl$ DECLARE t text; BEGIN
 FOREACH t IN ARRAY ARRAY['learning_link_policies','learning_catalog_objectives','learning_catalog_chapters',
 'learning_catalog_subunits','learning_catalog_subunit_knowledge','learning_submission_states',
 'learning_classifications','learning_classification_items','learning_item_evidence','learning_item_objectives',
 'recall_question_contexts','session_review_runs','review_item_contexts','review_item_learning_sources'] LOOP
  EXECUTE format('ALTER TABLE public.%I OWNER TO study_rpg_owner',t);
  EXECUTE format('REVOKE ALL ON public.%I FROM PUBLIC,study_rpg_app',t);
  EXECUTE format('GRANT SELECT ON public.%I TO study_rpg_app',t);
 END LOOP;
 FOREACH t IN ARRAY ARRAY['review_scopes','review_scope_concepts','review_difficulties','asset_delivery_reviews'] LOOP
  EXECUTE format('ALTER TABLE question_mapping.%I OWNER TO study_rpg_owner',t);
  EXECUTE format('REVOKE ALL ON question_mapping.%I FROM PUBLIC,study_rpg_app',t);
  EXECUTE format('GRANT SELECT ON question_mapping.%I TO study_rpg_app',t);
 END LOOP;
END $acl$;
GRANT INSERT ON public.learning_classifications,public.learning_classification_items,public.learning_item_evidence,
 public.learning_item_objectives,public.recall_question_contexts,public.session_review_runs,
 public.review_item_contexts,public.review_item_learning_sources TO study_rpg_app;
GRANT UPDATE(status,raw_output,payload_sha256,errors,completed_at,lease_token,lease_expires_at,attempt_count) ON public.learning_classifications TO study_rpg_app;
GRANT UPDATE(result) ON public.recall_question_contexts TO study_rpg_app;
GRANT INSERT(learning_policy_id,request_sha256,grading_status) ON public.recall_attempts TO study_rpg_app;
GRANT UPDATE(grading_status,grading_lease_token,grading_lease_expires_at,grading_attempts,grading_error,grading_raw_output)
 ON public.recall_attempts TO study_rpg_app;
COMMENT ON TABLE public.learning_classifications IS 'Server-validated submission observations, never a mastery or expert-approval claim. Highest requested version of current transcription wins.';
COMMENT ON TABLE question_mapping.review_scopes IS 'Immutable admin assertion that PRIMARY + REQUIRED coverage is complete. Mapping approval alone is insufficient.';
COMMENT ON TABLE public.session_review_runs IS 'Frozen review-only difficulty/scope provenance. Does not feed EXP or Rating.';
COMMIT;
