"""Real SQL + HTTP, using a new disposable database only (CI PostgreSQL service)."""
import hashlib
import io
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from unittest.mock import patch

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from PIL import Image
from fastapi import FastAPI
from fastapi.testclient import TestClient
from local_study import document_local_header
from local_study_config import LocalStudySettings
from service_auth import get_current_user
from psycopg.types.json import Jsonb
import question_bank as bank
import recommendations


SCHEMA = '''
CREATE TABLE users(id uuid PRIMARY KEY);
CREATE TABLE artifact_submissions(id uuid PRIMARY KEY,owner_id uuid REFERENCES users(id),UNIQUE(owner_id,id));
CREATE TABLE processing_jobs(id uuid PRIMARY KEY,owner_id uuid,submission_id uuid,job_kind text,created_at timestamptz);
CREATE TABLE evaluation_results(id uuid PRIMARY KEY,owner_id uuid,submission_id uuid,job_id uuid,item_index int,api_payload jsonb,created_at timestamptz);
CREATE TABLE evaluation_job_outcomes(id uuid DEFAULT gen_random_uuid(),owner_id uuid,job_id uuid,
 item_index int,attempt_no int DEFAULT 1,status text,result_id uuid REFERENCES evaluation_results(id));
CREATE TABLE concepts(id uuid PRIMARY KEY,code text UNIQUE,name text);
CREATE TABLE questions(id uuid PRIMARY KEY,created_at timestamptz DEFAULT now(),source_key text,source_type text,source_metadata jsonb,status text);
CREATE TABLE question_versions(id uuid PRIMARY KEY,question_id uuid REFERENCES questions(id),version_no int,subject_id uuid,unit_id uuid,
 format text,prompt_text text,choices jsonb,answer_spec jsonb,explanation text,delivery_ready bool,content_mode text,
 import_payload jsonb,source_correct_rate numeric,UNIQUE(question_id,id));
CREATE TABLE question_version_concepts(question_version_id uuid REFERENCES question_versions(id),concept_id uuid REFERENCES concepts(id));
CREATE TABLE evaluation_recommendations(owner_id uuid,evaluation_id uuid REFERENCES evaluation_results(id),
 question_id uuid REFERENCES questions(id),position_no int,PRIMARY KEY(evaluation_id,question_id),UNIQUE(evaluation_id,position_no));
CREATE TABLE file_assets(id uuid PRIMARY KEY,storage_key text,byte_size bigint,sha256 text,mime_type text,status text);
CREATE TABLE question_version_assets(question_version_id uuid REFERENCES question_versions(id),position_no int,file_asset_id uuid REFERENCES file_assets(id),role text);
CREATE TABLE review_tasks(id uuid PRIMARY KEY,owner_id uuid REFERENCES users(id),concept_id uuid REFERENCES concepts(id),status text,
 completed_at timestamptz,UNIQUE(owner_id,id));
CREATE TABLE assessment_runs(id uuid PRIMARY KEY DEFAULT gen_random_uuid(),owner_id uuid REFERENCES users(id),client_request_id uuid,
 status text DEFAULT 'IN_PROGRESS',started_at timestamptz DEFAULT now(),submitted_at timestamptz,answer_sha256 text,
 UNIQUE(owner_id,client_request_id));
CREATE TABLE assessment_items(id uuid PRIMARY KEY DEFAULT gen_random_uuid(),owner_id uuid,run_id uuid REFERENCES assessment_runs(id),
 question_id uuid,question_version_id uuid,position_no int,is_correct bool,graded_at timestamptz,
 FOREIGN KEY(question_id,question_version_id) REFERENCES question_versions(question_id,id));
CREATE TABLE assessment_answer_revisions(id uuid PRIMARY KEY DEFAULT gen_random_uuid(),owner_id uuid,assessment_item_id uuid UNIQUE,
 answer_text text,canonical_answer text);
CREATE TABLE learner_concept_state(owner_id uuid,concept_code text,mastery double precision,observations int);
CREATE SCHEMA question_mapping;
CREATE TABLE question_mapping.qm_jobs(id uuid PRIMARY KEY,source_key text,version int);
CREATE TABLE question_mapping.qm_question_concepts(job_id uuid,status text);
'''


