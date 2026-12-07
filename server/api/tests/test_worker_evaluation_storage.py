"""009 계약과 별도 빈 테스트 DB에서의 문항별 시도 저장 검사."""
import copy
import json
import os
import sys
import unittest
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from unittest.mock import patch

from prototype_contracts import AI, ContractError, validate
from worker_evaluation_storage import evaluation_id_for_attempt, read_latest_item_attempts, save_item_attempt

ROOT=Path(__file__).resolve().parents[1]
EXAMPLES=ROOT/'contracts'/'ai_20261027'/'examples'

def sample(name):
    return json.loads((EXAMPLES/name).read_text(encoding='utf-8'))


class NewContractTests(unittest.TestCase):
    def test_ai_examples_and_legacy_contract_remain_distinct(self):
        for name,kind in [('01_transcription.ocr_v1.example.json','transcription'),
                          ('02_evaluation_result.completed.example.json','evaluation'),
                          ('02_evaluation_result.failed.example.json','evaluation'),
                          ('03_llm_eval_output.raw.example.json','llm')]:
            payload=sample(name)
            self.assertIs(validate(kind,payload,contract_version=AI),payload)
        with self.assertRaises(ContractError):
            validate('evaluation',sample('02_evaluation_result.completed.example.json'))
        old=json.loads((ROOT/'contracts/w4/examples/02_evaluation_result.example.json').read_text(encoding='utf-8'))
        validate('evaluation',old)

    def test_rejects_inconsistent_score_cap_and_ambiguous_contract(self):
        base=sample('02_evaluation_result.completed.example.json')
        p=copy.deepcopy(base);p['evaluation']['criteria'][0]['score']=1
        with self.assertRaises(ContractError):validate('evaluation',p,contract_version=AI)
        p=copy.deepcopy(base);p['evaluation'].update(score=0,normalizedScore=0,grade='A',gradeCapped=True)
        with self.assertRaises(ContractError):validate('evaluation',p,contract_version=AI)
        p=copy.deepcopy(base);p['evaluation']['itemIndex']=None
        with self.assertRaises(ContractError):validate('evaluation',p,contract_version=AI)
        with self.assertRaises(ContractError):validate('llm',{},contract_version='unknown')


