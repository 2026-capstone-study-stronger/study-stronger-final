"""007 격리 DB 통합 테스트. 실제 사용 DB에서는 활성화하지 않는다.

RUN_FEATURE_DB_TESTS=1, TEST_ADMIN_DSN, 기존 DB_*와 LOCAL_STUDY_ENABLED 설정 필요.
관리자 연결은 테스트 fixture만 생성하며 서비스 요청은 study_rpg_app으로 실행한다.
"""
import io
import os
import tempfile
import unittest
from datetime import datetime,date,timezone,timedelta
from unittest.mock import patch
from uuid import UUID,uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import ValidationError
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from database import connect_db
from import_questions import QuestionImport,import_question
from account_support import member_fixture,authenticated_client
from main import app
from processing_storage import (EvaluationPayload,activate_job,claim_job,store_evaluation,store_transcription,fail_job)


class ThreeLevelContractTests(unittest.TestCase):
    def test_old_numeric_scores_and_missing_levels_are_rejected(self):
        base={'rubricVersionId':str(uuid4()),'status':'ASSESSED'}
        for item in [{'criterionCode':'CONCEPT','score':5,'rationale':'근거'},
                     {'criterionCode':'CONCEPT','level':3,'rationale':'근거'},
                     {'criterionCode':'CONCEPT','level':'A','rationale':'근거'}]:
            with self.assertRaises(ValidationError): EvaluationPayload.model_validate({**base,'scoreBreakdown':[item]})
        with self.assertRaises(ValidationError): EvaluationPayload.model_validate({**base,'scoreBreakdown':[]})

    def test_unassessable_has_no_fake_low_score(self):
        value=EvaluationPayload(rubricVersionId=uuid4(),status='UNASSESSABLE')
        self.assertEqual(value.scoreBreakdown,[])
        with self.assertRaises(ValidationError): EvaluationPayload.model_validate({**value.model_dump(),'normalizedScore':0})