@unittest.skipUnless(os.environ.get('TEST_DELIVERY_DB_DSN'), 'Disposable CI database required')
class QuestionDeliveryDBTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_dsn = os.environ['TEST_DELIVERY_DB_DSN']
        cls.database = 'question_delivery_' + uuid4().hex
        with psycopg.connect(cls.admin_dsn, autocommit=True) as c:
            c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(cls.database)))

    @classmethod
    def tearDownClass(cls):
        with psycopg.connect(cls.admin_dsn, autocommit=True) as c:
            c.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(cls.database)))

    def connect(self):
        return psycopg.connect(self.admin_dsn, dbname=self.database, autocommit=True, row_factory=dict_row)

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.owner, self.other, self.cid, self.qid, self.vid, self.rid = [uuid4() for _ in range(6)]
        content = io.BytesIO(); Image.new('RGB', (8, 8), 'white').save(content, format='PNG'); self.png = content.getvalue()
        fid = uuid4(); key = f'assets/{str(fid)[:2]}/{fid}.png'; path = self.root/key; path.parent.mkdir(parents=True); path.write_bytes(self.png)
        payload = {'sourceKey': 'SYNTHETIC', 'correctRate': .37, 'correctRateSource': 'synthetic',
                   'correctRateSourceUrl': 'https://example.test/rate', 'conceptCodes': ['C'],
                   'assets': [{'role': 'PROMPT'}, {'role': 'EXPLANATION'}]}
        with self.connect() as c:
            c.execute('DROP SCHEMA public CASCADE; DROP SCHEMA IF EXISTS question_mapping CASCADE; CREATE SCHEMA public;')
            c.execute(SCHEMA)
            migration = (Path(__file__).resolve().parents[1]/'sql/20261115_question_review_links.sql').read_text()
            c.execute(migration, prepare=False)
            c.execute(migration, prepare=False)  # Reapplying is safe.
            c.execute((Path(__file__).resolve().parents[1]/'sql/022_evaluation_immediate_review.sql').read_text(), prepare=False)
            c.execute((Path(__file__).resolve().parents[1]/'sql/023_practice_recommendation_pool.sql').read_text(), prepare=False)
            c.execute('INSERT INTO users VALUES(%s),(%s)', (self.owner,self.other))
            c.execute("INSERT INTO concepts VALUES(%s,'C','synthetic')", (self.cid,))
            c.execute("INSERT INTO questions VALUES(%s,now(),'SYNTHETIC','TEST_FIXTURE','{}','ACTIVE')", (self.qid,))
            c.execute("INSERT INTO question_versions VALUES(%s,%s,1,%s,%s,'INTEGER','image','[]','{\"value\":\"7\"}','solution',true,'IMAGE_PRIMARY',%s,.37)",
                      (self.vid,self.qid,uuid4(),uuid4(),Jsonb(payload)))
            c.execute('INSERT INTO question_version_concepts VALUES(%s,%s)', (self.vid,self.cid))
            c.execute("INSERT INTO file_assets VALUES(%s,%s,%s,%s,'image/png','READY')", (fid,key,len(self.png),hashlib.sha256(self.png).hexdigest()))
            c.execute("INSERT INTO question_version_assets VALUES(%s,1,%s,'PROMPT'),(%s,2,%s,'EXPLANATION')", (self.vid,fid,self.vid,fid))
            c.execute("INSERT INTO review_tasks VALUES(%s,%s,%s,'SCHEDULED',NULL)", (self.rid,self.owner,self.cid))
        app = FastAPI(); app.include_router(bank.router)
        app.dependency_overrides[get_current_user] = lambda: {'id': self.owner}
        app.dependency_overrides[document_local_header] = lambda: None
        self.app = app; self.client = TestClient(app)
        self.dbpatch = patch.object(bank, 'connect_db', self.connect); self.dbpatch.start()
        settings = LocalStudySettings(False,self.root,1000000,10,1000000)
        self.filepatch = patch.object(bank, 'local_study_settings', return_value=settings); self.filepatch.start()

    def tearDown(self):
        self.dbpatch.stop(); self.filepatch.stop(); self.client.close(); self.temp.cleanup()

    def start(self):
        response = self.client.post('/dev/question-runs', json={'clientRequestId':str(uuid4()),'questionIds':[str(self.qid)],'reviewId':str(self.rid)})
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def complete_items(self, c, sid):
        c.execute("""INSERT INTO evaluation_job_outcomes(owner_id,job_id,item_index,status,result_id)
                     SELECT owner_id,job_id,item_index,'COMPLETED',id FROM evaluation_results WHERE submission_id=%s""",(sid,))

    def test_bank_review_and_grading_share_identity_and_complete_only_owned_review(self):
        q = self.client.get('/dev/questions').json()['items'][0]
        review = self.client.get(f'/dev/reviews/{self.rid}/questions').json()['items'][0]
        self.assertEqual(q['questionId'],review['questionId'])
        self.assertEqual(q['correctRate'],.37); self.assertNotIn('correctAnswer',q)
        run = self.start(); item = run['items'][0]; url=f"/dev/question-runs/{run['runId']}/answers"
        body={'answers':[{'itemId':item['itemId'],'answer':'007'}]}
        self.assertEqual(self.client.get(f"/dev/question-runs/{run['runId']}/items/{item['itemId']}/explanation/2").status_code,409)
        response=self.client.post(url,json=body); self.assertEqual(response.status_code,200,response.text)
        result=response.json(); self.assertTrue(result['items'][0]['isCorrect']); self.assertEqual(result['items'][0]['correctAnswer'],'7')
        self.assertEqual(self.client.get(f"/dev/question-runs/{run['runId']}/items/{item['itemId']}/explanation/2").content,self.png)
        self.assertTrue(self.client.post(url,json=body).json()['reused'])
        with self.connect() as c:
            self.assertEqual(c.execute('SELECT status FROM review_tasks WHERE id=%s',(self.rid,)).fetchone()['status'],'COMPLETED')
            self.assertEqual(c.execute('SELECT count(*) n FROM assessment_answer_revisions').fetchone()['n'],1)

    def test_prompt_access_and_version_pinning(self):
        run=self.start(); item=run['items'][0]
        prompt=f'/dev/questions/{self.qid}/versions/{self.vid}/prompt/1'
        self.assertEqual(self.client.get(prompt).content,self.png)
        self.assertEqual(self.client.get(prompt[:-1]+'2').status_code,404)
        with self.connect() as c:
            c.execute('INSERT INTO question_versions SELECT %s,question_id,2,subject_id,unit_id,format,prompt_text,choices,answer_spec,explanation,true,content_mode,import_payload,source_correct_rate FROM question_versions WHERE id=%s',(uuid4(),self.vid))
        self.assertEqual(self.client.get(prompt).content,self.png)
        self.app.dependency_overrides[get_current_user]=lambda:{'id':self.other}
        self.assertEqual(self.client.get(prompt).status_code,404)
        self.assertEqual(self.client.get(f"/dev/question-runs/{run['runId']}").status_code,404)
        self.assertEqual(self.client.get(f'/dev/reviews/{self.rid}/questions').status_code,404)

    def test_unpublished_and_wrong_concept_questions_are_not_selected(self):
        with self.connect() as c: c.execute('UPDATE question_versions SET delivery_ready=false')
        self.assertEqual(self.client.get('/dev/questions').json()['items'],[])
        self.assertEqual(self.client.get('/dev/questions/recommendations?conceptCode=C').json()['items'],[])
        self.assertEqual(self.client.get('/dev/questions/coverage').json()['withCorrectRatePercent'],100)

    def test_submission_review_uses_only_the_latest_evaluation_job(self):
        sid, old, current = uuid4(), uuid4(), uuid4()
        with self.connect() as c:
            c.execute('INSERT INTO artifact_submissions VALUES(%s,%s)',(sid,self.owner))
            c.execute("INSERT INTO processing_jobs VALUES(%s,%s,%s,'EVALUATION',now()-interval '1 day'),(%s,%s,%s,'EVALUATION',now())",(old,self.owner,sid,current,self.owner,sid))
            c.execute('INSERT INTO evaluation_results VALUES(%s,%s,%s,%s,1,%s,now()-interval \'1 day\'),(%s,%s,%s,%s,0,%s,now())',
                      (uuid4(),self.owner,sid,old,Jsonb({'evaluation':{'mainConceptId':'C'}}),
                       uuid4(),self.owner,sid,current,Jsonb({'evaluation':{'mainConceptId':'NO_MATCH'}})))
            self.complete_items(c,sid)
        response=self.client.get(f'/dev/submissions/{sid}/review-questions')
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['items'],[])

    def test_submission_recommendations_are_scoped_to_the_requested_item(self):
        sid, job = uuid4(), uuid4()
        with self.connect() as c:
            c.execute('INSERT INTO artifact_submissions VALUES(%s,%s)', (sid, self.owner))
            c.execute("INSERT INTO processing_jobs VALUES(%s,%s,%s,'EVALUATION',now())", (job, self.owner, sid))
            for index, code in enumerate(('NO_MATCH', 'C')):
                c.execute('INSERT INTO evaluation_results VALUES(%s,%s,%s,%s,%s,%s,now())',
                          (uuid4(), self.owner, sid, job, index,
                           Jsonb({'evaluation': {'mainConceptId': code}})))
            self.complete_items(c,sid)
        path = f'/dev/submissions/{sid}/review-questions'
        self.assertEqual(self.client.get(path + '?itemIndex=0').json()['items'], [])
        self.assertEqual([q['questionId'] for q in self.client.get(path + '?itemIndex=1').json()['items']],
                         [str(self.qid)])
        self.assertEqual(self.client.get(path + '?itemIndex=2').json()['items'], [])
        self.assertEqual(self.client.get(path + '?itemIndex=-1').status_code, 422)
        self.app.dependency_overrides[get_current_user] = lambda: {'id': self.other}
        self.assertEqual(self.client.get(path + '?itemIndex=1').status_code, 404)

    def add_questions(self, count, rate=.5):
        ids = []
        with self.connect() as c:
            for n in range(count):
                qid, vid = uuid4(), uuid4()
                c.execute("INSERT INTO questions VALUES(%s,now(),%s,'TEST_FIXTURE','{}','ACTIVE')", (qid, f'EXTRA-{n}'))
                c.execute("INSERT INTO question_versions VALUES(%s,%s,1,%s,%s,'INTEGER','text','[]','{\"value\":\"7\"}','x',true,'TEXT','{}',%s)",
                          (vid, qid, uuid4(), uuid4(), rate))
                c.execute('INSERT INTO question_version_concepts VALUES(%s,%s)', (vid, self.cid))
                ids.append((qid, vid))
        return ids

    def evaluated_submission(self, *payloads):
        sid, job = uuid4(), uuid4()
        with self.connect() as c:
            c.execute('INSERT INTO artifact_submissions VALUES(%s,%s)', (sid, self.owner))
            c.execute("INSERT INTO processing_jobs VALUES(%s,%s,%s,'EVALUATION',now())", (job, self.owner, sid))
            for index, evaluation in enumerate(payloads):
                c.execute('INSERT INTO evaluation_results VALUES(%s,%s,%s,%s,%s,%s,now())',
                          (uuid4(), self.owner, sid, job, index, Jsonb({'status': 'COMPLETED', 'evaluation': evaluation})))
            self.complete_items(c, sid)
        return sid

    def per_item(self, sid, **params):
        response = self.client.get(f'/dev/submissions/{sid}/review-questions', params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_evaluation_items_get_distinct_reproducible_recommendations_with_shortage_reasons(self):
        self.add_questions(5)
        sid = self.evaluated_submission({'mainConceptId': 'C'}, {'mainConceptId': 'C'})
        first = self.per_item(sid, perItemLimit=3)
        ids = [[q['questionId'] for q in item['items']] for item in first['evaluationItems']]
        self.assertEqual([len(x) for x in ids], [3, 3])
        self.assertFalse(set(ids[0]) & set(ids[1]))
        self.assertEqual(ids, [[q['questionId'] for q in i['items']] for i in self.per_item(sid, perItemLimit=3)['evaluationItems']])
        self.assertEqual(len(first['items']), 6)
        scarce = self.per_item(sid, perItemLimit=5)['evaluationItems']
        self.assertEqual([i['providedCount'] for i in scarce], [5, 5])
        self.assertEqual({r['code'] for r in scarce[1]['shortageReasons']}, {'DUPLICATES_ALLOWED'})
        one = self.per_item(sid, itemIndex=1, perItemLimit=3)['evaluationItems']
        self.assertEqual([i['itemIndex'] for i in one], [1])

    def test_item_index_requests_reuse_full_allocation_and_immediate_review_ids(self):
        self.add_questions(5)
        sid = self.evaluated_submission({'mainConceptId': 'C'}, {'mainConceptId': 'C'})
        # Make both items prefer the same equal-fit IDs before the diversity policy.
        with patch.object(recommendations, 'tiebreak', side_effect=lambda _, __, qid: qid):
            whole = self.per_item(sid)
            single = [self.per_item(sid, itemIndex=i) for i in range(2)]
        first, second = [{row['questionId'] for row in result['items']} for result in single]
        self.assertEqual([len(first), len(second)], [3, 3])
        self.assertFalse(first & second)
        for index, result in enumerate(single):
            self.assertEqual(result['evaluationItems'], [whole['evaluationItems'][index]])
            self.assertEqual(result['items'], whole['evaluationItems'][index]['items'])

        queue = self.client.get('/dev/reviews/immediate-questions').json()['items']
        self.assertTrue(first | second <= {r['questionId'] for r in queue if r['sourceSubmissionId'] == str(sid)})
        qid = single[1]['items'][0]['questionId']
        started = self.client.post('/dev/question-runs', json={
            'clientRequestId': str(uuid4()), 'questionIds': [qid], 'sourceSubmissionId': str(sid),
        })
        self.assertEqual(started.status_code, 200, started.text)
        run = started.json()
        graded = self.client.post(f"/dev/question-runs/{run['runId']}/answers", json={
            'answers': [{'itemId': run['items'][0]['itemId'], 'answer': '7'}],
        })
        self.assertEqual(graded.status_code, 200, graded.text)
        self.assertTrue(graded.json()['items'][0]['isCorrect'])
        self.assertNotIn(qid, {r['questionId'] for r in
                              self.client.get('/dev/reviews/immediate-questions').json()['items']})

    def test_source_difficulty_and_bkt_change_the_order_and_missing_data_is_ignored(self):
        easy, hard = self.add_questions(2)
        levels = {self.vid: 'MEDIUM', easy[1]: 'EASY', hard[1]: 'HARD'}
        def first(sid):
            with patch.object(recommendations, 'question_levels', return_value=levels):
                item = self.per_item(sid, perItemLimit=1)['evaluationItems'][0]
            return item['items'][0]['questionId'], item
        by_level = {'EASY': str(easy[0]), 'HARD': str(hard[0])}
        self.assertEqual(first(self.evaluated_submission({'mainConceptId': 'C', 'difficulty': {'basis': 'AI_ESTIMATE', 'value': 'HARD'}}))[0], by_level['HARD'])
        self.assertEqual(first(self.evaluated_submission({'mainConceptId': 'C', 'difficulty': {'basis': 'AI_ESTIMATE', 'value': 'EASY'}}))[0], by_level['EASY'])
        sid = self.evaluated_submission({'mainConceptId': 'C'})
        qid, item = first(sid)
        self.assertEqual(item['conceptMastery'], {})
        self.assertNotIn('BKT_LEVEL_FIT', [s['code'] for s in item['items'][0]['recommendation']['signals']])
        with self.connect() as c:
            c.execute("INSERT INTO learner_concept_state VALUES(%s,'C',.1,0)", (self.owner,))   # default prior only
        self.assertEqual(first(sid)[1]['conceptMastery'], {'C': None})
        with self.connect() as c:
            c.execute("UPDATE learner_concept_state SET mastery=.1,observations=6")
        self.assertEqual(first(sid)[0], by_level['EASY'])
        with self.connect() as c:
            c.execute("UPDATE learner_concept_state SET mastery=.95")
        qid, item = first(sid)
        self.assertEqual(qid, by_level['HARD'])
        self.assertTrue(any('도전' in r for r in item['items'][0]['recommendation']['reasons']))

    def test_invalid_evaluation_is_not_recommended_from_and_other_owner_is_hidden(self):
        sid = self.evaluated_submission({'mainConceptId': 'C', 'needsReview': True})
        self.assertEqual(self.per_item(sid)['evaluationItems'], [])
        self.app.dependency_overrides[get_current_user] = lambda: {'id': self.other}
        self.assertEqual(self.client.get(f'/dev/submissions/{sid}/review-questions').status_code, 404)

    def test_artifact_review_run_preserves_its_source_and_rejects_another_owner(self):
        sid, job = uuid4(), uuid4()
        with self.connect() as c:
            c.execute('INSERT INTO artifact_submissions VALUES(%s,%s)',(sid,self.owner))
            c.execute("INSERT INTO processing_jobs VALUES(%s,%s,%s,'EVALUATION',now())",(job,self.owner,sid))
            c.execute('INSERT INTO evaluation_results VALUES(%s,%s,%s,%s,0,%s,now())',
                      (uuid4(),self.owner,sid,job,Jsonb({'evaluation':{'mainConceptId':'C'}})))
            self.complete_items(c,sid)
        body={'clientRequestId':str(uuid4()),'questionIds':[str(self.qid)],'sourceSubmissionId':str(sid)}
        result=self.client.post('/dev/question-runs',json=body)
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()['sourceSubmissionId'],str(sid))
        self.app.dependency_overrides[get_current_user]=lambda:{'id':self.other}
        body['clientRequestId']=str(uuid4())
        self.assertEqual(self.client.post('/dev/question-runs',json=body).status_code,404)

    def test_matches_are_frozen_and_failed_retries_do_not_revive_an_older_item(self):
        sid, job = uuid4(), uuid4()
        with self.connect() as c:
            c.execute('INSERT INTO artifact_submissions VALUES(%s,%s)',(sid,self.owner))
            c.execute("INSERT INTO processing_jobs VALUES(%s,%s,%s,'EVALUATION',now())",(job,self.owner,sid))
            for item in range(2):
                c.execute('INSERT INTO evaluation_results VALUES(%s,%s,%s,%s,%s,%s,now())',
                          (uuid4(),self.owner,sid,job,item,Jsonb({'evaluation':{'mainConceptId':'C'}})))
            self.complete_items(c,sid)
            c.execute('DELETE FROM question_version_concepts')
        queue='/dev/reviews/immediate-questions'
        self.assertEqual([q['questionId'] for q in self.client.get(queue).json()['items']],[str(self.qid)])
        with self.connect() as c:
            c.execute("INSERT INTO evaluation_job_outcomes(owner_id,job_id,item_index,attempt_no,status) "
                      "VALUES(%s,%s,0,2,'FAILED')",(self.owner,job))
        result=f'/dev/submissions/{sid}/review-questions'
        self.assertEqual(self.client.get(result+'?itemIndex=0').json()['items'],[])
        self.assertEqual(len(self.client.get(result+'?itemIndex=1').json()['items']),1)
        body={'clientRequestId':str(uuid4()),'questionIds':[str(self.qid)],'sourceSubmissionId':str(sid)}
        run=self.client.post('/dev/question-runs',json=body).json()
        item=run['items'][0]
        self.assertEqual(self.client.get(item['promptImages'][0]['url'].replace('/api/v1','/dev')).content,self.png)
        self.assertEqual(self.client.post('/dev/question-runs',json={**body,'reviewId':str(self.rid)}).status_code,422)
        answer=self.client.post(f"/dev/question-runs/{run['runId']}/answers",
                                json={'answers':[{'itemId':item['itemId'],'answer':'7'}]}).json()['items'][0]
        self.assertTrue(answer['isCorrect'])
        self.assertEqual(self.client.get(answer['explanationImages'][0]['url'].replace('/api/v1','/dev')).content,self.png)
        self.assertEqual(self.client.get(queue).json()['items'],[])
        self.assertEqual(len(self.client.get(result).json()['items']),1)
        with self.connect() as c:
            self.assertEqual(c.execute('SELECT status FROM review_tasks WHERE id=%s',(self.rid,)).fetchone()['status'],'SCHEDULED')
            c.execute('UPDATE question_versions SET delivery_ready=false')
        self.assertEqual(self.client.get(result).json()['items'],[])


if __name__ == '__main__': unittest.main()
