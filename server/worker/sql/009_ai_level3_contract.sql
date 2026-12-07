-- 009_ai_level3_contract.sql (integration 009 v2 기반, 문항별 시도 식별 및 권한 보완)
-- 목적: AI 채점 모듈(study-stronger-ai, 계약 AI_20261027)의 결과를 저장할 수 있게 007·008 저장 구조를 넓힌다.
--
--   1) 3단계 루브릭(LEVEL_3): 총점 0~4, 항목 0~2, normalizedScore = 총점/4, 등급 4=A·2~3=B·0~1=C
--      등급 상한은 FINAL_ANSWER_CAP 하나뿐(총점 4인데 최종 답 오답 → B). 그 밖의 등급·점수 불일치는 거부.
--      항목 점수의 합(총점에 들어가는 2개) = 총점, 항목 수준과 점수 일치 → 지연 제약 트리거로 검사(커밋 시점).
--   2) 문항별 결과 여러 개 + 재시도: 한 평가 작업(job)이 문항마다 결과 1개, 다시 시도하면 attempt_no+1.
--      AI 평가 작업은 전사 버전을 고정한다. 그래야 재시도 중에도 item_index가 같은 문항을 가리킨다.
--      007의 evaluation_results.job_id UNIQUE를 (job_id, item_index, attempt_no) 고유로 바꾼다 (기존 계약 행은 job_id 고유 유지).
--      008의 evaluation_job_outcomes.job_id UNIQUE도 같은 키로 바꾼다.
--   3) 오류 종류 NOTATION 추가
--   4) 전사 줄의 역할(role)·근거·위치(bbox), 학생 확인 항목(checkItems)·최종 답 선택(finalSelection) 저장
--   5) 평가의 문항 번호(item_index·item_label)·피드백 3줄 요약·적용 규칙·확인 필요 사유·방법 범위·대표 개념
--   6) 정답 입력은 10/28 팀 결정으로 제외. 운영 어댑터 호출은 answer_keys=None.
-- 기존 LEGACY_007 / W4_20261026 행은 그대로 유효하다. 새 결과는 contract_version='AI_20261027' 로 저장한다.
--
-- 시험: integration 저장소 test/run_test.sh — 실제 007·008 DDL(해당 부분)을 그대로 실행한 위에 009를 적용해 정상/거부 사례를 넣는다.
--       ⚠️ 그 스크립트는 접속한 서버에서 시험용 DB를 지우고 다시 만든다. 로컬 PostgreSQL에서만 실행할 것 (스크립트가 막음).
-- 사전에 DB와 파일 저장소를 백업하고, 실제 008 구조·권한과 별도 시험 DB를 확인한다.

BEGIN;
SET LOCAL search_path = pg_catalog, public;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';

DO $preflight$
BEGIN
 IF to_regclass('public.evaluation_results') IS NULL
    OR to_regclass('public.evaluation_job_outcomes') IS NULL
    OR to_regclass('public.transcription_versions') IS NULL THEN
  RAISE EXCEPTION 'MISSING_008_TABLE: inspect the existing schema before applying 009';
 END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='study_rpg_owner')
    OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='study_rpg_app') THEN
  RAISE EXCEPTION 'MISSING_008_ROLES: verify study_rpg_owner and study_rpg_app';
 END IF;
 IF (SELECT count(*) FROM pg_constraint WHERE conrelid='public.evaluation_results'::regclass
     AND contype='u' AND pg_get_constraintdef(oid)='UNIQUE (job_id)') <> 1
    OR (SELECT count(*) FROM pg_constraint WHERE conrelid='public.evaluation_job_outcomes'::regclass
        AND contype='u' AND pg_get_constraintdef(oid)='UNIQUE (job_id)') <> 1 THEN
  RAISE EXCEPTION 'UNEXPECTED_008_JOB_CONSTRAINT: inspect the schema before applying 009';
 END IF;
 IF EXISTS (SELECT 1 FROM public.evaluation_job_outcomes o
            JOIN public.evaluation_results e ON e.owner_id=o.owner_id AND e.id=o.result_id
            WHERE o.status='COMPLETED' AND (e.job_id IS DISTINCT FROM o.job_id
                                             OR e.submission_id IS DISTINCT FROM o.submission_id)) THEN
  RAISE EXCEPTION 'EXISTING_OUTCOME_MISMATCH: inspect legacy result links before applying 009';
 END IF;
END $preflight$;

