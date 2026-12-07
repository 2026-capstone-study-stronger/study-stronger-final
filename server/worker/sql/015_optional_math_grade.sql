-- 015: apply ONCE as migration administrator after 013 (independent of 014).
-- Optional, self-reported latest math result; never convert between grade scales.
BEGIN;
SET LOCAL search_path = pg_catalog, public;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';
DO $$ BEGIN
  IF to_regclass('public.auth_sessions') IS NULL THEN
    RAISE EXCEPTION 'MISSING_013';
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.columns
             WHERE table_schema='public' AND table_name='users' AND column_name='math_grade') THEN
    RAISE EXCEPTION 'ALREADY_APPLIED_015';
  END IF;
END $$;

ALTER TABLE public.users
  ADD COLUMN math_grade smallint,
  ADD COLUMN math_grade_scale smallint,
  ADD COLUMN math_exam_type varchar(16),
  ADD COLUMN math_exam_date date,
  ADD CONSTRAINT ck_users_math_grade CHECK (
    (math_grade IS NULL AND math_grade_scale IS NULL
      AND math_exam_type IS NULL AND math_exam_date IS NULL)
    OR
    (math_grade IS NOT NULL AND math_grade_scale IS NOT NULL AND math_exam_type IS NOT NULL
      AND math_grade_scale IN (5, 9) AND math_grade BETWEEN 1 AND math_grade_scale
      AND (math_exam_type='SCHOOL' OR (math_exam_type IN ('MOCK', 'CSAT') AND math_grade_scale=9)))
  );

COMMENT ON COLUMN public.users.math_grade IS 'Optional self-reported math grade, 1 is highest. NULL means not provided, never a default grade or inferred mastery.';
COMMENT ON COLUMN public.users.math_grade_scale IS 'Original scale: 5 or 9. Required with a grade; no automatic conversion.';
COMMENT ON COLUMN public.users.math_exam_type IS 'SCHOOL (5/9), MOCK (9), CSAT (9). Required with a grade.';
COMMENT ON COLUMN public.users.math_exam_date IS 'Optional exam date for the reported result. NULL when unknown or no grade is provided.';

GRANT INSERT(math_grade, math_grade_scale, math_exam_type, math_exam_date),
      UPDATE(math_grade, math_grade_scale, math_exam_type, math_exam_date)
  ON public.users TO study_rpg_app;
COMMIT;
