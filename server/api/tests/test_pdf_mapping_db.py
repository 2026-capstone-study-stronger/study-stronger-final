"""Run via tests/run_account_isolation.py --pdf-mapping-only (disposable DB/storage)."""
import io
import base64
import multiprocessing
import os
from copy import deepcopy
import unittest
from dataclasses import replace
from unittest.mock import patch
from uuid import uuid4

from pypdf import PdfReader

from account_support import authenticated_client, member_fixture
from database import connect_db
from pdf_mapping_worker import claim, run_once
from test_pdf_mapping import textbook


def try_slot(result):
    from worker_page_control import provider_slot
    try:
        with provider_slot(1, lambda: None, timeout=.35):
            result.put('acquired')
    except TimeoutError:
        result.put('timeout')


@unittest.skipUnless(os.environ.get('RUN_ACCOUNT_DB_TESTS') == '1', 'disposable account test database required')
class MappingDBTests(unittest.TestCase):
    def setUp(self):
        self.owner, tokens = member_fixture()
        self.client = authenticated_client(tokens)
        self.addCleanup(self.client.close)
        self.other = authenticated_client(member_fixture()[1])
        self.addCleanup(self.other.close)

    def upload(self, data, client=None, path='/api/v1/files/textbook'):
        return (client or self.client).post(path, data={'clientUploadId': str(uuid4())},
                                            files={'file': ('fixture.pdf', data, 'application/pdf')})

    def register(self, data):
        upload = self.upload(data)
        self.assertEqual(upload.status_code, 200, upload.text)
        return '/api/v1/files/' + upload.json()['fileId'] + '/page-mapping'

    def test_selected_nonconsecutive_pages_reach_worker_not_the_book(self):
        import cv2
        import numpy as np
        import pymupdf
        import ai_workflow
        from worker import claim_next, transcribe
        from worker_config import load_adapter, make_worker_client, worker_settings
        with pymupdf.open(stream=textbook([1,None,2,None,3,None]), filetype='pdf') as doc:
            for i, page in enumerate(doc):
                color={0:(1,0,0),2:(0,1,0),4:(0,0,1)}.get(i,(1,0,1))
                page.draw_rect((80,120,160,200), color=color, fill=color)
            book=doc.tobytes()
        path=self.register(book)
        self.client.post(path+'/analyze')
        with connect_db() as c:
            run_once(c)
        selected=self.client.post(path+'/range',json={'firstBookPage':1,'lastBookPage':3}).json()['pdfPages']
        self.assertEqual(selected,[1,3,5])
        crop=self.client.post('/api/v1/files/pdf-range',files=[('file',('book.pdf',book,'application/pdf')),
                               *(('pages',(None,str(n))) for n in reversed(selected))])
        self.assertEqual(crop.status_code,200)
        fid=self.upload(crop.content,path='/api/v1/files').json()['fileId']
        subject=self.client.get('/api/v1/subjects').json()['items'][0]['subjectId']
        session=self.client.post('/api/v1/sessions',json={'clientRequestId':str(uuid4()),'subjectId':subject})
        sub=self.client.post('/api/v1/submissions',json={'clientRequestId':str(uuid4()),'sessionId':session.json()['sessionId'],
                             'type':'PROBLEM_SOLVING','inputMethod':'PDF','fileIds':[fid]})
        sid=sub.json()['submissionId']
        settings=replace(worker_settings(),mock=True,transcription_concurrency=2)
        adapter=load_adapter(settings.repo)
        client=make_worker_client(adapter,settings)
        mock_ask=client._client.ask_json
        seen=[]
        def observe(name,system,content,*args,**kwargs):
            blocks=[b['source'] for b in content if b['type']=='image']
            self.assertEqual(len(blocks),3)
            # The worker must receive only the selected page rasters, in source order.
            colors=[(0,0,255),(0,255,0),(255,0,0),(255,0,255)]
            for block in blocks:
                pixels=cv2.imdecode(np.frombuffer(base64.b64decode(block['data']),dtype=np.uint8),cv2.IMREAD_COLOR)
                counts=[np.sum(np.max(np.abs(pixels.astype(np.int16)-c),axis=2)<25) for c in colors]
                i=int(np.argmax(counts))
                self.assertGreater(counts[i],20)
                self.assertLess(i,3)
                seen.append(i)
            output,info=mock_ask(name,system,content,*args,**kwargs)
            item=output['items'][0]
            output['items']=[]
            for i,label in enumerate(selected,1):
                row=deepcopy(item)
                row['item_label']=str(label)
                for block in row['printed_blocks']+row['student_blocks']:
                    block['page']=i
                    block['block_id']=block['block_id'].replace('p1-',f'p{i}-',1)
                output['items'].append(row)
            return output,info
        with connect_db() as c, patch.object(client._client,'ask_json',side_effect=observe):
            ai_workflow.request_evaluation(c,self.owner['id'],sid,uuid4())
            job=claim_next(c,settings)
            with patch.object(adapter,'run_transcription',wraps=adapter.run_transcription) as handed_off:
                transcribe(c,job,adapter,client)
                files=handed_off.call_args.args[0]
                self.assertEqual([(f['fileId'],f['content']) for f in files],[(fid,crop.content)])
            payload=ai_workflow.latest_version(c,self.owner['id'],sid)['api_payload']
            self.assertEqual([i['itemLabel'] for i in payload['items']],['1','3','5'])
            self.assertEqual([p['pageInFile'] for p in payload['pages']],[1,2,3])  # derivative PDF
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.transcription_page_cache WHERE submission_id=%s',(sid,)).fetchone()['n'],0)
        self.assertEqual(seen,[0,1,2])

    def test_global_slot_shared_by_different_worker_processes(self):
        from worker_page_control import provider_slot
        ctx=multiprocessing.get_context('spawn')
        result=ctx.Queue()
        def probe():
            proc=ctx.Process(target=try_slot,args=(result,))
            proc.start()
            proc.join(timeout=8)
            self.assertEqual(proc.exitcode,0)
            return result.get(timeout=1)
        try:
            with provider_slot(1, lambda: None):
                self.assertEqual(probe(),'timeout')
            self.assertEqual(probe(),'acquired')
        finally:
            result.close()

    def test_book_range_to_session_submission_and_owner_scoped_cache(self):
        data = textbook([None] * 6 + list(range(1, 46)))
        self.assertEqual(self.upload(data, path='/api/v1/files').status_code, 413)
        path = self.register(data)
        self.assertEqual(self.client.get(path + '/status').json()['status'], 'NOT_REQUESTED')
        self.assertEqual(self.client.post(path + '/analyze').status_code, 202)
        self.assertEqual(self.client.post(path + '/analyze').json()['status'], 'QUEUED')
        self.assertEqual(self.client.get(path).status_code, 409)
        with connect_db() as c:
            self.assertTrue(run_once(c))
            self.assertFalse(run_once(c))
        self.assertEqual(self.client.post(path + '/analyze').json()['status'], 'READY')
        self.assertEqual(self.client.get(path).json()['pageCount'], 51)
        self.assertEqual(self.client.get(path + '/pdf/38').json()['bookPages'], [32])
        self.assertEqual(self.client.get(path + '/book/32').json()['pdfPages'], [38])
        body = {'firstBookPage': 32, 'lastBookPage': 45}
        result = self.client.post(path + '/range', json=body).json()
        self.assertFalse(result['needsConfirmation'])
        self.assertEqual((result['firstPdfPage'], result['lastPdfPage']), (38, 51))
        crop = self.client.post('/api/v1/files/pdf-range', files=[
            ('file', ('fixture.pdf', data, 'application/pdf')),
            *(('pages', (None, str(p))) for p in result['pdfPages'])])
        self.assertEqual(crop.status_code, 200)
        self.assertEqual(len(PdfReader(io.BytesIO(crop.content)).pages), 14)
        crop_id = self.upload(crop.content, path='/api/v1/files').json()['fileId']
        subject = self.client.get('/api/v1/subjects').json()['items'][0]['subjectId']
        session = self.client.post('/api/v1/sessions', json={'clientRequestId': str(uuid4()), 'subjectId': subject})
        submitted = self.client.post('/api/v1/submissions', json={
            'clientRequestId': str(uuid4()), 'sessionId': session.json()['sessionId'],
            'type': 'PROBLEM_SOLVING', 'inputMethod': 'PDF', 'fileIds': [crop_id]})
        self.assertEqual(submitted.status_code, 201, submitted.text)
        self.assertEqual(len(submitted.json()['pages']), 14)

        self.assertEqual(self.client.get(path + '/book/46').status_code, 404)
        self.assertEqual(self.client.get(path + '/pdf/52').status_code, 404)
        for first, last in [(0, 1), (4, 1), (1, 10000)]:
            self.assertEqual(self.client.post(path + '/range', json={
                'firstBookPage': first, 'lastBookPage': last}).status_code, 400)
        for method, suffix, payload in [('POST', '/analyze', None), ('GET', '/status', None),
                ('GET', '', None), ('GET', '/book/1', None), ('GET', '/pdf/1', None),
                ('POST', '/range', body), ('PATCH', '/anchors', {'anchors': [{'pdfPage': 1, 'bookPages': [999]}]})]:
            with self.subTest(suffix=suffix):
                response = self.other.request(method, path + suffix, json=payload)
                self.assertEqual((response.status_code, response.json()['errorCode']), (404, 'FILE_NOT_FOUND'))
        same = self.upload(data, self.other).json()['fileId']
        self.assertEqual(self.other.get(f'/api/v1/files/{same}/page-mapping/status').json()['status'], 'NOT_REQUESTED')

    def test_persist_and_remove_anchors_duplicates_and_partial_ranges(self):
        path = self.register(textbook([1, 2, 2, 3, None, 5, 6]))
        self.client.post(path + '/analyze')
        with connect_db() as c:
            run_once(c)
        self.assertEqual(self.client.get(path + '/book/2').json()['ambiguousBookPages'], {'2': [2, 3]})

        def patch(items):
            return self.client.patch(path + '/anchors', json={
                'anchors': [{'pdfPage': pdf, 'bookPages': books} for pdf, books in items]})

        self.assertEqual(patch([(2, []), (7, [60, 61])]).status_code, 200)
        self.assertFalse(self.client.get(path + '/book/2').json()['ambiguousBookPages'])
        result = self.client.get(path + '/pdf/7').json()
        self.assertTrue(result['manual'])
        self.assertEqual(result['bookPages'], [60, 61])
        for items in [[(8, [])], [(2, []), (2, [3])], [(1, [2, 2])]]:
            self.assertEqual(patch(items).status_code, 400)
        self.assertEqual(patch([(7, None)]).status_code, 200)
        self.assertEqual(self.client.get(path + '/pdf/7').json()['bookPages'], [6])

    def test_expired_claim_recovered_and_failed_job_can_be_corrected(self):
        path = self.register(textbook([None, None]))
        self.client.post(path + '/analyze')
        with connect_db() as c:
            job = claim(c)
            self.assertIsNone(claim(c))
            self.assertEqual(self.client.get(path + '/status').json()['status'], 'RUNNING')
            c.execute("UPDATE public.pdf_mapping_jobs SET lease_until=now()-interval '1 minute',attempts=3 "
                      'WHERE lease_token=%s', (job['lease_token'],))
            self.assertTrue(run_once(c))
        failed = self.client.get(path + '/status').json()
        self.assertEqual((failed['status'], failed['errorCode']), ('FAILED', 'CLAIM_LIMIT'))
        self.client.patch(path + '/anchors', json={'anchors': [{'pdfPage': 2, 'bookPages': [42]}]})
        self.assertEqual(self.client.get(path + '/book/42').json()['pdfPages'], [2])
        self.assertEqual(self.client.post(path + '/analyze?retryFailed=true').status_code, 202)
        with connect_db() as c:
            self.assertTrue(run_once(c))
        self.assertEqual(self.client.get(path + '/pdf/2').json()['method'], 'MANUAL')

    def test_textbook_upload_limits_not_json_request_limit(self):
        data = textbook(range(1, 401))
        self.assertGreater(len(data), 128 * 1024)
        self.assertEqual(self.upload(data).json()['pageCount'], 400)
        self.assertEqual(self.upload(textbook(range(1, 402))).json()['errorCode'], 'PDF_PAGE_LIMIT')
        oversized = self.upload(b'%PDF-' + bytes(10 * 1024 * 1024))
        self.assertEqual((oversized.status_code, oversized.json()['errorCode']), (413, 'UPLOAD_SIZE_LIMIT'))