@unittest.skipUnless(os.environ.get('RUN_EVAL_ATTEMPT_DB_TESTS')=='1','009 빈 격리 테스트 DB 필요')
class EvaluationAttemptDBTests(unittest.TestCase):
    """빈 테스트 DB에 실제 007/008 관련 DDL과 009를 적용한다. 운영 DB에서 실행 금지."""

    @classmethod
    def setUpClass(cls):
        cls.c=psycopg.connect(os.environ['TEST_EVAL_ATTEMPTS_DSN'],autocommit=True,row_factory=dict_row)
        info=cls.c.execute('SELECT current_database() AS db, version() AS version').fetchone()
        db=info['db'].lower()
        is_pglite='pglite' in info['version'].lower()
        if not (db.startswith('test_') or db.endswith('_test') or (is_pglite and db=='postgres')):
            raise RuntimeError('009 test requires a disposable database named test_* or *_test')
        if cls.c.execute("SELECT 1 FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace "
                         "WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m') LIMIT 1").fetchone():
            raise RuntimeError('009 test requires an empty public schema')
        cls.c.execute((ROOT/'tests/fixtures/009_before_007.sql').read_text(encoding='utf-8'),prepare=False)
        s=(ROOT/'sql/007_learning_features.sql').read_text(encoding='utf-8')
        start=s.index('CREATE TABLE public.rubric_versions')
        end=s.index('CREATE INDEX ix_evaluation_owner_time ON public.evaluation_results(owner_id,completed_at DESC);',start)
        end+=len('CREATE INDEX ix_evaluation_owner_time ON public.evaluation_results(owner_id,completed_at DESC);')
        cls.c.execute(s[start:end],prepare=False)
        s=(ROOT/'sql/008_prototype_storage.sql').read_text(encoding='utf-8')
        cls.c.execute(s[s.index('-- 이미지와 여러 PDF 파일을'):s.index('-- 회상/복습도')],prepare=False)
        # 이관 전에 있던 W4 결과와 outcome을 만든다. 009가 실제 기존 행을 보존하는지 검사한다.
        cls.legacy_owner,cls.legacy_sub,cls.legacy_tjob,cls.legacy_trans,cls.legacy_ver,cls.legacy_job,cls.legacy_eid=[uuid4() for _ in range(7)]
        c=cls.c
        c.execute('INSERT INTO users(id) VALUES(%s)',(cls.legacy_owner,))
        c.execute("INSERT INTO artifact_submissions(id,owner_id,input_method) VALUES(%s,%s,'CAMERA')",(cls.legacy_sub,cls.legacy_owner))
        for jid,kind in [(cls.legacy_tjob,'TRANSCRIPTION'),(cls.legacy_job,'EVALUATION')]:
            c.execute("INSERT INTO processing_jobs(id,owner_id,submission_id,job_kind,client_request_id,input_sha256,status,finished_at) "
                      "VALUES(%s,%s,%s,%s,%s,%s,'SUCCEEDED',now())",(jid,cls.legacy_owner,cls.legacy_sub,kind,uuid4(),'a'*64))
        c.execute("INSERT INTO transcriptions(id,owner_id,submission_id,job_id,version_no,schema_version,raw_output,payload_sha256) "
                  "VALUES(%s,%s,%s,%s,1,'W4_20261026',%s,%s)",
                  (cls.legacy_trans,cls.legacy_owner,cls.legacy_sub,cls.legacy_tjob,Jsonb({}),'b'*64))
        c.execute("INSERT INTO transcription_versions(id,owner_id,submission_id,transcription_id,version_no,source_kind,status,low_confidence_count,api_payload,payload_sha256) "
                  "VALUES(%s,%s,%s,%s,1,'OCR','COMPLETED',0,%s,%s)",
                  (cls.legacy_ver,cls.legacy_owner,cls.legacy_sub,cls.legacy_trans,Jsonb({}),'c'*64))
        c.execute("INSERT INTO evaluation_results(id,owner_id,submission_id,job_id,transcription_id,status,score_scale,score_breakdown,feedback,raw_output,payload_sha256, "
                  "normalized_score,contract_version,api_payload,transcription_version_id,score_value,grade,feedback_text,next_direction,evaluator_version,rubric_version,method) "
                  "VALUES(%s,%s,%s,%s,%s,'VALID','SCORE_1_5',%s,%s,%s,%s,0.5,'W4_20261026',%s,%s,3,'B','f','n','e','1','llm')",
                  (cls.legacy_eid,cls.legacy_owner,cls.legacy_sub,cls.legacy_job,cls.legacy_trans,Jsonb([]),Jsonb({}),Jsonb({}),'d'*64,Jsonb({'status':'COMPLETED'}),cls.legacy_ver))
        c.execute("INSERT INTO evaluation_job_outcomes(owner_id,submission_id,job_id,evaluation_id,result_id,status,api_payload,payload_sha256) "
                  "VALUES(%s,%s,%s,%s,%s,'COMPLETED',%s,%s)",
                  (cls.legacy_owner,cls.legacy_sub,cls.legacy_job,cls.legacy_eid,cls.legacy_eid,Jsonb({'status':'COMPLETED'}),'d'*64))
        cls.c.execute((ROOT/'sql/009_ai_level3_contract.sql').read_text(encoding='utf-8'),prepare=False)
        # 007/008의 관련 ACL을 재현한다. 기초 테이블은 최소 스텁이다.
        cls.c.execute('GRANT ALL ON ALL TABLES IN SCHEMA public TO study_rpg_owner')
        cls.c.execute('GRANT SELECT ON ALL TABLES IN SCHEMA public TO study_rpg_app')
        cls.c.execute('GRANT INSERT ON public.processing_jobs,public.transcriptions,public.evaluation_results, '
                      'public.transcription_versions,public.transcription_pages,public.transcription_blocks, '
                      'public.evaluation_job_outcomes,public.evaluation_criteria,public.evaluation_errors, '
                      'public.evaluation_result_concepts,public.evaluation_evidence,public.evaluation_recommendations TO study_rpg_app')
        cls.c.execute('GRANT UPDATE(status,attempt_count,lease_token,lease_expires_at,started_at,finished_at,error_code,updated_at) '
                      'ON public.processing_jobs TO study_rpg_app')

    @classmethod
    def tearDownClass(cls):
        cls.c.close()

    def setUp(self):
        c=self.c
        self.owner,self.sub,self.file,self.tjob,self.trans,self.ver,self.job,self.lease=[uuid4() for _ in range(8)]
        c.execute('INSERT INTO users(id) VALUES(%s)',(self.owner,))
        c.execute("INSERT INTO concepts(code,name) VALUES('MATH-2022-CAL1-DIFF-006','함수의 증감과 극값') ON CONFLICT(code) DO NOTHING")
        c.execute("INSERT INTO artifact_submissions(id,owner_id,input_method) VALUES(%s,%s,'CAMERA')",(self.sub,self.owner))
        c.execute("INSERT INTO file_assets(id,owner_id,mime_type,page_count) VALUES(%s,%s,'image/jpeg',1)",(self.file,self.owner))
        c.execute('INSERT INTO submission_files(owner_id,submission_id,file_asset_id,file_order,selected_pages) VALUES(%s,%s,%s,1,%s)',
                  (self.owner,self.sub,self.file,Jsonb([1])))
        c.execute("INSERT INTO processing_jobs(id,owner_id,submission_id,job_kind,client_request_id,input_sha256,status,finished_at) "
                  "VALUES(%s,%s,%s,'TRANSCRIPTION',%s,%s,'SUCCEEDED',now())",
                  (self.tjob,self.owner,self.sub,uuid4(),'a'*64))
        c.execute("INSERT INTO transcriptions(id,owner_id,submission_id,job_id,version_no,schema_version,raw_output,payload_sha256) "
                  "VALUES(%s,%s,%s,%s,1,%s,%s,%s)",(self.trans,self.owner,self.sub,self.tjob,AI,Jsonb({}),'b'*64))
        transcription={'items':[{'itemLabel':'1'},{'itemLabel':'1'},{'itemLabel':None}]}
        c.execute("INSERT INTO transcription_versions(id,owner_id,submission_id,transcription_id,version_no,source_kind,status,low_confidence_count,api_payload,payload_sha256) "
                  "VALUES(%s,%s,%s,%s,1,'OCR','COMPLETED',0,%s,%s)",
                  (self.ver,self.owner,self.sub,self.trans,Jsonb(transcription),'c'*64))
        c.execute('INSERT INTO transcription_pages(owner_id,submission_id,version_id,page_no) VALUES(%s,%s,%s,1)',
                  (self.owner,self.sub,self.ver))
        for idx in range(3):
            c.execute("INSERT INTO transcription_blocks(owner_id,version_id,block_key,page_no,item_index,item_label,block_kind,content) "
                      "VALUES(%s,%s,%s,1,%s,%s,'STUDENT','풀이')",
                      (self.owner,self.ver,f'p1-b{idx+3}',idx,'1' if idx<2 else None))
        c.execute("INSERT INTO processing_jobs(id,owner_id,submission_id,job_kind,client_request_id,input_sha256,transcription_id,transcription_version_id,status,lease_token,lease_expires_at) "
                  "VALUES(%s,%s,%s,'EVALUATION',%s,%s,%s,%s,'RUNNING',%s,now()+interval '5 minutes')",
                  (self.job,self.owner,self.sub,uuid4(),'a'*64,self.trans,self.ver,self.lease))

    def completed(self,idx,attempt=1):
        p=sample('02_evaluation_result.completed.example.json')
        p.update(submissionId=str(self.sub),evaluationId=str(evaluation_id_for_attempt(self.job,idx,attempt)))
        e=p['evaluation'];e.update(itemIndex=idx,itemLabel='1' if idx<2 else None,
                                   transcriptionId=str(self.trans),transcriptionVersion=1)
        for part in e['criteria']+e['errors']:
            if 'evidenceBlockIds' in part:part['evidenceBlockIds']=[f'p1-b{idx+3}']
        return p

    def failed(self,idx,attempt=1):
        p=sample('02_evaluation_result.failed.example.json')
        p.update(submissionId=str(self.sub),evaluationId=str(evaluation_id_for_attempt(self.job,idx,attempt)))
        return p

    def save(self,idx,attempt,p,raw=None,lease=None):
        self.c.execute('SET ROLE study_rpg_app')
        try:
            return save_item_attempt(self.c,self.owner,self.job,lease or self.lease,item_index=idx,
                                     attempt_no=attempt,payload=p,raw_output=raw)
        finally:self.c.execute('RESET ROLE')

    def test_multiple_completed_items_and_idempotence(self):
        raw=sample('03_llm_eval_output.raw.example.json')
        first=self.completed(0); second=self.completed(1); third=self.completed(2)
        self.assertFalse(self.save(0,1,first,raw)['reused'])
        self.assertTrue(self.save(0,1,first,raw)['reused'])
        self.assertFalse(self.save(1,1,second,raw)['reused'])
        self.save(2,1,third,raw)
        self.c.execute('SET ROLE study_rpg_app')
        try:latest=read_latest_item_attempts(self.c,self.owner,self.job)
        finally:self.c.execute('RESET ROLE')
        self.assertEqual([(r['itemIndex'],r['attemptNo'],r['status']) for r in latest],
                         [(0,1,'COMPLETED'),(1,1,'COMPLETED'),(2,1,'COMPLETED')])
        self.assertNotIn('modelIdentifier',latest[0]['result']['evaluation'])
        self.assertEqual(self.c.execute('SELECT count(*) AS n FROM evaluation_job_outcomes WHERE job_id=%s',(self.job,)).fetchone()['n'],3)
        self.assertEqual(self.c.execute('SELECT count(*) AS n FROM evaluation_results WHERE job_id=%s',(self.job,)).fetchone()['n'],3)

    def test_failure_outcomes_store_only_public_errors_without_evaluation_rows(self):
        for index,status in enumerate(('FAILED','REJECTED')):
            payload=self.failed(index)
            payload['status']=status
            payload['error']['message']='sensitive provider diagnostics'
            self.assertFalse(self.save(index,1,payload)['reused'])
            self.assertTrue(self.save(index,1,payload)['reused'])
        rows=read_latest_item_attempts(self.c,self.owner,self.job)
        self.assertEqual([r['status'] for r in rows],['FAILED','REJECTED'])
        self.assertTrue(all(r['result']['evaluation'] is None for r in rows))
        self.assertNotIn('sensitive provider diagnostics',str(rows))
        self.assertEqual(self.c.execute('SELECT count(*) AS n FROM evaluation_results WHERE job_id=%s',(self.job,)).fetchone()['n'],0)

    def test_conflicting_duplicate_gap_or_retry_after_success_rejected(self):
        raw=sample('03_llm_eval_output.raw.example.json');p=self.completed(0)
        self.save(0,1,p,raw)
        altered=copy.deepcopy(p);altered['evaluation']['feedback']='다른 결과'
        with self.assertRaisesRegex(ContractError,'ATTEMPT_CONFLICT'):self.save(0,1,altered,raw)
        changed_raw=copy.deepcopy(raw);changed_raw['feedback']['strengths'][0]='다른 원본'
        with self.assertRaisesRegex(ContractError,'ATTEMPT_CONFLICT'):self.save(0,1,p,changed_raw)
        with self.assertRaisesRegex(ContractError,'ATTEMPT_SEQUENCE'):self.save(1,2,self.completed(1,2),raw)
        with self.assertRaisesRegex(ContractError,'ATTEMPT_NOT_RETRYABLE'):self.save(0,2,self.completed(0,2),raw)

    def test_stale_lease_and_unknown_evidence_cannot_write(self):
        raw=sample('03_llm_eval_output.raw.example.json');p=self.completed(0)
        with self.assertRaises(Exception):self.save(0,1,p,raw,lease=uuid4())
        p['evaluation']['criteria'][0]['evidenceBlockIds']=['p1-b99']
        with self.assertRaisesRegex(ContractError,'evidence block'):self.save(0,1,p,raw)
        with self.assertRaisesRegex(ContractError,'itemIndex'):self.save(99,1,self.completed(99),raw)
        p=self.completed(0);p['evaluation']['transcriptionVersion']=2
        with self.assertRaisesRegex(ContractError,'pinned transcription version'):self.save(0,1,p,raw)
        self.assertEqual(self.c.execute('SELECT count(*) AS n FROM evaluation_job_outcomes WHERE job_id=%s',(self.job,)).fetchone()['n'],0)

    def test_success_outcome_cannot_reference_another_item(self):
        p=self.completed(0);self.save(0,1,p,sample('03_llm_eval_output.raw.example.json'))
        self.c.execute('DELETE FROM evaluation_job_outcomes WHERE evaluation_id=%s',(p['evaluationId'],))
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.c.execute("INSERT INTO evaluation_job_outcomes(owner_id,submission_id,job_id,evaluation_id,result_id,status,api_payload,payload_sha256,item_index,attempt_no) "
                           "VALUES(%s,%s,%s,%s,%s,'COMPLETED',%s,%s,1,1)",
                           (self.owner,self.sub,self.job,p['evaluationId'],p['evaluationId'],Jsonb({}),'d'*64))
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.c.execute("INSERT INTO evaluation_job_outcomes(owner_id,submission_id,job_id,evaluation_id,result_id,status,api_payload,payload_sha256,item_index,attempt_no) "
                           "VALUES(%s,%s,%s,%s,%s,'COMPLETED',%s,%s,NULL,1)",
                           (self.owner,self.sub,self.job,p['evaluationId'],p['evaluationId'],Jsonb({}),'d'*64))

    def test_existing_w4_result_is_preserved_and_remains_one_per_job(self):
        row=self.c.execute('SELECT id,contract_version,item_index,attempt_no FROM evaluation_results WHERE id=%s',
                           (self.legacy_eid,)).fetchone()
        self.assertEqual((row['id'],row['contract_version'],row['item_index'],row['attempt_no']),
                         (self.legacy_eid,'W4_20261026',None,1))
        with self.assertRaises(psycopg.errors.UniqueViolation):
            self.c.execute('INSERT INTO evaluation_results(id,owner_id,submission_id,job_id,transcription_id,status,score_scale,score_breakdown,feedback,raw_output,payload_sha256, '
                           'normalized_score,contract_version,api_payload,transcription_version_id,score_value,grade,feedback_text,next_direction,evaluator_version,rubric_version,method) '
                           'SELECT %s,owner_id,submission_id,job_id,transcription_id,status,score_scale,score_breakdown,feedback,raw_output,payload_sha256, '
                           'normalized_score,contract_version,api_payload,transcription_version_id,score_value,grade,feedback_text,next_direction,evaluator_version,rubric_version,method '
                           'FROM evaluation_results WHERE id=%s',(uuid4(),self.legacy_eid))

    def test_rerunning_009_fails_without_changing_existing_rows(self):
        before=self.c.execute('SELECT count(*) AS n FROM evaluation_results').fetchone()['n']
        try:
            with self.assertRaises(psycopg.Error):
                self.c.execute((ROOT/'sql/009_ai_level3_contract.sql').read_text(encoding='utf-8'),prepare=False)
        finally:
            self.c.execute('ROLLBACK')
        self.assertEqual(self.c.execute('SELECT count(*) AS n FROM evaluation_results').fetchone()['n'],before)

    @unittest.skipUnless(os.environ.get('TEST_AI_REPO'),'실제 AI 어댑터 경로가 필요')
    def test_ai_mock_adapter_result_is_saved_without_id_conversion(self):
        ai_path=Path(os.environ['TEST_AI_REPO'])/'12_코드'/'pipeline'
        sys.path.insert(0,str(ai_path))
        try:
            import worker_adapter
            tr=sample('01_transcription.ocr_v1.example.json')
            tr.update(submissionId=str(self.sub),transcriptionId=str(self.trans))
            tr['pages'][0]['fileId']=str(self.file)
            self.c.execute('UPDATE transcription_versions SET api_payload=%s WHERE id=%s',(Jsonb(tr),self.ver))
            for item in tr['items']:
                for kind,group in [('PRINTED','printedBlocks'),('STUDENT','studentBlocks')]:
                    for b in item[group]:
                        self.c.execute('INSERT INTO transcription_blocks(owner_id,version_id,block_key,page_no,item_index,item_label,block_kind,content) '
                                       'VALUES(%s,%s,%s,1,0,%s,%s,%s) ON CONFLICT DO NOTHING',
                                       (self.owner,self.ver,b['blockId'],item['itemLabel'],kind,b['content']))
            with patch.dict(os.environ,{'AI_MOCK':'1'}):
                answer=worker_adapter.run_evaluation(tr,unit_code='MATH-2022-CAL1-DIFF',
                    meta={'jobId':str(self.job),'attempt':1})['results'][0]
            self.assertEqual(answer['itemIndex'],0)
            self.assertEqual(answer['evaluation']['evaluationId'],str(evaluation_id_for_attempt(self.job,0,1)))
            self.assertEqual(answer['status'],'COMPLETED')
            self.save(0,1,answer['evaluation'],answer['rawOutput'])
            latest=read_latest_item_attempts(self.c,self.owner,self.job)
            self.assertEqual(latest[0]['result']['evaluation']['itemIndex'],0)
        finally:
            sys.path.remove(str(ai_path))
