-- Renamed from 015_detailed_feedback.sql; skip when feedback_results already exists.
-- 013 이후 적용 (014는 진행 중인 학습 연결 작업에 예약). 이미 저장된 전사·평가·점수는 변경하지 않는다.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='30s';
CREATE UNIQUE INDEX uq_evaluation_feedback_item_015 ON public.evaluation_results(owner_id,id,item_index);
CREATE TABLE public.feedback_results (
 id uuid PRIMARY KEY,
 owner_id uuid NOT NULL,
 evaluation_id uuid NOT NULL,
 item_index integer NOT NULL CHECK(item_index>=0),
 version integer NOT NULL DEFAULT 1 CHECK(version>=1),
 contract_version varchar(32) NOT NULL CHECK(contract_version='FEEDBACK_20261101'),
 status varchar(16) NOT NULL CHECK(status IN ('COMPLETED','SKIPPED','FAILED')),
 needs_review boolean NOT NULL DEFAULT false,
 payload jsonb,
 ai_mode varchar(8) CHECK(ai_mode IN ('mock','live')),
 payload_sha256 char(64) NOT NULL CHECK(payload_sha256 ~ '^[0-9a-f]{64}$'),
 error_code varchar(32),
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(owner_id,evaluation_id,version),
 FOREIGN KEY(owner_id,evaluation_id,item_index) REFERENCES public.evaluation_results(owner_id,id,item_index),
 CHECK((status='COMPLETED')=(payload IS NOT NULL)),
 CHECK(payload IS NULL OR (jsonb_typeof(payload)='object'
   AND payload ?& ARRAY['contractVersion','itemIndex','needsReview']
   AND jsonb_typeof(payload->'contractVersion')='string'
   AND jsonb_typeof(payload->'itemIndex')='number'
   AND jsonb_typeof(payload->'needsReview')='boolean'
   AND payload->>'contractVersion'='FEEDBACK_20261101'
   AND payload->>'itemIndex'=item_index::text
   AND payload->>'needsReview'=needs_review::text)),
 CHECK(status='COMPLETED' OR (NOT needs_review AND ai_mode IS NULL)),
 CHECK((status='COMPLETED')=(ai_mode IS NOT NULL)),
 CHECK((status='FAILED' AND error_code='FEEDBACK_UNAVAILABLE') OR (status<>'FAILED' AND error_code IS NULL))
);
ALTER TABLE public.feedback_results OWNER TO study_rpg_owner;
REVOKE ALL ON public.feedback_results FROM PUBLIC,study_rpg_app;
GRANT SELECT,INSERT ON public.feedback_results TO study_rpg_app;
COMMIT;
