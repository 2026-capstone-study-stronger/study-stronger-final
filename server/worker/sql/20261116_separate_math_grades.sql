-- Apply ONCE as migration administrator after 013. Compatible with optional-grade 015.
-- Independent of detailed-feedback 015/016, learning 014 and BKT 017/018.
BEGIN;
SET LOCAL search_path = pg_catalog, public;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';
DO $$ BEGIN
  IF to_regclass('public.auth_sessions') IS NULL THEN
    RAISE EXCEPTION 'MISSING_013';
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public'
             AND table_name='users' AND column_name='school_math_grade') THEN
    RAISE EXCEPTION 'ALREADY_APPLIED_20261116_SEPARATE_MATH_GRADES';
  END IF;
END $$;

-- Existing 015 installations retain these columns and their original check.
ALTER TABLE public.users
  ADD COLUMN IF NOT EXISTS math_grade smallint,
  ADD COLUMN IF NOT EXISTS math_grade_scale smallint,
  ADD COLUMN IF NOT EXISTS math_exam_type varchar(16),
  ADD COLUMN IF NOT EXISTS math_exam_date date;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='public.users'::regclass
                 AND conname='ck_users_math_grade') THEN
    ALTER TABLE public.users ADD CONSTRAINT ck_users_math_grade CHECK (
      (math_grade IS NULL AND math_grade_scale IS NULL AND math_exam_type IS NULL AND math_exam_date IS NULL)
      OR (math_grade IS NOT NULL AND math_grade_scale IS NOT NULL AND math_exam_type IS NOT NULL
          AND math_grade_scale IN (5,9) AND math_grade BETWEEN 1 AND math_grade_scale
          AND (math_exam_type='SCHOOL' OR (math_exam_type IN ('MOCK','CSAT') AND math_grade_scale=9))));
  END IF;
END $$;

ALTER TABLE public.users
  ADD COLUMN school_math_grade smallint,
  ADD COLUMN school_math_grade_scale smallint,
  ADD COLUMN school_math_exam_date date,
  ADD CONSTRAINT ck_users_school_math_grade CHECK (
    (school_math_grade IS NULL AND school_math_grade_scale IS NULL AND school_math_exam_date IS NULL)
    OR (school_math_grade IS NOT NULL AND school_math_grade_scale IS NOT NULL
        AND school_math_grade_scale IN (5,9) AND school_math_grade BETWEEN 1 AND school_math_grade_scale));

-- Only this exam's existing result is copied; no inferred grades or scale conversion.
UPDATE public.users SET school_math_grade=math_grade, school_math_grade_scale=math_grade_scale, school_math_exam_date=math_exam_date
 WHERE math_exam_type='SCHOOL' AND math_grade IS NOT NULL;
COMMENT ON COLUMN public.users.school_math_grade IS 'Latest optional self-reported SCHOOL math grade; NULL means not provided. Independent of other exam types.';

ALTER TABLE public.users
  ADD COLUMN mock_math_grade smallint,
  ADD COLUMN mock_math_grade_scale smallint,
  ADD COLUMN mock_math_exam_date date,
  ADD CONSTRAINT ck_users_mock_math_grade CHECK (
    (mock_math_grade IS NULL AND mock_math_grade_scale IS NULL AND mock_math_exam_date IS NULL)
    OR (mock_math_grade IS NOT NULL AND mock_math_grade_scale IS NOT NULL
        AND mock_math_grade_scale =9 AND mock_math_grade BETWEEN 1 AND mock_math_grade_scale));

-- Only this exam's existing result is copied; no inferred grades or scale conversion.
UPDATE public.users SET mock_math_grade=math_grade, mock_math_grade_scale=math_grade_scale, mock_math_exam_date=math_exam_date
 WHERE math_exam_type='MOCK' AND math_grade IS NOT NULL;
COMMENT ON COLUMN public.users.mock_math_grade IS 'Latest optional self-reported MOCK math grade; NULL means not provided. Independent of other exam types.';

ALTER TABLE public.users
  ADD COLUMN csat_math_grade smallint,
  ADD COLUMN csat_math_grade_scale smallint,
  ADD COLUMN csat_math_exam_date date,
  ADD CONSTRAINT ck_users_csat_math_grade CHECK (
    (csat_math_grade IS NULL AND csat_math_grade_scale IS NULL AND csat_math_exam_date IS NULL)
    OR (csat_math_grade IS NOT NULL AND csat_math_grade_scale IS NOT NULL
        AND csat_math_grade_scale =9 AND csat_math_grade BETWEEN 1 AND csat_math_grade_scale));

-- Only this exam's existing result is copied; no inferred grades or scale conversion.
UPDATE public.users SET csat_math_grade=math_grade, csat_math_grade_scale=math_grade_scale, csat_math_exam_date=math_exam_date
 WHERE math_exam_type='CSAT' AND math_grade IS NOT NULL;
COMMENT ON COLUMN public.users.csat_math_grade IS 'Latest optional self-reported CSAT math grade; NULL means not provided. Independent of other exam types.';

GRANT INSERT(math_grade,math_grade_scale,math_exam_type,math_exam_date,school_math_grade,school_math_grade_scale,school_math_exam_date,mock_math_grade,mock_math_grade_scale,mock_math_exam_date,csat_math_grade,csat_math_grade_scale,csat_math_exam_date),
      UPDATE(math_grade,math_grade_scale,math_exam_type,math_exam_date,school_math_grade,school_math_grade_scale,school_math_exam_date,mock_math_grade,mock_math_grade_scale,mock_math_exam_date,csat_math_grade,csat_math_grade_scale,csat_math_exam_date)
  ON public.users TO study_rpg_app;
COMMIT;
