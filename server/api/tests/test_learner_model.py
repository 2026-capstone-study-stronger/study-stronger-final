"""BKT integration against the disposable real PostgreSQL and authenticated HTTP."""
import copy
import json
import os
import unittest
from unittest.mock import patch
import psycopg
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

import test_learning_link as flows
from account_support import authenticated_client, member_fixture
from ai_workflow import queue_job
from database import connect_db
from learner_model import (PgStore, capture_assessment_context, engine, feedback_snapshot, observe_assessment_run,
                           observe_evaluation, observe_recall, settings)
from processing_storage import claim_job
from prototype_contracts import ContractError
from worker_evaluation_storage import evaluation_id_for_attempt, save_item_attempt

A, B, C = flows.A, flows.B, flows.C
ROOT = flows.ROOT


@unittest.skipUnless(os.environ.get('RUN_LEARNER_DB_TESTS')=='1','use tests/run_learning_link.py')
class LearnerModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        flows.LearningLinkTests.setUpClass.__func__(cls)

    admin = staticmethod(flows.LearningLinkTests.admin)
    setUp = flows.LearningLinkTests.setUp
    post = flows.LearningLinkTests.post
    session = flows.LearningLinkTests.session
    submission = flows.LearningLinkTests.submission
    transcribe = flows.LearningLinkTests.transcribe
    item = flows.LearningLinkTests.item
    classify = flows.LearningLinkTests.classify
    learned = flows.LearningLinkTests.learned
    bank = flows.LearningLinkTests.bank
    recall = flows.LearningLinkTests.recall
    review = flows.LearningLinkTests.review
    candidate_data = flows.LearningLinkTests.candidate_data

    def tearDown(self):
        # artifact() leaves the lease available for idempotence assertions in
        # this test. Release it before suites sharing the test database run.
        with self.admin() as c:
            c.execute(
                "UPDATE public.processing_jobs SET status='CANCELLED',lease_token=NULL,"
                "lease_expires_at=NULL,finished_at=now() "
                "WHERE owner_id=%s AND job_kind='EVALUATION' AND status='RUNNING'",
                (self.owner,),
            )
        flows.LearningLinkTests.tearDown(self)

    def state(self,code=A,owner=None):
        with connect_db() as c:
            return c.execute('SELECT * FROM public.learner_concept_state WHERE owner_id=%s AND concept_code=%s',
                             (owner or self.owner,code)).fetchone()

    def events(self,owner=None):
        with connect_db() as c:
            return c.execute('SELECT * FROM public.learner_observation_events WHERE owner_id=%s ORDER BY applied_at,id',
                             (owner or self.owner,)).fetchall()

    def profile(self,grade=2,scale=9,exam='MOCK'):
        response=self.client.patch('/api/v1/me',json={'mathGrade':grade,'mathGradeScale':scale,'mathExamType':exam})
        self.assertEqual(response.status_code,200,response.text)

    def practice(self,question_id,answer='1'):
        run=self.post('/question-runs',{'clientRequestId':str(uuid4()),'questionIds':[str(question_id)]})
        body={'answers':[{'itemId':x['itemId'],'answer':answer} for x in run['items']]}
        result=self.post('/question-runs/'+run['runId']+'/answers',body)
        return run,body,result

    def artifact(self,*,level='충족',errors=None,review=False,learned=None,weak=(),difficulty=None):
        sub,s,fid,vid,_,_,tr=learned or self.learned()
        with connect_db() as c,c.transaction():
            source=c.execute('SELECT * FROM public.artifact_submissions WHERE owner_id=%s AND id=%s',
                             (self.owner,UUID(sub['submissionId']))).fetchone()
            ver=c.execute('SELECT * FROM public.transcription_versions WHERE owner_id=%s AND id=%s',(self.owner,vid)).fetchone()
            request_id=uuid4()
            c.execute('INSERT INTO public.ai_pipeline_requests(owner_id,request_id,submission_id) VALUES(%s,%s,%s)',
                      (self.owner,request_id,source['id']))
            queued=queue_job(c,self.owner,source,request_id,'EVALUATION',ver)
            job=claim_job(c,self.owner,queued['id'],60)
        payload=json.loads((ROOT/'contracts/ai_20261027/examples/02_evaluation_result.completed.example.json').read_text())
        eid=evaluation_id_for_attempt(job['id'],0,1)
        payload.update(submissionId=sub['submissionId'],evaluationId=str(eid),completedAt=datetime.now(timezone.utc).isoformat())
        ev=payload['evaluation'];ev.update(itemLabel='fixture-1',mainConceptId=A,transcriptionId=tr['transcriptionId'],
                                         transcriptionVersion=1,errors=errors or [],uncertainty=[],
                                         weakConcepts=[{'conceptId':code,'name':'보완 개념','reason':'합성 보완 근거','priority':n,'masteryScore':.3}
                                                       for n,code in enumerate(weak,1)])
        if difficulty:ev['difficulty']={'basis':'AI_ESTIMATE','value':difficulty}
        if review:ev['resultStatus']='NEEDS_REVIEW';ev['reviewReasons']=['EXPLICIT_TEST_REVIEW']
        score={'충족':2,'부분충족':1,'미충족':0}[level]
        ev['criteria'][0].update(level=level,score=score,grade={2:'A',1:'B',0:'C'}[score])
        ev.update(score=score+1,normalizedScore=(score+1)/4,grade='B' if score+1>=2 else 'C')
        for criterion in ev['criteria']:criterion['evidenceBlockIds']=['p1-b2']
        raw=json.loads((ROOT/'contracts/ai_20261027/examples/03_llm_eval_output.raw.example.json').read_text())
        with connect_db() as c:
            save_item_attempt(c,self.owner,job['id'],job['lease_token'],item_index=0,attempt_no=1,payload=payload,raw_output=raw)
        return eid,job,payload,raw

    def set_mastery(self,code,mastery,observations):
        with self.admin() as c:
            c.execute('INSERT INTO public.learner_accounts(owner_id) VALUES(%s) ON CONFLICT DO NOTHING',(self.owner,))
            c.execute('INSERT INTO public.learner_concept_state(owner_id,concept_code,mastery,observations,slips,source,observed_at) '
                      "VALUES(%s,%s,%s,%s,0,'DEFAULT',now()) ON CONFLICT(owner_id,concept_code) DO UPDATE "
                      'SET mastery=excluded.mastery,observations=excluded.observations',(self.owner,code,mastery,observations))

    def test_evaluated_concepts_join_session_review_scope_for_lookup_and_run(self):
        learned=self.learned()
        _,s,*_=learned
        qa=self.bank()[0];qb=self.bank(primary=B)[0]
        before=self.candidate_data(s)
        self.assertEqual({i['questionId'] for i in before['items']},{str(qa)})
        self.assertEqual(before['evaluationLinks'],[])
        bad=self.client.post('/api/v1/question-runs',json={'clientRequestId':str(uuid4()),'sessionId':s['sessionId'],'conceptKeys':['SERVICE:'+B],'count':1})
        self.assertEqual(bad.status_code,400,bad.text)
        self.artifact(learned=learned,weak=[B],difficulty='MEDIUM')
        after=self.candidate_data(s,conceptKeys=['SERVICE:'+B])
        self.assertEqual([i['questionId'] for i in after['items']],[str(qb)])
        self.assertEqual({(x['conceptKey'],x['role']) for x in after['evaluationLinks']},{('SERVICE:'+A,'PRIMARY'),('SERVICE:'+B,'SUPPLEMENTARY')})
        request=str(uuid4())
        run=self.review(s,count=1,key=request,conceptKeys=['SERVICE:'+B])
        self.assertEqual([i['questionId'] for i in run['items']],[str(qb)])
        self.assertTrue(self.review(s,count=1,key=request,conceptKeys=['SERVICE:'+B])['reused'])
        conflict=self.client.post('/api/v1/question-runs',json={'clientRequestId':request,'sessionId':s['sessionId'],'count':1})
        self.assertEqual((conflict.status_code,conflict.json()['errorCode']),(409,'RUN_REQUEST_CONFLICT'))
        done=self.post('/question-runs/'+run['runId']+'/answers',{'answers':[{'itemId':run['items'][0]['itemId'],'answer':'1'}]})
        self.assertEqual(done['status'],'COMPLETED')
        other=self.review(s,count=1)
        self.assertEqual(other['review']['scope']['concepts'][-1]['source'],'EVALUATION')

    def test_session_review_and_bank_order_follow_bkt_and_ignore_missing_state(self):
        learned=self.learned()
        _,s,*_=learned
        easy=self.bank(rate=.9,format='INTEGER',unitCode='MATH-2022-CM1-POLY')[0]
        hard=self.bank(rate=.2,format='INTEGER',unitCode='MATH-2022-CM1-POLY')[0]
        with self.admin() as c:
            unit=str(c.execute('SELECT unit_id FROM public.question_versions v JOIN public.questions q ON q.id=v.question_id WHERE q.id=%s',(easy,)).fetchone()['unit_id'])
        def listed(path,params):
            response=self.client.get(path,params=params)
            self.assertEqual(response.status_code,200,response.text)
            return response.json()
        def session_order():return [i['questionId'] for i in listed('/api/v1/sessions/'+s['sessionId']+'/review-candidates',{})['items']]
        def bank_order():return [i['questionId'] for i in listed('/api/v1/questions/explore',{'unitId':unit})['items']]
        self.set_mastery(A,.1,0)   # default prior: no evidence, so no BKT signal
        item=listed('/api/v1/sessions/'+s['sessionId']+'/review-candidates',{})['items'][0]
        self.assertNotIn('BKT_LEVEL_FIT',[x['code'] for x in item['recommendation']['signals']])
        self.assertEqual(session_order(),sorted(session_order(),key=lambda q:q))
        self.set_mastery(A,.1,6)
        self.assertEqual(session_order(),[str(easy),str(hard)]);self.assertEqual(bank_order()[:2],[str(easy),str(hard)])
        self.set_mastery(A,.95,6)
        self.assertEqual(session_order(),[str(hard),str(easy)]);self.assertEqual(bank_order()[:2],[str(hard),str(easy)])
        page=listed('/api/v1/questions/explore',{'unitId':unit,'limit':1,'offset':1})
        self.assertEqual([i['questionId'] for i in page['items']],[str(easy)])
        self.assertEqual((page['hasMore'],page['total']),(False,2))
        top=listed('/api/v1/questions/explore',{'unitId':unit,'limit':1})['items'][0]
        self.assertTrue(any('도전' in r for r in top['recommendationReasons']))
        self.assertEqual([i['questionId'] for i in listed('/api/v1/questions/explore',{'unitId':unit,'difficulty':'EASY'})['items']],[str(easy)])
        review=self.review(s,count=1)
        self.assertEqual(review['items'][0]['questionId'],str(hard))

    def test_profile_priors_scales_delete_and_existing_observations(self):
        self.profile(1)
        self.assertAlmostEqual(self.state()['mastery'],(0.84-0.2)/0.7)
        with connect_db() as c:
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.learner_concept_state WHERE owner_id=%s',(self.owner,)).fetchone()['n'],120)
        self.assertEqual(self.events(),[])
        qid,*_=self.bank(rate=None)
        self.practice(qid)
        before=self.state()
        self.profile(4,5,'SCHOOL')
        self.assertEqual(self.state(),before)
        self.assertAlmostEqual(self.state(B)['mastery'],(0.32-0.2)/0.7)
        response=self.client.patch('/api/v1/me',json={'mathGrade':None})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.state(),before)
        self.assertEqual(response.json()['mathExamType'],'MOCK')
        self.assertEqual(response.json()['mathGrades']['MOCK']['grade'],1)
        self.assertAlmostEqual(self.state(B)['mastery'],(0.84-0.2)/0.7)
        response=self.client.patch('/api/v1/me',json={'mathGrades':{'MOCK':None}})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.state(),before)
        self.assertIsNone(self.state(B))

    def test_separate_exam_grades_sync_priors_without_overwriting_observed_concepts(self):
        school={'grade':4,'gradeScale':5,'examDate':None}
        mock={'grade':1,'gradeScale':9,'examDate':None}
        response=self.client.patch('/api/v1/me',json={'mathGrades':{'SCHOOL':school,'MOCK':mock}})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['mathGrades'],{'SCHOOL':school,'MOCK':mock,'CSAT':None})
        self.assertEqual(response.json()['mathExamType'],'MOCK')
        self.assertEqual(self.events(),[])
        qid,*_=self.bank(rate=None)
        self.practice(qid)
        observed=self.state();events=self.events()
        response=self.client.patch('/api/v1/me',json={'mathGrades':{'MOCK':None}})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['mathGrades'],{'SCHOOL':school,'MOCK':None,'CSAT':None})
        self.assertEqual(response.json()['mathExamType'],'SCHOOL')
        self.assertEqual(self.state(),observed)
        self.assertEqual(self.events(),events)
        self.assertAlmostEqual(self.state(B)['mastery'],(0.32-0.2)/0.7)

    def test_failed_prior_sync_rolls_back_exam_grade_update(self):
        self.profile(2)
        before=self.client.get('/api/v1/me').json()
        state=self.state();events=self.events()
        with patch('learner_model.sync_profile',side_effect=RuntimeError('forced prior synchronization failure')):
            with self.assertRaisesRegex(RuntimeError,'forced prior synchronization failure'):
                self.client.patch('/api/v1/me',json={'mathGrades':{'SCHOOL':{'grade':4,'gradeScale':5}}})
        self.assertEqual(self.client.get('/api/v1/me').json(),before)
        self.assertEqual(self.state(),state)
        self.assertEqual(self.events(),events)

    def test_artifact_atomic_hook_and_retry_deduplication(self):
        eid,job,payload,raw=self.artifact()
        self.assertEqual(self.state()['observations'],1)
        self.assertAlmostEqual(self.state()['mastery'],.7875)
        with connect_db() as c:
            save_item_attempt(c,self.owner,job['id'],job['lease_token'],item_index=0,attempt_no=1,payload=payload,raw_output=raw)
        self.assertEqual(self.state()['observations'],1)
        self.assertEqual(len(self.events()),1)
        self.assertEqual(self.events()[0]['activity'],'ARTIFACT')

    def test_review_needed_artifact_does_not_change_mastery(self):
        self.artifact(review=True)
        self.assertIsNone(self.state())
        self.assertEqual(self.events(),[])

    def test_completed_evaluation_to_immediate_practice_and_learning_record(self):
        qid, *_ = self.bank(rate=.6)
        eid,job,payload,raw = self.artifact()
        sid = payload['submissionId']
        queue = '/api/v1/reviews/immediate-questions'
        result_path = f'/api/v1/submissions/{sid}/review-questions?itemIndex=0'
        # The worker registered the bank ID before either GET, not on first view.
        with connect_db() as c:
            save_item_attempt(c,self.owner,job['id'],job['lease_token'],item_index=0,attempt_no=1,payload=payload,raw_output=raw)
            self.assertEqual(c.execute('SELECT question_id FROM public.evaluation_recommendations '
                'WHERE owner_id=%s AND evaluation_id=%s',(self.owner,eid)).fetchall(),[{'question_id':qid}])
        for _ in range(2):
            self.assertEqual([q['questionId'] for q in self.client.get(result_path).json()['items']],[str(qid)])
            queued = self.client.get(queue).json()['items']
            self.assertEqual([(q['sourceSubmissionId'],q['questionId']) for q in queued],[(sid,str(qid))])
        _,tokens = member_fixture()
        start = {'clientRequestId':str(uuid4()),'sourceSubmissionId':sid,'questionIds':[str(qid)]}
        with authenticated_client(tokens) as other:
            self.assertEqual(other.get(queue).json()['items'],[])
            self.assertEqual(other.get(result_path).status_code,404)
            self.assertEqual(other.post('/api/v1/question-runs',json=start).status_code,404)
        with self.admin() as c:
            def facts(table):
                return c.execute(f'SELECT * FROM public.{table} WHERE owner_id=%s ORDER BY 1',(self.owner,)).fetchall()
            before = {t:facts(t) for t in ('review_tasks','exp_ledger','user_growth','course_ratings','rating_attempts')}
            run = self.post('/question-runs',start)
            self.assertEqual(run['sourceSubmissionId'],sid)
            self.assertNotIn('correctAnswer',run['items'][0])
            body = {'answers':[{'itemId':run['items'][0]['itemId'],'answer':'1'}]}
            path = '/question-runs/'+run['runId']+'/answers'
            result = self.post(path,body)
            self.assertTrue(result['items'][0]['isCorrect'])
            self.assertTrue(result['items'][0]['explanation'])
            self.assertEqual(result['ratingStatus'],'PRACTICE')
            self.assertTrue(self.post(path,body)['reused'])
            self.assertEqual(before,{t:facts(t) for t in before})
        self.assertEqual(self.client.get(queue).json()['items'],[])
        self.assertIn(run['runId'],[r['runId'] for r in self.client.get('/api/v1/question-runs?status=COMPLETED').json()['items']])
        self.assertEqual([e['activity'] for e in self.events()],['ARTIFACT','REVIEW'])
        self.assertEqual(self.state()['observations'],2)

    def test_calculation_error_records_slip_without_concept_failure(self):
        self.artifact(errors=[{'type':'CALCULATION_ERROR','description':'synthetic arithmetic slip',
            'conceptId':A,'evidenceBlockIds':['p1-b2']}])
        self.assertEqual(self.state()['slips'],1)
        self.assertAlmostEqual(self.state()['mastery'],.7875)

    def test_no_difficulty_practice_and_frozen_concept_mapping(self):
        qid,vid,_=self.bank(rate=None)
        run=self.post('/question-runs',{'clientRequestId':str(uuid4()),'questionIds':[str(qid)]})
        with self.admin() as c:
            scope=c.execute('SELECT id FROM question_mapping.review_scopes WHERE question_version_id=%s',(vid,)).fetchone()
            c.execute('UPDATE question_mapping.review_scope_concepts SET concept_code=%s WHERE scope_id=%s AND role=%s',(B,scope['id'],'PRIMARY'))
        body={'answers':[{'itemId':run['items'][0]['itemId'],'answer':'1'}]}
        self.post('/question-runs/'+run['runId']+'/answers',body)
        self.post('/question-runs/'+run['runId']+'/answers',body)
        self.assertEqual(self.state()['observations'],1)
        self.assertIsNone(self.state(B))
        event=self.events()[0]
        self.assertEqual(event['activity'],'QUESTION_BANK')
        self.assertEqual(event['answer_format'],'CHOICE')
        self.assertEqual(event['parameters']['baseParameters']['pGuess'],.2)
        self.assertEqual(event['parameters']['pGuess'],.36)
        self.assertIsNone(event['difficulty_basis'])

    def test_review_run_updates_primary_and_only_proven_required_concepts(self):
        _,session,*_=self.learned((A,B))
        self.bank(required=(B,),rate=None)
        run=self.post('/question-runs',{'clientRequestId':str(uuid4()),'sessionId':session['sessionId'],'count':1,'difficulty':'ALL'})
        self.post('/question-runs/'+run['runId']+'/answers',{'answers':[{'itemId':run['items'][0]['itemId'],'answer':'1'}]})
        self.assertEqual(self.state()['observations'],1);self.assertEqual(self.state(B)['observations'],1)
        self.assertEqual({r['activity'] for r in self.events()},{'REVIEW'})

    def test_recall_all_four_formats_use_frozen_credit_and_ignore_blank(self):
        _,session,*_=self.learned()
        recall=self.recall(session)
        rid=UUID(recall['recallId'])
        # The fixtures supply frozen, already-graded evidence. This tests the
        # storage contract for dictionary questions, not generated answer keys.
        with self.admin() as c,c.transaction():
            first=c.execute('SELECT * FROM public.recall_answers WHERE recall_id=%s ORDER BY question_no LIMIT 1',(rid,)).fetchone()
            context=c.execute('SELECT * FROM public.recall_question_contexts WHERE recall_id=%s ORDER BY question_no LIMIT 1',(rid,)).fetchone()
            c.execute('DELETE FROM public.recall_question_contexts WHERE recall_id=%s',(rid,))
            c.execute('DELETE FROM public.recall_answers WHERE recall_id=%s',(rid,))
            for no,(fmt,verdict) in enumerate(zip(('OX','CHOICE','SHORT_ANSWER','DESCRIPTIVE','OX'),('CORRECT','INCORRECT','CORRECT','PARTIAL','BLANK')),1):
                c.execute('INSERT INTO public.recall_answers(owner_id,recall_id,question_no,question_text,concept_id,verdict,is_correct) '
                    'VALUES(%s,%s,%s,%s,%s,%s,%s)',(self.owner,rid,no,'Explicit frozen fixture',first['concept_id'],verdict,verdict=='CORRECT'))
                rubric={**context['rubric'],'answerFormat':fmt,'partialCredit':.25,'nChoices':4 if fmt=='CHOICE' else None}
                c.execute('INSERT INTO public.recall_question_contexts(owner_id,session_id,recall_id,question_no,learning_item_id,question_type,'
                    'policy_id,source_snapshot,rubric) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                    (self.owner,context['session_id'],rid,no,context['learning_item_id'],fmt,context['policy_id'],Jsonb(context['source_snapshot']),Jsonb(rubric)))
            c.execute("UPDATE public.recall_attempts SET status='SUBMITTED',submitted_at=now(),grading_status='QUEUED' WHERE id=%s",(rid,))
        from recall_service import claim_grading,grading_input,save_grade
        with connect_db() as c:
            leased=claim_grading(c,60)
            inputs=grading_input(c,leased)
            results=[]
            for question,verdict in zip(inputs['questions'],('CORRECT','INCORRECT','CORRECT','PARTIAL','BLANK')):
                keys=[x['id'] for x in question['rubric']['criteria']]
                covered=keys if verdict=='CORRECT' else keys[:1] if verdict=='PARTIAL' else []
                results.append({'questionNo':question['question_no'],'verdict':verdict,'feedback':'Explicit grading fixture',
                                'coveredCriteria':covered,'missingCriteria':[x for x in keys if x not in covered]})
            save_grade(c,leased,{'results':results},provenance={'mode':'EXPLICIT_TEST_FIXTURE'})
            with self.assertRaises(ContractError):save_grade(c,leased,{'results':results})
            observe_recall(c,self.owner,rid)
        events=self.events()
        self.assertEqual(len(events),4)
        self.assertEqual({e['answer_format'] for e in events},{'OX','CHOICE','SHORT_ANSWER','DESCRIPTIVE'})
        self.assertEqual(sorted(e['observation'] for e in events),[0,.25,1,1])
        self.assertEqual(self.state()['observations'],4)

    def test_parallel_duplicate_answers_apply_once_and_snapshot_cannot_overwrite(self):
        qid,*_=self.bank(rate=None)
        run,_,_=self.practice(qid)
        owner=self.owner;run_id=UUID(run['runId'])
        def replay(_):
            with connect_db() as c:return observe_assessment_run(c,owner,run_id)
        with ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(replay,range(8)))
        self.assertEqual(len(self.events()),1)
        with connect_db() as c:
            snapshot,_=feedback_snapshot(c,owner,uuid4())
        old=snapshot.get(str(owner))
        self.practice(qid)
        snapshot.save(old)
        self.assertEqual(self.state()['observations'],2)

    def test_two_fresh_answer_transactions_do_not_lose_an_observation(self):
        qid,*_=self.bank(rate=None)
        runs=[self.post('/question-runs',{'clientRequestId':str(uuid4()),'questionIds':[str(qid)]}) for _ in range(2)]
        def submit(run):
            with authenticated_client(self.tokens) as client:
                return client.post('/api/v1/question-runs/'+run['runId']+'/answers',json={
                    'answers':[{'itemId':run['items'][0]['itemId'],'answer':'1'}]}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(submit,runs)),[200,200])
        self.assertEqual(self.state()['observations'],2)
        self.assertEqual(len(self.events()),2)
        self.assertAlmostEqual(self.state()['mastery'],.86599690795,places=5)

    def test_database_parameters_are_the_parameters_actually_used(self):
        qid,*_=self.bank(rate=None)
        with self.admin() as c:
            original=c.execute('SELECT p_learn,p_guess FROM public.learner_concept_params WHERE concept_code=%s',(A,)).fetchone()
            c.execute('UPDATE public.learner_concept_params SET p_learn=0,p_guess=.1 WHERE concept_code=%s',(A,))
        try:
            self.practice(qid)
            self.assertAlmostEqual(self.state()['mastery'],.36/(.36+.168))
            self.assertEqual(self.events()[0]['parameters']['baseParameters']['pGuess'],.1)
            self.assertEqual(self.events()[0]['parameters']['pGuess'],.28)
        finally:
            with self.admin() as c:
                c.execute('UPDATE public.learner_concept_params SET p_learn=%s,p_guess=%s WHERE concept_code=%s',
                          (original['p_learn'],original['p_guess'],A))

    def test_read_api_account_isolation_and_forgetting_does_not_persist(self):
        self.profile(1)
        result=self.client.get('/api/v1/me/mastery',params={'courseCode':'MATH-2022-CM1'})
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(len(result.json()['items']),24)
        self.assertTrue(all(x['estimatedOnly'] for x in result.json()['items']))
        qid,*_=self.bank();self.practice(qid)
        before=self.state()
        self.client.get('/api/v1/me/mastery');self.client.get('/api/v1/me/mastery')
        self.assertEqual(self.state(),before)
        _,tokens=member_fixture()
        with authenticated_client(tokens) as other:
            self.assertEqual(other.get('/api/v1/me/mastery/events').json()['items'],[])
            data=other.get('/api/v1/me/mastery').json()
            self.assertTrue(all(x['observations']==0 and x['source']=='DEFAULT' for x in data['items']))
        with connect_db() as c:
            with self.assertRaises(ContractError):observe_evaluation(c,self.owner,uuid4())

    def test_result_and_learner_failure_rollback_together(self):
        qid,*_=self.bank(rate=None)
        run=self.post('/question-runs',{'clientRequestId':str(uuid4()),'questionIds':[str(qid)]})
        body={'answers':[{'itemId':run['items'][0]['itemId'],'answer':'1'}]}
        with patch('learner_model._apply',side_effect=RuntimeError('injected write failure')):
            with self.assertRaises(RuntimeError):
                self.client.post('/api/v1/question-runs/'+run['runId']+'/answers',json=body)
        read=self.client.get('/api/v1/question-runs/'+run['runId']).json()
        self.assertEqual(read['status'],'IN_PROGRESS')
        self.assertIsNone(read['items'][0]['isCorrect'])
        self.assertEqual(self.events(),[])
        self.assertIsNone(self.state())
        self.post('/question-runs/'+run['runId']+'/answers',body)
        self.assertEqual(self.state()['observations'],1)

    def test_frozen_difficulty_and_choice_count_are_logged(self):
        qid,vid,_=self.bank(rate=.183)
        run=self.post('/question-runs',{'clientRequestId':str(uuid4()),'questionIds':[str(qid)]})
        with self.admin() as c:
            c.execute('UPDATE public.question_versions SET source_correct_rate=.785 WHERE id=%s',(vid,))
        self.post('/question-runs/'+run['runId']+'/answers',{'answers':[{'itemId':run['items'][0]['itemId'],'answer':'1'}]})
        event=self.events()[0]
        self.assertEqual(event['difficulty_basis'],'REAL')
        self.assertEqual(event['difficulty_rate'],.183)
        self.assertEqual(event['n_choices'],5)
        self.assertEqual(event['source_type'],'BANK')
        self.assertEqual(event['parameters']['pGuess'],.28)
        self.assertEqual(event['parameters']['pSlip'],.16)

    def test_runtime_cannot_edit_parameters_or_observation_ledger(self):
        qid,*_=self.bank();self.practice(qid)
        with connect_db() as c:
            for sql in ('UPDATE public.learner_observation_events SET observation=0 WHERE owner_id=%s',
                        'DELETE FROM public.learner_observation_events WHERE owner_id=%s',
                        'UPDATE public.learner_concept_params SET p_guess=.5 WHERE concept_code=%s'):
                with self.assertRaises(psycopg.errors.InsufficientPrivilege),c.transaction():
                    c.execute(sql,(A if 'concept_params' in sql else self.owner,))

    def test_predeployment_run_without_issuance_snapshot_is_not_reclassified(self):
        qid,*_=self.bank()
        run=self.post('/question-runs',{'clientRequestId':str(uuid4()),'questionIds':[str(qid)]})
        with self.admin() as c:
            c.execute('DELETE FROM learner_assessment_contexts WHERE item_id=%s',(UUID(run['items'][0]['itemId']),))
        self.post('/question-runs/'+run['runId']+'/answers',{'answers':[{'itemId':run['items'][0]['itemId'],'answer':'1'}]})
        self.assertEqual(self.events(),[])

    def test_feedback_snapshot_releases_lock_and_passes_database_parameters(self):
        eid,*_=self.artifact()
        with connect_db() as c:
            store,params=feedback_snapshot(c,self.owner,eid)
            self.assertEqual(c.info.transaction_status,psycopg.pq.TransactionStatus.IDLE)
            snapshot=store.get(str(self.owner))
            before=self.state()['observations']
            qid,*_=self.bank(rate=None)
            self.practice(qid)
            store.save(snapshot)
            self.assertEqual(self.state()['observations'],before+1)
            self.assertEqual(params[0][A]['pGuess'],.2)

    def test_classification_and_submission_are_not_mastery_evidence(self):
        self.learned()
        self.assertEqual(self.events(),[])
        self.assertIsNone(self.state())

    def test_profile_all_supported_original_scales_and_dates(self):
        for scale,exam in ((5,'SCHOOL'),(9,'SCHOOL'),(9,'MOCK'),(9,'CSAT')):
            response=self.client.patch('/api/v1/me',json={'mathGrade':2,'mathGradeScale':scale,
                'mathExamType':exam,'mathExamDate':'2025-11-01'})
            self.assertEqual(response.status_code,200,response.text)
            with connect_db() as c:
                rows=c.execute('SELECT payload FROM learner_priors WHERE owner_id=%s',(self.owner,)).fetchall()
            self.assertEqual(len(rows),7)
            self.assertTrue(all(x['payload']['examDate']=='2025-11-01' and x['payload']['weight']<1 for x in rows))
        self.assertEqual(self.events(),[])

    def test_ai_estimate_never_becomes_a_measured_rate(self):
        from learner_model import difficulty_context
        from decimal import Decimal
        self.assertEqual(difficulty_context(Decimal('.183'))['basis'],'REAL')
        result=difficulty_context(estimate={'value':'EASY','basis':'AI_ESTIMATE','correctRate':.99})
        self.assertEqual(result['basis'],'AI_ESTIMATE')
        self.assertEqual(result['rate'],.785)
        self.assertIsNone(difficulty_context(estimate={'value':'EASY','basis':'REAL','correctRate':.99})['rate'])

    def _save_fixture_feedback(self,needs_review=False):
        from feedback_storage import feedback_source,save_feedback
        eid,job,payload,raw=self.artifact()
        feedback=json.loads((ROOT/'contracts/feedback_20261101/examples/07_feedback_result.example.json').read_text())
        def remap(value):
            if isinstance(value,dict):
                return {k:('p1-b2' if k in ('blockId','quoteBlockId') else True if k=='verified' else remap(v)) for k,v in value.items()}
            if isinstance(value,list):return [remap(v) for v in value]
            return value
        feedback=remap(feedback)
        feedback.update(itemIndex=0,grade=payload['evaluation']['grade'],needsReview=needs_review,flags=[],
            personalization={'version':'learner-v0.3','conceptCode':A,'strategy':'REFUTATION','visualMissing':False})
        feedback['conceptCard']['conceptCode']=A
        for item in feedback['checks']:item['passed']=True
        with connect_db() as c:
            source=feedback_source(c,self.owner,job['id'],0)
            save_feedback(c,job,source,status='COMPLETED',payload=feedback,mode='mock')
            save_feedback(c,job,source,status='COMPLETED',payload=feedback,mode='mock')
        return feedback

    def test_confirmed_misconception_is_durable_deduplicated_and_resolved_by_next_result(self):
        self._save_fixture_feedback()
        with connect_db() as c:
            rows=c.execute('SELECT * FROM learner_misconception_events WHERE owner_id=%s',(self.owner,)).fetchall()
        self.assertEqual(len(rows),1)
        self.assertIsNone(rows[0]['outcome'])
        qid,*_=self.bank(rate=None);self.practice(qid)
        with connect_db() as c:
            self.assertEqual(c.execute('SELECT outcome FROM learner_misconception_events WHERE owner_id=%s',(self.owner,)).fetchone()['outcome'],'IMPROVED')

    def test_review_needed_feedback_does_not_confirm_misconceptions(self):
        self._save_fixture_feedback(needs_review=True)
        with connect_db() as c:
            self.assertEqual(c.execute('SELECT count(*) AS n FROM learner_misconception_events WHERE owner_id=%s',(self.owner,)).fetchone()['n'],0)

    def test_pending_answer_or_image_review_never_becomes_learning_evidence(self):
        from learner_model import evidence_holds
        for source_key in ('GYEONGGI-2025-04-COMMON-16','KICE-2023-11-COMMON-1'):
            self.assertIn(source_key,evidence_holds()['items'])
            qid,*_=self.bank(rate=None,sourceKey=source_key)
            run,body,result=self.practice(qid)
            self.assertTrue(result['items'][0]['isCorrect'])
            self.assertEqual(result['status'],'COMPLETED')
            self.assertEqual(self.events(),[])
            self.assertIsNone(self.state())
            with connect_db() as c:
                context=c.execute('SELECT provenance FROM learner_assessment_contexts WHERE item_id=%s',
                                  (UUID(run['items'][0]['itemId']),)).fetchone()['provenance']
            self.assertFalse(context['bktEligible'])
            self.assertIn(context['reason'],('ANSWER_KEY_REVIEW','IMAGE_REVIEW'))


if __name__=='__main__':unittest.main()
