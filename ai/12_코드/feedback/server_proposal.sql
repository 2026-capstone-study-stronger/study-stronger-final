-- 첨삭 결과 저장 제안 (11/02, 대경 → 승준 검토용, 아직 서버에 적용하지 않음)
-- 호출 시점: 워커가 평가 결과(02)를 저장한 직후 worker_adapter.run_feedback(...) → 문항별 07을 이 표에 저장.
-- 첨삭 실패는 평가에 영향을 주지 않는다 (평가는 이미 저장됨). 다시 만들면 version을 올려 새 행으로.
CREATE TABLE public.feedback_results (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL,
  evaluation_id uuid NOT NULL,                 -- public.evaluation_results(id)
  item_index integer NOT NULL CHECK (item_index >= 0),
  version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
  contract_version varchar(32) NOT NULL,       -- 'FEEDBACK_20261101'
  status varchar(16) NOT NULL CHECK (status IN ('COMPLETED','SKIPPED','FAILED')),
  needs_review boolean NOT NULL DEFAULT false, -- 앱: '선생님 확인 중' 표시
  payload jsonb,                               -- 07_feedback_result (SKIPPED/FAILED면 NULL)
  ai_mode varchar(8),                          -- live / mock
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (evaluation_id, item_index, version),
  FOREIGN KEY (owner_id, evaluation_id) REFERENCES public.evaluation_results(owner_id, id)
);
-- 앱 조회: 최신 version 한 건. 학생 본인 것만 (기존 owner_id 정책과 같게).
