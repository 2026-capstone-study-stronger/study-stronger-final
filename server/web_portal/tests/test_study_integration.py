"""006이 적용된 격리 PostgreSQL에서 실행: RUN_STUDY_DB_TESTS=1.

실제 SQL/파일/HTTP 검사. 테스트 데이터가 남으므로 실제 사용 DB에서 실행하지 않는다.
"""

import hashlib
import io
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

import psycopg
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfWriter

from database import connect_db
from account_support import member_fixture,authenticated_client
from main import app
from verify_local_study import verify


def png(color='navy'):
    stream = io.BytesIO()
    Image.new('RGB', (60, 80), color).save(stream, format='PNG')
    return stream.getvalue()


def pdf(count=2, encrypted=False):
    writer = PdfWriter()
    for n in range(count):
        page = writer.add_blank_page(width=300 + 100 * n, height=400 + 100 * n)
        if n == 1:
            page.rotate(90)
    if encrypted:
        writer.encrypt('test-password')
    stream = io.BytesIO()
    writer.write(stream)
    return stream.getvalue()


class FaultConnection:
    """실제 SQL로 중간 rollback과 commit 응답 유실을 재현한다."""
    def __init__(self, mode, prefix="UPDATE public.file_assets SET status = 'READY'"):
        self.inner = connect_db()
        self.mode = mode
        self.prefix = prefix

    def __enter__(self):
        self.inner.__enter__()
        return self

    def __exit__(self, *args):
        return self.inner.__exit__(*args)

    def execute(self, sql, params=None):
        if self.mode == 'rollback' and sql.startswith(self.prefix):
            raise psycopg.OperationalError('SIMULATED_RESPONSE_LOSS')
        return self.inner.execute(sql, params)

    @contextmanager
    def transaction(self):
        with self.inner.transaction():
            yield
        if self.mode == 'committed':
            raise psycopg.OperationalError('SIMULATED_RESPONSE_LOSS')


