-- Mapping tables/outbox. Administrator only, apply once after 011.
BEGIN;
CREATE SCHEMA question_mapping AUTHORIZATION study_rpg_owner;
SET LOCAL search_path=question_mapping,public;

CREATE TABLE IF NOT EXISTS qm_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS qm_units (code TEXT PRIMARY KEY, name TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS qm_knowledge (
 id TEXT PRIMARY KEY, unit_code TEXT NOT NULL REFERENCES qm_units(code),
 standard_code TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS qm_concepts (
 code TEXT PRIMARY KEY, unit_code TEXT NOT NULL REFERENCES qm_units(code),
 name TEXT NOT NULL, namespace TEXT NOT NULL CHECK(namespace IN ('SERVICE','REFERENCE_STAGING')),
 payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS qm_reference_links (
 concept_code TEXT NOT NULL REFERENCES qm_concepts(code),
 knowledge_id TEXT NOT NULL REFERENCES qm_knowledge(id),
 status TEXT NOT NULL CHECK(status IN ('CANDIDATE','CONFIRMED','REJECTED','CATALOG_EDGE')),
 method TEXT NOT NULL, reason TEXT NOT NULL, reviewed_by TEXT,
 PRIMARY KEY(concept_code,knowledge_id));
CREATE TABLE IF NOT EXISTS qm_questions (
 source_key TEXT NOT NULL, version INTEGER NOT NULL CHECK(version>0),
 content_hash TEXT NOT NULL, source_status TEXT NOT NULL, payload TEXT NOT NULL,
 context_payload TEXT NOT NULL, created_at TEXT NOT NULL,
 PRIMARY KEY(source_key,version));
CREATE TABLE IF NOT EXISTS qm_jobs (
 id TEXT PRIMARY KEY, source_key TEXT NOT NULL, version INTEGER NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('NEEDS_INPUT','NEEDS_REVIEW','REVIEWED')),
 policy_version TEXT NOT NULL, dataset_version TEXT NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(source_key,version), FOREIGN KEY(source_key,version) REFERENCES qm_questions(source_key,version));
CREATE TABLE IF NOT EXISTS qm_question_concepts (
 job_id TEXT NOT NULL REFERENCES qm_jobs(id), concept_code TEXT NOT NULL REFERENCES qm_concepts(code),
 role TEXT NOT NULL CHECK(role IN ('PRIMARY','SUPPORTING')),
 status TEXT NOT NULL CHECK(status IN ('CANDIDATE','CONFIRMED','REJECTED')),
 method TEXT NOT NULL, ranking_score REAL NOT NULL CHECK(ranking_score>=0 AND ranking_score<=1),
 evidence TEXT NOT NULL, reviewed_by TEXT, reviewed_at TEXT,
 PRIMARY KEY(job_id,concept_code));
CREATE TABLE IF NOT EXISTS qm_events (
 id TEXT PRIMARY KEY, entity TEXT NOT NULL, event TEXT NOT NULL,
 reviewer TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS qm_unit_hints (
 job_id TEXT PRIMARY KEY REFERENCES qm_jobs(id), unit_code TEXT NOT NULL REFERENCES qm_units(code),
 evidence TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS qm_question_concepts_lookup ON qm_question_concepts(concept_code,status);
CREATE INDEX IF NOT EXISTS qm_reference_lookup ON qm_reference_links(knowledge_id,status);

-- 기존 서버의 신규 문항 버전 저장과 같은 트랜잭션에서 매핑 요청을 남긴다.
-- 관리자 연결로 한 번 설치. module_schema.sql 또는 CLI init 이후 실행.
CREATE TABLE IF NOT EXISTS question_mapping.qm_server_outbox (
 question_version_id TEXT PRIMARY KEY,
 state TEXT NOT NULL DEFAULT 'PENDING' CHECK(state IN ('PENDING','DONE','FAILED')),
 attempts INTEGER NOT NULL DEFAULT 0,
 last_error TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 processed_at TIMESTAMPTZ
);

CREATE OR REPLACE FUNCTION question_mapping.enqueue_question_version()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 INSERT INTO question_mapping.qm_server_outbox(question_version_id)
 VALUES(NEW.id::text) ON CONFLICT DO NOTHING;
 RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS enqueue_concept_mapping ON public.question_versions;
CREATE TRIGGER enqueue_concept_mapping AFTER INSERT ON public.question_versions
FOR EACH ROW EXECUTE FUNCTION question_mapping.enqueue_question_version();

-- 설치 이전 문항도 한 번 수집. 원래 공개 상태와 버전은 worker가 보존한다.
INSERT INTO question_mapping.qm_server_outbox(question_version_id)
SELECT id::text FROM public.question_versions ON CONFLICT DO NOTHING;

-- 기존 importer의 DB 역할에 따라 qm_server_outbox INSERT 권한이 필요하다.
-- 실제 워커 역할에는 outbox SELECT/UPDATE 및 매핑 스키마 쓰기 권한을 부여한다.
-- 승인·검수 API의 권한은 기존 관리자 인증 체계를 사용한다.

-- 1) 기존 public 스키마와 별도 question_mapping 스키마를 연결하는 조회 뷰.
-- 2) 연결 DB에 CLI init/bootstrap을 먼저 실행해야 합니다.
-- 3) 읽기 전용 뷰이며 기존 문항/개념/공개 상태를 변경하지 않습니다.
CREATE OR REPLACE VIEW question_mapping.server_confirmed_question_concepts AS
SELECT q.id AS question_id, v.id AS question_version_id,
       q.source_key, v.version_no, cc.concept_code,
       c.id AS existing_service_concept_id,
       k.standard_code, k.id AS knowledge_id
FROM public.questions q
JOIN public.question_versions v ON v.question_id=q.id
JOIN question_mapping.qm_jobs j ON j.source_key=q.source_key AND j.version=v.version_no
JOIN question_mapping.qm_question_concepts cc ON cc.job_id=j.id AND cc.status='CONFIRMED'
JOIN question_mapping.qm_reference_links r ON r.concept_code=cc.concept_code
 AND r.status IN ('CONFIRMED','CATALOG_EDGE')
JOIN question_mapping.qm_knowledge k ON k.id=r.knowledge_id
LEFT JOIN public.concepts c ON c.code=cc.concept_code
WHERE q.status='ACTIVE' AND v.delivery_ready
 AND v.version_no=(SELECT max(v2.version_no) FROM public.question_versions v2 WHERE v2.question_id=q.id);

DO $$ DECLARE t text; BEGIN
 FOR t IN SELECT tablename FROM pg_tables WHERE schemaname='question_mapping' LOOP
  EXECUTE format('ALTER TABLE question_mapping.%I OWNER TO study_rpg_owner',t);
  EXECUTE format('REVOKE ALL ON question_mapping.%I FROM PUBLIC,study_rpg_app',t);
  EXECUTE format('GRANT SELECT ON question_mapping.%I TO study_rpg_app',t);
 END LOOP;
END $$;
ALTER FUNCTION question_mapping.enqueue_question_version() OWNER TO study_rpg_owner;
REVOKE ALL ON FUNCTION question_mapping.enqueue_question_version() FROM PUBLIC,study_rpg_app;
REVOKE ALL ON SCHEMA question_mapping FROM PUBLIC,study_rpg_app;
GRANT USAGE ON SCHEMA question_mapping TO study_rpg_app;
GRANT SELECT ON question_mapping.server_confirmed_question_concepts TO study_rpg_app;
COMMIT;
