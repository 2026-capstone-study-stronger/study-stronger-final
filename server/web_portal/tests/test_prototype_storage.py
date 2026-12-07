"""008 계약/실제 SQL 통합 검사. 반드시 별도 테스트 DB에서만 활성화."""
import copy,io,json,os,tempfile,unittest
from datetime import date,datetime,timezone
from pathlib import Path
from unittest.mock import patch
from uuid import UUID,uuid4
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fastapi.testclient import TestClient
from PIL import Image
from database import connect_db
from account_support import member_fixture,authenticated_client
from prototype_contracts import validate,ContractError,public_recall
from prototype_storage import save_transcription,save_evaluation,save_recall,save_review,confirm_transcription,read_transcription
from main import app

BASE=Path(__file__).parents[1]
def sample(n):
    path=next((BASE/'contracts/w4/examples').glob(n+'*.json'))
    return json.loads(path.read_text(encoding='utf-8'))

class ContractTests(unittest.TestCase):
    def test_all_supplied_w4_examples(self):
        for n,kind in [('01','transcription'),('02','evaluation'),('04','recall'),('05','review')]:validate(kind,sample(n))
    def test_bad_uuid_block_page_and_duplicate_block(self):
        for change in ['uuid','page','duplicate']:
            p=sample('01')
            if change=='uuid':p['submissionId']='bad'
            elif change=='page':p['items'][0]['studentBlocks'][0]['page']=9
            else:p['items'][0]['studentBlocks'].append(copy.deepcopy(p['items'][0]['studentBlocks'][0]))
            with self.assertRaises(ContractError):validate('transcription',p)
    def test_duplicate_criteria_unknown_fields_and_reward(self):
        p=sample('02');p['evaluation']['criteria'][1]['criterionId']=p['evaluation']['criteria'][0]['criterionId']
        with self.assertRaises(ContractError):validate('evaluation',p)
        p=sample('02');p['evaluation']['unexpected']=1
        with self.assertRaises(ContractError):validate('evaluation',p)
        p=sample('02');p['reward']={'status':'GRANTED','totalExp':120}
        with self.assertRaises(ContractError):validate('evaluation',p)
    def test_recall_answers_and_teacher_points(self):
        p=sample('04');public=public_recall(p)
        self.assertNotIn('expectedPoints',public['questions'][0]);self.assertIn('expectedPoints',p['questions'][0])
        p['result']['perQuestion'][0]['questionNo']=9
        with self.assertRaises(ContractError):validate('recall',p)
    def test_invalid_v1_request_uses_400(self):
        with patch.dict(os.environ,{'LOCAL_STUDY_ENABLED':'true'}):
            c=TestClient(app,base_url='http://127.0.0.1:8000',client=('127.0.0.1',5000),headers={'X-Study-Local':'1'})
            r=c.get('/api/v1/subjects/not-a-uuid/units')
            self.assertEqual(r.status_code,400);self.assertEqual(r.json()['errorCode'],'INVALID_REQUEST')
            self.assertNotIn('detail',r.json());c.close()
    def test_v1_private_api_requires_service_authentication(self):
        with patch.dict(os.environ,{'LOCAL_STUDY_ENABLED':'true'}):
            c=TestClient(app,base_url='http://127.0.0.1:8000',client=('127.0.0.1',5000))
            self.assertEqual(c.get('/api/v1/files').status_code,401)
            c.close()

