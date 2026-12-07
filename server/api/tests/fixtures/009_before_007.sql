-- 009 시험용 최소 스텁: 007·008이 참조하는 001~006의 부모 테이블과 역할만 흉내 낸다 (실제 DB 아님).
-- 007·008 본문은 서버 저장소의 SQL 파일에서 그대로 잘라 실행한다 (run_test.sh).
DO $r$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='study_rpg_owner') THEN CREATE ROLE study_rpg_owner NOLOGIN; END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='study_rpg_app') THEN CREATE ROLE study_rpg_app NOLOGIN; END IF;
END $r$;
CREATE TABLE public.users(id uuid PRIMARY KEY);
CREATE TABLE public.concepts(id uuid PRIMARY KEY DEFAULT gen_random_uuid(), code text UNIQUE, name text);
CREATE TABLE public.file_assets(id uuid PRIMARY KEY, owner_id uuid NOT NULL, status text NOT NULL DEFAULT 'READY',
 mime_type text NOT NULL, page_count integer, UNIQUE(owner_id,id));
CREATE TABLE public.artifact_submissions(id uuid PRIMARY KEY, owner_id uuid NOT NULL, input_method text,
 UNIQUE(owner_id,id));
CREATE TABLE public.submission_files(owner_id uuid NOT NULL, submission_id uuid NOT NULL, file_asset_id uuid NOT NULL,
 file_order integer NOT NULL, selected_pages jsonb NOT NULL, UNIQUE(submission_id,file_asset_id));


-- 008 evidence/recommendation FK test parent.
CREATE TABLE public.questions(id uuid PRIMARY KEY DEFAULT gen_random_uuid());