-- 1. 전사 ---------------------------------------------------------------
ALTER TABLE public.transcription_blocks
 ADD COLUMN role varchar(16) CHECK(role IS NULL OR role IN ('ATTEMPT','SELF_MARK','CORRECTION')),
 ADD COLUMN role_evidence text,
 ADD COLUMN bbox jsonb CHECK(bbox IS NULL OR (jsonb_typeof(bbox)='array' AND jsonb_array_length(bbox)=4));

ALTER TABLE public.transcription_versions
 ADD COLUMN check_items jsonb NOT NULL DEFAULT '[]'
  CHECK(jsonb_typeof(check_items)='array' AND jsonb_array_length(check_items)<=3),
 ADD COLUMN final_selection jsonb NOT NULL DEFAULT '[]'
  CHECK(jsonb_typeof(final_selection)='array');

-- 전사 ID만으로는 학생 수정 전/후 버전을 구분할 수 없다. 기존 작업은 NULL로 보존한다.
ALTER TABLE public.transcription_versions ADD CONSTRAINT uq_transcription_version_ref_009
 UNIQUE(owner_id,submission_id,transcription_id,id);
ALTER TABLE public.processing_jobs ADD COLUMN transcription_version_id uuid;
ALTER TABLE public.processing_jobs ADD CONSTRAINT ck_eval_job_version_009
 CHECK(transcription_version_id IS NULL OR (job_kind='EVALUATION' AND transcription_id IS NOT NULL));
ALTER TABLE public.processing_jobs ADD CONSTRAINT fk_job_transcription_version_009
 FOREIGN KEY(owner_id,submission_id,transcription_id,transcription_version_id)
 REFERENCES public.transcription_versions(owner_id,submission_id,transcription_id,id);

-- 2. 정답 입력 제외 (10/28 팀 결정 D4). 운영 평가에는 answer_keys=None.

-- 3. 평가 결과 ------------------------------------------------------------
ALTER TABLE public.evaluation_results
 ADD COLUMN item_index integer CHECK(item_index IS NULL OR item_index>=0),
 ADD COLUMN item_label text,
 ADD COLUMN attempt_no integer NOT NULL DEFAULT 1 CHECK(attempt_no>0),
 ADD COLUMN feedback_summary jsonb CHECK(feedback_summary IS NULL OR jsonb_typeof(feedback_summary)='object'),
 ADD COLUMN applied_rules jsonb NOT NULL DEFAULT '[]' CHECK(jsonb_typeof(applied_rules)='array'),
 ADD COLUMN review_reasons jsonb NOT NULL DEFAULT '[]' CHECK(jsonb_typeof(review_reasons)='array'),
 ADD COLUMN method_scope varchar(32)
  CHECK(method_scope IS NULL OR method_scope IN ('IN_CURRICULUM','PRIOR_COURSE','OUT_OF_CURRICULUM','AREA_FORMULA')),
 ADD COLUMN main_concept_id uuid REFERENCES public.concepts(id);

-- 3-1. 007의 job_id UNIQUE → 기존 계약은 job_id 고유 유지, AI_20261027은 (job, 문항, 시도) 고유
DO $u$ DECLARE r record; BEGIN
 FOR r IN SELECT conname FROM pg_constraint
          WHERE conrelid='public.evaluation_results'::regclass AND contype='u'
            AND pg_get_constraintdef(oid)='UNIQUE (job_id)' LOOP
  EXECUTE format('ALTER TABLE public.evaluation_results DROP CONSTRAINT %I', r.conname);
 END LOOP;
END $u$;
CREATE UNIQUE INDEX uq_eval_job_legacy_009 ON public.evaluation_results(job_id)
 WHERE contract_version<>'AI_20261027';
CREATE UNIQUE INDEX uq_eval_job_item_attempt_009 ON public.evaluation_results(job_id,item_index,attempt_no)
 WHERE contract_version='AI_20261027';
-- 성공한 outcome이 같은 제출·작업·문항·시도의 결과를 가리키도록 복합 FK의 대상 키를 준비한다.
ALTER TABLE public.evaluation_results ADD CONSTRAINT uq_eval_attempt_ref_009
 UNIQUE(owner_id,submission_id,job_id,item_index,attempt_no,id);

