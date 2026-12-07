"""Real PostgreSQL tests for atomic queue claims and evaluation capacity.

TEST_WORKER_DB_DSN must point to an isolated test PostgreSQL administrator.
The suite creates and drops its own randomly named worker_claim_test_* database.
No real AI calls or application credentials are used.
"""
import os
import unittest
from types import SimpleNamespace
from uuid import uuid4

from test_worker_latency import load_worker


@unittest.skipUnless(os.environ.get('TEST_WORKER_DB_DSN'),'isolated TEST_WORKER_DB_DSN required')
class QueueClaimDBTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg
        from psycopg import sql
        from psycopg.rows import dict_row
        cls.sql=sql
        cls.admin=psycopg.connect(os.environ['TEST_WORKER_DB_DSN'],autocommit=True)
        cls.db_name='worker_claim_test_'+uuid4().hex
        cls.admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(cls.db_name)))
        cls.c1=psycopg.connect(os.environ['TEST_WORKER_DB_DSN'],dbname=cls.db_name,autocommit=True,row_factory=dict_row)
        cls.c2=psycopg.connect(os.environ['TEST_WORKER_DB_DSN'],dbname=cls.db_name,autocommit=True,row_factory=dict_row)
        cls.c1.execute('''CREATE TABLE public.processing_jobs (
            id uuid PRIMARY KEY,owner_id uuid NOT NULL,pipeline_version text NOT NULL,
            job_kind text NOT NULL DEFAULT 'TRANSCRIPTION',status text NOT NULL,
            attempt_count integer NOT NULL DEFAULT 0,lease_token uuid,lease_expires_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),started_at timestamptz,updated_at timestamptz NOT NULL DEFAULT now());
            CREATE INDEX queue_candidates ON public.processing_jobs(created_at,id)
                WHERE status IN ('QUEUED','RUNNING');''')
        cls.role_name='worker_claim_role_'+uuid4().hex
        cls.admin.execute(sql.SQL('CREATE ROLE {}').format(sql.Identifier(cls.role_name)))
        cls.c1.execute(sql.SQL('GRANT SELECT, UPDATE(status,attempt_count,lease_token,lease_expires_at,started_at,updated_at) '
                              'ON public.processing_jobs TO {}').format(sql.Identifier(cls.role_name)))

    @classmethod
    def tearDownClass(cls):
        cls.c1.close();cls.c2.close()
        # Only this suite's explicitly created test database is eligible for cleanup.
        if not cls.db_name.startswith('worker_claim_test_'):
            raise RuntimeError('unexpected test database name')
        cls.admin.execute(cls.sql.SQL('DROP DATABASE {}').format(cls.sql.Identifier(cls.db_name)))
        cls.admin.execute(cls.sql.SQL('DROP ROLE {}').format(cls.sql.Identifier(cls.role_name)))
        cls.admin.close()

    def setUp(self):
        self.c1.execute('TRUNCATE public.processing_jobs')
        self.worker=load_worker()
        self.settings=SimpleNamespace(lease_seconds=300,transcription_jobs=2)

    def insert(self,*,status='QUEUED',age=0,pipeline='AI_20261027',expired=False,attempts=0,kind='TRANSCRIPTION'):
        job,owner,token=uuid4(),uuid4(),uuid4()
        self.c1.execute('''INSERT INTO public.processing_jobs
            (id,owner_id,pipeline_version,job_kind,status,attempt_count,lease_token,lease_expires_at,created_at,started_at)
            VALUES(%s,%s,%s,%s,%s,%s,%s,clock_timestamp()+(%s*interval '1 second'),
                   clock_timestamp()-(%s*interval '1 second'),
                   CASE WHEN %s THEN clock_timestamp()-interval '10 minutes' ELSE NULL END)''',
            (job,owner,pipeline,kind,status,attempts,token,-1 if expired else 1000,age,status=='RUNNING'))
        return job,owner,token

    def test_fifo_claim_preserves_owner_sets_lease_and_increments_attempt(self):
        old=self.insert(age=60)
        self.insert(age=30)
        result=self.worker.claim_next(self.c1,self.settings)
        self.assertEqual((result['id'],result['owner_id']),(old[0],old[1]))
        self.assertEqual((result['status'],result['attempt_count']),('RUNNING',1))
        self.assertNotEqual(result['lease_token'],old[2])
        self.assertGreater(result['lease_expires_at'],result['claimed_at'])
        self.assertIsNotNone(result['started_at'])

    def test_active_leases_other_pipelines_and_terminal_jobs_are_not_claimed(self):
        self.insert(status='RUNNING')
        self.insert(pipeline='OTHER')
        self.insert(status='SUCCEEDED')
        self.assertIsNone(self.worker.claim_next(self.c1,self.settings))

    def test_expired_lease_reclaims_with_new_token_and_preserves_first_start(self):
        job=self.insert(status='RUNNING',expired=True,attempts=2)
        original=self.c1.execute('SELECT started_at FROM public.processing_jobs WHERE id=%s',(job[0],)).fetchone()
        result=self.worker.claim_next(self.c1,self.settings)
        self.assertEqual(result['id'],job[0])
        self.assertEqual(result['attempt_count'],3)
        self.assertEqual(result['started_at'],original['started_at'])
        self.assertNotEqual(result['lease_token'],job[2])

    def test_locked_oldest_job_is_skipped_without_waiting_or_double_claim(self):
        first=self.insert(age=60)
        second=self.insert(age=30)
        with self.c1.transaction():
            self.c1.execute('SELECT id FROM public.processing_jobs WHERE id=%s FOR UPDATE',(first[0],))
            claimed=self.worker.claim_next(self.c2,self.settings)
            self.assertEqual(claimed['id'],second[0])
            self.assertIsNone(self.worker.claim_next(self.c2,self.settings))
        self.assertEqual(self.worker.claim_next(self.c2,self.settings)['id'],first[0])

    def test_finished_claim_is_visible_to_another_connection(self):
        job=self.insert()
        result=self.worker.claim_next(self.c1,self.settings)
        stored=self.c2.execute('SELECT * FROM public.processing_jobs WHERE id=%s',(job[0],)).fetchone()
        self.assertEqual(stored['lease_token'],result['lease_token'])
        self.assertIsNone(self.worker.claim_next(self.c2,self.settings))

    def test_evaluation_cap_leaves_transcription_claimable(self):
        active = self.insert(kind='EVALUATION',status='RUNNING')
        self.insert(kind='EVALUATION',status='RUNNING')
        evaluation = self.insert(kind='EVALUATION',age=60)
        transcription = self.insert(age=30)
        self.assertEqual(self.worker.claim_next(self.c1,self.settings)['id'],transcription[0])
        self.assertIsNone(self.worker.claim_next(self.c2,self.settings))
        self.c1.execute("UPDATE public.processing_jobs SET status='SUCCEEDED' WHERE id=%s",(active[0],))
        self.assertEqual(self.worker.claim_next(self.c2,self.settings)['id'],evaluation[0])

    def test_page_render_jobs_are_capped_independently_of_evaluation(self):
        self.settings.transcription_jobs=1
        self.insert(status='RUNNING')
        self.insert(age=60)
        evaluation=self.insert(kind='EVALUATION')
        self.assertEqual(self.worker.claim_next(self.c2,self.settings)['id'],evaluation[0])
        self.assertIsNone(self.worker.claim_next(self.c1,self.settings))

    def test_invalid_lease_is_rejected_without_claiming(self):
        self.insert()
        with self.assertRaises(ValueError):
            self.worker.claim_next(self.c1,SimpleNamespace(lease_seconds=0))
        self.assertEqual(self.c1.execute("SELECT count(*) AS n FROM public.processing_jobs WHERE status='QUEUED'").fetchone()['n'],1)

    def test_claim_uses_existing_select_and_column_update_privileges(self):
        job=self.insert()
        self.c1.execute(self.sql.SQL('SET ROLE {}').format(self.sql.Identifier(self.role_name)))
        try:
            result=self.worker.claim_next(self.c1,self.settings)
        finally:
            self.c1.execute('RESET ROLE')
        self.assertEqual(result['id'],job[0])


if __name__=='__main__':
    unittest.main()