@unittest.skipUnless(os.environ.get('RUN_FEATURE_DB_TESTS')=='1','007 격리 DB 테스트 별도 활성화')
class LearningFeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.flags=patch.dict(os.environ,{'LOCAL_STUDY_ENABLED':'true','UPLOAD_STORAGE_DIR':os.environ.get('TEST_SHARED_STORAGE_DIR',cls.temp.name)})
        cls.flags.start()
        cls.user,cls.tokens=member_fixture();cls.owner=cls.user['id']
        cls.client=cls.new_client()
        with cls.admin() as c:
            cls.subject=c.execute("SELECT id FROM public.subjects WHERE code='MATH'").fetchone()['id']
            cls.unit=c.execute("SELECT id FROM public.learning_units WHERE code='MATH-2022-CM1-POLY'").fetchone()['id']
            cls.concept=c.execute('SELECT id FROM public.concepts WHERE unit_id=%s ORDER BY code LIMIT 1',(cls.unit,)).fetchone()['id']
            cls.other=uuid4()
            c.execute("INSERT INTO public.users(id,nickname,status,role,age_group,timezone) VALUES(%s,'격리 테스트','PENDING','LEARNER','UNKNOWN','Asia/Seoul')",(cls.other,))
            cls.rubric=c.execute("INSERT INTO public.rubric_versions(code,version_no,status,criteria) VALUES(%s,1,'ACTIVE',%s) RETURNING id",
                                  ('TEST-'+uuid4().hex,Jsonb([{'criterionCode':'CONCEPT'},{'criterionCode':'REASONING'}]))).fetchone()['id']

    @classmethod
    def tearDownClass(cls):
        cls.client.close();cls.flags.stop();cls.temp.cleanup()

    @staticmethod
    def admin():
        return psycopg.connect(os.environ['TEST_ADMIN_DSN'],autocommit=True,row_factory=dict_row)

    @classmethod
    def new_client(cls):
        return authenticated_client(cls.tokens)

    def session(self):
        r=self.client.post('/dev/sessions',json={'clientRequestId':str(uuid4()),'subjectId':str(self.subject),'unitId':str(self.unit)})
        self.assertEqual(r.status_code,200,r.text);return r.json()

    def submission(self):
        stream=io.BytesIO();pdf=PdfWriter();pdf.add_blank_page(width=100,height=100);pdf.write(stream)
        f=self.client.post('/dev/files',files={'file':('test.pdf',stream.getvalue(),'application/pdf')},
                           data={'clientUploadId':str(uuid4())})
        self.assertEqual(f.status_code,200,f.text)
        r=self.client.post('/dev/submissions',json={'clientRequestId':str(uuid4()),'sessionId':self.session()['sessionId'],
                                                  'files':[{'fileId':f.json()['fileId']}]})
        self.assertEqual(r.status_code,200,r.text);return r.json()

    def question(self,correct='5',**extra):
        data={'sourceKey':'isolated:'+uuid4().hex,'sourceType':'TEST_FIXTURE','format':'INTEGER',
              'unitCode':'MATH-2022-CM1-POLY','prompt':'[테스트] 2+3','correctAnswer':correct,**extra}
        with self.admin() as c,c.transaction():
            vid=import_question(c,QuestionImport.model_validate(data))
            qid=c.execute('SELECT question_id FROM public.question_versions WHERE id=%s',(vid,)).fetchone()['question_id']
        return qid,vid,data

    def question_run(self,questions,key=None):
        r=self.client.post('/dev/question-runs',json={'clientRequestId':str(key or uuid4()),'questionIds':[str(q) for q in questions]})
        self.assertEqual(r.status_code,200,r.text);return r.json()

    def job(self,sub,kind='TRANSCRIPTION',**extra):
        r=self.client.post('/dev/submissions/'+sub['submissionId']+'/jobs',json={'clientRequestId':str(uuid4()),'jobKind':kind,**extra})
        self.assertEqual(r.status_code,200,r.text);return r.json()

    def claim(self,job):
        with connect_db() as c,c.transaction():
            activate_job(c,self.owner,UUID(job['jobId']))
            return claim_job(c,self.owner,UUID(job['jobId']))

    def test_question_answers_hidden_until_final_and_integer_normalization(self):
        q,_,_=self.question()
        r=self.client.get('/dev/questions/'+str(q))
        self.assertEqual(r.status_code,200)
        self.assertNotIn('answer_spec',r.text);self.assertNotIn('correctAnswer',r.text);self.assertNotIn('explanation',r.text)
        run=self.question_run([q]);self.assertIsNone(run['items'][0]['isCorrect']);self.assertIsNone(run['correctCount'])
        body={'answers':[{'itemId':run['items'][0]['itemId'],'answer':'+005'}]}
        result=self.client.post('/dev/question-runs/'+run['runId']+'/answers',json=body)
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()['correctCount'],1);self.assertEqual(result.json()['items'][0]['correctAnswer'],'5')
        self.assertTrue(self.client.post('/dev/question-runs/'+run['runId']+'/answers',json=body).json()['reused'])
        body['answers'][0]['answer']='8'
        self.assertEqual(self.client.post('/dev/question-runs/'+run['runId']+'/answers',json=body).status_code,409)

    def test_question_versions_are_frozen_for_existing_runs(self):
        q,v,data=self.question();run=self.question_run([q])
        with self.admin() as c,c.transaction(): import_question(c,QuestionImport.model_validate({**data,'version':2,'correctAnswer':'8'}))
        result=self.client.post('/dev/question-runs/'+run['runId']+'/answers',json={'answers':[{'itemId':run['items'][0]['itemId'],'answer':'5'}]})
        self.assertEqual(result.json()['correctCount'],1)
        self.assertEqual(result.json()['items'][0]['questionVersionId'],str(v))
        self.assertEqual(self.client.get('/dev/questions/'+str(q)).json()['version'],2)
        with self.admin() as c,c.transaction():
            with self.assertRaises(ValueError): import_question(c,QuestionImport.model_validate({**data,'correctAnswer':'6'}))

    def test_answer_validation_rolls_back_whole_batch(self):
        a,_,_=self.question();b,_,_=self.question();run=self.question_run([a,b]);url='/dev/question-runs/'+run['runId']+'/answers'
        body={'answers':[{'itemId':run['items'][0]['itemId'],'answer':'5'},{'itemId':run['items'][1]['itemId'],'answer':'1/2'}]}
        self.assertEqual(self.client.post(url,json=body).status_code,422)
        self.assertEqual(self.client.get('/dev/question-runs/'+run['runId']).json()['status'],'IN_PROGRESS')
        with connect_db() as c:
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.assessment_answer_revisions a JOIN public.assessment_items i '
                                      'ON i.id=a.assessment_item_id WHERE i.run_id=%s',(UUID(run['runId']),)).fetchone()['n'],0)
        body['answers'][1]['answer']='4'
        self.assertEqual(self.client.post(url,json=body).json()['correctCount'],1)

    def test_choice_answers_use_registered_ids(self):
        q,_,_=self.question(correct='B',format='CHOICE',choices=[{'id':'A','text':'첫째'},{'id':'B','text':'둘째'}])
        run=self.question_run([q]);url='/dev/question-runs/'+run['runId']+'/answers'
        body={'answers':[{'itemId':run['items'][0]['itemId'],'answer':'C'}]}
        self.assertEqual(self.client.post(url,json=body).status_code,422)
        body['answers'][0]['answer']='B';self.assertEqual(self.client.post(url,json=body).json()['correctCount'],1)

    def test_run_request_retry_and_changed_questions_conflict(self):
        a,_,_=self.question();b,_,_=self.question();key=uuid4()
        first=self.question_run([a],key);again=self.question_run([a],key)
        self.assertEqual(first['runId'],again['runId']);self.assertTrue(again['reused'])
        r=self.client.post('/dev/question-runs',json={'clientRequestId':str(key),'questionIds':[str(b)]})
        self.assertEqual(r.status_code,409)

    def test_jobs_wait_for_real_integration_and_cannot_be_completed_from_http(self):
        sub=self.submission();job=self.job(sub)
        self.assertEqual(job['status'],'WAITING_INTEGRATION');self.assertEqual(job['attemptCount'],0)
        status=self.client.get('/dev/submissions/'+sub['submissionId']+'/status').json()
        self.assertEqual(status['processingStatus'],'WAITING_INTEGRATION')
        self.assertEqual(status['gradingStatus'],'NOT_CONFIGURED')
        self.assertEqual(self.client.get('/dev/submissions/'+sub['submissionId']).json()['processingStatus'],'WAITING_INTEGRATION')
        self.assertEqual(self.client.get('/dev/submissions/'+sub['submissionId']+'/result').status_code,409)
        self.assertIn(self.client.post('/dev/jobs/'+job['jobId']+'/complete',json={'score':5}).status_code,[404,405])
        body={'clientRequestId':str(uuid4()),'jobKind':'TRANSCRIPTION'}
        self.assertEqual(self.client.post('/dev/submissions/'+sub['submissionId']+'/jobs',json=body).status_code,409)
        self.assertNotIn('lease',str(status).lower())

    def test_cancelled_and_stale_worker_results_are_rejected(self):
        sub=self.submission();job=self.job(sub);lease=self.claim(job)
        self.assertEqual(self.client.post('/dev/jobs/'+job['jobId']+'/cancel').status_code,200)
        with connect_db() as c,c.transaction():
            with self.assertRaises(Exception) as ctx: store_transcription(c,self.owner,lease['id'],lease['lease_token'],'TEST',{})
            self.assertEqual(ctx.exception.status_code,409)
        job=self.job(sub);old=self.claim(job)
        with self.admin() as c: c.execute("UPDATE public.processing_jobs SET lease_expires_at=now()-interval '1 second' WHERE id=%s",(old['id'],))
        with connect_db() as c,c.transaction(): fresh=claim_job(c,self.owner,old['id'])
        with connect_db() as c,c.transaction():
            with self.assertRaises(Exception): store_transcription(c,self.owner,old['id'],old['lease_token'],'TEST',{})
        with connect_db() as c,c.transaction():
            t=store_transcription(c,self.owner,fresh['id'],fresh['lease_token'],'TEST',{'pages':[]})
        with connect_db() as c,c.transaction():
            self.assertEqual(store_transcription(c,self.owner,fresh['id'],fresh['lease_token'],'TEST',{'pages':[]})['id'],t['id'])

    def test_three_level_evaluation_storage_and_no_exp_score(self):
        sub=self.submission();j=self.job(sub,'EVALUATION',rubricVersionId=str(self.rubric));lease=self.claim(j)
        payload=EvaluationPayload(rubricVersionId=self.rubric,status='ASSESSED',scoreBreakdown=[
            {'criterionCode':'CONCEPT','level':'MET','rationale':'개념 확인'},
            {'criterionCode':'REASONING','level':'PARTIALLY_MET','rationale':'근거 일부 누락'}],feedback={'summary':'피드백'})
        with connect_db() as c,c.transaction(): result=store_evaluation(c,self.owner,lease['id'],lease['lease_token'],payload)
        self.assertIsNone(result['normalizedScore']);self.assertEqual(result['expStatus'],'NOT_CONFIGURED')
        saved=self.client.get('/dev/submissions/'+sub['submissionId']+'/result')
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual(saved.json()['scoreBreakdown'][0]['level'],'MET')
        self.assertNotIn('rawOutput',saved.text)
        self.assertEqual(self.client.get('/dev/jobs/'+j['jobId']).json()['status'],'SUCCEEDED')
        with connect_db() as c,c.transaction():
            self.assertEqual(store_evaluation(c,self.owner,lease['id'],lease['lease_token'],payload)['evaluationId'],result['evaluationId'])

    def test_failed_job_has_safe_error_code_and_no_result(self):
        job=self.job(self.submission());lease=self.claim(job)
        with connect_db() as c,c.transaction(): fail_job(c,self.owner,lease['id'],lease['lease_token'],'AI_TIMEOUT')
        result=self.client.get('/dev/jobs/'+job['jobId']).json()
        self.assertEqual(result['status'],'FAILED');self.assertEqual(result['errorCode'],'AI_TIMEOUT')

    def test_calendar_kst_boundary_counts_no_join_multiplication_and_history(self):
        s=self.session()
        with self.admin() as c:
            c.execute("UPDATE public.learning_sessions SET timer_status='FINISHED',started_at=%s,ended_at=%s,active_seconds=120 "
                      'WHERE id=%s',(datetime(2026,10,25,15,tzinfo=timezone.utc),datetime(2026,10,25,15,2,tzinfo=timezone.utc),UUID(s['sessionId'])))
        r=self.client.get('/dev/calendar',params={'startDate':'2026-10-25','endDate':'2026-10-26'})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['items'][0]['sessionCount'],0)
        self.assertEqual(r.json()['items'][1]['sessionCount'],1);self.assertEqual(r.json()['items'][1]['activeSeconds'],120)
        self.assertEqual(r.json()['timeAttribution'],'SESSION_START_DATE')
        # 다른 테스트의 당일 QUESTION_RUN도 정상적으로 더 최신일 수 있다.
        events=self.client.get('/dev/history',params={'startDate':'2026-10-26','endDate':'2026-10-26','limit':100}).json()
        self.assertIn(s['sessionId'],[x['recordId'] for x in events['items'] if x['kind']=='SESSION'])
        self.assertEqual(self.client.get('/dev/calendar',params={'startDate':'2026-01-01','endDate':'2026-12-31'}).status_code,422)

    def test_recall_answers_stored_without_invented_accuracy_and_reviews_query(self):
        sub=self.submission()
        with self.admin() as c,c.transaction():
            recall=c.execute('INSERT INTO public.recall_attempts(owner_id,submission_id,client_request_id) VALUES(%s,%s,%s) RETURNING id',
                              (self.owner,UUID(sub['submissionId']),uuid4())).fetchone()['id']
            c.execute('INSERT INTO public.recall_answers(owner_id,recall_id,question_no,question_text) VALUES(%s,%s,1,%s)',
                      (self.owner,recall,'기억한 개념은?'))
            review=c.execute('INSERT INTO public.review_tasks(owner_id,concept_id,policy_version,stage_index,due_at) '
                              "VALUES(%s,%s,'TEST_ONLY',0,clock_timestamp()) RETURNING id",(self.owner,self.concept)).fetchone()['id']
        body={'answers':[{'questionNo':1,'answer':'기억한 내용'}]}
        result=self.client.post('/dev/recalls/'+str(recall)+'/answers',json=body)
        self.assertEqual(result.status_code,200,result.text);self.assertEqual(result.json()['status'],'SUBMITTED')
        self.assertIsNone(result.json()['accuracy']);self.assertIsNone(result.json()['questions'][0]['isCorrect'])
        self.assertTrue(self.client.post('/dev/recalls/'+str(recall)+'/answers',json=body).json()['reused'])
        self.assertIn(str(review),[r['reviewId'] for r in self.client.get('/dev/reviews').json()['items']])

    def test_other_owner_feature_records_are_hidden_and_app_cannot_edit_facts(self):
        with self.admin() as c:
            other_run=c.execute('INSERT INTO public.assessment_runs(owner_id,client_request_id) VALUES(%s,%s) RETURNING id',
                                 (self.other,uuid4())).fetchone()['id']
        self.assertEqual(self.client.get('/dev/question-runs/'+str(other_run)).status_code,404)
        q,v,_=self.question()
        for statement,params in [('UPDATE public.question_versions SET answer_spec=%s WHERE id=%s',(Jsonb({'value':'10'}),v)),
                                 ('DELETE FROM public.assessment_runs WHERE id=%s',(other_run,)),
                                 ("INSERT INTO public.rubric_versions(code,version_no,criteria) VALUES('forbidden',1,'[]')",None)]:
            with connect_db() as c:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege): c.execute(statement,params)
        with self.new_client() as client,patch.dict(os.environ,{'LOCAL_STUDY_ENABLED':'false'}):
            for path in ['/dev/questions','/dev/calendar','/dev/jobs/'+str(uuid4()),'/dev/recalls','/dev/history','/dev/reviews']:
                self.assertEqual(client.get(path).status_code,404)

    def test_migration_rerun_is_rolled_back(self):
        from pathlib import Path
        with self.admin() as c:
            before=c.execute('SELECT count(*) AS n FROM public.questions').fetchone()['n']
            with self.assertRaises(psycopg.Error): c.execute((Path(__file__).parents[1]/'sql/007_learning_features.sql').read_text())
            c.execute('ROLLBACK')
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.questions').fetchone()['n'],before)
