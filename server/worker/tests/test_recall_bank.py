"""Recall acceptance tests. DB cases require the isolated PostgreSQL runner."""
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import UUID,uuid4

import psycopg
from psycopg.rows import dict_row
from fastapi.testclient import TestClient
from PIL import Image

from database import connect_db
from recall_bank_import import load_bank,import_bank
from recall_bank_grading import grade_rule,grade_essay
from recall_bank_service import save_grade,attempt_items,update_attempt_status
from recall_bank_worker import run_recall_once
from recall_math import short_verdict
from worker_config import WorkerSettings,load_adapter
from worker import run_once
from main import app
from account_support import member_fixture,authenticated_client

ROOT=Path(__file__).resolve().parents[1]
REPO=Path(os.environ.get('TEST_AI_REPO',str(ROOT/'ai_model')))


def essay_output(answer,statuses=('MET','MET','MET'),*,review=False,critical=False):
    return {'semanticSimilarity':.99,'rubric':[
        {'key':k,'status':status,'evidence':answer[:100] if status!='NOT_MET' else '', 'rationale':'합성 검증용 근거'}
        for k,status in zip(('CONCEPT','REASON','MISCONCEPTION'),statuses)],
        'contradictions':[{'studentClaim':answer[:50],'whyIncorrect':'합성 반례','critical':True}] if critical else [],
        'feedback':{'strength':'임의 인용을 공개하지 않는다','missing':'','correction':'','nextAction':'조건을 설명할까요?'},
        'needsReview':review}


class FakeProvider:
    model='test-provider-no-network'
    def __init__(self,result,mode='live'):
        self.result=result;self.mode=mode;self.calls=0
    def ask_json(self,*args,**kwargs):
        self.calls+=1
        # Intentionally ignores callback: server must validate the output itself.
        if isinstance(self.result,Exception):raise self.result
        return copy.deepcopy(self.result),{'mode':self.mode}


class BankIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.questions,cls.courses=load_bank()

    def test_all_480_codes_answers_choices_sources_and_audited_keys(self):
        spec=importlib.util.spec_from_file_location('audit',ROOT/'vendor/recall_ai/12_코드/recall_essay/verify_bank.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        module.BASE=ROOT/'data/recall_bank'
        self.assertEqual(len(module.verify()),7)
        for q in self.questions:
            if q['type']!='ESSAY':
                result=grade_rule(q,q['correctAnswer'])
                self.assertEqual(result['verdict'],'CORRECT',q['id'])
            self.assertEqual(q['provenance']['primarySource']['conceptCode'],q['conceptCode'])

    def test_wrong_choices_and_blanks(self):
        for kind in ('TRUE_FALSE','MULTIPLE_CHOICE'):
            q=next(q for q in self.questions if q['type']==kind)
            wrong=next(o['id'] for o in q['options'] if o['id']!=q['correctAnswer'])
            self.assertEqual(grade_rule(q,wrong)['verdict'],'INCORRECT')
            self.assertEqual(grade_rule(q,'')['verdict'],'BLANK')

    def test_fraction_decimal_polynomial_unicode_and_integral_equivalence(self):
        for a,b in [('0.5','1/2'),('2(x+1)','2*x+2'),('(x-3)(x+3)','x²-9'),('x²+7+C','x^2+C'),('＋003','3')]:
            with self.subTest(a=a,b=b):self.assertEqual(short_verdict(a,[b]),'CORRECT')

    def test_math_unknowns_are_reviewed_and_proven_errors_are_incorrect(self):
        for a,b in [('x^2','x^2+C'),('1/x','x^-1'),('수학적 다른 표현','원래 표현'),('__import__("os")','3'),('9^999999','3')]:
            with self.subTest(a=a):self.assertEqual(short_verdict(a,[b]),'NEEDS_REVIEW')
        self.assertEqual(short_verdict('4',['3']),'INCORRECT')
        self.assertEqual(short_verdict('x^2+1',['x^2+2']),'INCORRECT')
        self.assertEqual(short_verdict('',['3']),'BLANK')

    def test_essay_rubric_full_partial_contradiction_and_review(self):
        question=next(q for q in self.questions if q['type']=='ESSAY')
        answer=question['correctAnswer']
        for statuses,review,critical,expected,score in [
                (('MET','MET','MET'),False,False,'CORRECT',4),
                (('MET','PARTIAL','NOT_MET'),False,False,'PARTIAL',2.2),
                (('MET','NOT_MET','NOT_MET'),False,False,'INCORRECT',1.2),
                (('MET','MET','MET'),False,True,'INCORRECT',1.5),
                (('MET','MET','MET'),True,False,'NEEDS_REVIEW',None)]:
            result=grade_essay(question,answer,FakeProvider(essay_output(answer,statuses,review=review,critical=critical)),REPO)
            self.assertEqual(result['verdict'],expected)
            self.assertEqual(result['score'],score)
            self.assertFalse(result['bktEligible'])
            self.assertEqual(set(result['feedback']),{'wellUnderstood','missing','misunderstood','correctConcept','nextLearningQuestion','notice'})

    def test_essay_bad_quotes_schema_mock_and_timeout_never_finalize(self):
        q=next(q for q in self.questions if q['type']=='ESSAY');answer=q['correctAnswer']
        bad=essay_output(answer);bad['rubric'][0]['evidence']='답안에 없는 가짜 인용'
        empty=essay_output(answer);empty['rubric'][0]['evidence']=''
        for provider in [FakeProvider(bad),FakeProvider(empty),FakeProvider({}),
                         FakeProvider(TimeoutError()),FakeProvider(essay_output(answer),mode='mock')]:
            result=grade_essay(q,answer,provider,REPO)
            self.assertEqual(result['verdict'],'NEEDS_REVIEW')
            self.assertIsNone(result['score'])


@unittest.skipUnless(os.environ.get('RUN_RECALL_BANK_DB_TESTS')=='1','use tests/run_account_isolation.py')
class RecallBankDBTests(unittest.TestCase):
    def admin(self):
        return psycopg.connect(os.environ['TEST_ADMIN_DSN'],autocommit=True,row_factory=dict_row)

    def setUp(self):
        flags=patch.dict(os.environ,{'RECALL_BANK_ENABLED':'true','RECALL_BANK_AUDIENCE':'test',
            'AI_WORKER_ENABLED':'true','AI_MOCK':'1','AI_REPO_PATH':str(REPO)})
        flags.start();self.addCleanup(flags.stop)
        self.user,self.tokens=member_fixture();self.owner=self.user['id']
        self.http=authenticated_client(self.tokens);self.addCleanup(self.http.close)
        self.other_user,self.other_tokens=member_fixture()
        self.other=authenticated_client(self.other_tokens);self.addCleanup(self.other.close)
        with connect_db() as c:
            self.subject=c.execute("SELECT id FROM public.subjects WHERE code='MATH'").fetchone()['id']
        self.session=self.check(self.http.post('/api/v1/sessions',json={'clientRequestId':str(uuid4()),'subjectId':str(self.subject)}))['sessionId']
        image=io.BytesIO();Image.new('RGB',(32,32),'white').save(image,format='PNG')
        file=self.check(self.http.post('/api/v1/files',files={'file':('synthetic.png',image.getvalue(),'image/png')},
                                      data={'clientUploadId':str(uuid4())}))
        sub=self.check(self.http.post('/api/v1/submissions',json={'clientRequestId':str(uuid4()),'sessionId':self.session,
            'type':'PROBLEM_SOLVING','inputMethod':'GALLERY','fileIds':[file['fileId']]}),201)
        self.submission=sub['submissionId']
        self.check(self.http.post(f"/api/v1/submissions/{self.submission}/evaluate",json={'clientRequestId':str(uuid4())}),202)
        adapter=load_adapter(REPO);client=adapter.make_client(mock=True)
        settings=WorkerSettings(True,REPO,True,'')
        self.assertTrue(run_once(settings,adapter,client,use_heartbeat=False))
        self.check(self.http.post(f"/api/v1/submissions/{self.submission}/transcription/confirm",
                                  json={'version':1,'edits':[],'answers':[]}),202)
        self.assertTrue(run_once(settings,adapter,client,use_heartbeat=False))
        self.addCleanup(self.cancel_queued)

    def cancel_queued(self):
        with self.admin() as c:
            c.execute("UPDATE public.recall_bank_items SET grading_status='NEEDS_REVIEW',lease_token=NULL,lease_expires_at=NULL "
                      "WHERE owner_id=%s AND grading_status IN ('QUEUED','RUNNING')",(self.owner,))

    def check(self,response,status=200):
        self.assertEqual(response.status_code,status,response.json().get('errorCode') if response.headers.get('content-type','').startswith('application/json') else response.status_code)
        return response.json()

    def create(self,counts=None,request_id=None):
        body={'sessionId':self.session,'clientRequestId':str(request_id or uuid4()),
              'countsByType':counts or {'OX':1,'CHOICE':1,'SHORT':1,'ESSAY':1}}
        return self.check(self.http.post('/api/v1/recall-bank/attempts',json=body)),body

    def answer_body(self,attempt):
        with connect_db() as c:
            items=attempt_items(c,self.owner,UUID(attempt['recallAttemptId']))
        return {'answers':[{'questionNo':i['question_no'],'answer':i['payload']['correctAnswer']} for i in items]}

    def test_catalog_count_import_idempotency_roles_and_null_difficulty(self):
        with self.admin() as c:
            self.assertEqual(import_bank(c)['reused'],480)
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.recall_bank_versions').fetchone()['n'],480)
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.recall_bank_versions WHERE difficulty IS NOT NULL').fetchone()['n'],0)
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.recall_bank_questions WHERE production_public').fetchone()['n'],0)
        with connect_db() as c:
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                c.execute("UPDATE public.recall_bank_questions SET production_public=true")
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                c.execute('SELECT * FROM public.v_recall_bank_observation_events')

    def test_scope_from_evaluated_submission_weak_priority_no_keys_and_provenance(self):
        scope=self.check(self.http.get(f'/api/v1/recall-bank/sessions/{self.session}/concepts'))
        self.assertTrue(scope['conceptCodes'])
        attempt,_=self.create()
        self.assertEqual(len(attempt['questions']),4)
        for q in attempt['questions']:
            self.assertIn(q['conceptCode'],scope['conceptCodes'])
            self.assertIsNone(q['result']);self.assertIsNone(q['difficulty'])
            for key in ('correctAnswer','acceptedAnswers','expectedPoints','grading','explanation','payload','mathAudit'):
                self.assertNotIn(key,q)
        question=attempt['questions'][0]
        source=self.check(self.http.get(question['sourceUrl']))
        self.assertEqual(source['creator'],'Study Stronger 자체 제작')
        self.assertFalse(source['referenceInstitutionsAreOriginalQuestionSources'])

    def test_owner_boundaries_and_missing_scope(self):
        attempt,_=self.create()
        aid=attempt['recallAttemptId']
        for route in (f'/attempts/{aid}',f'/sessions/{self.session}/concepts'):
            self.check(self.other.get('/api/v1/recall-bank'+route),404)
        self.check(self.other.post(f'/api/v1/recall-bank/attempts/{aid}/answers',json=self.answer_body(attempt)),404)
        self.assertEqual(self.other.get('/api/v1/recall-bank/observations').json()['items'],[])
        self.check(self.other.post('/api/v1/recall-bank/attempts',json={
            'sessionId':self.session,'clientRequestId':str(uuid4()),'countsByType':{'OX':1}}),404)
        empty=self.check(self.http.post('/api/v1/sessions',json={'clientRequestId':str(uuid4()),'subjectId':str(self.subject)}))
        self.check(self.http.post('/api/v1/recall-bank/attempts',json={
            'sessionId':empty['sessionId'],'clientRequestId':str(uuid4()),'countsByType':{'OX':1}}),409)

    def test_all_types_store_records_events_and_same_answer_is_idempotent(self):
        with connect_db() as c:
            from learner_model import installed
            has_bkt=installed(c)
            before=c.execute('SELECT * FROM public.learner_concept_state WHERE owner_id=%s ORDER BY concept_code',(self.owner,)).fetchall() if has_bkt else None
            ledger=c.execute('SELECT * FROM public.learner_observation_events WHERE owner_id=%s ORDER BY id',(self.owner,)).fetchall() if has_bkt else None
        attempt,body=self.create()
        self.assertEqual(self.check(self.http.post('/api/v1/recall-bank/attempts',json=body))['recallAttemptId'],attempt['recallAttemptId'])
        self.check(self.http.post('/api/v1/recall-bank/attempts',json={**body,'countsByType':{'OX':1}}),409)
        answers=self.answer_body(attempt);aid=attempt['recallAttemptId'];url=f'/api/v1/recall-bank/attempts/{aid}/answers'
        result=self.check(self.http.post(url,json=answers))
        self.assertEqual(result['status'],'NEEDS_REVIEW')
        self.assertTrue(self.check(self.http.post(url,json=answers))['reused'])
        changed=copy.deepcopy(answers);changed['answers'][0]['answer']='different'
        self.check(self.http.post(url,json=changed),409)
        events=self.check(self.http.get('/api/v1/recall-bank/observations'))['items']
        self.assertEqual(len(events),4)
        self.assertEqual(len({e['event_key'] for e in events}),4)
        self.assertTrue(all(e['bkt_status']=='NOT_APPLIED' for e in events))
        with connect_db() as c:
            if has_bkt:
                self.assertEqual(c.execute('SELECT * FROM public.learner_concept_state WHERE owner_id=%s ORDER BY concept_code',(self.owner,)).fetchall(),before)
                self.assertEqual(c.execute('SELECT * FROM public.learner_observation_events WHERE owner_id=%s ORDER BY id',(self.owner,)).fetchall(),ledger)
        self.assertTrue(all(q['result']['score'] is None if q['questionType']=='ESSAY' else q['result']['verdict']=='CORRECT' for q in result['questions']))

    def test_blank_invalid_option_and_missing_answers(self):
        attempt,_=self.create();aid=attempt['recallAttemptId'];url=f'/api/v1/recall-bank/attempts/{aid}/answers'
        answers=self.answer_body(attempt)
        self.check(self.http.post(url,json={'answers':answers['answers'][:-1]}),400)
        invalid=copy.deepcopy(answers)
        no=next(q['questionNo'] for q in attempt['questions'] if q['questionType']=='CHOICE')
        next(a for a in invalid['answers'] if a['questionNo']==no)['answer']='invalid-choice'
        self.check(self.http.post(url,json=invalid),400)
        blanks={'answers':[{'questionNo':q['questionNo'],'answer':''} for q in attempt['questions']]}
        result=self.check(self.http.post(url,json=blanks))
        self.assertEqual(result['status'],'COMPLETED')
        self.assertTrue(all(q['result']['verdict']=='BLANK' for q in result['questions']))

    def test_repeat_history_and_concurrent_selection(self):
        first,_=self.create({'OX':1})
        with ThreadPoolExecutor(max_workers=2) as pool:
            outputs=list(pool.map(lambda _:self.create({'OX':1})[0],range(2)))
        counts=[q['priorSessionCount'] for a in [first,*outputs] for q in a['questions']]
        self.assertEqual(sorted(counts),[0,1,2])
        same=uuid4()
        with ThreadPoolExecutor(max_workers=2) as pool:
            outputs=list(pool.map(lambda _:self.create({'OX':1},same)[0],range(2)))
        self.assertEqual(outputs[0]['recallAttemptId'],outputs[1]['recallAttemptId'])

    def test_production_and_disabled_flags_hide_teacher_pending_bank(self):
        with patch.dict(os.environ,{'RECALL_BANK_AUDIENCE':'production'}):
            self.assertEqual(self.check(self.http.get('/api/v1/recall-bank/questions'))['items'],[])
            self.check(self.http.post('/api/v1/recall-bank/attempts',json={
                'sessionId':self.session,'clientRequestId':str(uuid4()),'countsByType':{'OX':1}}),409)
        with patch.dict(os.environ,{'RECALL_BANK_ENABLED':'false'}):
            self.check(self.http.get('/api/v1/recall-bank/config'),503)

    def test_authenticated_guest_and_expired_or_missing_credentials(self):
        anon=TestClient(app,base_url='http://127.0.0.1:8000');self.addCleanup(anon.close)
        self.check(anon.get('/api/v1/recall-bank/questions'),401)
        guest=self.check(anon.post('/api/v1/auth/guest',json={}),201)
        guest_client=authenticated_client(guest);self.addCleanup(guest_client.close)
        self.assertTrue(self.check(guest_client.get('/api/v1/recall-bank/questions'))['items'])
        self.check(guest_client.get(f"/api/v1/recall-bank/attempts/{self.create()[0]['recallAttemptId']}"),404)
        from service_auth import token_hash
        with self.admin() as c:
            c.execute("UPDATE public.auth_sessions SET access_expires_at=now()-interval '1 second' WHERE access_token_hash=%s",
                      (token_hash(guest['accessToken']),))
        self.check(guest_client.get('/api/v1/recall-bank/questions'),401)

    def test_essay_worker_and_regrade_keep_one_logical_observation(self):
        attempt,_=self.create({'ESSAY':1});aid=UUID(attempt['recallAttemptId']);answers=self.answer_body(attempt)
        with patch.dict(os.environ,{'AI_MOCK':'0','ANTHROPIC_API_KEY':'nonnetwork-test-only'}):
            self.check(self.http.post(f'/api/v1/recall-bank/attempts/{aid}/answers',json=answers))
        answer=answers['answers'][0]['answer'];provider=FakeProvider(essay_output(answer))
        settings=WorkerSettings(True,REPO,False,'nonnetwork-test-only')
        with connect_db() as c:
            self.assertTrue(run_recall_once(c,provider,settings,use_heartbeat=False))
        result=self.check(self.http.get(f'/api/v1/recall-bank/attempts/{aid}'))
        self.assertEqual(result['status'],'COMPLETED')
        self.assertEqual(result['questions'][0]['result']['score'],4)
        with connect_db() as c,c.transaction():
            item=attempt_items(c,self.owner,aid)[0]
            save_grade(c,item,grade_essay(item['payload'],answer,FakeProvider(
                essay_output(answer,('MET','PARTIAL','NOT_MET'))),REPO))
            update_attempt_status(c,self.owner,aid)
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.recall_bank_observations WHERE owner_id=%s',(self.owner,)).fetchone()['n'],1)
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.recall_bank_grades WHERE owner_id=%s',(self.owner,)).fetchone()['n'],2)
            self.assertEqual(c.execute('SELECT revision FROM public.recall_bank_observations WHERE owner_id=%s',(self.owner,)).fetchone()['revision'],2)

    def test_two_accounts_same_request_keys_are_independent(self):
        attempt,_=self.create({'OX':1})
        other_session=self.check(self.other.post('/api/v1/sessions',json={'clientRequestId':str(uuid4()),'subjectId':str(self.subject)}))
        # The second account cannot nominate a foreign evaluated session, even with its request ID.
        self.check(self.other.post('/api/v1/recall-bank/attempts',json={
            'clientRequestId':str(uuid4()),'sessionId':self.session,'countsByType':{'OX':1}}),404)
        self.assertEqual(self.check(self.other.get('/api/v1/recall-bank/attempts'))['items'],[])

    def test_worker_error_becomes_review_and_stale_lease_cannot_save(self):
        attempt,_=self.create({'ESSAY':1});aid=UUID(attempt['recallAttemptId']);answers=self.answer_body(attempt)
        with patch.dict(os.environ,{'AI_MOCK':'0','ANTHROPIC_API_KEY':'nonnetwork-test-only'}):
            self.check(self.http.post(f'/api/v1/recall-bank/attempts/{aid}/answers',json=answers))
        test=self
        class StealingProvider(FakeProvider):
            def ask_json(self,*args,**kwargs):
                with test.admin() as c:
                    c.execute('UPDATE public.recall_bank_items SET lease_token=%s WHERE owner_id=%s AND attempt_id=%s',
                              (uuid4(),test.owner,aid))
                return super().ask_json(*args,**kwargs)
        settings=WorkerSettings(True,REPO,False,'nonnetwork-test-only')
        with connect_db() as c:
            self.assertTrue(run_recall_once(c,StealingProvider(essay_output(answers['answers'][0]['answer'])),settings,use_heartbeat=False))
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.recall_bank_grades WHERE owner_id=%s',(self.owner,)).fetchone()['n'],0)
        with self.admin() as c:
            c.execute("UPDATE public.recall_bank_items SET lease_expires_at=now()-interval '1 second' WHERE owner_id=%s AND attempt_id=%s",(self.owner,aid))
        with connect_db() as c:
            self.assertTrue(run_recall_once(c,FakeProvider(TimeoutError()),settings,use_heartbeat=False))
        result=self.check(self.http.get(f'/api/v1/recall-bank/attempts/{aid}'))
        self.assertEqual(result['status'],'NEEDS_REVIEW');self.assertIsNone(result['questions'][0]['result']['score'])

    def test_existing_attempt_keeps_question_version_and_answer_reference(self):
        attempt,_=self.create({'OX':1});question=attempt['questions'][0]
        with self.admin() as c:
            version=c.execute('SELECT * FROM public.recall_bank_versions WHERE id=%s',(UUID(question['questionVersionId']),)).fetchone()
            from psycopg.types.json import Jsonb
            modified=copy.deepcopy(version['payload']);modified['prompt']='A later edited prompt'
            vid=uuid4()
            c.execute('INSERT INTO public.recall_bank_versions(id,question_id,version,subject_id,unit_id,concept_id,question_type,payload,payload_sha256,source_commit) '
                      'VALUES(%s,%s,2,%s,%s,%s,%s,%s,%s,%s)',(vid,version['question_id'],version['subject_id'],version['unit_id'],version['concept_id'],
                       version['question_type'],Jsonb(modified),'0'*64,version['source_commit']))
            try:
                frozen=self.check(self.http.get('/api/v1/recall-bank/attempts/'+attempt['recallAttemptId']))
                self.assertEqual(frozen['questions'][0]['questionVersion'],1)
                self.assertEqual(frozen['questions'][0]['prompt'],question['prompt'])
                result=self.check(self.http.post('/api/v1/recall-bank/attempts/'+attempt['recallAttemptId']+'/answers',json=self.answer_body(attempt)))
                self.assertEqual(result['questions'][0]['result']['verdict'],'CORRECT')
            finally:
                c.execute('DELETE FROM public.recall_bank_versions WHERE id=%s',(vid,))


if __name__=='__main__':unittest.main()