@unittest.skipUnless(os.environ.get('RUN_STUDY_DB_TESTS') == '1', '격리 DB 통합 테스트는 별도 활성화')
class StudyDatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        shared = os.environ.get('TEST_SHARED_STORAGE_DIR')
        if shared:
            from types import SimpleNamespace
            cls.folder = SimpleNamespace(name=shared, cleanup=lambda: None)
        else:
            cls.folder = tempfile.TemporaryDirectory(prefix='study_storage_test_')
        cls.flags = patch.dict(os.environ, {'LOCAL_STUDY_ENABLED': 'true', 'UPLOAD_STORAGE_DIR': cls.folder.name})
        cls.flags.start()
        cls.user,cls.tokens=member_fixture();cls.owner=cls.user['id']
        cls.other,_=member_fixture()
        cls.client = cls.new_client()
        subjects = cls.client.get('/dev/catalog/subjects').json()['items']
        cls.subject = next(s['subjectId'] for s in subjects if s['code'] == 'MATH')
        units = cls.client.get(f'/dev/catalog/subjects/{cls.subject}/units').json()['items']
        cls.unit = next(u['unitId'] for u in units if u['code'] == 'MATH-2022-CM1-POLY')
        with connect_db() as c:
            cls.engine = c.execute('SELECT version() AS version').fetchone()['version']
        assert verify()['status'] == 'ok'

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        cls.flags.stop()
        cls.folder.cleanup()

    @classmethod
    def new_client(cls):
        return authenticated_client(cls.tokens)

    def upload(self, data=None, name='answer.pdf', mime='application/pdf', request_id=None):
        return self.client.post('/dev/files', files={'file': (name, data if data is not None else pdf(), mime)},
                                data={'clientUploadId': str(request_id or uuid4())})

    def session(self, unit=True, request_id=None):
        response = self.client.post('/dev/sessions', json={'subjectId': self.subject,
                                    'unitId': self.unit if unit else None, 'clientRequestId': str(request_id or uuid4())})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['sessionKind'], 'FILE_STUDY')
        return response.json()

    def submit(self, session, files, request_id=None, **extra):
        return self.client.post('/dev/submissions', json={'sessionId': session['sessionId'],
                                'files': [{'fileId': f['fileId']} for f in files],
                                'clientRequestId': str(request_id or uuid4()), **extra})

    def test_pdf_storage_retry_and_reuse_in_two_sessions(self):
        data = pdf()
        request_id = uuid4()
        first = self.upload(data, request_id=request_id)
        self.assertEqual(first.status_code, 200, first.text)
        saved = first.json()
        self.assertEqual(saved['sha256'], hashlib.sha256(data).hexdigest())
        self.assertNotIn('storage_key', first.text)
        self.assertNotIn(self.folder.name, first.text)
        duplicate = self.upload(data, request_id=request_id).json()
        self.assertEqual(saved['fileId'], duplicate['fileId'])
        self.assertTrue(duplicate['reused'])
        self.assertEqual(self.upload(pdf(1), request_id=request_id).status_code, 409)
        s1, s2 = self.session(), self.session()
        a, b = self.submit(s1, [saved]), self.submit(s2, [saved])
        self.assertEqual(a.status_code, 200, a.text)
        self.assertEqual(b.status_code, 200, b.text)
        self.assertNotEqual(a.json()['submissionId'], b.json()['submissionId'])
        self.assertEqual(a.json()['contentSha256'], b.json()['contentSha256'])
        self.assertEqual(a.json()['files'][0]['selectedPages'], [1, 2])
        self.assertEqual(a.json()['files'][0]['fileId'], b.json()['files'][0]['fileId'])
        self.assertEqual(self.client.get(f"/dev/sessions/{s1['sessionId']}").json()['timerStatus'], 'CREATED')
        with self.new_client() as reopened:
            response = reopened.get(saved['contentUrl'])
            self.assertEqual(response.content, data)
            self.assertIn('attachment', response.headers['content-disposition'])
            self.assertEqual(reopened.get(f"/dev/submissions/{a.json()['submissionId']}").json()['files'][0]['fileId'], saved['fileId'])
        with connect_db() as c:
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.file_assets WHERE owner_id = %s AND client_upload_id = %s',
                                      (self.owner, request_id)).fetchone()['n'], 1)

    def test_submission_idempotency_and_changed_order_type_session_conflicts(self):
        files = [self.upload(pdf(1)).json(), self.upload(pdf(2)).json()]
        s, request_id = self.session(), uuid4()
        first = self.submit(s, files, request_id).json()
        repeated = self.submit(s, files, request_id).json()
        self.assertEqual(first['submissionId'], repeated['submissionId'])
        self.assertTrue(repeated['reused'])
        self.assertEqual([f['fileOrder'] for f in first['files']], [1, 2])
        self.assertEqual(self.submit(s, list(reversed(files)), request_id).status_code, 409)
        self.assertEqual(self.submit(s, files, request_id, artifactType='MIXED').status_code, 409)
        self.assertEqual(self.submit(self.session(), files, request_id).status_code, 409)
        with connect_db() as c:
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.artifact_submissions WHERE client_request_id = %s',
                                      (request_id,)).fetchone()['n'], 1)
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.submission_files WHERE submission_id = %s',
                                      (UUID(first['submissionId']),)).fetchone()['n'], 2)

    def test_images_are_saved_but_not_submitted_for_grading(self):
        data = png()
        r = self.upload(data, 'image.png', 'image/png')
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.client.get(r.json()['contentUrl']).content, data)
        response = self.submit(self.session(), [r.json()])
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()['detail']['errorCode'], 'PDF_REQUIRED')
        jpeg = io.BytesIO()
        Image.new('RGB', (30, 40)).save(jpeg, 'JPEG')
        self.assertEqual(self.upload(jpeg.getvalue(), 'image.jpg', 'image/jpeg').status_code, 200)

    def test_empty_encrypted_corrupt_mime_and_size_limits(self):
        for data, name, mime in [(b'', 'empty.pdf', 'application/pdf'),
                                 (pdf(encrypted=True), 'locked.pdf', 'application/pdf'),
                                 (b'%PDF-1.7\ntruncated', 'broken.pdf', 'application/pdf'),
                                 (png(), 'fake.pdf', 'application/pdf'),
                                 (pdf(), 'real.pdf', 'image/png')]:
            with self.subTest(name=name, mime=mime):
                self.assertEqual(self.upload(data, name, mime).status_code, 415)
        with patch.dict(os.environ, {'UPLOAD_MAX_BYTES': '1024'}):
            self.assertEqual(self.upload(pdf(10)).status_code, 413)
        with patch.dict(os.environ, {'UPLOAD_MAX_IMAGE_PIXELS': '1'}):
            self.assertEqual(self.upload(png(), 'huge.png', 'image/png').status_code, 413)

    def test_unknown_units_nullable_unit_and_removed_notebook_fields(self):
        r = self.session(unit=False)
        self.assertIsNone(r['unitId'])
        self.assertNotIn('notebookId', r)
        bad = self.client.post('/dev/sessions', json={'subjectId': self.subject, 'unitId': str(uuid4()),
                                                    'clientRequestId': str(uuid4())})
        self.assertEqual(bad.status_code, 422)
        for extra in ({'notebookId': str(uuid4())}, {'sessionKind': 'NOTEBOOK_STUDY'}, {'ownerId': str(uuid4())}):
            self.assertEqual(self.client.post('/dev/sessions', json={'subjectId': self.subject,
                             'clientRequestId': str(uuid4()), **extra}).status_code, 422)
        with connect_db() as c:
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.learning_units').fetchone()['n'], 29)

    def test_timer_state_time_and_retries_do_not_submit_or_complete_workflow(self):
        s = self.session()
        url = f"/dev/sessions/{s['sessionId']}"
        self.assertEqual(self.client.post(url+'/finish').status_code, 409)
        t = datetime(2026, 10, 9, 10, tzinfo=timezone.utc)
        def action(name, seconds):
            with patch('local_study.server_now', return_value=t+timedelta(seconds=seconds)):
                r = self.client.post(url+'/'+name)
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()
        start = action('start', 0)
        again = action('start', 2)
        self.assertEqual(start['activeSegmentStartedAt'], again['activeSegmentStartedAt'])
        self.assertEqual(action('pause', 9.7)['activeSeconds'], 9)
        self.assertEqual(action('pause', 20)['activeSeconds'], 9)
        self.assertEqual(self.client.get(url).json()['activeSeconds'], 9)
        action('resume', 30)
        result = action('finish', 34.8)
        self.assertEqual(result['activeSeconds'], 13)
        self.assertEqual(action('finish', 50)['activeSeconds'], 13)
        self.assertEqual(result['workflowStatus'], 'IN_PROGRESS')
        self.assertEqual(self.client.post(url+'/resume').status_code, 409)
        self.assertEqual(self.client.get('/dev/submissions', params={'sessionId': s['sessionId']}).json()['items'], [])

    def test_session_creation_retry_and_context_conflict(self):
        request_id = uuid4()
        first, second = self.session(request_id=request_id), self.session(request_id=request_id)
        self.assertEqual(first['sessionId'], second['sessionId'])
        self.assertTrue(second['reused'])
        r = self.client.post('/dev/sessions', json={'subjectId': self.subject, 'unitId': None,
                                                 'clientRequestId': str(request_id)})
        self.assertEqual(r.status_code, 409)

    def test_submission_has_no_fake_grade_or_queued_job(self):
        s = self.session()
        saved = self.submit(s, [self.upload().json()]).json()
        self.assertEqual(saved['submissionStatus'], 'SUBMITTED')
        self.assertEqual(saved['gradingStatus'], 'NOT_CONFIGURED')
        self.assertIsNone(saved['evaluation'])
        url = '/dev/submissions/'+saved['submissionId']
        status = self.client.get(url+'/status').json()
        self.assertEqual(status['gradingStatus'], 'NOT_CONFIGURED')
        r = self.client.get(url+'/result')
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()['detail']['errorCode'], 'AI_GRADING_NOT_CONNECTED')
        self.assertFalse(self.client.get('/dev/study/config').json()['gradingAvailable'])
        self.assertEqual(self.client.get('/dev/submissions', params={'sessionId':s['sessionId']}).json()['items'][0]['submissionId'], saved['submissionId'])

    def test_total_pdf_pages_and_strict_request_shapes(self):
        s, f = self.session(), [self.upload(pdf(1)).json(), self.upload(pdf(1)).json()]
        with patch.dict(os.environ, {'UPLOAD_MAX_PDF_PAGES': '1'}):
            self.assertEqual(self.submit(s, f).status_code, 413)
        self.assertEqual(self.submit(s, [f[0], f[0]]).status_code, 422)
        self.assertEqual(self.submit(s, [], ownerId=str(uuid4())).status_code, 422)
        r = self.client.post('/dev/submissions', json={'sessionId': s['sessionId'], 'clientRequestId': str(uuid4()),
                             'files':[{'fileId': f[0]['fileId'], 'pageNumbers':[1]}]})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.client.get('/dev/submissions', params={'sessionId':s['sessionId']}).json()['items'], [])

    def test_revision_creates_new_submission_and_preserves_original(self):
        s = self.session()
        old = self.submit(s, [self.upload(pdf(1)).json()]).json()
        changed = self.submit(s, [self.upload(pdf(2)).json()], previousSubmissionId=old['submissionId'])
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(changed.json()['previousSubmissionId'], old['submissionId'])
        old_again = self.client.get('/dev/submissions/'+old['submissionId']).json()
        self.assertEqual(old_again, {k:v for k,v in old.items() if k!='reused'})
        self.assertEqual(self.client.get(old_again['files'][0]['contentUrl']).content, pdf(1))
        self.assertEqual(self.submit(self.session(), [self.upload().json()], previousSubmissionId=old['submissionId']).status_code, 422)

    def test_storage_tampering_and_path_traversal_are_not_used(self):
        saved = self.upload().json()
        with connect_db() as c:
            key = c.execute('SELECT storage_key FROM public.file_assets WHERE id = %s', (UUID(saved['fileId']),)).fetchone()['storage_key']
        path = Path(self.folder.name) / key
        original = path.read_bytes()
        path.write_bytes(b'x' * len(original))
        self.assertEqual(self.client.get(saved['contentUrl']).status_code, 503)
        self.assertEqual(self.submit(self.session(), [saved]).status_code, 503)
        path.write_bytes(original)
        saved = self.upload(name='../../escape.pdf').json()
        self.assertEqual(self.client.get(saved['contentUrl']).status_code, 200)
        with connect_db() as c:
            key = c.execute('SELECT storage_key FROM public.file_assets WHERE id = %s', (UUID(saved['fileId']),)).fetchone()['storage_key']
            self.assertNotIn('escape', key)
            self.assertTrue((Path(self.folder.name) / key).is_file())

    def test_upload_rollback_and_commit_response_loss_are_recoverable(self):
        for mode in ('rollback', 'committed'):
            with self.subTest(mode=mode):
                request_id = uuid4()
                with patch('local_study.connect_db', side_effect=lambda: FaultConnection(mode)):
                    response = self.upload(request_id=request_id)
                self.assertEqual(response.status_code, 503)
                self.assertNotIn('SIMULATED_RESPONSE_LOSS', response.text)
                retry = self.upload(request_id=request_id)
                self.assertEqual(retry.status_code, 200, retry.text)
                self.assertEqual(retry.json()['reused'], mode == 'committed')
                self.assertEqual(self.client.get(retry.json()['contentUrl']).content, pdf())

    def test_submission_partial_rollback_and_commit_response_loss_are_recoverable(self):
        for mode in ('rollback', 'committed'):
            with self.subTest(mode=mode):
                s, f, request_id = self.session(), self.upload().json(), uuid4()
                with patch('pdf_submissions.connect_db', side_effect=lambda: FaultConnection(mode, 'INSERT INTO public.submission_files')):
                    r = self.submit(s, [f], request_id)
                self.assertEqual(r.status_code, 503)
                retry = self.submit(s, [f], request_id)
                self.assertEqual(retry.status_code, 200, retry.text)
                self.assertEqual(retry.json()['reused'], mode == 'committed')
                with connect_db() as c:
                    self.assertEqual(c.execute('SELECT count(*) AS n FROM public.artifact_submissions WHERE client_request_id=%s', (request_id,)).fetchone()['n'], 1)
                    self.assertEqual(c.execute('SELECT count(*) AS n FROM public.submission_files WHERE submission_id=%s', (UUID(retry.json()['submissionId']),)).fetchone()['n'], 1)

    def test_other_owner_files_sessions_and_submissions_are_not_accessible(self):
        other = str(self.other['id'])
        other, file_id, session_id, sub_id = UUID(other), uuid4(), uuid4(), uuid4()
        with connect_db() as c, c.transaction():
            c.execute('INSERT INTO public.file_assets(id,owner_id,visibility,asset_kind,storage_key,mime_type,byte_size,sha256,status,client_upload_id) '
                      "VALUES (%s,%s,'PRIVATE','SOURCE_PDF',%s,'application/pdf',1,%s,'UPLOADING',%s)",
                      (file_id,other,f'fixture/{file_id}','a'*64,uuid4()))
            c.execute("UPDATE public.file_assets SET status='READY',verified_at=clock_timestamp() WHERE id=%s",(file_id,))
            c.execute('INSERT INTO public.learning_sessions(id,owner_id,client_start_id,timezone_snapshot,session_kind,subject_id) '
                      "VALUES (%s,%s,%s,'Asia/Seoul','FILE_STUDY',%s)",(session_id,other,uuid4(),UUID(self.subject)))
            c.execute('INSERT INTO public.artifact_submissions(id,owner_id,session_id,submission_kind,artifact_type,client_request_id,content_sha256,submitted_at,input_method) '
                      "VALUES (%s,%s,%s,'LEARNING','PROBLEM_SOLVING',%s,%s,clock_timestamp(),'PDF')",(sub_id,other,session_id,uuid4(),'b'*64))
        for url in [f'/dev/files/{file_id}', f'/dev/files/{file_id}/content', f'/dev/sessions/{session_id}',
                    f'/dev/submissions/{sub_id}',f'/dev/submissions/{sub_id}/status', f'/dev/submissions/{sub_id}/result']:
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.submit({'sessionId':str(session_id)},[self.upload().json()]).status_code,404)
        self.assertEqual(self.submit(self.session(),[{'fileId':str(file_id)}]).status_code,404)
        self.assertEqual(self.submit(self.session(),[self.upload().json()],previousSubmissionId=str(sub_id)).status_code,404)
        ids={i['submissionId'] for i in self.client.get('/dev/submissions').json()['items']}
        self.assertNotIn(str(sub_id),ids)

    def test_submission_and_source_metadata_are_immutable_to_app_sql(self):
        saved=self.submit(self.session(),[self.upload().json()]).json()
        for sql,params in [
            ('UPDATE public.artifact_submissions SET content_sha256=%s WHERE id=%s',('a'*64,UUID(saved['submissionId']))),
            ('UPDATE public.submission_files SET selected_pages=%s WHERE submission_id=%s',('[]',UUID(saved['submissionId']))),
            ('UPDATE public.file_assets SET sha256=%s WHERE id=%s',('a'*64,UUID(saved['files'][0]['fileId']))),
            ('DELETE FROM public.artifact_submissions WHERE id=%s',(UUID(saved['submissionId']),)),
            ('CREATE TABLE public.forbidden(id integer)',None),
        ]:
            with self.subTest(sql=sql),connect_db() as c:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege): c.execute(sql,params)

    def test_concurrent_same_submission_has_one_header_and_one_file(self):
        if 'PGlite' in self.engine:
            self.skipTest('PGlite는 단일 backend. 독립 연결 동시 트랜잭션은 네이티브 PostgreSQL에서 검사.')
        s,f,key=self.session(),self.upload().json(),uuid4()
        def send(_):
            with self.new_client() as client:
                return client.post('/dev/submissions',json={'sessionId':s['sessionId'],'files':[{'fileId':f['fileId']}],
                                                           'clientRequestId':str(key)})
        with ThreadPoolExecutor(max_workers=2) as pool: responses=list(pool.map(send,range(2)))
        self.assertTrue(all(r.status_code==200 for r in responses),[r.text for r in responses])
        self.assertEqual(responses[0].json()['submissionId'],responses[1].json()['submissionId'])
        with connect_db() as c:
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.artifact_submissions WHERE client_request_id=%s',(key,)).fetchone()['n'],1)
            self.assertEqual(c.execute('SELECT count(*) AS n FROM public.submission_files WHERE submission_id=%s',
                                      (UUID(responses[0].json()['submissionId']),)).fetchone()['n'],1)
