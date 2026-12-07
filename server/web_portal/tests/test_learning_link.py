"""Acceptance tests: disposable PostgreSQL + actual HTTP/storage, explicit AI fixtures.

No fixture is a real exam, a real Claude result or expert curriculum approval.
"""
import copy
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import UUID,uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pypdf import PdfWriter
from PIL import Image

from account_support import authenticated_client,member_fixture
from curriculum_mapper import Mapper
from database import connect_db
from import_questions import QuestionImport,import_question
from learning_context import begin_classification,session_scope,store_classification
from prototype_contracts import ContractError
from prototype_storage import save_transcription
from question_assets import QuestionAssets
from question_review_admin import approve_asset,approve_scope
from recall_service import claim_grading,grading_input,save_grade
from worker import run_once
from worker_config import WorkerSettings,load_adapter

ROOT=Path(__file__).resolve().parents[1]
A='MATH-2022-CM1-POLY-001'
B='MATH-2022-CM1-POLY-002'
C='MATH-2022-CAL1-DIFF-001'
R='MATH-2022-CM1-POLY-101'


@unittest.skipUnless(os.environ.get('RUN_LEARNING_LINK_DB_TESTS')=='1','use tests/run_learning_link.py')
class LearningLinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get('DB_HOST','').startswith('/tmp/study-auth-tests-'):
            raise RuntimeError('disposable runner required')
        with cls.admin() as c,c.transaction():
            cls.subject=c.execute("SELECT id FROM public.subjects WHERE code='MATH'").fetchone()['id']
            cls.unit=c.execute("SELECT id FROM public.learning_units WHERE code='MATH-2022-CM1-POLY'").fetchone()['id']
            for code in (A,B,C):
                k=c.execute('SELECT k.* FROM question_mapping.qm_knowledge k JOIN public.learning_units u ON u.code=k.unit_code '
                            'JOIN public.concepts pc ON pc.unit_id=u.id WHERE pc.code=%s ORDER BY k.id LIMIT 1',(code,)).fetchone()
                c.execute("INSERT INTO question_mapping.qm_reference_links(concept_code,knowledge_id,status,method,reason,reviewed_by) "
                          "VALUES(%s,%s,'CONFIRMED','TEST_FIXTURE','Synthetic explicit link, no expert claim','fixture-admin') "
                          "ON CONFLICT(concept_code,knowledge_id) DO UPDATE SET status='CONFIRMED',reviewed_by='fixture-admin'",(code,k['id']))
            cls.dataset=c.execute("SELECT value FROM question_mapping.qm_metadata WHERE key='dataset_version'").fetchone()['value']

    @staticmethod
    def admin():
        return psycopg.connect(os.environ['TEST_ADMIN_DSN'],autocommit=True,row_factory=dict_row)

    def setUp(self):
        self.user,self.tokens=member_fixture()
        self.owner=self.user['id']
        self.client=authenticated_client(self.tokens)
        self.addCleanup(self.client.close)
        self.question_ids=[]

    def tearDown(self):
        with self.admin() as c:
            if self.question_ids:
                c.execute("UPDATE public.questions SET status='RETIRED' WHERE id=ANY(%s)",(self.question_ids,))
            c.execute('UPDATE public.learning_link_policies SET active=false')
            c.execute("UPDATE public.learning_link_policies SET active=true WHERE id IN ('classification-v1','recall-v1','difficulty-heuristic-v1','selection-v1')")

    def post(self,path,body,client=None,status=200):
        response=(client or self.client).post('/api/v1'+path,json=body)
        self.assertEqual(response.status_code,status,response.text)
        return response.json()

    def session(self,client=None,key=None):
        return self.post('/sessions',{'clientRequestId':str(key or uuid4()),'subjectId':str(self.subject),'unitId':str(self.unit)},client)

    def submission(self,client=None,owner=None,session=None,previous=None):
        client=client or self.client
        session=session or self.session(client)
        stream=io.BytesIO();pdf=PdfWriter()
        pdf.add_blank_page(width=100,height=100);pdf.add_blank_page(width=100,height=100)
        pdf.add_metadata({'/SyntheticFixture':str(uuid4())});pdf.write(stream)
        response=client.post('/api/v1/files',files={'file':('synthetic.pdf',stream.getvalue(),'application/pdf')},
                             data={'clientUploadId':str(uuid4())})
        self.assertEqual(response.status_code,200,response.text)
        fid=response.json()['fileId']
        body={'clientRequestId':str(uuid4()),'sessionId':session['sessionId'],'type':'MIXED','inputMethod':'PDF','fileIds':[fid]}
        if previous:body['previousSubmissionId']=str(previous)
        sub=self.post('/submissions',body,client,status=201)
        return sub,session,UUID(fid)

    def transcribe(self,sub,file_id,owner=None,version=1,tid=None):
        owner=owner or self.owner
        payload={'submissionId':sub['submissionId'],'transcriptionId':str(tid or uuid4()),'version':version,
                 'transcriptionStatus':'COMPLETED','sourceKind':'OCR' if version==1 else 'USER_EDIT',
                 'qualityFlags':[],'lowConfidenceCount':0,'confirmed':True,'error':None,
                 'pages':[{'page':i,'fileId':str(file_id),'pageInFile':i,'mimeType':'application/pdf'} for i in (1,2)],
                 'items':[{'itemLabel':'fixture-1','printedBlocks':[{'blockId':'p1-b1','page':1,'content':'[합성 문제] 다항식의 연산과 항등식을 어떻게 연결할지 설명한다.'}],
                           'studentBlocks':[{'blockId':'p1-b2','page':1,'content':'[합성 학생 기록] 동류항을 모아 연산한다. 항등식은 모든 x에 성립한다.',
                                             'lowConfidence':False,'edited':False}]},
                          {'itemLabel':'fixture-2','printedBlocks':[{'blockId':'p2-b1','page':2,'content':'[합성 문제] 함수의 미분계수를 정의로 구한다.'}],
                           'studentBlocks':[{'blockId':'p2-b2','page':2,'content':'[합성 학생 기록] 미분계수는 차분몫의 극한이고 극한의 존재를 확인한다.',
                                             'lowConfidence':False,'edited':False}]}]}
        with connect_db() as c,c.transaction():
            vid=save_transcription(c,owner,payload)
        return vid,payload

    def item(self,code,file_id,**extra):
        unit='-'.join(code.split('-')[:-1]);major='-'.join(unit.split('-')[:-1])
        page=2 if code==C else 1
        return {'subjectCode':'MATH','majorUnitCode':major,'unitCode':unit,
                'conceptNamespace':'REFERENCE_STAGING' if code==R else 'SERVICE','conceptCode':code,
                'observation':'STUDENT_WORK','importance':'CORE','confidence':.95,'rationale':'Synthetic observed work evidence.',
                'evidence':[{'fileId':str(file_id),'page':page,'pageInFile':page,'blockId':f'p{page}-b2','itemIndex':page-1}],**extra}

    def classify(self,sub,vid,items,owner=None,request=None,store=True):
        owner=owner or self.owner
        payload={'schemaVersion':'learning-context-v1','datasetVersion':self.dataset,'items':items}
        with connect_db() as c,c.transaction():
            row=begin_classification(c,owner,UUID(sub['submissionId']),vid,request or uuid4(),model='explicit-test-fixture',prompt_version='fixture-v1')
            if store:row=store_classification(c,owner,row['id'],payload)
        return row,payload

    def learned(self,codes=(A,),client=None,owner=None,session=None):
        sub,session,fid=self.submission(client,owner,session)
        vid,tr=self.transcribe(sub,fid,owner)
        cl,payload=self.classify(sub,vid,[self.item(code,fid) for code in codes],owner)
        return sub,session,fid,vid,cl,payload,tr

    def scope(self,session,client=None):
        response=(client or self.client).get('/api/v1/sessions/'+session['sessionId']+'/learning-context')
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def bank(self,primary=A,required=(),supporting=(),rate=.7,format='CHOICE',status='ACTIVE',approve=True,**extra):
        codes=list(dict.fromkeys([primary,*required,*supporting]))
        body={'sourceKey':'learning-fixture:'+uuid4().hex,'sourceType':'TEST_FIXTURE','subjectCode':'MATH',
              'unitCode':None,'conceptCodes':codes,'format':format,
              'prompt':'[합성 테스트 문항] 정의와 조건을 확인하는 예제이며 실제 기출이 아닙니다.',
              'correctAnswer':'1','explanation':'[합성 테스트 해설] 정답 예시 1.','status':status,
              'choices':[{'id':str(i),'text':f'[합성 보기] {i}'} for i in range(1,6)] if format=='CHOICE' else [],
              'review':{'checkedBy':'fixture-admin','checked':{'prompt':True,'answer':True,'explanation':True,'classification':True}},**extra}
        if rate is not None:body.update(correctRate=rate,correctRateSource='synthetic fixture',correctRateSourceUrl='https://example.invalid/fixture')
        with self.admin() as c,c.transaction():
            vid=import_question(c,QuestionImport.model_validate(body),mapping=True)
            qid=c.execute('SELECT question_id FROM public.question_versions WHERE id=%s',(vid,)).fetchone()['question_id']
            self.question_ids.append(qid)
            job=c.execute('SELECT id FROM question_mapping.qm_jobs WHERE source_key=%s AND version=1',(body['sourceKey'],)).fetchone()['id']
            rows=c.execute('SELECT concept_code FROM question_mapping.qm_question_concepts WHERE job_id=%s',(job,)).fetchall()
            for r in rows:
                code=r['concept_code']
                c.execute('UPDATE question_mapping.qm_question_concepts SET role=%s WHERE job_id=%s AND concept_code=%s',
                          ('PRIMARY' if code==primary else 'SUPPORTING',job,code))
                if approve:
                    Mapper(connection=c).review_question(job,code,'approve' if code in codes else 'reject','fixture-admin','synthetic mapping review')
            if approve:approve_scope(c,vid,reviewer='fixture-admin',note='Synthetic complete essential-concept fixture',complete=True,required_codes=required)
        return qid,vid,body

    def candidate_data(self,session,**params):
        response=self.client.get('/api/v1/sessions/'+session['sessionId']+'/review-candidates',params=params)
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def review(self,session,count=1,difficulty='ALL',client=None,key=None,**extra):
        return self.post('/question-runs',{'clientRequestId':str(key or uuid4()),'sessionId':session['sessionId'],
                                         'count':count,'difficulty':difficulty,**extra},client)

    def recall(self,session,client=None,key=None,**extra):
        return self.post('/recalls',{'clientRequestId':str(key or uuid4()),'sessionId':session['sessionId'],**extra},client,status=201)

    def test_bulk_image_approval_retains_transcription_history_and_requires_known_scope(self):
        _, session, *_ = self.learned()
        qid, vid, _ = self.bank()
        with self.admin() as c:
            c.execute("UPDATE public.question_versions SET content_mode='IMAGE_PRIMARY',text_transcription_pending=true WHERE id=%s", (vid,))
        with patch('review_selection.assets_ready', return_value=True):
            self.assertEqual(self.candidate_data(session)['availableCount'], 0)
            with self.admin() as c:
                c.execute("UPDATE public.question_versions SET collection_provenance=%s WHERE id=%s", (Jsonb({'aiClassification':{'approvalBasis':'USER_BULK_AI_APPROVAL'}}),vid))
            self.assertEqual(self.candidate_data(session)['availableCount'], 1)
            with self.admin() as c:
                c.execute('UPDATE public.question_versions SET delivery_ready=false WHERE id=%s', (vid,))
            self.assertEqual(self.candidate_data(session)['availableCount'], 0)

    def test_bulk_scope_prefilter_never_relaxes_unstudied_required_concepts(self):
        _, session, *_ = self.learned()
        _, vid, _ = self.bank(required=(C,))
        with self.admin() as c:
            c.execute("UPDATE public.question_versions SET content_mode='IMAGE_PRIMARY',text_transcription_pending=true,collection_provenance=%s WHERE id=%s", (Jsonb({'aiClassification':{'approvalBasis':'USER_BULK_AI_APPROVAL'}}),vid))
        with patch('review_selection.assets_ready', return_value=True):
            data = self.candidate_data(session)
            self.assertEqual(data['availableCount'], 0)
            self.assertGreater(data['excludedReasons'].get('UNSTUDIED_REQUIRED_CONCEPT',0),0)

    def test_unit_bank_difficulty_reasons_and_personal_history(self):
        q,vid,_=self.bank(rate=.9,format='INTEGER',unitCode='MATH-2022-CM1-POLY')
        with self.admin() as c:
            uid=str(c.execute('SELECT unit_id FROM public.question_versions WHERE id=%s',(vid,)).fetchone()['unit_id'])
        response=self.client.get('/api/v1/questions/explore',params={'unitId':uid,'difficulty':'EASY'})
        self.assertEqual(response.status_code,200,response.text)
        question=next(x for x in response.json()['items'] if x['questionId']==str(q))
        self.assertEqual(question['correctRate'],.9)
        self.assertTrue(question['recommendationReasons']);self.assertNotIn('correctAnswer',question)
        self.assertEqual(question['progress']['attempts'],0)
        run=self.post('/question-runs',{'clientRequestId':str(uuid4()),'questionIds':[str(q)]})
        self.post('/question-runs/'+run['runId']+'/answers',{'answers':[{'itemId':run['items'][0]['itemId'],'answer':'1'}]})
        history=self.client.get('/api/v1/question-runs?status=COMPLETED').json()['items']
        self.assertTrue(any(x['runId']==run['runId'] for x in history))
        response=self.client.get('/api/v1/questions/explore',params={'unitId':uid,'difficulty':'EASY'})
        question=next(x for x in response.json()['items'] if x['questionId']==str(q))
        self.assertEqual(question['progress']['attempts'],1)
        other,tokens=member_fixture();foreign=authenticated_client(tokens)
        self.addCleanup(foreign.close)
        question=next(x for x in foreign.get('/api/v1/questions/explore',params={'unitId':uid,'difficulty':'EASY'}).json()['items'] if x['questionId']==str(q))
        self.assertEqual(question['progress']['attempts'],0)
        self.assertFalse(any(x['runId']==run['runId'] for x in foreign.get('/api/v1/question-runs?status=COMPLETED').json()['items']))

    def test_core_collection_has_stable_identity_and_approved_members(self):
        self.bank(rate=.5,unitCode='MATH-2022-CM1-POLY')
        first=self.client.get('/api/v1/questions/collections');self.assertEqual(first.status_code,200,first.text)
        group=next(g for g in first.json()['items'] if g['collectionKey']=='MATH-2022-CM1-POLY')
        second=self.client.get('/api/v1/questions/collections').json()['items']
        self.assertEqual(group,next(g for g in second if g['collectionKey']==group['collectionKey']))
        page=self.client.get('/api/v1/questions/explore',params={'collectionKey':group['collectionKey']})
        self.assertEqual(page.status_code,200,page.text)
        self.assertEqual(len(page.json()['items']),group['questionCount'])
        self.assertTrue(all(x['unitCode']==group['collectionKey'] for x in page.json()['items']))
        self.assertEqual(self.client.get('/api/v1/questions/explore?collectionKey=unknown').status_code,404)

    def test_recall_options_and_single_type_use_only_owned_grounded_session(self):
        _,session,*_=self.learned()
        options=self.client.get('/api/v1/sessions/'+session['sessionId']+'/recall-options')
        self.assertEqual(options.status_code,200,options.text)
        self.assertGreater(next(x['availableCount'] for x in options.json()['types'] if x['type']=='CONCEPT_EXPLANATION'),0)
        recall=self.recall(session,countsByType={'CONCEPT_EXPLANATION':1})
        self.assertEqual(len(recall['questions']),1)
        other,tokens=member_fixture();foreign=authenticated_client(tokens);self.addCleanup(foreign.close)
        self.assertEqual(foreign.get('/api/v1/sessions/'+session['sessionId']+'/recall-options').status_code,404)

    def test_multichapter_service_reference_fk_objectives_and_no_mastery(self):
        sub,s,fid,vid,cl,_,_=self.learned((A,C,R))
        data=self.scope(s)
        self.assertEqual(data['status'],'READY');self.assertEqual(len(data['concepts']),3)
        self.assertEqual({i['majorUnitCode'] for i in data['learningItems']},{'MATH-2022-CM1','MATH-2022-CAL1'})
        self.assertFalse(data['masteryInferred'])
        for item in data['learningItems']:
            self.assertTrue(item['objectives']);self.assertFalse(item['expertReviewed']);self.assertIsNone(item['mastery'])
            self.assertEqual(item['evidence'][0]['fileId'],str(fid))
        with self.admin() as c:
            rows=c.execute('SELECT * FROM public.learning_classification_items WHERE classification_id=%s',(cl['id'],)).fetchall()
            self.assertEqual(sum(r['service_concept_id'] is not None for r in rows),2)
            self.assertEqual(sum(r['reference_concept_code'] is not None for r in rows),1)
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.concepts WHERE code=%s',(R,)).fetchone()['n'],0)

    def test_exact_reference_chapter_subunit_fk_and_namespace_are_validated(self):
        sub,s,fid=self.submission();vid,_=self.transcribe(sub,fid)
        item=self.item(R,fid,referenceChapterId='MATH-2022-CM1-POLY-CH01',referenceSubunitId='MATH-2022-CM1-POLY-CH01-S01')
        cl,_=self.classify(sub,vid,[item]);self.assertEqual(cl['status'],'VALIDATED')
        self.assertEqual(self.scope(s)['learningItems'][0]['referenceSubunitId'],item['referenceSubunitId'])
        wrong={**item,'referenceChapterId':'MATH-2022-CAL1-DIFF-CH01'}
        cl,_=self.classify(sub,vid,[wrong]);self.assertEqual(cl['status'],'NEEDS_REVIEW')
        cl,_=self.classify(sub,vid,[self.item(R,fid,conceptNamespace='SERVICE')])
        self.assertEqual(cl['status'],'NEEDS_REVIEW')

    def test_actual_transcription_worker_persists_adapter_context_without_evaluation_id(self):
        sub,s,fid=self.submission()
        settings=WorkerSettings(True,ROOT/'ai_model',True,'',lease_seconds=60)
        actual=load_adapter(settings.repo);client=actual.make_client(mock=True)
        def transcribe(*args,**kwargs):
            result=actual.run_transcription(*args,**kwargs)
            if result['ok']:
                result['learningContext']={'schemaVersion':'learning-context-v1','datasetVersion':self.dataset,'items':[self.item(A,fid)]}
                result['learningContextMeta']={'modelIdentifier':'explicit-worker-mock','promptVersion':'fixture-classifier-v1'}
            return result
        wrapper=SimpleNamespace(run_transcription=transcribe,run_evaluation=actual.run_evaluation)
        with patch.dict(os.environ,{'AI_WORKER_ENABLED':'true','AI_MOCK':'1'}):
            self.post('/submissions/'+sub['submissionId']+'/evaluate',{'clientRequestId':str(uuid4())},status=202)
            self.assertTrue(run_once(settings,wrapper,client,use_heartbeat=False))
        data=self.scope(s);self.assertEqual([x['conceptCode'] for x in data['concepts']],[A])
        with self.admin() as c:
            row=c.execute('SELECT * FROM public.learning_classifications WHERE owner_id=%s AND submission_id=%s',
                          (self.owner,UUID(sub['submissionId']))).fetchone()
            self.assertIsNotNone(row['job_id']);self.assertIsNotNone(row['transcription_version_id'])
            self.assertIsNone(row['evaluation_result_id']);self.assertEqual(row['status'],'VALIDATED')
            c.execute("UPDATE public.processing_jobs SET status='CANCELLED',lease_token=NULL,lease_expires_at=NULL,finished_at=now() "
                      "WHERE owner_id=%s AND status IN ('QUEUED','RUNNING')",(self.owner,))
        from learning_ai import enqueue_classification
        with connect_db() as c,c.transaction():
            job=c.execute('SELECT * FROM public.processing_jobs WHERE owner_id=%s AND id=%s',(self.owner,row['job_id'])).fetchone()
            same=enqueue_classification(c,job,row['transcription_version_id'],client=client)
            self.assertEqual(same['id'],row['id'])
        self.assertEqual(self.scope(s)['status'],'READY')

    def test_late_bundled_result_cannot_replace_a_newer_explicit_request(self):
        sub,s,fid=self.submission();vid,_=self.transcribe(sub,fid)
        with self.admin() as c:
            c.execute("UPDATE public.processing_jobs SET started_at=clock_timestamp()-interval '1 hour' WHERE owner_id=%s AND submission_id=%s",
                      (self.owner,UUID(sub['submissionId'])))
            job=c.execute('SELECT * FROM public.processing_jobs WHERE owner_id=%s AND submission_id=%s',
                          (self.owner,UUID(sub['submissionId']))).fetchone()
        newer,_=self.classify(sub,vid,[self.item(B,fid)])
        from learning_ai import enqueue_classification
        payload={'schemaVersion':'learning-context-v1','datasetVersion':self.dataset,'items':[self.item(A,fid)]}
        with connect_db() as c,c.transaction():
            late=enqueue_classification(c,job,vid,payload=payload,
                provenance={'modelIdentifier':'late-fixture','promptVersion':'fixture-old'},client=SimpleNamespace(model='late-fixture'))
        self.assertEqual(late['status'],'SUPERSEDED');self.assertEqual(late['raw_output'],payload)
        self.assertEqual([x['conceptCode'] for x in self.scope(s)['concepts']],[B])
        response=self.client.get('/api/v1/learning-classifications/'+str(late['id']))
        self.assertFalse(response.json()['isCurrent'])

    def test_classification_model_repairs_invalid_labels_before_adoption(self):
        sub,s,fid=self.submission();vid,_=self.transcribe(sub,fid)
        row,payload=self.classify(sub,vid,[self.item(A,fid)],store=False)
        invalid=copy.deepcopy(payload)
        invalid['items'][0].update(observation='학생 풀이',importance='PRIMARY')
        adapter=load_adapter(ROOT/'ai_model')
        client=adapter.make_client(key='synthetic-test-key',mock=False)
        settings=WorkerSettings(True,ROOT/'ai_model',False,'synthetic-test-key',lease_seconds=60)
        outputs=[(json.dumps(invalid),{},'end_turn'),(json.dumps(payload),{},'end_turn')]
        with patch.dict(os.environ,{'LEARNING_CLASSIFICATION_ENABLED':'true'}), \
             patch.object(client,'call',side_effect=outputs) as calls:
            from learning_ai import run_learning_once
            with connect_db() as c:
                self.assertTrue(run_learning_once(c,client,settings,use_heartbeat=False))
        self.assertEqual(calls.call_count,2)
        self.assertIn('CORE',calls.call_args_list[1].args[1])
        self.assertEqual(self.scope(s)['status'],'READY')
        with self.admin() as c:
            saved=c.execute('SELECT status,raw_output FROM public.learning_classifications WHERE id=%s',(row['id'],)).fetchone()
            self.assertEqual(saved['status'],'VALIDATED');self.assertEqual(saved['raw_output'],payload)

    def test_durable_classification_ai_boundary_and_reclaimed_lease(self):
        sub,s,fid=self.submission();vid,_=self.transcribe(sub,fid)
        reserved,payload=self.classify(sub,vid,[self.item(A,fid)],store=False)
        def respond(name,system,content,validate,**kwargs):
            self.assertEqual(name,'learning_classification')
            inputs=json.loads(content)
            self.assertEqual(inputs['transcription']['submissionId'],sub['submissionId'])
            self.assertTrue(any(x['namespace']=='SERVICE' for x in inputs['catalog']))
            self.assertTrue(any(x['namespace']=='REFERENCE_STAGING' for x in inputs['catalog']))
            return payload,{'mode':'EXPLICIT_TEST_MOCK'}
        settings=WorkerSettings(True,ROOT/'ai_model',True,'',lease_seconds=60)
        with patch.dict(os.environ,{'AI_WORKER_ENABLED':'true','AI_MOCK':'1','LEARNING_CLASSIFICATION_ENABLED':'true'}):
            from learning_ai import run_learning_once
            with connect_db() as c:self.assertTrue(run_learning_once(c,SimpleNamespace(model='test-classification',ask_json=respond),settings))
        self.assertEqual(self.scope(s)['status'],'READY')
        row,p=self.classify(sub,vid,[self.item(A,fid)],store=False)
        old,new=uuid4(),uuid4()
        with self.admin() as c:
            c.execute("UPDATE public.learning_classifications SET lease_token=%s,lease_expires_at=now()+interval '60 seconds' WHERE id=%s",(new,row['id']))
        with connect_db() as c:
            with self.assertRaises(ContractError):store_classification(c,self.owner,row['id'],p,lease_token=old)
            store_classification(c,self.owner,row['id'],p,lease_token=new)

    def test_invalid_code_hierarchy_subject_evidence_and_uncertainty_are_held(self):
        sub,s,fid=self.submission();vid,_=self.transcribe(sub,fid)
        bad_hierarchy=self.item(B,fid,majorUnitCode='MATH-2022-CAL1')
        bad_evidence=self.item(C,fid);bad_evidence['evidence'][0]['fileId']=str(uuid4())
        items=[self.item(A,fid),bad_hierarchy,bad_evidence,self.item('MATH-2022-CM1-POLY-999',fid),
               self.item(R,fid,subjectCode='NOT_A_SUBJECT')]
        cl,raw=self.classify(sub,vid,items)
        self.assertEqual(cl['status'],'PARTIAL');self.assertEqual(cl['raw_output'],raw)
        self.assertEqual([x['conceptCode'] for x in self.scope(s)['concepts']],[A])
        self.assertEqual({e['code'] for e in cl['errors']},{'UNIT_HIERARCHY_INVALID','EVIDENCE_INVALID','SERVICE_CONCEPT_INVALID','SUBJECT_OUT_OF_SCOPE'})
        cl,_=self.classify(sub,vid,[self.item(A,fid,uncertainties=['ambiguous work'])])
        self.assertEqual(cl['status'],'NEEDS_REVIEW');self.assertEqual(self.scope(s)['concepts'],[])

    def test_printed_and_supporting_observations_do_not_expand_core_studied_scope(self):
        sub,s,fid=self.submission();vid,_=self.transcribe(sub,fid)
        printed=self.item(B,fid,observation='PRINTED_PROBLEM');printed['evidence'][0]['blockId']='p1-b1'
        cl,_=self.classify(sub,vid,[self.item(A,fid),printed,self.item(C,fid,importance='SUPPORTING')])
        data=self.scope(s)
        self.assertEqual(len(data['learningItems']),3);self.assertEqual([i['conceptCode'] for i in data['concepts']],[A])
        wrong=self.item(B,fid,observation='STUDENT_WORK');wrong['evidence'][0]['blockId']='p1-b1'
        cl,_=self.classify(sub,vid,[wrong]);self.assertEqual(cl['status'],'NEEDS_REVIEW')

    def test_multiple_submissions_deduplicate_replace_and_invalidate_preserving_history(self):
        sub,s,fid,vid,cl,_,_=self.learned((A,))
        sub2,_,fid2,vid2,cl2,_,_=self.learned((A,C),session=s)
        self.assertEqual(len(self.scope(s)['concepts']),2)
        replacement,_,fid3=self.submission(session=s,previous=UUID(sub2['submissionId']))
        vid3,_=self.transcribe(replacement,fid3);self.classify(replacement,vid3,[self.item(B,fid3)])
        self.assertEqual({x['conceptCode'] for x in self.scope(s)['concepts']},{A,B})
        with self.admin() as c:
            c.execute('INSERT INTO public.learning_submission_states(owner_id,session_id,submission_id,reason) VALUES(%s,%s,%s,%s)',
                      (self.owner,UUID(s['sessionId']),UUID(replacement['submissionId']),'fixture invalidation'))
        self.assertEqual({x['conceptCode'] for x in self.scope(s)['concepts']},{A})
        self.assertEqual(self.client.get('/api/v1/learning-classifications/'+str(cl2['id'])).status_code,200)

    def test_idempotency_reclassification_reverse_arrival_pending_and_raw_conflict(self):
        sub,s,fid=self.submission();vid,_=self.transcribe(sub,fid);request=uuid4()
        first,p=self.classify(sub,vid,[self.item(A,fid)],request=request)
        again,_=self.classify(sub,vid,[self.item(A,fid)],request=request)
        self.assertEqual(first['id'],again['id']);self.assertTrue(again['reused'])
        with connect_db() as c:
            with self.assertRaises(ContractError):store_classification(c,self.owner,first['id'],{**p,'items':[]})
        older,op=self.classify(sub,vid,[self.item(A,fid)],store=False)
        newer,np=self.classify(sub,vid,[self.item(B,fid)],store=False)
        self.assertEqual(self.scope(s)['status'],'PENDING');self.assertEqual(self.scope(s)['concepts'],[])
        with connect_db() as c:
            store_classification(c,self.owner,newer['id'],np);store_classification(c,self.owner,older['id'],op)
        self.assertEqual([i['conceptCode'] for i in self.scope(s)['concepts']],[B])
        self.assertEqual(newer['version_no'],older['version_no']+1)

    def test_new_transcription_prevents_old_result_adoption(self):
        sub,s,fid=self.submission();vid,tr=self.transcribe(sub,fid)
        older,p=self.classify(sub,vid,[self.item(A,fid)],store=False)
        vid2,_=self.transcribe(sub,fid,version=2,tid=UUID(tr['transcriptionId']))
        new,_=self.classify(sub,vid2,[self.item(B,fid)])
        with connect_db() as c:old=store_classification(c,self.owner,older['id'],p)
        self.assertEqual(old['status'],'SUPERSEDED')
        self.assertEqual([i['conceptCode'] for i in self.scope(s)['concepts']],[B])

    def test_bad_schema_dataset_and_no_evidence_preserve_raw(self):
        sub,s,fid=self.submission();vid,_=self.transcribe(sub,fid)
        for payload in ({'unexpected':'raw-invalid'},
                        {'schemaVersion':'learning-context-v1','datasetVersion':'wrong','items':[]},
                        {'schemaVersion':'learning-context-v1','datasetVersion':self.dataset,'items':[self.item(A,fid,evidence=[])]}):
            row,_=self.classify(sub,vid,[],store=False)
            with connect_db() as c:saved=store_classification(c,self.owner,row['id'],payload)
            self.assertEqual(saved['status'],'INVALID');self.assertEqual(saved['raw_output'],payload)
        self.assertEqual(self.scope(s)['concepts'],[])

    def test_recall_two_types_hidden_rubrics_answers_and_explicit_semantic_mock(self):
        sub,s,*_=self.learned()
        key=uuid4();recall=self.recall(s,key=key)
        self.assertEqual({q['questionType'] for q in recall['questions']},{'CONCEPT_EXPLANATION','SOLUTION_STRATEGY'})
        self.assertEqual(self.recall(s,key=key)['recallId'],recall['recallId'])
        initial=json.dumps(recall,ensure_ascii=False)
        for secret in ('rubric','expectedPoints','definitions','criteria','correctAnswer','gradingPromptVersion'):
            self.assertNotIn(secret,initial)
        answers={'answers':[{'questionNo':q['questionNo'],'answer':'[합성 응답] 동치인 표현과 다른 타당한 순서를 설명한다.'} for q in recall['questions']]}
        submitted=self.post('/recalls/'+recall['recallId']+'/answers',answers)
        self.assertEqual(submitted['evaluationStatus'],'NOT_CONFIGURED');self.assertIsNone(submitted['accuracy'])
        self.assertTrue(self.post('/recalls/'+recall['recallId']+'/answers',answers)['reused'])
        with patch.dict(os.environ,{'AI_WORKER_ENABLED':'true','AI_MOCK':'1','RECALL_SEMANTIC_ENABLED':'true'}):
            self.post('/recalls/'+recall['recallId']+'/evaluate',{},status=202)
            def respond(name,system,content,validate,**kwargs):
                self.assertEqual(name,'recall_grading');self.assertIn('키워드',system)
                inputs=json.loads(content);results=[]
                for q in inputs['questions']:
                    ids=[x['id'] for x in q['rubric']['criteria']]
                    partial=q['question_type']=='SOLUTION_STRATEGY'
                    results.append({'questionNo':q['question_no'],'verdict':'PARTIAL' if partial else 'CORRECT',
                                    'feedback':'Explicit synthetic semantic evaluator: equivalent explanation accepted.',
                                    'coveredCriteria':ids[:-1] if partial else ids,'missingCriteria':ids[-1:] if partial else []})
                output={'results':results};self.assertEqual(validate(output),[])
                return output,{'mode':'EXPLICIT_TEST_MOCK'}
            settings=WorkerSettings(True,ROOT/'ai_model',True,'',lease_seconds=60)
            self.assertTrue(run_once(settings,load_adapter(settings.repo),SimpleNamespace(model='test-semantic',ask_json=respond),use_heartbeat=False))
        result=self.client.get('/api/v1/recalls/'+recall['recallId']+'/result').json()
        self.assertEqual(result['status'],'EVALUATED');self.assertAlmostEqual(result['accuracy'],.75)
        self.assertTrue(all(q['result'] for q in result['questions']))
        with self.admin() as c:
            row=c.execute('SELECT grading_raw_output FROM public.recall_attempts WHERE id=%s',(UUID(recall['recallId']),)).fetchone()
            self.assertEqual(row['grading_raw_output']['provenance']['mode'],'EXPLICIT_TEST_MOCK')

    def test_recall_missing_material_and_bad_type_are_real_unavailability(self):
        _,s,*_=self.learned(('MATH-2022-GEO-VECTOR-001',))
        # A known service concept now has versioned reference material. Simulate
        # a genuinely unavailable reference instead of relying on an empty seed.
        with patch('learning_context.service_recall_reference',return_value=None):
            r=self.client.post('/api/v1/recalls',json={'clientRequestId':str(uuid4()),'sessionId':s['sessionId']})
        self.assertEqual(r.status_code,409,r.text);self.assertEqual(r.json()['errorCode'],'RECALL_SOURCE_UNAVAILABLE')
        _,s,*_=self.learned()
        r=self.client.post('/api/v1/recalls',json={'clientRequestId':str(uuid4()),'sessionId':s['sessionId'],'countsByType':{'INVENTED':1}})
        self.assertEqual(r.status_code,400,r.text)

    def test_strategy_selects_one_real_problem_when_concept_spans_multiple_items(self):
        sub,s,fid=self.submission();vid,_=self.transcribe(sub,fid)
        item=self.item(A,fid)
        item['evidence'].append({'fileId':str(fid),'page':2,'pageInFile':2,'blockId':'p2-b2','itemIndex':1})
        self.classify(sub,vid,[item])
        recall=self.recall(s,countsByType={'SOLUTION_STRATEGY':1})
        source=recall['questions'][0]['source']
        self.assertEqual(source['itemIndex'],0)
        self.assertEqual(source['blockIds'],['p1-b1'])
        self.assertNotIn('미분계수',recall['questions'][0]['question'])

    def test_configurable_recall_counts_templates_and_frozen_grading_policy(self):
        _,s,*_=self.learned((A,B))
        old=self.recall(s,countsByType={'CONCEPT_EXPLANATION':2,'SOLUTION_STRATEGY':0})
        self.assertEqual({q['conceptCode'] for q in old['questions']},{A,B})
        with self.admin() as c,c.transaction():
            p=copy.deepcopy(c.execute("SELECT parameters FROM public.learning_link_policies WHERE id='recall-v1'").fetchone()['parameters'])
            p['partialCredit']=.25
            p['types']['CONCEPT_EXPLANATION'].update(count=2,template='[NEW FIXTURE TEMPLATE] {name}')
            p['types']['SOLUTION_STRATEGY']['count']=0
            c.execute("UPDATE public.learning_link_policies SET active=false WHERE kind='RECALL'")
            c.execute("INSERT INTO public.learning_link_policies(id,kind,active,parameters) VALUES(%s,'RECALL',true,%s)",
                      ('fixture-recall-'+uuid4().hex,Jsonb(p)))
        new=self.recall(s)
        self.assertTrue(all(q['question'].startswith('[NEW FIXTURE TEMPLATE]') for q in new['questions']))
        self.assertEqual(self.client.get('/api/v1/recalls/'+old['recallId']).json()['questions'],old['questions'])
        self.post('/recalls/'+old['recallId']+'/answers',{'answers':[{'questionNo':q['questionNo'],'answer':'synthetic partial'} for q in old['questions']]})
        with self.admin() as c:c.execute("UPDATE public.recall_attempts SET grading_status='QUEUED' WHERE id=%s",(UUID(old['recallId']),))
        with connect_db() as c:
            leased=claim_grading(c,60);inputs=grading_input(c,leased)
            output={'results':[]}
            for q in inputs['questions']:
                ids=[x['id'] for x in q['rubric']['criteria']]
                output['results'].append({'questionNo':q['question_no'],'verdict':'PARTIAL','feedback':'explicit synthetic partial',
                                          'coveredCriteria':ids[:-1],'missingCriteria':ids[-1:]})
            save_grade(c,leased,output,provenance={'mode':'EXPLICIT_TEST_MOCK'})
        self.assertAlmostEqual(self.client.get('/api/v1/recalls/'+old['recallId']).json()['accuracy'],.5)

    def test_recall_grading_lease_and_invalid_semantic_result_are_rejected(self):
        _,s,*_=self.learned();recall=self.recall(s)
        self.post('/recalls/'+recall['recallId']+'/answers',{'answers':[{'questionNo':q['questionNo'],'answer':'fixture'} for q in recall['questions']]})
        with self.admin() as c:c.execute("UPDATE public.recall_attempts SET grading_status='QUEUED' WHERE id=%s",(UUID(recall['recallId']),))
        with connect_db() as c:
            leased=claim_grading(c,60)
            inputs=grading_input(c,leased)
            output={'results':[{'questionNo':q['question_no'],'verdict':'CORRECT','feedback':'invalid missing criteria',
                                'coveredCriteria':[],'missingCriteria':[]} for q in inputs['questions']]}
            with self.assertRaises(ContractError):save_grade(c,leased,output)
            with self.admin() as admin:admin.execute('UPDATE public.recall_attempts SET grading_lease_token=%s WHERE id=%s',(uuid4(),leased['id']))
            with self.assertRaises(ContractError):save_grade(c,leased,output)

    def test_review_excludes_unknown_requirements_support_only_candidates_drafts_and_unready(self):
        _,s,*_=self.learned()
        good=self.bank()[0]
        self.bank(required=(B,))
        self.bank(primary=B,supporting=(A,))
        self.bank(approve=False)
        self.bank(status='DRAFT');self.bank(status='RETIRED')
        _,unready,_=self.bank()
        with self.admin() as c:c.execute('UPDATE public.question_versions SET delivery_ready=false WHERE id=%s',(unready,))
        data=self.candidate_data(s)
        self.assertEqual({i['questionId'] for i in data['items']},{str(good)})
        for reason in ('UNSTUDIED_REQUIRED_CONCEPT','NO_PRIMARY_CONCEPT_OVERLAP','REQUIRED_SCOPE_NOT_REVIEWED',
                       'QUESTION_NOT_ACTIVE','ASSET_OR_TRANSCRIPTION_NOT_READY'):
            self.assertGreater(data['excludedReasons'].get(reason,0),0)
        with self.admin() as c:
            c.execute("UPDATE question_mapping.qm_question_concepts cc SET status='CANDIDATE' FROM question_mapping.qm_jobs j "
                      "JOIN public.questions q ON q.source_key=j.source_key WHERE q.id=%s AND cc.job_id=j.id AND cc.concept_code=%s",(good,A))
        self.assertEqual(self.candidate_data(s)['availableCount'],0)

    def test_difficulty_filters_unknown_zero_shortage_recent_and_no_duplicate_fill(self):
        _,s,*_=self.learned()
        easy=self.bank(rate=.9)[0];medium=self.bank(rate=.7)[0];hard=self.bank(rate=.2)[0];unknown=self.bank(rate=None)[0]
        for difficulty,qid in (('EASY',easy),('MEDIUM',medium),('HARD',hard),('UNKNOWN',unknown)):
            data=self.candidate_data(s,difficulty=difficulty)
            self.assertEqual([i['questionId'] for i in data['items']],[str(qid)])
        run=self.review(s,count=7,difficulty='MEDIUM')
        self.assertEqual(run['review']['providedCount'],1);self.assertTrue(run['review']['shortageReasons'])
        for value in ('correctAnswer','explanation','answer_spec'):
            self.assertNotIn(value,json.dumps(run))
        first=self.review(s);second=self.review(s)
        self.assertNotEqual(first['items'][0]['questionId'],second['items'][0]['questionId'])
        bad=self.client.post('/api/v1/question-runs',json={'clientRequestId':str(uuid4()),'sessionId':s['sessionId'],
                         'conceptKeys':['SERVICE:'+C],'count':1})
        self.assertEqual(bad.status_code,400,bad.text)
        _,empty,*_=self.learned((C,))
        no=self.client.post('/api/v1/question-runs',json={'clientRequestId':str(uuid4()),'sessionId':empty['sessionId'],'count':3,'difficulty':'HARD'})
        self.assertEqual(no.status_code,409,no.text);self.assertEqual(no.json()['providedCount'],0)

    def test_new_import_approval_version_and_policy_snapshots_remain_frozen(self):
        sub,s,fid,vid,*_=self.learned()
        self.assertEqual(self.candidate_data(s)['availableCount'],0)
        q,v,body=self.bank()
        self.assertEqual(self.candidate_data(s)['availableCount'],1)
        key=uuid4();run=self.review(s,key=key)
        self.assertTrue(self.review(s,key=key)['reused'])
        original=copy.deepcopy(run['review'])
        with self.admin() as c,c.transaction():
            new=import_question(c,QuestionImport.model_validate({**body,'version':2,'correctAnswer':'2'}),mapping=True)
            c.execute("UPDATE public.learning_link_policies SET active=false WHERE kind='DIFFICULTY'")
            c.execute("INSERT INTO public.learning_link_policies(id,kind,active,parameters) VALUES(%s,'DIFFICULTY',true,%s)",
                      ('fixture-policy-'+uuid4().hex,Jsonb({'lambda':1,'easyMinimum':.8,'mediumMinimum':.4,'manualPriority':True})))
        self.assertEqual(self.candidate_data(s)['availableCount'],0)
        with self.admin() as c,c.transaction():
            job=c.execute('SELECT id FROM question_mapping.qm_jobs WHERE source_key=%s AND version=2',(body['sourceKey'],)).fetchone()['id']
            rows=c.execute('SELECT concept_code FROM question_mapping.qm_question_concepts WHERE job_id=%s',(job,)).fetchall()
            for row in rows:
                Mapper(connection=c).review_question(job,row['concept_code'],'approve' if row['concept_code']==A else 'reject',
                                                    'fixture-admin','synthetic new version mapping review')
            approve_scope(c,new,reviewer='fixture-admin',note='Synthetic current-version complete mapping',complete=True)
        current=self.review(s)
        self.assertEqual(current['items'][0]['questionVersionId'],str(new))
        self.assertNotEqual(current['review']['difficultyPolicyId'],original['difficultyPolicyId'])
        self.classify(sub,vid,[self.item(B,fid)])
        result=self.post('/question-runs/'+run['runId']+'/answers',{'answers':[{'itemId':run['items'][0]['itemId'],'answer':'1'}]})
        self.assertEqual(result['correctCount'],1);self.assertEqual(result['items'][0]['questionVersionId'],str(v))
        self.assertEqual(result['review']['scope'],original['scope'])
        self.assertEqual(result['review']['difficultyPolicyId'],original['difficultyPolicyId'])
        actual=result['review']['items'][0]['difficulty']
        self.assertEqual({k:v for k,v in actual.items() if k not in ('source','sourceUrl','exam')},original['items'][0]['difficulty'])

    def test_admin_review_is_required_and_runtime_cannot_approve_catalog(self):
        _,v,_=self.bank(approve=False)
        with self.admin() as c:
            with self.assertRaises(ValueError):approve_scope(c,v,reviewer='fixture',note='incomplete',complete=False)
            with self.assertRaises(ValueError):approve_scope(c,v,reviewer='fixture',note='unknown requirements',complete=True)
        for statement in ("INSERT INTO question_mapping.review_scopes(question_version_id,mapping_sha256,reviewed_by,review_note) VALUES(%s,'x','student','forbidden')",
                          "INSERT INTO question_mapping.review_difficulties(question_version_id,difficulty,reviewed_by,reason) VALUES(%s,'EASY','student','forbidden')"):
            with connect_db() as c:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):c.execute(statement,(v,))
        self.assertIn(self.client.post('/api/v1/learning-classifications',json={}).status_code,(404,405))

    def test_review_existing_schedule_completion_and_answer_idempotency(self):
        _,s,*_=self.learned();self.bank()
        with self.admin() as c:
            task=c.execute('INSERT INTO public.review_tasks(owner_id,concept_id,policy_version,stage_index,due_at) '
                           "SELECT %s,id,'EXISTING_UNCHANGED',0,now() FROM public.concepts WHERE code=%s RETURNING id",
                           (self.owner,A)).fetchone()['id']
        run=self.review(s,reviewTaskId=str(task))
        answers={'answers':[{'itemId':run['items'][0]['itemId'],'answer':'1'}]}
        self.post('/question-runs/'+run['runId']+'/answers',answers)
        self.assertTrue(self.post('/question-runs/'+run['runId']+'/answers',answers)['reused'])
        with self.admin() as c:
            row=c.execute('SELECT status,next_due_date,policy_version FROM public.review_tasks WHERE id=%s',(task,)).fetchone()
            self.assertEqual(row['status'],'COMPLETED');self.assertIsNone(row['next_due_date']);self.assertEqual(row['policy_version'],'EXISTING_UNCHANGED')

    def test_source_metadata_and_answer_links_do_not_leak_before_submission(self):
        _,s,*_=self.learned()
        self.bank(sourceMetadata={'examYear':2026,'correctAnswer':'PRIVATE_PROVENANCE_SENTINEL'})
        run=self.review(s)
        self.assertNotIn('PRIVATE_PROVENANCE_SENTINEL',json.dumps(run))
        result=self.post('/question-runs/'+run['runId']+'/answers',{'answers':[{'itemId':run['items'][0]['itemId'],'answer':'1'}]})
        self.assertEqual(result['correctCount'],1)

    def test_recall_and_review_leave_existing_exp_and_growth_facts_unchanged(self):
        _,s,*_=self.learned();self.bank()
        with self.admin() as c,c.transaction():
            p=c.execute("INSERT INTO public.policy_versions(policy_type,version_no,status,parameters) VALUES('EXP',2147483000,'DRAFT','{}') RETURNING id").fetchone()['id']
            c.execute('INSERT INTO public.exp_ledger(owner_id,event_key,policy_version_id,calculated_exp,granted_exp,calculation_inputs,reward_date) '
                      "VALUES(%s,'synthetic-preservation',%s,123,123,'{}',current_date)",(self.owner,p))
            c.execute('INSERT INTO public.user_growth(owner_id,total_exp) VALUES(%s,123)',(self.owner,))
            before={table:c.execute(f'SELECT * FROM public.{table} WHERE owner_id=%s',(self.owner,)).fetchall() for table in ('exp_ledger','user_growth')}
        def remove_reward_fixture():
            with self.admin() as c,c.transaction():
                c.execute("DELETE FROM public.exp_ledger WHERE owner_id=%s AND event_key='synthetic-preservation'",(self.owner,))
                c.execute('DELETE FROM public.user_growth WHERE owner_id=%s',(self.owner,))
                c.execute('DELETE FROM public.policy_versions WHERE id=%s',(p,))
        self.addCleanup(remove_reward_fixture)
        recall=self.recall(s)
        self.post('/recalls/'+recall['recallId']+'/answers',{'answers':[{'questionNo':q['questionNo'],'answer':'synthetic'} for q in recall['questions']]})
        run=self.review(s)
        self.post('/question-runs/'+run['runId']+'/answers',{'answers':[{'itemId':run['items'][0]['itemId'],'answer':'1'}]})
        with self.admin() as c:
            for table,rows in before.items():
                self.assertEqual(c.execute(f'SELECT * FROM public.{table} WHERE owner_id=%s',(self.owner,)).fetchall(),rows)

    def test_direct_fk_cross_owner_and_classification_reservation_are_rejected(self):
        sub,s,fid,vid,cl,*_=self.learned()
        other,_=member_fixture()
        with connect_db() as c,c.transaction():
            with self.assertRaises(ContractError):begin_classification(c,other['id'],UUID(sub['submissionId']),vid,uuid4(),model='fixture',prompt_version='fixture')
        with self.admin() as c:
            with self.assertRaises(psycopg.errors.CheckViolation),c.transaction():
                c.execute("UPDATE public.learning_classification_items SET service_concept_id=NULL,"
                          "reference_concept_code='NOT_IN_CATALOG',reference_namespace=NULL WHERE classification_id=%s",(cl['id'],))
            with self.assertRaises(psycopg.errors.ForeignKeyViolation),c.transaction():
                c.execute('INSERT INTO public.learning_classifications(owner_id,session_id,submission_id,submission_version,submission_sha256,'
                          'version_no,request_id,transcription_version_id,policy_id,dataset_version,model_identifier,prompt_version) '
                          "VALUES(%s,%s,%s,1,%s,100,%s,%s,'classification-v1',%s,'fixture','fixture')",
                          (other['id'],UUID(s['sessionId']),UUID(sub['submissionId']),'a'*64,uuid4(),vid,self.dataset))

    def test_014_rerun_rollback_preserves_data_and_reward_tables(self):
        self.learned()
        with self.admin() as c:
            before=c.execute('SELECT count(*) n FROM public.learning_classifications').fetchone()['n']
            rewards={t:c.execute(f'SELECT count(*) n FROM public.{t}').fetchone()['n'] for t in ('exp_ledger','user_growth')}
            with self.assertRaises(psycopg.Error):c.execute((ROOT/'sql/014_learning_context_recall_review.sql').read_text(),prepare=False)
            c.execute('ROLLBACK')
            self.assertEqual(c.execute('SELECT count(*) n FROM public.learning_classifications').fetchone()['n'],before)
            self.assertEqual({t:c.execute(f'SELECT count(*) n FROM public.{t}').fetchone()['n'] for t in rewards},rewards)

    def test_four_accounts_same_request_ids_and_private_vs_curated_image_access(self):
        import hashlib
        from local_study_config import local_study_settings
        from question_assets import COLLECTION_OWNER_ID
        qid,version,_=self.bank()
        storage=local_study_settings().storage_dir
        source=storage/('collection-fixture-'+uuid4().hex);source.mkdir(parents=True)
        manifest={'images':[],'originals':[]}
        for name,color in (('prompt.png','white'),('explanation.png','red')):
            path=source/name;Image.new('RGB',(14,14),color).save(path)
            manifest['images'].append({'file':name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'width':14,'height':14})
        assets=QuestionAssets(source,storage,manifest)
        with self.admin() as c,c.transaction():
            ids={m['file']:assets.register(c,m['file'],m['sha256']) for m in manifest['images']}
            for role,name in (('PROMPT','prompt.png'),('EXPLANATION','explanation.png')):
                c.execute('INSERT INTO public.question_version_assets(question_version_id,position_no,file_asset_id,role,original_path) VALUES(%s,1,%s,%s,%s)',
                          (version,ids[name],role,name))
                approve_asset(c,version,ids[name],role=role,reviewer='fixture-admin',note='Synthetic image inspected without answers in prompt')
        member,_tokens=member_fixture();member_http=authenticated_client(_tokens);self.addCleanup(member_http.close)
        accounts=[(self.owner,self.client),(member['id'],member_http)]
        for _ in range(2):
            tokens=self.post('/auth/guest',{},status=201)
            http=authenticated_client(tokens);self.addCleanup(http.close)
            accounts.append((UUID(tokens['user']['userId']),http))
        shared=uuid4();records=[]
        for owner,http in accounts:
            session=self.session(http,key=shared)
            sub,_,fid=self.submission(http,owner,session)
            vid,_=self.transcribe(sub,fid,owner)
            cl,_=self.classify(sub,vid,[self.item(A,fid)],owner,request=shared)
            recall=self.recall(session,http,key=shared)
            run=self.review(session,client=http,key=shared)
            self.assertEqual(run['items'][0]['questionId'],str(qid))
            self.assertEqual(http.get(f'/api/v1/questions/{qid}/assets/{ids["prompt.png"]}').status_code,200)
            self.assertEqual(http.get(f'/api/v1/questions/{qid}/assets/{ids["explanation.png"]}').status_code,404)
            self.assertEqual(http.get(f'/api/v1/files/{ids["prompt.png"]}/content').status_code,404)
            records.append((session,sub,fid,cl,recall,run))
        self.assertEqual(len({r[3]['id'] for r in records}),4)
        self.assertEqual(len({r[4]['recallId'] for r in records}),4)
        self.assertEqual(len({r[5]['runId'] for r in records}),4)
        for index,(owner,http) in enumerate(accounts):
            for other,record in enumerate(records):
                if other==index:continue
                s,sub,fid,cl,recall,run=record
                for path in (f'/sessions/{s["sessionId"]}/learning-context',f'/learning-classifications/{cl["id"]}',
                             f'/recalls/{recall["recallId"]}',f'/recalls/{recall["recallId"]}/result',
                             f'/question-runs/{run["runId"]}',f'/files/{fid}/content',
                             f'/question-runs/{run["runId"]}/items/{run["items"][0]["itemId"]}/assets/{ids["prompt.png"]}'):
                    self.assertEqual(http.get('/api/v1'+path).status_code,404,path)
                self.assertEqual(http.post('/api/v1/recalls/'+recall['recallId']+'/answers',json={'answers':[{'questionNo':1,'answer':'foreign'}]}).status_code,404)
                self.assertEqual(http.post('/api/v1/question-runs/'+run['runId']+'/answers',json={'answers':[{'itemId':run['items'][0]['itemId'],'answer':'1'}]}).status_code,404)
                denied=http.post('/api/v1/recalls',json={'sessionId':s['sessionId'],'clientRequestId':str(uuid4())})
                self.assertEqual(denied.status_code,404)
            run=records[index][5]
            url=f'/api/v1/question-runs/{run["runId"]}/items/{run["items"][0]["itemId"]}/assets/{ids["explanation.png"]}'
            self.assertEqual(http.get(url).status_code,404)
            self.post('/question-runs/'+run['runId']+'/answers',{'answers':[{'itemId':run['items'][0]['itemId'],'answer':'1'}]},http)
            self.assertEqual(http.get(url).status_code,200)
        with self.admin() as c:
            self.assertEqual(c.execute('SELECT owner_id,visibility FROM public.file_assets WHERE id=%s',(ids['prompt.png'],)).fetchone(),
                             {'owner_id':COLLECTION_OWNER_ID,'visibility':'PRIVATE'})
