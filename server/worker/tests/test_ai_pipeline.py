"""실제 AI mock 어댑터 + 007~010 DDL + HTTP 경로를 잇는 격리 통합 시험."""
import copy
import hashlib
import io
import os
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime,timezone
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock,patch
from uuid import UUID,uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image,ImageDraw
from psycopg.types.json import Jsonb

import test_worker_evaluation_storage as attempts
import ai_workflow as flow
from prototype_contracts import AI,ContractError,public_evaluation
from prototype_storage import save_transcription
from processing_storage import finish_job
from worker import claim_next,transcribe,evaluate,run_once
from worker_config import WorkerSettings,load_adapter,worker_settings,make_worker_client
from worker_evaluation_storage import read_latest_item_attempts,save_item_attempt

ROOT=Path(__file__).resolve().parents[1]

class WorkerConfigurationTests(unittest.TestCase):
    def test_connection_reports_unavailable_until_live_credentials_are_set(self):
        from main import app
        flags={'STUDY_ACCESS_MODE':'local','LOCAL_STUDY_ENABLED':'true'}
        cases=[('true','0','',False),('true','0','test-secret',True),
               ('true','1','',True),('false','0','test-secret',False)]
        for enabled,mock,key,expected in cases:
            with self.subTest(enabled=enabled,mock=mock,key_configured=bool(key)),patch.dict(os.environ,{
                    **flags,'AI_WORKER_ENABLED':enabled,'AI_MOCK':mock,'ANTHROPIC_API_KEY':key}):
                with patch('prototype_api.connect_db') as db,patch('prototype_api.load_adapter') as adapter:
                    with TestClient(app,base_url='http://localhost',client=('127.0.0.1',12345),headers={'X-Study-Local':'1'}) as http:
                        response=http.get('/api/v1/connection')
                    self.assertEqual(response.status_code,200,response.text)
                    self.assertIs(response.json()['aiEvaluationAvailable'],expected)
                    self.assertNotIn('test-secret',response.text)
                    db.assert_not_called();adapter.assert_not_called()

    def test_dotenv_key_and_environment_precedence_without_secret_repr(self):
        with patch.dict(os.environ,{'AI_MOCK':'1'},clear=True),patch('worker_config.dotenv_values',return_value={
            'AI_WORKER_ENABLED':'true','ANTHROPIC_API_KEY':'test-secret','AI_MOCK':'0'}):
            settings=worker_settings()
        self.assertTrue(settings.enabled);self.assertTrue(settings.mock)
        self.assertEqual(settings.key,'test-secret');self.assertNotIn('test-secret',repr(settings))

    def test_invalid_worker_claim_limit_is_rejected(self):
        from database import DatabaseConfigurationError
        with patch.dict(os.environ,{'AI_MAX_JOB_CLAIMS':'0'},clear=True),patch('worker_config.dotenv_values',return_value={}):
            with self.assertRaises(DatabaseConfigurationError):worker_settings()

    def test_model_paths_are_relative_to_server_configuration(self):
        with patch.dict(os.environ,{},clear=True),patch('worker_config.dotenv_values',return_value={}):
            self.assertEqual(worker_settings().repo,ROOT.parent/'ai')
        with patch.dict(os.environ,{'AI_REPO_PATH':'../study-stronger-ai'},clear=True),patch('worker_config.dotenv_values',return_value={}):
            self.assertEqual(worker_settings().repo,(ROOT/'../study-stronger-ai').resolve())

    def test_dotenv_key_and_workspace_are_passed_without_provider_call(self):
        with patch.dict(os.environ,{},clear=True),patch('worker_config.dotenv_values',return_value={
            'ANTHROPIC_API_KEY':'test-secret','ANTHROPIC_WORKSPACE_ID':'test-workspace','AI_MOCK':'1'}):
            settings=worker_settings()
        adapter=Mock();adapter.make_client.return_value=SimpleNamespace(workspace_id=None)
        client=make_worker_client(adapter,settings)
        adapter.make_client.assert_called_once_with(key='test-secret',mock=True)
        self.assertEqual(client.workspace_id,'test-workspace')
        self.assertNotIn('test-secret',repr(settings))

