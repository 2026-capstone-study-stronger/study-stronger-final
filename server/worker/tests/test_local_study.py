"""로컬 기능 차단은 DB 접근/파일 본문 파싱보다 먼저 동작해야 한다."""

import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from main import app


class LocalGuardTests(unittest.TestCase):
    def setUp(self):
        self.flags = patch.dict(os.environ, {'LOCAL_STUDY_ENABLED': 'true'})
        self.flags.start()
        self.addCleanup(self.flags.stop)
        self.client = TestClient(app, base_url='http://127.0.0.1:8000', client=('127.0.0.1', 50000),
                                 headers={'X-Study-Local': '1'})

    def test_disabled_route_rejects_before_parsing_or_database(self):
        with patch.dict(os.environ, {'LOCAL_STUDY_ENABLED': 'false'}), patch('local_study.connect_db') as db:
            response = self.client.post('/dev/files', content=b'invalid multipart',
                                        headers={'Content-Type': 'multipart/form-data'})
        self.assertEqual(response.status_code, 404)
        db.assert_not_called()

    def test_remote_peer_cannot_spoof_loopback_with_forwarded_header(self):
        remote = TestClient(app, base_url='http://127.0.0.1:8000', client=('192.0.2.10', 50000),
                            headers={'X-Study-Local': '1', 'X-Forwarded-For': '127.0.0.1'})
        with patch('local_study.connect_db') as db:
            self.assertEqual(remote.get('/dev/files').status_code, 403)
        db.assert_not_called()

    def test_external_origin_and_missing_header_cannot_upload(self):
        with patch('local_study.connect_db') as db:
            self.assertEqual(self.client.post('/dev/files', headers={'Origin': 'https://example.com'}).status_code, 403)
            self.assertEqual(self.client.post('/dev/files', headers={'X-Study-Local': ''}).status_code, 403)
        db.assert_not_called()

    def test_large_declared_body_is_rejected_before_parsing_or_database(self):
        with patch('local_study.connect_db') as db:
            self.assertEqual(self.client.post('/dev/files', content=b'x',
                                             headers={'Content-Length': '999999999'}).status_code, 413)
        db.assert_not_called()

    def test_ui_and_openapi_are_available_without_an_account(self):
        with patch('local_study.connect_db') as db:
            response = self.client.get('/dev/study')
        self.assertEqual(response.status_code, 200)
        self.assertIn('PDF 저장·제출과 학습 세션', response.text)
        db.assert_not_called()
        parameters = self.client.get('/openapi.json').json()['paths']['/dev/files']['post']['parameters']
        self.assertTrue(any(p['name'].lower() == 'x-study-local' for p in parameters))

    def test_chunked_body_cannot_bypass_the_request_limit(self):
        def content():
            yield b'--test\r\nContent-Disposition: form-data; name="file"; filename="big.png"\r\n\r\n'
            for _ in range(300):
                yield b'x' * 4096
            yield b'\r\n--test--\r\n'
        with patch.dict(os.environ, {'UPLOAD_MAX_BYTES': '1024'}), patch('local_study.connect_db') as db:
            response = self.client.post('/dev/files', content=content(),
                                        headers={'Content-Type': 'multipart/form-data; boundary=test'})
        self.assertEqual(response.status_code, 413)
        db.assert_not_called()

    def test_removed_notebook_routes_are_not_in_openapi(self):
        paths = self.client.get('/openapi.json').json()['paths']
        self.assertFalse(any('/notebooks' in p for p in paths))
        self.assertIn('/dev/submissions', paths)
        with patch('local_study.connect_db') as db:
            self.assertEqual(self.client.post('/dev/notebooks', json={}).status_code, 404)
        db.assert_not_called()