-- 3-2. 계약별 검사
ALTER TABLE public.evaluation_results DROP CONSTRAINT ck_eval_contract_008;
ALTER TABLE public.evaluation_results ADD CONSTRAINT ck_eval_contract_009 CHECK(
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
   AND method IS NOT NULL AND method IN ('llm','rule') AND evaluator_version IS NOT NULL AND rubric_version IS NOT NULL) OR
  (contract_version='AI_20261027' AND api_payload IS NOT NULL AND jsonb_typeof(api_payload)='object'
   AND transcription_version_id IS NOT NULL AND transcription_id IS NOT NULL
   AND item_index IS NOT NULL
   AND status IN ('VALID','NEEDS_REVIEW') AND score_scale='LEVEL_3'
   AND score_value IS NOT NULL AND score_value IN (0,1,2,3,4)
   AND grade IS NOT NULL AND grade_capped IS NOT NULL
   -- 등급: 상한이 없으면 총점 그대로(4=A, 2~3=B, 0~1=C). 상한(grade_capped)은 FINAL_ANSWER_CAP뿐 → 총점 4, 등급 B
   AND ((NOT grade_capped AND grade = CASE WHEN score_value=4 THEN 'A' WHEN score_value>=2 THEN 'B' ELSE 'C' END)
        OR (grade_capped AND score_value=4 AND grade='B' AND applied_rules ? 'FINAL_ANSWER_CAP'))
   AND normalized_score IS NOT NULL AND normalized_score = round(score_value/4,5)
   AND feedback_text IS NOT NULL AND next_direction IS NOT NULL AND feedback_summary IS NOT NULL
   AND feedback_summary ? 'strength' AND feedback_summary ? 'nextAction'
   AND method IS NOT NULL AND method='llm' AND evaluator_version IS NOT NULL AND rubric_version IS NOT NULL));

-- 3-3. 항목 점수: 1~5 → 0~5 (LEVEL_3 항목 0~2는 아래 트리거가 검사)
DO $c$ DECLARE r record; BEGIN
 FOR r IN SELECT conname FROM pg_constraint
          WHERE conrelid='public.evaluation_criteria'::regclass AND contype='c'
            AND pg_get_constraintdef(oid) LIKE '%score >= 1%' LOOP
  EXECUTE format('ALTER TABLE public.evaluation_criteria DROP CONSTRAINT %I', r.conname);
 END LOOP;
END $c$;
ALTER TABLE public.evaluation_criteria ADD CONSTRAINT ck_criteria_score_009 CHECK(score BETWEEN 0 AND 5);

-- 3-4. LEVEL_3 결과와 항목의 일관성 (커밋 시점에 검사 → 결과·항목을 한 트랜잭션에서 넣으면 됨)
--   항목 점수 0~2, 수준↔점수(충족 2 · 부분충족 1 · 미충족 0), 총점에 들어가는 항목(in_overall)은 정확히 2개이고 합 = 총점
CREATE FUNCTION public.check_level3_consistency() RETURNS trigger LANGUAGE plpgsql
 SET search_path=pg_catalog,public AS $fn$
DECLARE eid uuid; r record; n integer; s integer; bad integer;
BEGIN
 IF TG_TABLE_NAME='evaluation_results' THEN eid := NEW.id;
 ELSIF TG_OP='DELETE' THEN eid := OLD.evaluation_id;
 ELSE eid := NEW.evaluation_id;
 END IF;
 SELECT id,score_value,contract_version INTO r FROM public.evaluation_results WHERE id=eid;
 IF NOT FOUND OR r.contract_version<>'AI_20261027' THEN RETURN NULL; END IF;
 SELECT count(*) FILTER(WHERE in_overall), COALESCE(sum(score) FILTER(WHERE in_overall),0),
        count(*) FILTER(WHERE score NOT BETWEEN 0 AND 2
                           OR score <> CASE level WHEN '충족' THEN 2 WHEN '부분충족' THEN 1 ELSE 0 END)
   INTO n,s,bad FROM public.evaluation_criteria WHERE evaluation_id=eid;
 IF bad>0 THEN RAISE EXCEPTION 'LEVEL3_CRITERION_INVALID: evaluation %', eid USING ERRCODE='check_violation'; END IF;
 IF n<>2 OR s<>r.score_value THEN
  RAISE EXCEPTION 'LEVEL3_TOTAL_MISMATCH: evaluation % (in_overall %, sum %, score %)', eid, n, s, r.score_value
   USING ERRCODE='check_violation';
 END IF;
 RETURN NULL;
END $fn$;
CREATE CONSTRAINT TRIGGER trg_level3_result_009 AFTER INSERT OR UPDATE ON public.evaluation_results
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.check_level3_consistency();
CREATE CONSTRAINT TRIGGER trg_level3_criteria_009 AFTER INSERT OR UPDATE OR DELETE ON public.evaluation_criteria
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.check_level3_consistency();

-- 4. 오류 종류 NOTATION 추가 -------------------------------------------------
DO $e$ DECLARE r record; BEGIN
 FOR r IN SELECT conname FROM pg_constraint
          WHERE conrelid='public.evaluation_errors'::regclass AND contype='c'
            AND pg_get_constraintdef(oid) LIKE '%CALCULATION_ERROR%' LOOP
  EXECUTE format('ALTER TABLE public.evaluation_errors DROP CONSTRAINT %I', r.conname);
 END LOOP;
