"""Synthetic tests only. DB tests require a separately prepared integration database."""
import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from PIL import Image
from psycopg.rows import dict_row
from pydantic import ValidationError

from curriculum_mapper import Mapper
from import_questions import QuestionImport, import_question
from main import app
from mapping_outbox import drain
from question_assets import COLLECTION_OWNER_ID, QuestionAssets, relative_file

ROOT=Path(__file__).resolve().parent.parent


def fixture():
    value=json.loads((ROOT/'tests/fixtures/mapping_question.json').read_text('utf-8'))
    value.update(sourceKey='TEST-'+uuid4().hex,sourceType='TEST_FIXTURE',status='DRAFT',
                 conceptCodes=['MATH-2022-ALG-SEQ-001'],
                 review={'extractedBy':'synthetic-test','checkedBy':None,
                         'checked':{'prompt':False,'answer':False,'explanation':False,'classification':False},'notes':'synthetic'})
    return value


class CollectionValidationTests(unittest.TestCase):
    def test_source_draft_is_preserved(self):
        self.assertEqual(QuestionImport.model_validate(fixture()).status,'DRAFT')

    def test_active_requires_all_review_checks(self):
        value=fixture();value['status']='ACTIVE'
        with self.assertRaises(ValidationError): QuestionImport.model_validate(value)

    def test_rate_does_not_become_ai_difficulty(self):
        value=fixture();value.update(correctRate=.245,correctRateSource='synthetic',correctRateSourceUrl='https://example.org/rate')
        body=QuestionImport.model_validate(value)
        self.assertIsNone(body.aiDifficultyEstimate)
        value['correctRate']=24.5
        with self.assertRaises(ValidationError): QuestionImport.model_validate(value)

    def test_asset_paths_do_not_escape_root(self):
        for path in ['/etc/passwd','../secret','images/../../secret','images\\secret']:
            with self.assertRaises(ValueError): relative_file(path)

    def test_curriculum_uses_the_existing_local_access_guard(self):
        from unittest.mock import patch
        client=TestClient(app,base_url='http://127.0.0.1:8000',client=('203.0.113.1',50000))
        with patch.dict(os.environ,{'LOCAL_STUDY_ENABLED':'true'}),patch('curriculum_api.connect_db') as connect:
            response=client.get('/dev/curriculum/units')
        self.assertEqual(response.status_code,403)
        connect.assert_not_called()