@unittest.skipUnless(os.environ.get('RUN_PROTOTYPE_DB_TESTS')=='1','008 별도 테스트 DB 필요')
class PrototypeDBTests(unittest.TestCase):
    @staticmethod
    def admin():return psycopg.connect(os.environ['TEST_ADMIN_DSN'],autocommit=True,row_factory=dict_row)
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.flags=patch.dict(os.environ,{'LOCAL_STUDY_ENABLED':'true','UPLOAD_STORAGE_DIR':self.temp.name});self.flags.start()
        self.user,self.tokens=member_fixture();self.owner=self.user['id']
        self.client=authenticated_client(self.tokens)
        with connect_db() as c:self.subject=c.execute("SELECT id FROM public.subjects WHERE code='MATH'").fetchone()['id']
    def tearDown(self):self.client.close();self.flags.stop();self.temp.cleanup()
    def session(self):
        r=self.client.post('/api/v1/sessions',json={'clientRequestId':str(uuid4()),'subjectId':str(self.subject)})
        self.assertEqual(r.status_code,200,r.text);return r.json()
    def submission(self):
        buf=io.BytesIO();Image.new('RGB',(8,8),'white').save(buf,format='PNG')
        f=self.client.post('/api/v1/files',files={'file':('note.png',buf.getvalue(),'image/png')},data={'clientUploadId':str(uuid4())})
        self.assertEqual(f.status_code,200,f.text)
        session=self.session()
        body={'clientRequestId':str(uuid4()),'sessionId':session['sessionId'],'type':'PROBLEM_SOLVING','inputMethod':'GALLERY','fileIds':[f.json()['fileId']]}
        r=self.client.post('/api/v1/submissions',json=body);self.assertEqual(r.status_code,201,r.text)
        return r.json(),body
    def transcript(self,sub):
        p=sample('01');p.update(submissionId=sub['submissionId'],transcriptionId=str(uuid4()))
        p['pages'][0].update(fileId=sub['fileIds'][0],mimeType='image/png')
        with connect_db() as c:vid=save_transcription(c,self.owner,p)
        return p,vid
    def evaluation(self,sub,t):
        p=sample('02');p.update(submissionId=sub['submissionId'],evaluationId=str(uuid4()),completedAt=datetime.now(timezone.utc).isoformat())
        p['evaluation'].update(transcriptionId=t['transcriptionId'],transcriptionVersion=t['version'])
        return p
    def test_submission_idempotency_and_page_manifest(self):
        sub,body=self.submission();self.assertEqual(sub['pages'][0]['pageInFile'],1)
        r=self.client.post('/api/v1/submissions',json=body);self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['submissionId'],sub['submissionId'])
        body['type']='MIXED';self.assertEqual(self.client.post('/api/v1/submissions',json=body).status_code,409)
        with connect_db() as c:self.assertEqual(c.execute('SELECT count(*) AS n FROM public.submission_pages WHERE submission_id=%s',(UUID(sub['submissionId']),)).fetchone()['n'],1)
    def test_flutter_network_file_submission_timer_and_history_flow(self):
        token='sql-test-development-key-'+('A'*32)
        flags={'STUDY_ACCESS_MODE':'integration','STUDY_INTEGRATION_TOKEN':token,
               'STUDY_ALLOWED_HOSTS':'127.0.0.1,10.0.2.2','STUDY_ALLOWED_CLIENTS':'127.0.0.0/8',
               'STUDY_ALLOWED_ORIGINS':'http://localhost:5173'}
        with patch.dict(os.environ,flags),TestClient(app,base_url='http://10.0.2.2:8000',
                client=('127.0.0.1',5000),headers={'X-Study-Local':'1','X-Study-Token':token,'Authorization':'Bearer '+self.tokens['accessToken'],
                                               'Origin':'http://localhost:5173'}) as client:
            self.assertEqual(client.get('/api/v1/connection').status_code,200)
            self.assertEqual(client.get('/api/v1/subjects').status_code,200)
            session=client.post('/api/v1/sessions',json={'clientRequestId':str(uuid4()),
                                 'sessionKind':'FILE_STUDY','subjectId':str(self.subject)}).json()
            self.assertIn('sessionId',session,session)
            session_url='/api/v1/sessions/'+session['sessionId']
            self.assertEqual(client.post(session_url+'/start').status_code,200)
            image=io.BytesIO();Image.frombytes('RGB',(256,256),os.urandom(256*256*3)).save(image,format='PNG')
            raw=image.getvalue();self.assertGreater(len(raw),128*1024)
            uploaded=client.post('/api/v1/files',files={'file':('flutter.png',raw,'image/png')},
                                 data={'clientUploadId':str(uuid4())})
            self.assertEqual(uploaded.status_code,200,uploaded.text)
            file=uploaded.json();url='/api/v1/files/'+file['fileId']+'/content'
            self.assertEqual(file['contentUrl'],url)
            self.assertEqual(client.get('/api/v1/files/'+file['fileId']).json()['contentUrl'],url)
            listed=client.get('/api/v1/files').json()['items']
            self.assertTrue(any(x['fileId']==file['fileId'] and x['contentUrl']==url for x in listed))
            content=client.get(url);self.assertEqual(content.status_code,200,content.text[:100])
            self.assertEqual(content.content,raw)
            self.assertEqual(content.headers['access-control-allow-origin'],'http://localhost:5173')
            sub=client.post('/api/v1/submissions',json={'clientRequestId':str(uuid4()),
                            'sessionId':session['sessionId'],'type':'PROBLEM_SOLVING',
                            'inputMethod':'GALLERY','fileIds':[file['fileId']]})
            self.assertEqual(sub.status_code,201,sub.text)
            self.assertEqual(client.post(session_url+'/finish').status_code,200)
            for path in ('history','calendar','statistics'):
                r=client.get('/api/v1/'+path+'?startDate=2026-10-01&endDate=2026-10-31')
                self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(client.post('/api/v1/submissions/'+sub.json()['submissionId']+'/evaluate').status_code,503)
    def test_transcription_version_confirmation_and_immutability(self):
        sub,_=self.submission();p,vid=self.transcript(sub)
        with connect_db() as c:
            self.assertEqual(save_transcription(c,self.owner,p),vid)
            confirm_transcription(c,self.owner,vid);self.assertTrue(read_transcription(c,self.owner,sub['submissionId'])['confirmed'])
            changed=copy.deepcopy(p);changed['items'][0]['studentBlocks'][0]['content']='변경'
            with self.assertRaises(ContractError):save_transcription(c,self.owner,changed)
            changed.update(version=2,sourceKind='USER_EDIT');save_transcription(c,self.owner,changed)
            latest=read_transcription(c,self.owner,sub['submissionId']);self.assertEqual(latest['version'],2);self.assertFalse(latest['confirmed'])
        r=self.client.get('/api/v1/submissions/'+sub['submissionId']+'/transcription');validate('transcription',r.json())
    def test_result_roundtrip_feedback_children_and_no_exp(self):
        sub,_=self.submission();t,vid=self.transcript(sub);p=self.evaluation(sub,t)
        with connect_db() as c:
            eid=save_evaluation(c,self.owner,p);self.assertEqual(save_evaluation(c,self.owner,p),eid)
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.evaluation_criteria WHERE evaluation_id=%s',(eid,)).fetchone()['n'],3)
            row=c.execute('SELECT score_value,normalized_score FROM public.evaluation_results WHERE id=%s',(eid,)).fetchone()
            self.assertEqual(float(row['score_value']),3.5);self.assertEqual(float(row['normalized_score']),.625)
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.exp_ledger').fetchone()['n'],0)
        r=self.client.get('/api/v1/submissions/'+sub['submissionId']+'/result');self.assertEqual(r.status_code,200,r.text);validate('evaluation',r.json())
        self.assertNotIn('modelIdentifier',r.json()['evaluation']);self.assertEqual(r.json()['evaluation']['feedbackDetail'],p['evaluation']['feedbackDetail'])
        self.assertEqual(self.client.get('/api/v1/submissions/'+sub['submissionId']+'/status').json()['status'],'COMPLETED')
    def test_invalid_evidence_foreign_page_and_owner_roll_back(self):
        sub,_=self.submission();t,vid=self.transcript(sub);p=self.evaluation(sub,t)
        p['evaluation']['criteria'][0]['evidenceBlockIds']=['p1-b999']
        with connect_db() as c:
            with self.assertRaises(ContractError):save_evaluation(c,self.owner,p)
            self.assertIsNone(c.execute('SELECT id FROM public.evaluation_results WHERE id=%s',(UUID(p['evaluationId']),)).fetchone())
            with self.assertRaises(ContractError):save_transcription(c,uuid4(),t)
            x=copy.deepcopy(t);x['transcriptionId']=str(uuid4());x['pages'][0]['fileId']=str(uuid4())
            with self.assertRaises(ContractError):save_transcription(c,self.owner,x)
    def test_rejected_result_is_not_a_zero_score(self):
        sub,_=self.submission();p={'submissionId':sub['submissionId'],'evaluationId':str(uuid4()),'status':'REJECTED','evaluation':None,'error':{'errorCode':'NO_HANDWRITING','message':'필기가 없습니다.'}}
        with connect_db() as c:
            save_evaluation(c,self.owner,p)
            self.assertIsNone(c.execute('SELECT id FROM public.evaluation_results WHERE id=%s',(UUID(p['evaluationId']),)).fetchone())
        result=self.client.get('/api/v1/submissions/'+sub['submissionId']+'/result').json();self.assertIsNone(result['evaluation'])
        self.assertEqual(self.client.get('/api/v1/submissions/'+sub['submissionId']+'/status').json()['status'],'REJECTED')
    def test_timer_segment_trigger_and_finish(self):
        s=self.session();url='/api/v1/sessions/'+s['sessionId']
        for action in ['start','start','pause','resume','finish']:
            r=self.client.post(url+'/'+action);self.assertEqual(r.status_code,200,r.text)
        with connect_db() as c:
            rows=c.execute('SELECT * FROM public.session_activity_segments WHERE session_id=%s',(UUID(s['sessionId']),)).fetchall()
            self.assertEqual(len(rows),2);self.assertTrue(all(x['ended_at'] for x in rows))
    def test_calendar_splits_midnight_and_statistics_null_score(self):
        s=self.session();sid=UUID(s['sessionId'])
        with self.admin() as c:
            c.execute("UPDATE public.learning_sessions SET timer_status='FINISHED',started_at='2026-10-25T14:59:00Z',ended_at='2026-10-25T15:01:00Z',active_seconds=120 WHERE id=%s",(sid,))
            c.execute("INSERT INTO public.session_activity_segments(owner_id,session_id,started_at,ended_at) VALUES(%s,%s,'2026-10-25T14:59:00Z','2026-10-25T15:01:00Z')",(self.owner,sid))
        r=self.client.get('/api/v1/calendar?startDate=2026-10-25&endDate=2026-10-26');self.assertEqual(r.status_code,200,r.text)
        self.assertGreaterEqual(r.json()['items'][0]['activeSeconds'],60);self.assertGreaterEqual(r.json()['items'][1]['activeSeconds'],60)
        r=self.client.get('/api/v1/statistics?startDate=2000-01-01&endDate=2000-01-02');self.assertEqual(r.status_code,200,r.text)
        self.assertIsNone(r.json()['totals']['questionAccuracy']);self.assertEqual(r.json()['evaluationGroups'],[])
        self.assertEqual(self.client.get('/api/v1/history?startDate=2026-01-01&endDate=2026-12-31').status_code,400)
    def test_recall_snapshot_normalized_and_ungraded_not_faked(self):
        sub,_=self.submission();p=sample('04');p.update(recallSetId=str(uuid4()),sessionId=sub['sessionId'],basisSubmissionId=sub['submissionId'])
        # 유일 일자 fixture. 반환 점수는 수신값을 보존하며 재계산하지 않는다.
        with connect_db() as c:
            rid=save_recall(c,self.owner,p,date(2040,1,1))
            self.assertEqual(save_recall(c,self.owner,p,date(2040,1,1)),rid)
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.recall_answers WHERE recall_id=%s',(rid,)).fetchone()['n'],3)
            p['result']['accuracy']=.6
            with self.assertRaises(ContractError):save_recall(c,self.owner,p,date(2040,1,1))
    def test_review_registered_versions_answers_and_results(self):
        p=sample('05');p.update(reviewId=str(uuid4()),runId=str(uuid4()))
        old_to_new={}
        with self.admin() as c:
            for item in p['items']:
                old=item['itemId'];item['itemId']=str(uuid4());old_to_new[old]=item['itemId'];item['questionVersionId']=str(uuid4())
                qid=uuid4();cid=c.execute('SELECT id,unit_id FROM public.concepts WHERE code=%s',(item['conceptId'],)).fetchone()
                c.execute("INSERT INTO public.questions(id,source_key,source_type,status,exam_source) VALUES(%s,%s,'TEST_FIXTURE','ACTIVE','OTHER_PAST')",(qid,str(qid)))
                c.execute("INSERT INTO public.question_versions(id,question_id,version_no,subject_id,unit_id,format,prompt_text,choices,answer_spec,payload_sha256) VALUES(%s,%s,1,%s,%s,'CHOICE',%s,%s,%s,%s)",
                          (UUID(item['questionVersionId']),qid,self.subject,cid['unit_id'],item['stem'],Jsonb([{'id':str(i),'text':x} for i,x in enumerate(item['choices'],1)]),Jsonb({'value':'3'}),'0'*64))
                c.execute('INSERT INTO public.question_version_concepts(question_version_id,concept_id) VALUES(%s,%s)',(UUID(item['questionVersionId']),cid['id']))
        p['submission']['clientRequestId']=str(uuid4())
        for x in p['submission']['answers']+p['result']['results']:x['itemId']=old_to_new[x['itemId']]
        with connect_db() as c:
            save_review(c,self.owner,p);save_review(c,self.owner,p)
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.assessment_answer_batches WHERE run_id=%s',(UUID(p['runId']),)).fetchone()['n'],1)
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.assessment_answer_revisions WHERE batch_id IN (SELECT id FROM public.assessment_answer_batches WHERE run_id=%s)',(UUID(p['runId']),)).fetchone()['n'],2)
    def test_app_cannot_edit_completed_results_or_source_facts(self):
        with connect_db() as c:
            for statement in ['UPDATE public.evaluation_results SET score_value=5','DELETE FROM public.transcription_versions','UPDATE public.evaluation_criteria SET score=5','INSERT INTO public.session_activity_segments(owner_id,session_id,started_at) VALUES(gen_random_uuid(),gen_random_uuid(),now())']:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    with c.transaction():c.execute(statement)
    def test_migration_rerun_rollback(self):
        with self.admin() as c:
            with self.assertRaises(psycopg.Error):c.execute((BASE/'sql/008_prototype_storage.sql').read_text())
            c.execute('ROLLBACK')
            self.assertIsNotNone(c.execute("SELECT to_regclass('public.transcription_versions')").fetchone())