@unittest.skipUnless(os.environ.get('RUN_AI_PIPELINE_DB_TESTS')=='1','010 격리 DB와 TEST_AI_REPO 필요')
class PipelineDBTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        attempts.EvaluationAttemptDBTests.setUpClass();cls.c=attempts.EvaluationAttemptDBTests.c
        cls.c.execute((ROOT/'sql/010_ai_pipeline.sql').read_text(),prepare=False)
        cls.c.execute((ROOT/'sql/016_detailed_feedback.sql').read_text(),prepare=False)
        cls.c.execute((ROOT/'sql/021_transcription_page_cache.sql').read_text(),prepare=False)
        # 실제 006 스키마의 이름을 사용한다. units라는 가짜 테이블을 만들면
        # 운영 쿼리의 잘못된 테이블명을 테스트가 숨기게 된다.
        cls.c.execute('''ALTER TABLE users ADD COLUMN account_type text DEFAULT 'MEMBER', ADD COLUMN status text DEFAULT 'ACTIVE',
          ADD COLUMN signup_completed_at timestamptz DEFAULT now(), ADD COLUMN guest_expires_at timestamptz;
          GRANT UPDATE(account_type) ON users TO study_rpg_app;
          CREATE TABLE learning_units(id uuid PRIMARY KEY,code text);
          CREATE TABLE learning_sessions(id uuid PRIMARY KEY,owner_id uuid,unit_id uuid REFERENCES learning_units(id),subject_id uuid,
            session_kind text DEFAULT 'FILE_STUDY',created_at timestamptz DEFAULT now(),started_at timestamptz,active_seconds integer DEFAULT 0);
          ALTER TABLE artifact_submissions ADD COLUMN content_sha256 char(64) DEFAULT repeat('a',64),
            ADD COLUMN previous_submission_id uuid,
            ADD COLUMN session_id uuid,ADD COLUMN artifact_type text DEFAULT 'PROBLEM_SOLVING',ADD COLUMN submitted_at timestamptz DEFAULT now(),
            ADD COLUMN submission_kind text DEFAULT 'LEARNING',ADD COLUMN client_request_id uuid,ADD COLUMN created_at timestamptz DEFAULT now(),
            ADD UNIQUE(owner_id,client_request_id);
          ALTER TABLE file_assets ADD COLUMN storage_key text,ADD COLUMN byte_size bigint,ADD COLUMN sha256 char(64),
            ADD COLUMN visibility text DEFAULT 'PRIVATE',ADD COLUMN asset_kind text DEFAULT 'SOURCE_IMAGE',ADD COLUMN client_upload_id uuid,
            ADD COLUMN upload_expires_at timestamptz,ADD COLUMN verified_at timestamptz,ADD COLUMN created_at timestamptz DEFAULT now(),
            ADD UNIQUE(owner_id,client_upload_id);
          ALTER TABLE submission_files ADD COLUMN id uuid DEFAULT gen_random_uuid();
          CREATE TABLE session_activity_segments(owner_id uuid,session_id uuid,started_at timestamptz,ended_at timestamptz);
          CREATE TABLE recall_attempts(owner_id uuid,submitted_at timestamptz,status text);
          CREATE TABLE review_tasks(owner_id uuid,due_at timestamptz,status text);
          CREATE TABLE assessment_runs(id uuid,owner_id uuid,submitted_at timestamptz,status text);
          CREATE TABLE assessment_items(id uuid,owner_id uuid,run_id uuid,is_correct boolean);
          GRANT SELECT ON learning_units,learning_sessions TO study_rpg_app;
          GRANT INSERT ON file_assets,artifact_submissions,submission_files TO study_rpg_app;
          GRANT UPDATE(status,verified_at,upload_expires_at) ON file_assets TO study_rpg_app;
          GRANT UPDATE(active_seconds) ON learning_sessions TO study_rpg_app;
          GRANT SELECT,INSERT ON transcription_confirmations TO study_rpg_app;
          GRANT UPDATE(stage,error_message) ON processing_jobs TO study_rpg_app;''',prepare=False)
        sql=(ROOT/'sql/008_prototype_storage.sql').read_text()
        cls.c.execute(sql[sql.index('CREATE VIEW public.v_evaluation_statistics AS'):sql.index('DO $acl$')],prepare=False)
        cls.adapter=load_adapter(os.environ['TEST_AI_REPO'])
        cls.client=cls.adapter.make_client(mock=True)
        cls.c.execute("INSERT INTO concepts(code,name) VALUES('MATH-2022-CAL1-DIFF-006','함수의 증감과 극값') ON CONFLICT(code) DO NOTHING")

    @classmethod
    def tearDownClass(cls):cls.c.close()

    def setUp(self):
        self.owner,self.sid,self.fid,self.session,self.request=[uuid4() for _ in range(5)]
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.env=patch.dict(os.environ,{'UPLOAD_STORAGE_DIR':self.tmp.name,'LOCAL_STUDY_ENABLED':'true','STUDY_ACCESS_MODE':'local',
                     'AI_WORKER_ENABLED':'true','AI_MOCK':'1','AI_REPO_PATH':os.environ['TEST_AI_REPO']})
        self.env.start();self.addCleanup(self.env.stop)
        self.settings=WorkerSettings(True,Path(os.environ['TEST_AI_REPO']),True,'')
        c=self.c
        c.execute('INSERT INTO users(id) VALUES(%s)',(self.owner,))
        c.execute('INSERT INTO learning_sessions(id,owner_id) VALUES(%s,%s)',(self.session,self.owner))
        c.execute("INSERT INTO artifact_submissions(id,owner_id,input_method,session_id) VALUES(%s,%s,'CAMERA',%s)",(self.sid,self.owner,self.session))
        im=Image.new('RGB',(1000,1400),'white');draw=ImageDraw.Draw(im)
        for y in range(70,1300,45):draw.text((90,y),'f(x)=x^3-3x^2-9x+k; k=5',fill='black',stroke_width=1)
        b=io.BytesIO();im.save(b,format='JPEG');content=b.getvalue()
        key=f'assets/{self.fid.hex[:2]}/{self.fid}.jpg';p=Path(self.tmp.name)/key;p.parent.mkdir(parents=True);p.write_bytes(content)
        c.execute("INSERT INTO file_assets(id,owner_id,mime_type,page_count,storage_key,byte_size,sha256) VALUES(%s,%s,'image/jpeg',1,%s,%s,%s)",
                  (self.fid,self.owner,key,len(content),hashlib.sha256(content).hexdigest()))
        c.execute('INSERT INTO submission_files(owner_id,submission_id,file_asset_id,file_order,selected_pages) VALUES(%s,%s,%s,1,%s)',
                  (self.owner,self.sid,self.fid,Jsonb([1])))

    def tearDown(self):
        self.c.execute("UPDATE processing_jobs SET status='CANCELLED',lease_token=NULL,lease_expires_at=NULL,finished_at=now() "
                       "WHERE owner_id=%s AND status IN ('QUEUED','RUNNING')",(self.owner,))

    @contextmanager
    def app_connection(self):
        self.c.execute('SET ROLE study_rpg_app')
        try:yield self.c
        finally:self.c.execute('RESET ROLE')

    def request_job(self):
        with self.app_connection() as c:
            flow.request_evaluation(c,self.owner,self.sid,self.request)
            return claim_next(c,self.settings)

    def prepare_evaluation(self):
        job=self.request_job()
        with self.app_connection() as c:transcribe(c,job,self.adapter,self.client)
        current=flow.latest_version(self.c,self.owner,self.sid)
        with self.app_connection() as c:
            flow.confirm(c,self.owner,self.sid,{'version':1,'edits':[],'answers':[]},self.adapter)
            return claim_next(c,self.settings)

    def test_http_request_confirmation_results_and_private_image(self):
        self.settings=replace(self.settings,feedback_enabled=True,grading_votes_enabled=True)
        from main import app
        from service_auth import get_current_user
        app.dependency_overrides[get_current_user]=lambda:{'id':self.owner,'timezone':'Asia/Seoul'}
        self.addCleanup(app.dependency_overrides.clear)
        with patch('prototype_api.connect_db',self.app_connection):
            with TestClient(app,base_url='http://localhost',client=('127.0.0.1',12345),headers={'X-Study-Local':'1'}) as http:
                url=f'/api/v1/submissions/{self.sid}'
                r=http.post(url+'/evaluate',json={'clientRequestId':str(self.request)})
                self.assertEqual(r.status_code,202,r.text);first=r.json()['jobId']
                self.assertEqual((r.json()['status'],r.json()['stage'],r.json()['itemCount']),('QUEUED','TRANSCRIBING',None))
                self.assertEqual(http.post(url+'/evaluate',json={'clientRequestId':str(self.request)}).json()['jobId'],first)
                with self.app_connection() as c:job=claim_next(c,self.settings)
                state=http.get(url+'/status').json()
                self.assertEqual((state['status'],state['stage']),('PROCESSING','TRANSCRIBING'))
                with self.app_connection() as c:transcribe(c,job,self.adapter,self.client)
                self.assertEqual(http.get(url+'/status').json()['stage'],'WAITING_CONFIRM')
                tr=http.get(url+'/transcription').json();self.assertIn('checkItems',tr);self.assertIn('bbox',tr['items'][0]['studentBlocks'][0])
                stored=flow.latest_version(self.c,self.owner,self.sid)
                self.assertEqual(tr['checkItems'],stored['check_items']);self.assertEqual(tr['finalSelection'],stored['final_selection'])
                image=http.get(tr['pages'][0]['imageUrl']);self.assertEqual(image.status_code,200);self.assertEqual(image.headers['cache-control'],'private, no-store')
                confirmation={'version':1,'edits':[{'blockId':'p1-b4','lineIndex':0,'content':'$7+k=10$'}],'answers':[]}
                r=http.post(url+'/transcription/confirm',json=confirmation);self.assertEqual(r.status_code,202,r.text)
                self.assertEqual((r.json()['status'],r.json()['stage'],r.json()['itemCount'],r.json()['completedItemCount']),('QUEUED','EVALUATING',1,0))
                self.assertEqual(http.post(url+'/transcription/confirm',json=confirmation).json()['jobId'],r.json()['jobId'])
                tr2=http.get(url+'/transcription').json()
                self.assertEqual((tr2['version'],tr2['sourceKind'],tr2['confirmed'],tr2['checkItems']),(2,'USER_EDIT',True,[]))
                self.assertEqual(next(b['content'] for item in tr2['items'] for b in item['studentBlocks'] if b['blockId']=='p1-b4').split('\n')[0],'$7+k=10$')
                changed=copy.deepcopy(confirmation);changed['edits'][0]['content']='different'
                self.assertEqual(http.post(url+'/transcription/confirm',json=changed).status_code,409)
                with self.app_connection() as c:job=claim_next(c,self.settings)
                state=http.get(url+'/status').json()
                self.assertEqual((state['status'],state['stage'],state['itemCount'],state['processedItemCount']),('PROCESSING','EVALUATING',1,0))
                with self.app_connection() as c, patch.object(
                    self.adapter,'run_evaluation_and_feedback', wraps=self.adapter.run_evaluation_and_feedback,
                ) as vote, patch.object(self.adapter,'run_evaluation', wraps=self.adapter.run_evaluation) as grade:
                    evaluate(c,job,self.adapter,self.client,self.settings)
                vote.assert_called_once()
                self.assertEqual(grade.call_count,3)
                r=http.get(url+'/result');self.assertEqual(r.status_code,200,r.text)
                self.assertEqual(len(r.json()['items']),1);ev=r.json()['items'][0]['result']['evaluation']
                self.assertEqual(ev['scoreScale'],'LEVEL_3');self.assertEqual(ev['transcriptionVersion'],2)
                self.assertNotIn('modelIdentifier',ev)
                detail=r.json()['items'][0]['detailedFeedback']
                self.assertEqual((detail['status'],detail['mode']),('COMPLETED','mock'))
                self.assertEqual(detail['payload']['grade'],ev['grade'])
                self.assertEqual(detail['payload']['similarQuestions'],[])
                self.assertEqual(http.get(url+'/status').json()['stage'],None)
                self.assertEqual(http.post(url+'/evaluate',json={'clientRequestId':str(uuid4()),'answerKeys':[]}).status_code,400)
                app.dependency_overrides[get_current_user]=lambda:{'id':uuid4(),'timezone':'Asia/Seoul'}
                # owner 파라미터를 사용하는 이미지 DB 조회는 다른 사용자의 이미지를 반환하지 않는다.
                self.assertEqual(http.get(url+'/pages/1/image').status_code,404)

    def test_reclaims_expired_lease_and_skips_stored_success(self):
        self.settings=replace(self.settings,feedback_enabled=True)
        job=self.prepare_evaluation();tr=flow.latest_version(self.c,self.owner,self.sid)['api_payload']
        r=self.adapter.run_evaluation(tr,None,meta={'jobId':str(job['id']),'attempt':1},client=self.client,only_items=[0])['results'][0]
        save_item_attempt(self.c,self.owner,job['id'],job['lease_token'],item_index=0,attempt_no=1,payload=r['evaluation'],raw_output=r['rawOutput'])
        self.c.execute("UPDATE processing_jobs SET lease_expires_at=now()-interval '1 second' WHERE id=%s",(job['id'],))
        with self.app_connection() as c:
            new=claim_next(c,self.settings)
            with self.assertRaises(HTTPException):evaluate(c,job,self.adapter,self.client,self.settings)
            with patch.object(self.adapter,'run_evaluation',side_effect=AssertionError('successful item called again')):
                evaluate(c,new,self.adapter,self.client,self.settings)
        self.assertEqual(flow.workflow_status(self.c,self.owner,self.sid)['status'],'COMPLETED')
        self.assertEqual(self.c.execute('SELECT count(*) AS n FROM feedback_results WHERE owner_id=%s',(self.owner,)).fetchone()['n'],1)

    def test_all_subject_units_reach_ai_prompt_and_feedback_result_api(self):
        """동일 mock 입력으로 과목 선택·저장·HTTP 계약을 확인한다. 채점 정확도 시험은 아니다."""
        import csv
        from main import app
        from service_auth import get_current_user
        self.settings=replace(self.settings,feedback_enabled=True)
        with open(self.settings.repo/'04_개념사전/highschool_math_2022.csv',encoding='utf-8-sig') as source:
            rows=list(csv.DictReader(source))
        units={}
        for row in rows:units.setdefault('-'.join(row['단원코드'].split('-')[:3]),row['단원코드'])
        self.assertEqual(set(units),{'MATH-2022-'+s for s in ('CM1','CM2','ALG','CAL1','CAL2','PROB','GEO')})
        app.dependency_overrides[get_current_user]=lambda:{'id':self.owner,'timezone':'Asia/Seoul'}
        self.addCleanup(app.dependency_overrides.clear)
        with patch('prototype_api.connect_db',self.app_connection),TestClient(
                app,base_url='http://localhost',client=('127.0.0.1',12345),headers={'X-Study-Local':'1'}) as http:
            for index,(course,unit_code) in enumerate(sorted(units.items())):
                with self.subTest(course=course):
                    if index:
                        self.sid,self.request=uuid4(),uuid4()
                        self.c.execute("INSERT INTO artifact_submissions(id,owner_id,input_method,session_id) VALUES(%s,%s,'CAMERA',%s)",
                                       (self.sid,self.owner,self.session))
                        self.c.execute('INSERT INTO submission_files(owner_id,submission_id,file_asset_id,file_order,selected_pages) VALUES(%s,%s,%s,1,%s)',
                                       (self.owner,self.sid,self.fid,Jsonb([1])))
                    unit=uuid4()
                    self.c.execute('INSERT INTO learning_units(id,code) VALUES(%s,%s)',(unit,unit_code))
                    self.c.execute('UPDATE learning_sessions SET unit_id=%s WHERE id=%s',(unit,self.session))
                    job=self.prepare_evaluation()
                    prompts=[];ask=self.client.ask_json
                    def capture(kind,system,*args,**kwargs):
                        if kind=='evaluation':prompts.append(system)
                        return ask(kind,system,*args,**kwargs)
                    with patch.object(self.adapter,'run_evaluation',wraps=self.adapter.run_evaluation) as called,\
                            patch.object(self.client,'ask_json',side_effect=capture),self.app_connection() as c:
                        evaluate(c,job,self.adapter,self.client,self.settings)
                    self.assertEqual(called.call_args.kwargs['unit_code'],unit_code)
                    self.assertTrue(prompts)
                    self.assertIn(course+'-',prompts[0])
                    self.assertNotIn('미작성',prompts[0])
                    for other in units:
                        if other!=course:self.assertNotIn(other+'-',prompts[0])
                    response=http.get(f'/api/v1/submissions/{self.sid}/result')
                    self.assertEqual(response.status_code,200,response.text)
                    item=response.json()['items'][0]
                    detail=item['detailedFeedback']
                    self.assertEqual((detail['status'],detail['mode']),('COMPLETED','mock'))
                    self.assertEqual(detail['payload']['grade'],item['result']['evaluation']['grade'])
                    self.assertEqual(detail['payload']['similarQuestions'],[])

    def test_feedback_failure_preserves_both_evaluations_and_hides_provider_error(self):
        self.settings=replace(self.settings,feedback_enabled=True)
        job=self.prepare_two_items()
        with patch.object(self.adapter,'run_feedback',side_effect=RuntimeError('secret-provider-response')):
            with self.app_connection() as c:evaluate(c,job,self.adapter,self.client,self.settings)
        result=flow.workflow_result(self.c,self.owner,self.sid)
        self.assertEqual(result['status'],'COMPLETED')
        self.assertEqual(len(result['items']),2)
        self.assertEqual([x['detailedFeedback']['status'] for x in result['items']],['FAILED','FAILED'])
        self.assertNotIn('secret',str(result))
        self.assertTrue(all(x['result']['evaluation']['grade'] in ('A','B','C') for x in result['items']))

    def test_feedback_skipped_preserves_evaluation(self):
        self.settings=replace(self.settings,feedback_enabled=True)
        job=self.prepare_evaluation()
        def skipped(transcription,results,**kwargs):
            return {'contractVersion':'FEEDBACK_20261101','results':[{
                'itemIndex':0,'evaluationId':results[0]['evaluation']['evaluationId'],
                'status':'SKIPPED','feedback':None,'needsReview':False,'mode':None}]}
        with patch.object(self.adapter,'run_feedback',side_effect=skipped):
            with self.app_connection() as c:evaluate(c,job,self.adapter,self.client,self.settings)
        result=flow.workflow_result(self.c,self.owner,self.sid)
        self.assertEqual(result['status'],'COMPLETED')
        detail=result['items'][0]['detailedFeedback']
        self.assertEqual(detail['status'],'SKIPPED')
        self.assertIsNone(detail['payload']);self.assertIsNone(detail['errorCode'])
        self.assertIsNone(detail['mode']);self.assertFalse(detail['needsReview'])
        self.assertIn(result['items'][0]['result']['evaluation']['grade'],('A','B','C'))

    def test_feedback_same_labels_are_isolated_by_item_and_owner(self):
        from feedback_storage import attach_feedback,feedback_source,save_feedback
        import psycopg
        self.settings=replace(self.settings,feedback_enabled=True)
        job=self.prepare_two_items()
        with self.app_connection() as c:evaluate(c,job,self.adapter,self.client,self.settings)
        result=flow.workflow_result(self.c,self.owner,self.sid)
        self.assertEqual([r['detailedFeedback']['payload']['itemIndex'] for r in result['items']],[0,1])
        foreign=attach_feedback(self.c,uuid4(),job['id'],copy.deepcopy(result['items']))
        self.assertTrue(all(r['detailedFeedback'] is None for r in foreign))
        # DB FK 자체도 타 사용자·다른 문항에 대한 잘못된 연결을 거부해야 한다.
        source=feedback_source(self.c,self.owner,job['id'],0)
        for owner,index in [(self.owner,99),(uuid4(),0)]:
            with self.c.transaction():
                with self.assertRaises(psycopg.errors.ForeignKeyViolation),self.c.transaction():
                    self.c.execute("INSERT INTO feedback_results(id,owner_id,evaluation_id,item_index,version,contract_version,status,payload_sha256) "
                                   "VALUES(%s,%s,%s,%s,2,'FEEDBACK_20261101','SKIPPED',%s)",
                                   (uuid4(),owner,source['id'],index,'a'*64))

    def test_feedback_is_idempotent_on_worker_resume(self):
        from feedback_storage import feedback_source,save_feedback
        from worker import generate_feedback
        self.settings=replace(self.settings,feedback_enabled=True)
        job=self.prepare_evaluation();tr=flow.latest_version(self.c,self.owner,self.sid)['api_payload']
        r=self.adapter.run_evaluation(tr,None,meta={'jobId':str(job['id']),'attempt':1},client=self.client,only_items=[0])['results'][0]
        save_item_attempt(self.c,self.owner,job['id'],job['lease_token'],item_index=0,attempt_no=1,payload=r['evaluation'],raw_output=r['rawOutput'])
        with self.app_connection() as c:generate_feedback(c,job,tr,0,self.adapter,self.client,self.settings)
        with patch.object(self.adapter,'run_feedback',side_effect=AssertionError('feedback regenerated')):
            with self.app_connection() as c:evaluate(c,job,self.adapter,self.client,self.settings)
        self.assertEqual(self.c.execute('SELECT count(*) AS n FROM feedback_results WHERE owner_id=%s',(self.owner,)).fetchone()['n'],1)

    def test_diagnoses_hints_and_concept_card_are_preserved(self):
        import sys
        self.settings=replace(self.settings,feedback_enabled=True)
        job=self.prepare_evaluation();actual=self.adapter.run_feedback
        def with_feedback_responder(transcription,results,**kwargs):
            # 실제 첨삭 조립·검사 코드를 쓰고, 모델의 08 응답만 입력에 맞는 mock으로 제공한다.
            actual(transcription,[],**kwargs)
            module=sys.modules['feedback']
            index=results[0]['itemIndex']
            item=self.adapter.pl.from_api_transcription(transcription)['items'][index]
            ev=results[0]['evaluation']['evaluation']
            client=copy.copy(kwargs['client'])
            client.mock_responder=lambda kind:module.mock_output(item,ev,answer_key='5')
            return actual(transcription,results,**{**kwargs,'client':client})
        with patch.object(self.adapter,'run_feedback',side_effect=with_feedback_responder):
            with self.app_connection() as c:evaluate(c,job,self.adapter,self.client,self.settings)
        result=flow.workflow_result(self.c,self.owner,self.sid)
        detail=result['items'][0]['detailedFeedback'];payload=detail['payload']
        self.assertEqual(detail['status'],'COMPLETED')
        self.assertNotIn('AI_FAILED_FALLBACK',payload['flags'])
        self.assertTrue(payload['diagnoses'])
        self.assertEqual(len(payload['hints']),3)
        self.assertIsNotNone(payload['modelFeedback'])
        self.assertIsNotNone(payload['conceptCard'])
        self.assertEqual(payload['similarQuestions'],[])
        self.assertEqual(payload['grade'],result['items'][0]['result']['evaluation']['grade'])

    def test_feedback_from_expired_lease_cannot_be_saved(self):
        self.settings=replace(self.settings,feedback_enabled=True)
        job=self.prepare_evaluation();actual=self.adapter.run_feedback
        def expire_during_feedback(*args,**kwargs):
            value=actual(*args,**kwargs)
            self.c.execute("UPDATE processing_jobs SET lease_expires_at=now()-interval '1 second' WHERE id=%s",(job['id'],))
            return value
        with patch.object(self.adapter,'run_feedback',side_effect=expire_during_feedback):
            with self.app_connection() as c:
                with self.assertRaises(HTTPException):evaluate(c,job,self.adapter,self.client,self.settings)
        self.assertEqual(self.c.execute('SELECT count(*) AS n FROM feedback_results WHERE owner_id=%s',(self.owner,)).fetchone()['n'],0)
        with self.app_connection() as c:
            new=claim_next(c,self.settings)
            with patch.object(self.adapter,'run_evaluation',side_effect=AssertionError('evaluation repeated')):
                evaluate(c,new,self.adapter,self.client,self.settings)
        self.assertEqual(flow.workflow_result(self.c,self.owner,self.sid)['items'][0]['detailedFeedback']['status'],'COMPLETED')

    def test_invalid_feedback_identity_is_failed_without_changing_grade(self):
        self.settings=replace(self.settings,feedback_enabled=True)
        job=self.prepare_evaluation()
        wrong={'contractVersion':'FEEDBACK_20261101','results':[{'itemIndex':0,'evaluationId':str(uuid4()),'status':'COMPLETED'}]}
        with patch.object(self.adapter,'run_feedback',return_value=wrong):
            with self.app_connection() as c:evaluate(c,job,self.adapter,self.client,self.settings)
        result=flow.workflow_result(self.c,self.owner,self.sid)
        self.assertEqual(result['status'],'COMPLETED')
        self.assertEqual(result['items'][0]['detailedFeedback']['errorCode'],'FEEDBACK_UNAVAILABLE')

    def test_pdf_upload_to_confirmed_evaluation_is_persisted(self):
        import pymupdf
        from main import app
        from service_auth import get_current_user

        # 실제 PDF 바이트 → HTTP 업로드·산출물 제출 → 워커 → 확인 → 평가.
        # AI 응답만 mock이며 PDF 렌더링과 DB 저장은 실제 구현을 사용한다.
        with pymupdf.open() as document:
            for page_no in range(2):
                page=document.new_page(width=595,height=842)
                for y in range(60,780,30):
                    page.insert_text((60,y),f'Page {page_no+1}: f(x)=x^3-3x^2-9x+k; 7+k=10; k=3',fontsize=12)
            pdf=document.tobytes()
        unit=uuid4()
        self.c.execute("INSERT INTO learning_units(id,code) VALUES(%s,'MATH-2022-CAL1-DIFF')",(unit,))
        self.c.execute('UPDATE learning_sessions SET unit_id=%s WHERE id=%s',(unit,self.session))
        app.dependency_overrides[get_current_user]=lambda:{'id':self.owner,'timezone':'UTC'}
        self.addCleanup(app.dependency_overrides.clear)
        with patch('prototype_api.connect_db',self.app_connection),patch('local_study.connect_db',self.app_connection):
            with TestClient(app,base_url='http://localhost',client=('127.0.0.1',12345),headers={'X-Study-Local':'1'}) as http:
                upload_id=str(uuid4())
                uploaded=http.post('/api/v1/files',data={'clientUploadId':upload_id},files={'file':('solution.pdf',pdf,'application/pdf')})
                self.assertEqual(uploaded.status_code,200,uploaded.text)
                file=uploaded.json();self.assertEqual((file['mimeType'],file['pageCount']),('application/pdf',2))
                downloaded=http.get(file['contentUrl'])
                self.assertEqual(downloaded.status_code,200)
                self.assertEqual(downloaded.content,pdf)
                self.assertEqual(hashlib.sha256(downloaded.content).hexdigest(),file['sha256'])
                request={'clientRequestId':str(uuid4()),'sessionId':str(self.session),'type':'PROBLEM_SOLVING','inputMethod':'PDF','fileIds':[file['fileId']]}
                submitted=http.post('/api/v1/submissions',json=request)
                self.assertEqual(submitted.status_code,201,submitted.text)
                self.sid=UUID(submitted.json()['submissionId'])
                url=f'/api/v1/submissions/{self.sid}'
                self.assertEqual([x['pageInFile'] for x in submitted.json()['pages']],[1,2])
                self.assertEqual(http.post('/api/v1/submissions',json=request).status_code,200)
                queued=http.post(url+'/evaluate',json={'clientRequestId':str(self.request)})
                self.assertEqual(queued.status_code,202,queued.text)
                original_transcribe=self.adapter.run_transcription;transcriptions=[]
                def capture_transcription(*args,**kwargs):
                    value=original_transcribe(*args,**kwargs)
                    transcriptions.append(copy.deepcopy(value['transcription']))
                    return value
                with patch.object(self.adapter,'run_transcription',side_effect=capture_transcription):
                    self.assertTrue(run_once(self.settings,self.adapter,self.client,self.app_connection,use_heartbeat=False))
                state=http.get(url+'/status').json();self.assertEqual(state['stage'],'WAITING_CONFIRM',state)
                transcription=http.get(url+'/transcription').json()
                self.assertEqual([p['pageInFile'] for p in transcription['pages']],[1,2])
                for page in transcription['pages']:
                    image=http.get(page['imageUrl'])
                    self.assertEqual(image.status_code,200,image.text if image.status_code!=200 else '')
                    self.assertEqual(image.headers['content-type'],'image/jpeg')
                confirmed=http.post(url+'/transcription/confirm',json={'version':1,'edits':[],'answers':[]})
                self.assertEqual(confirmed.status_code,202,confirmed.text)
                original_evaluate=self.adapter.run_evaluation;evaluations=[]
                def capture_evaluation(*args,**kwargs):
                    value=original_evaluate(*args,**kwargs)
                    evaluations.extend(copy.deepcopy(value['results']))
                    return value
                with patch.object(self.adapter,'run_evaluation',side_effect=capture_evaluation) as called:
                    self.assertTrue(run_once(self.settings,self.adapter,self.client,self.app_connection,use_heartbeat=False))
                state=http.get(url+'/status').json();self.assertEqual(state['status'],'COMPLETED',state)
                self.assertIsNotNone(called.call_args)
                self.assertEqual(called.call_args.kwargs['unit_code'],'MATH-2022-CAL1-DIFF')
                self.assertIsNone(called.call_args.kwargs['answer_keys'])
                response=http.get(url+'/result');self.assertEqual(response.status_code,200,response.text)
                result=response.json();self.assertEqual(result['status'],'COMPLETED',result)
                self.assertEqual(len(result['items']),1)
                payload=result['items'][0]['result'];evaluation=payload['evaluation']
                self.assertEqual((evaluation['scoreScale'],evaluation['transcriptionVersion']),('LEVEL_3',2))
                self.assertIn('NO_ANSWER_KEY',evaluation['appliedRules'])
                app.dependency_overrides[get_current_user]=lambda:{'id':uuid4(),'timezone':'UTC'}
                self.assertEqual(http.get(file['contentUrl']).status_code,404)
                self.assertEqual(http.get(url+'/result').status_code,404)

        c=self.c
        asset=c.execute('SELECT * FROM file_assets WHERE id=%s',(UUID(file['fileId']),)).fetchone()
        self.assertEqual((asset['owner_id'],asset['mime_type'],asset['byte_size'],asset['sha256'].strip(),asset['page_count']),
                         (self.owner,'application/pdf',len(pdf),hashlib.sha256(pdf).hexdigest(),2))
        self.assertEqual((Path(self.tmp.name)/asset['storage_key']).read_bytes(),pdf)
        files=c.execute('SELECT file_asset_id,selected_pages FROM submission_files WHERE submission_id=%s',(self.sid,)).fetchall()
        self.assertEqual([(f['file_asset_id'],f['selected_pages']) for f in files],[(UUID(file['fileId']),[1,2])])
        versions=c.execute('SELECT * FROM transcription_versions WHERE owner_id=%s AND submission_id=%s ORDER BY version_no',
                           (self.owner,self.sid)).fetchall()
        self.assertEqual([(v['version_no'],v['source_kind']) for v in versions],[(1,'OCR'),(2,'USER_EDIT')])
        self.assertEqual(versions[0]['api_payload'],transcriptions[0])
        version=versions[1]
        self.assertIsNotNone(c.execute('SELECT version_id FROM transcription_confirmations WHERE version_id=%s',(version['id'],)).fetchone())
        self.assertEqual(version['final_selection'],version['api_payload']['finalSelection'])
        self.assertEqual(versions[0]['check_items'],transcriptions[0]['checkItems'])
        blocks={b['block_key']:b for b in c.execute('SELECT * FROM transcription_blocks WHERE version_id=%s',(version['id'],)).fetchall()}
        for item in version['api_payload']['items']:
            for group in ('printedBlocks','studentBlocks'):
                for block in item[group]:
                    stored_block=blocks[block['blockId']]
                    for source,column in [('content','content'),('role','role'),('roleEvidence','role_evidence'),('bbox','bbox')]:
                        self.assertEqual(stored_block[column],block.get(source))
        self.assertEqual(c.execute('SELECT count(*) AS n FROM transcription_page_images WHERE transcription_id=%s',
                                   (version['transcription_id'],)).fetchone()['n'],2)
        stored=c.execute('SELECT * FROM evaluation_results WHERE owner_id=%s AND submission_id=%s',(self.owner,self.sid)).fetchall()
        self.assertEqual(len(stored),1);stored=stored[0];eid=stored['id']
        self.assertEqual((stored['contract_version'],stored['score_scale'],stored['score_value'],stored['grade']),
                         (AI,'LEVEL_3',evaluation['score'],evaluation['grade']))
        self.assertEqual(stored['transcription_version_id'],version['id'])
        self.assertEqual(stored['api_payload'],evaluations[0]['evaluation'])
        self.assertEqual(stored['raw_output'],evaluations[0]['rawOutput'])
        self.assertEqual(public_evaluation(stored['api_payload']),payload)
        self.assertEqual(stored['normalized_score'],evaluation['score']/4)
        self.assertEqual(stored['applied_rules'],evaluation['appliedRules'])
        self.assertEqual(stored['review_reasons'],evaluation['reviewReasons'])
        self.assertEqual(stored['method_scope'],evaluation['methodScope'])
        self.assertEqual(stored['feedback_summary'],evaluation['feedbackSummary']);self.assertTrue(stored['raw_output'])
        criteria=c.execute('SELECT criterion_id,score FROM evaluation_criteria WHERE evaluation_id=%s',(eid,)).fetchall()
        self.assertEqual({r['criterion_id']:int(r['score']) for r in criteria},{r['criterionId']:r['score'] for r in evaluation['criteria']})
        if evaluation.get('mainConceptId'):
            self.assertEqual(c.execute('SELECT code FROM concepts WHERE id=%s',(stored['main_concept_id'],)).fetchone()['code'],evaluation['mainConceptId'])
        for table,expected in [('evaluation_errors',evaluation['errors']),('evaluation_result_concepts',evaluation['weakConcepts'])]:
            self.assertEqual(c.execute(f'SELECT count(*) AS n FROM {table} WHERE evaluation_id=%s',(eid,)).fetchone()['n'],len(expected))
        evidence=set()
        for part in evaluation['criteria']+evaluation['errors']:evidence.update(part.get('evidenceBlockIds',[]))
        for part in evaluation.get('uncertainty',[]):evidence.update(part.get('blockIds',[]))
        linked=c.execute('SELECT e.block_key FROM evaluation_evidence e JOIN transcription_blocks b ON b.version_id=e.version_id AND b.block_key=e.block_key '
                         'WHERE e.evaluation_id=%s AND e.version_id=%s',(eid,version['id'])).fetchall()
        self.assertEqual({r['block_key'] for r in linked},evidence)
        outcome=c.execute('SELECT * FROM evaluation_job_outcomes WHERE job_id=%s',(stored['job_id'],)).fetchone()
        self.assertEqual((outcome['item_index'],outcome['attempt_no'],outcome['result_id'],outcome['status']),(0,1,eid,'COMPLETED'))
        jobs=c.execute('SELECT job_kind,status,transcription_version_id FROM processing_jobs WHERE owner_id=%s AND submission_id=%s',
                       (self.owner,self.sid)).fetchall()
        self.assertEqual({r['job_kind']:r['status'] for r in jobs},{'TRANSCRIPTION':'SUCCEEDED','EVALUATION':'SUCCEEDED'})
        self.assertEqual(next(j['transcription_version_id'] for j in jobs if j['job_kind']=='EVALUATION'),version['id'])

    def prepare_two_items(self):
        job=self.prepare_evaluation();c=self.c
        ver=flow.latest_version(c,self.owner,self.sid);tr=copy.deepcopy(ver['api_payload'])
        second=copy.deepcopy(tr['items'][0]);second['itemLabel']='1'
        for group in ('printedBlocks','studentBlocks'):
            for b in second[group]:b['blockId']='p1-b'+str(100+int(b['blockId'].split('b')[1]))
        tr['items'].append(second)
        # 별도의 새 버전에 두 문항을 저장하고, 그 버전으로 작업 입력을 고정한다.
        tr['version']=3;vid=save_transcription(c,self.owner,tr,contract_version=AI)
        c.execute('UPDATE processing_jobs SET transcription_version_id=%s WHERE id=%s',(vid,job['id']))
        job=c.execute('SELECT * FROM processing_jobs WHERE id=%s',(job['id'],)).fetchone()
        return job

    def test_two_successes_share_one_job_and_statistics(self):
        job=self.prepare_two_items()
        with self.app_connection() as c:evaluate(c,job,self.adapter,self.client,self.settings)
        self.assertEqual([(r['itemIndex'],r['attemptNo'],r['status']) for r in read_latest_item_attempts(self.c,self.owner,job['id'])],[(0,1,'COMPLETED'),(1,1,'COMPLETED')])
        from prototype_reporting import statistics_data
        today=datetime.now(timezone.utc).date()
        stats=statistics_data(self.c,{'id':self.owner,'timezone':'UTC'},today,today)
        self.assertEqual(stats['totals']['evaluationCount'],2)
        self.assertEqual(stats['evaluationGroups'][0]['scoreScale'],'LEVEL_3')
        self.assertEqual(stats['evaluationGroups'][0]['evaluationCount'],2)

    def test_incomplete_item_is_saved_without_failing_the_other_item(self):
        job=self.prepare_two_items()
        actual=self.adapter.run_evaluation;calls=[]
        def fail_once(*args,**kwargs):
            idx=kwargs['only_items'][0];n=kwargs['meta']['attempt'];calls.append((idx,n))
            if (idx,n)==(1,1):
                from worker_evaluation_storage import evaluation_id_for_attempt
                p=attempts.sample('02_evaluation_result.failed.example.json');p.update(submissionId=str(self.sid),evaluationId=str(evaluation_id_for_attempt(job['id'],idx,n)))
                return {'results':[{'itemIndex':idx,'attemptNo':n,'status':'FAILED','evaluation':p,'rawOutput':None}]}
            return actual(*args,**kwargs)
        with patch.object(self.adapter,'run_evaluation',side_effect=fail_once):
            with self.app_connection() as c:evaluate(c,job,self.adapter,self.client,self.settings)
        self.assertCountEqual(calls,[(0,1),(1,1)])
        state=flow.workflow_result(self.c,self.owner,self.sid)
        self.assertEqual((state['status'],state['stage'],state['itemCount'],state['completedItemCount']),
                         ('NEEDS_REVIEW',None,2,1))
        self.assertEqual([(r['itemIndex'],r['status']) for r in state['items']],
                         [(0,'COMPLETED'),(1,'FAILED')])
        self.assertIsNone(state['items'][1]['result']['evaluation'])
        self.assertIsNone(state['error'])

    def test_finished_item_is_visible_while_another_item_is_still_evaluating(self):
        from threading import Event
        import psycopg
        from psycopg.rows import dict_row

        self.settings=replace(self.settings,feedback_enabled=True)
        job=self.prepare_two_items()
        release_first=Event()
        observed=[]
        actual_evaluation=self.adapter.run_evaluation
        actual_feedback=self.adapter.run_feedback

        def slow_first(*args,**kwargs):
            if kwargs['only_items']==[0]:
                if not release_first.wait(10):
                    raise RuntimeError('second item did not finish while first item was blocked')
                # An unexpected adapter exception should also be isolated to its item.
                raise RuntimeError('sensitive provider diagnostics')
            return actual_evaluation(*args,**kwargs)

        def observe_before_feedback(transcription, results, **kwargs):
            if results[0]['itemIndex']==1:
                try:
                    with psycopg.connect(self.c.info.dsn,autocommit=True,row_factory=dict_row) as reader:
                        state=flow.workflow_result(reader,self.owner,self.sid)
                        observed.append((state['status'],state['completedItemCount'],
                                         [row['itemIndex'] for row in state['items']]))
                finally:
                    release_first.set()
            return actual_feedback(transcription,results,**kwargs)

        with patch.object(self.adapter,'run_evaluation',side_effect=slow_first), \
             patch.object(self.adapter,'run_feedback',side_effect=observe_before_feedback):
            with self.app_connection() as c:
                evaluate(c,job,self.adapter,self.client,self.settings)

        self.assertEqual(observed,[('PROCESSING',1,[1])])
        state=flow.workflow_result(self.c,self.owner,self.sid)
        self.assertEqual([(row['itemIndex'],row['status']) for row in state['items']],
                         [(0,'FAILED'),(1,'COMPLETED')])
        self.assertEqual(state['items'][0]['result']['error']['errorCode'],'LLM_OUTPUT_INVALID')
        self.assertNotIn('sensitive provider diagnostics',str(state))
        self.assertEqual(state['items'][1]['detailedFeedback']['status'],'COMPLETED')

    def test_multiple_photos_use_parallel_requests_with_one_page_each(self):
        from threading import Barrier, Lock

        image_path=Path(self.tmp.name)/'assets'/self.fid.hex[:2]/f'{self.fid}.jpg'
        image=image_path.read_bytes()
        file_ids=[str(uuid4()) for _ in range(3)]
        files=[{'fileId':file_id,'mimeType':'image/jpeg','content':image,'pages':None}
               for file_id in file_ids]
        identity={'submissionId':str(self.sid),'transcriptionId':str(uuid4())}

        client=make_worker_client(self.adapter,self.settings)
        actual=client.ask_json
        started=Barrier(2)
        lock=Lock()
        image_counts=[]

        def observe(name, system, content, *args, **kwargs):
            if name=='transcription':
                with lock:
                    image_counts.append(sum(block['type']=='image' for block in content))
                    first_pair=len(image_counts)<=2
                if first_pair:
                    started.wait(timeout=5)
            return actual(name,system,content,*args,**kwargs)

        with patch.object(client,'ask_json',side_effect=observe):
            result=self.adapter.run_transcription(files,identity,client=client)

        self.assertTrue(result['ok'])
        self.assertEqual(image_counts,[1,1,1])
        transcription=result['transcription']
        self.assertEqual([page['fileId'] for page in transcription['pages']],file_ids)
        self.assertEqual([page['page'] for page in transcription['pages']],[1,2,3])
        self.assertEqual({block['page'] for item in transcription['items']
                          for block in item['studentBlocks']},{1,2,3})

    def test_whole_transcription_failure_is_terminal_and_sanitized(self):
        self.request_job()
        # 첫 claim을 만료시켜 run_once가 같은 작업을 회수하도록 한다.
        self.c.execute("UPDATE processing_jobs SET lease_expires_at=now()-interval '1 second' WHERE owner_id=%s",(self.owner,))
        fake=SimpleNamespace(run_transcription=lambda *a,**kw:{'ok':False,'failure':{'status':'REJECTED','error':{'errorCode':'UNREADABLE','message':'secret-provider-response'}}})
        self.assertTrue(run_once(self.settings,fake,self.client,self.app_connection,use_heartbeat=False))
        status=flow.workflow_status(self.c,self.owner,self.sid)
        self.assertEqual(status['status'],'REJECTED');self.assertNotIn('secret',str(status))
        self.assertIsNone(claim_next(self.c,self.settings))

    def test_legacy_jobs_are_skipped_and_queue_conflict_rolls_back(self):
        with self.app_connection() as c:flow.request_evaluation(c,self.owner,self.sid,self.request)
        other=uuid4()
        # 기존 007 작업은 앞에 대기해도 새 워커가 가져가지 않는다.
        self.c.execute("INSERT INTO processing_jobs(owner_id,submission_id,job_kind,client_request_id,input_sha256,status,created_at) "
                       "VALUES(%s,%s,'EVALUATION',%s,%s,'QUEUED',now()-interval '1 day')",(self.owner,self.sid,other,'a'*64))
        actual=self.adapter.run_transcription
        def clear_checks(*args,**kwargs):
            result=actual(*args,**kwargs)
            result['transcription']['checkItems']=[]
            return result
        with patch.object(self.adapter,'run_transcription',side_effect=clear_checks):
            # 옛 EVALUATION 작업이 있으므로 자동 평가 생성의 고유 제약이 충돌하고
            # 전사 버전/이미지 참조까지 모두 rollback되어야 한다.
            run_once(self.settings,self.adapter,self.client,self.app_connection,use_heartbeat=False)
        self.assertIsNone(flow.latest_version(self.c,self.owner,self.sid))
        self.assertEqual(flow.workflow_status(self.c,self.owner,self.sid)['status'],'FAILED')
        self.assertIsNone(claim_next(self.c,self.settings))

    def test_clean_transcription_automatically_queues_evaluation(self):
        with self.app_connection() as c:flow.request_evaluation(c,self.owner,self.sid,self.request)
        actual=self.adapter.run_transcription
        def clear_checks(*args,**kwargs):
            result=actual(*args,**kwargs);result['transcription']['checkItems']=[];return result
        with patch.object(self.adapter,'run_transcription',side_effect=clear_checks):
            self.assertTrue(run_once(self.settings,self.adapter,self.client,self.app_connection,use_heartbeat=False))
        state=flow.workflow_status(self.c,self.owner,self.sid)
        self.assertEqual((state['status'],state['stage']),('QUEUED','EVALUATING'))
        self.assertTrue(run_once(self.settings,self.adapter,self.client,self.app_connection,use_heartbeat=False))
        self.assertEqual(flow.workflow_status(self.c,self.owner,self.sid)['status'],'COMPLETED')

if __name__=='__main__':unittest.main()