@unittest.skipUnless(os.environ.get('RUN_QUESTION_IMPORT_DB_TESTS')=='1','Isolated 011/012 DB required')
class CollectionDBTests(unittest.TestCase):
    def setUp(self):
        self.c=psycopg.connect(os.environ['TEST_ADMIN_DSN'],autocommit=False,row_factory=dict_row)
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        (self.root/'images').mkdir()
        p=self.root/'images/synthetic.png';Image.new('RGB',(10,10),'white').save(p)
        self.sha=hashlib.sha256(p.read_bytes()).hexdigest()
        manifest={'images':[{'file':'images/synthetic.png','sha256':self.sha,'width':10,'height':10}],'originals':[]}
        self.assets=QuestionAssets(self.root,self.root/'storage',manifest)
        self.value=fixture();self.value['assets']=[{'role':'PROMPT','file':'images/synthetic.png','sha256':self.sha}]
        self.inventory={'contentMode':'IMAGE_PRIMARY','textTranscriptionPending':True,'sample':'synthetic'}

    def tearDown(self):
        self.c.rollback();self.c.close();self.temp.cleanup()

    def put(self,value=None,mapping=True):
        return import_question(self.c,QuestionImport.model_validate(value or self.value),
                               inventory=self.inventory,assets=self.assets,mapping=mapping)

    def test_import_retry_preserves_status_assets_and_candidates(self):
        first=self.put();self.assertEqual(first,self.put())
        row=self.c.execute('SELECT v.*,q.status FROM public.question_versions v JOIN public.questions q ON q.id=v.question_id WHERE v.id=%s',(first,)).fetchone()
        self.assertEqual(row['status'],'DRAFT');self.assertFalse(row['delivery_ready'])
        self.assertEqual(row['import_payload']['review']['checkedBy'],None)
        self.assertEqual(self.c.execute('SELECT count(*) n FROM public.question_version_assets WHERE question_version_id=%s',(first,)).fetchone()['n'],1)
        refs=Mapper(connection=self.c).references(self.value['sourceKey'])
        self.assertEqual(refs['items'],[])

    def test_same_version_mutation_is_rejected(self):
        self.put();changed=copy.deepcopy(self.value);changed['prompt']='다른 합성 문항'
        with self.assertRaises(ValueError): self.put(changed)

    def test_new_version_does_not_inherit_approved_mapping(self):
        self.put();mapper=Mapper(connection=self.c)
        job=mapper.references(self.value['sourceKey'])['jobId']
        mapper.review_question(job,'MATH-2022-ALG-SEQ-001','approve','test','synthetic approval')
        value=copy.deepcopy(self.value);value['version']=2
        self.put(value)
        current=mapper.job(mapper.references(value['sourceKey'])['jobId'])
        self.assertEqual(current['version'],2)
        self.assertTrue(all(x['status']=='CANDIDATE' for x in current['candidates']))

    def test_shared_image_is_linked_to_two_questions(self):
        first=self.put();value=copy.deepcopy(self.value);value['sourceKey']='TEST-'+uuid4().hex
        second=self.put(value)
        ids=self.c.execute('SELECT file_asset_id FROM public.question_version_assets WHERE question_version_id=ANY(%s)',([first,second],)).fetchall()
        self.assertEqual(len(ids),2);self.assertEqual(ids[0]['file_asset_id'],ids[1]['file_asset_id'])

    def test_archive_preserves_private_owner_constraint(self):
        ident=self.put()
        asset=self.c.execute('SELECT a.* FROM public.file_assets a JOIN public.question_version_assets x ON x.file_asset_id=a.id '
                             'WHERE x.question_version_id=%s',(ident,)).fetchone()
        self.assertEqual(asset['owner_id'],COLLECTION_OWNER_ID)
        self.assertEqual(asset['visibility'],'PRIVATE')
        self.assertEqual(self.c.execute('SELECT status FROM public.users WHERE id=%s',(COLLECTION_OWNER_ID,)).fetchone()['status'],'DISABLED')
        with self.assertRaises(psycopg.errors.CheckViolation),self.c.transaction():
            self.c.execute("INSERT INTO public.file_assets(owner_id,visibility,asset_kind,storage_key,mime_type,byte_size,sha256,status) "
                           "VALUES(NULL,'PRIVATE','SOURCE_IMAGE',%s,'image/png',10,%s,'UPLOADING')",('synthetic/'+uuid4().hex,'a'*64))

    def test_active_pending_collection_is_hidden_from_student_routes(self):
        value=copy.deepcopy(self.value);value['status']='ACTIVE'
        value['review']['checkedBy']='synthetic reviewer'
        value['review']['checked']={k:True for k in value['review']['checked']}
        ident=self.put(value)
        row=self.c.execute('SELECT question_id FROM public.question_versions WHERE id=%s',(ident,)).fetchone()
        from question_bank import QUESTION_SELECT
        self.assertIsNone(self.c.execute(QUESTION_SELECT+' AND q.id=%s',(row['question_id'],)).fetchone())
        asset=self.c.execute('SELECT a.* FROM public.file_assets a JOIN public.question_version_assets x ON x.file_asset_id=a.id '
                             'WHERE x.question_version_id=%s',(ident,)).fetchone()
        from local_study_config import DEV_USER_ID
        self.assertNotEqual(asset['owner_id'],DEV_USER_ID)

    def test_future_import_is_drained_once(self):
        ident=self.put(mapping=False)
        result=drain(self.c,1000)
        self.assertGreaterEqual(result['done'],1)
        state=self.c.execute('SELECT state FROM question_mapping.qm_server_outbox WHERE question_version_id=%s',(str(ident),)).fetchone()
        self.assertEqual(state['state'],'DONE')
        self.assertEqual(drain(self.c,1000)['done'],0)

    def test_two_administrator_cli_processes_reuse_one_version(self):
        # Separate processes exercise connection lifecycle and the actual import entrypoint.
        value=fixture();path=self.root/'synthetic.json'
        path.write_text(json.dumps([value],ensure_ascii=False),'utf-8')
        env=os.environ.copy()
        from psycopg.conninfo import conninfo_to_dict
        config=conninfo_to_dict(env['TEST_ADMIN_DSN'])
        env.update(DB_HOST=config.get('host','127.0.0.1'),DB_PORT=config.get('port','5432'),
                   DB_NAME=config.get('dbname','study_rpg'),DB_USER=config.get('user','postgres'),
                   DB_PASSWORD=config.get('password','isolated-ci-password'))
        command=[sys.executable,str(ROOT/'import_questions.py'),str(path),'--with-mapping']
        if env.get('TEST_COLLECTION_LOCAL_ADMIN')=='1':
            command.extend(['--local-admin','--database',env['DB_NAME']])
        for _ in range(2):
            result=subprocess.run(command,env=env,capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stderr)
        count=self.c.execute('SELECT count(*) n FROM public.question_versions v JOIN public.questions q ON q.id=v.question_id '
                             'WHERE q.source_key=%s',(value['sourceKey'],)).fetchone()['n']
        self.assertEqual(count,1)