END $e$;
ALTER TABLE public.evaluation_errors ADD CONSTRAINT ck_error_type_009
 CHECK(error_type IN ('CALCULATION_ERROR','CONCEPT_ERROR','REASONING_ERROR','NOTATION','OTHER'));

-- 5. 작업 결과 기록(008 evaluation_job_outcomes): 작업 1개 → 문항별·시도별 결과 N개 ----------------
DO $o$ DECLARE r record; BEGIN
 FOR r IN SELECT conname FROM pg_constraint
          WHERE conrelid='public.evaluation_job_outcomes'::regclass AND contype='u'
            AND pg_get_constraintdef(oid)='UNIQUE (job_id)' LOOP
  EXECUTE format('ALTER TABLE public.evaluation_job_outcomes DROP CONSTRAINT %I', r.conname);
 END LOOP;
END $o$;
ALTER TABLE public.evaluation_job_outcomes
 ADD COLUMN item_index integer CHECK(item_index IS NULL OR item_index>=0),
 ADD COLUMN attempt_no integer NOT NULL DEFAULT 1 CHECK(attempt_no>0);
-- 기존 행(item_index NULL)은 작업당 1개 그대로, 새 행은 (작업, 문항, 시도)당 1개
CREATE UNIQUE INDEX uq_eval_outcome_job_item_attempt_009
 ON public.evaluation_job_outcomes(job_id, coalesce(item_index,-1), attempt_no);
-- 기존 W4 행은 item_index가 NULL이므로 유지한다. 새 문항의 성공 결과는 같은 시도의 결과만 참조한다.
ALTER TABLE public.evaluation_job_outcomes ADD CONSTRAINT fk_eval_outcome_attempt_009
 FOREIGN KEY(owner_id,submission_id,job_id,item_index,attempt_no,result_id)
 REFERENCES public.evaluation_results(owner_id,submission_id,job_id,item_index,attempt_no,id);
-- MATCH SIMPLE FK는 item_index가 NULL이면 검사를 건너뛴다. 새 AI 결과의 NULL 우회를 막고
-- 기존 W4 결과도 같은 제출·작업에 속하도록 검증한다.
CREATE FUNCTION public.check_eval_outcome_attempt_009() RETURNS trigger LANGUAGE plpgsql
 SET search_path=pg_catalog,public AS $fn$
DECLARE result_row record;
BEGIN
 IF NEW.status<>'COMPLETED' THEN RETURN NEW; END IF;
 SELECT contract_version,submission_id,job_id,item_index,attempt_no INTO result_row
  FROM public.evaluation_results WHERE owner_id=NEW.owner_id AND id=NEW.result_id;
 IF NOT FOUND OR result_row.submission_id IS DISTINCT FROM NEW.submission_id
    OR result_row.job_id IS DISTINCT FROM NEW.job_id THEN
  RAISE EXCEPTION 'OUTCOME_RESULT_MISMATCH: result must belong to the same submission and job'
   USING ERRCODE='check_violation';
 END IF;
 IF result_row.contract_version='AI_20261027' THEN
  IF NEW.item_index IS DISTINCT FROM result_row.item_index OR NEW.attempt_no<>result_row.attempt_no THEN
   RAISE EXCEPTION 'OUTCOME_ATTEMPT_MISMATCH: AI outcome must match item and attempt'
    USING ERRCODE='check_violation';
  END IF;
 ELSIF NEW.item_index IS NOT NULL OR NEW.attempt_no<>1 THEN
  RAISE EXCEPTION 'LEGACY_OUTCOME_MISMATCH: legacy outcome has no item index'
   USING ERRCODE='check_violation';
 END IF;
 RETURN NEW;
END $fn$;
CREATE TRIGGER trg_eval_outcome_attempt_009 BEFORE INSERT OR UPDATE ON public.evaluation_job_outcomes
 FOR EACH ROW EXECUTE FUNCTION public.check_eval_outcome_attempt_009();

ALTER FUNCTION public.check_level3_consistency() OWNER TO study_rpg_owner;
REVOKE ALL ON FUNCTION public.check_level3_consistency() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.check_level3_consistency() TO study_rpg_app;
ALTER FUNCTION public.check_eval_outcome_attempt_009() OWNER TO study_rpg_owner;
REVOKE ALL ON FUNCTION public.check_eval_outcome_attempt_009() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.check_eval_outcome_attempt_009() TO study_rpg_app;

COMMIT;
