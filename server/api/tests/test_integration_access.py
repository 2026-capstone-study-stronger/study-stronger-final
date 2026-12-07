"""Flutter 통합 개발의 네트워크/CORS/키/설정 및 업로드 경계 검사."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dotenv import dotenv_values
from fastapi.testclient import TestClient
from fastapi import FastAPI
from starlette.requests import Request
from starlette.responses import JSONResponse

from configure_flutter_dev import configure
from database import DatabaseConfigurationError
from integration_access import IntegrationAccessMiddleware, integration_settings
from local_study import LocalStudyGuard
from main import app

TOKEN = 'test-only-development-key-' + 'A'*32
FLAGS = {
    'LOCAL_STUDY_ENABLED':'true','STUDY_ACCESS_MODE':'integration',
    'STUDY_ALLOWED_HOSTS':'127.0.0.1,localhost,::1,10.0.2.2,192.168.0.10,api.study.example',
    'STUDY_ALLOWED_CLIENTS':'127.0.0.0/8,::1/128,192.168.0.21/32',
    'STUDY_ALLOWED_ORIGINS':'http://localhost:5173,http://127.0.0.1:5173,https://api.study.example',
    'STUDY_INTEGRATION_TOKEN':TOKEN,
}
HEADERS={'X-Study-Local':'1','X-Study-Token':TOKEN}


class IntegrationAccessTests(unittest.TestCase):
    def setUp(self):
        flags=patch.dict(os.environ,FLAGS)
        flags.start();self.addCleanup(flags.stop)
        self.client=TestClient(app,base_url='http://10.0.2.2:8000',client=('127.0.0.1',5000),headers=HEADERS)
        self.addCleanup(self.client.close)

    def test_math_grade_patch_is_allowed_by_web_cors_and_still_requires_authentication(self):
        response=self.client.options('/api/v1/me',headers={'Origin':'http://localhost:5173',
                                     'Access-Control-Request-Method':'PATCH',
                                     'Access-Control-Request-Headers':'authorization,content-type'})
        self.assertEqual(response.status_code,200)
        self.assertIn('PATCH',response.headers['access-control-allow-methods'])
        response=self.client.patch('/api/v1/me',json={'mathGrade':None},headers={'Origin':'http://localhost:5173'})
        self.assertEqual(response.status_code,401)
        self.assertEqual(response.headers['access-control-allow-origin'],'http://localhost:5173')

    def test_emulator_connection_checks_network_without_database(self):
        with patch('database.psycopg.connect') as db:
            r=self.client.get('/api/v1/connection')
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['accessMode'],'integration')
        self.assertEqual(r.json()['userScope'],'AUTHENTICATED_ACCOUNT')
        self.assertFalse(r.json()['aiEvaluationAvailable'])
        db.assert_not_called()

    def test_lan_client_must_be_in_allowlist(self):
        with TestClient(app,base_url='http://192.168.0.10:8000',client=('192.168.0.21',5000),headers=HEADERS) as c:
            self.assertEqual(c.get('/api/v1/connection').status_code,200)
        with TestClient(app,base_url='http://192.168.0.10:8000',client=('192.168.0.22',5000),headers=HEADERS) as c:
            self.assertEqual(c.get('/api/v1/connection').status_code,403)

    def test_forwarded_headers_cannot_spoof_allowed_client(self):
        with TestClient(app,base_url='http://10.0.2.2:8000',client=('203.0.113.10',5000),headers=HEADERS) as c:
            r=c.get('/api/v1/connection',headers={'X-Forwarded-For':'127.0.0.1','Forwarded':'for=127.0.0.1'})
        self.assertEqual(r.status_code,403)

    def test_host_is_exact_and_malformed_host_is_rejected(self):
        for host in ('api.study.example.evil.test','evil.test','localhost:0','user@localhost','localhost/path'):
            with self.subTest(host=host):
                self.assertEqual(self.client.get('/api/v1/connection',headers={'Host':host}).status_code,403)

    def test_shared_headers_do_not_authorize_private_data(self):
        with patch('local_study.connect_db') as db:
            for token in ('','wrong','é'):
                r=self.client.get('/api/v1/files',headers={'X-Study-Token':token.encode('latin1')})
                self.assertEqual(r.status_code,401)
                self.assertNotIn(TOKEN,r.text)
            self.assertEqual(self.client.get('/api/v1/connection?token='+TOKEN,headers={'X-Study-Token':''}).status_code,200)
            self.assertEqual(self.client.get('/api/v1/files',headers={'X-Study-Local':''}).status_code,401)
        db.assert_not_called()

    def test_cors_preflight_has_no_token_but_validates_requested_headers(self):
        r=self.client.options('/api/v1/files',headers={'Origin':'http://localhost:5173',
                              'Access-Control-Request-Method':'POST',
                              'Access-Control-Request-Headers':'authorization,content-type',
                              'X-Study-Token':''})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.headers['access-control-allow-origin'],'http://localhost:5173')
        self.assertNotIn('access-control-allow-credentials',r.headers)
        bad=self.client.options('/api/v1/files',headers={'Origin':'http://localhost:5173',
                                'Access-Control-Request-Method':'DELETE','Access-Control-Request-Headers':'x-unknown'})
        self.assertEqual(bad.status_code,400)

    def test_math_grade_patch_is_allowed_by_web_cors_and_still_requires_authentication(self):
        response=self.client.options('/api/v1/me',headers={'Origin':'http://localhost:5173',
                                     'Access-Control-Request-Method':'PATCH',
                                     'Access-Control-Request-Headers':'authorization,content-type'})
        self.assertEqual(response.status_code,200)
        self.assertIn('PATCH',response.headers['access-control-allow-methods'])
        response=self.client.patch('/api/v1/me',json={'mathGrade':None},headers={'Origin':'http://localhost:5173'})
        self.assertEqual(response.status_code,401)
        self.assertEqual(response.headers['access-control-allow-origin'],'http://localhost:5173')

    def test_cors_actual_success_and_error_are_readable(self):
        for path,status in (('/api/v1/connection',200),('/api/v1/files',401)):
            r=self.client.get(path,headers={'Origin':'http://localhost:5173'})
            self.assertEqual(r.status_code,status)
            self.assertEqual(r.headers['access-control-allow-origin'],'http://localhost:5173')
            self.assertIn('Origin',r.headers.get('vary',''))

    def test_unlisted_origins_and_null_origins_are_rejected(self):
        for origin in ('https://evil.test','http://localhost:5174','null','http://localhost:5173/path'):
            self.assertEqual(self.client.get('/api/v1/connection',headers={'Origin':origin}).status_code,403)

    def test_https_reverse_proxy_host_and_origin_work_without_trusting_forwarded_ip(self):
        with TestClient(app,base_url='http://api.study.example',client=('127.0.0.1',5000),headers=HEADERS) as c:
            r=c.get('/api/v1/connection',headers={'Origin':'https://api.study.example','X-Forwarded-For':'198.51.100.1'})
            self.assertEqual(r.status_code,200)
            self.assertEqual(c.get('/docs').status_code,200)
            with patch('database.psycopg.connect') as db:
                self.assertEqual(c.get('/health/db').status_code,403)
                self.assertEqual(c.get('/dev/auth/providers').status_code,403)
            db.assert_not_called()

    def test_legacy_dev_routes_remain_local(self):
        with TestClient(app,base_url='http://192.168.0.10:8000',client=('192.168.0.21',5000),headers=HEADERS) as c:
            for path in ('/dev/files','/dev/study','/dev/catalog/subjects','/health/db'):
                self.assertEqual(c.get(path).status_code,403)

    def test_invalid_config_and_disabled_mode_fail_before_database(self):
        with patch('database.psycopg.connect') as db:
            for updates in ({'STUDY_ALLOWED_HOSTS':'*'},
                            {'STUDY_ALLOWED_CLIENTS':'0.0.0.0/0'},{'STUDY_ALLOWED_ORIGINS':'*'},
                            {'STUDY_ACCESS_MODE':'public'}):
                with patch.dict(os.environ,updates):
                    r=self.client.get('/api/v1/connection')
                    self.assertEqual(r.status_code,503)
                    self.assertNotIn(TOKEN,r.text)
            with patch.dict(os.environ,{'LOCAL_STUDY_ENABLED':'false'}):
                self.assertEqual(self.client.get('/api/v1/connection').status_code,200)
                self.assertEqual(self.client.get('/api/v1/files').status_code,401)
        db.assert_not_called()

    def test_local_mode_allows_service_api_and_configured_cors(self):
        with patch.dict(os.environ,{'STUDY_ACCESS_MODE':'local'}):
            self.assertEqual(self.client.get('/api/v1/connection').status_code,200)
            with TestClient(app,base_url='http://127.0.0.1:8000',client=('127.0.0.1',5000),headers={'X-Study-Local':'1'}) as c:
                self.assertEqual(c.get('/api/v1/connection').status_code,200)
                self.assertEqual(c.get('/api/v1/connection',headers={'Origin':'http://localhost:5173'}).status_code,200)
                self.assertEqual(c.get('/api/v1/files').status_code,401)

    def test_openapi_documents_service_bearer_and_connection_route(self):
        data=self.client.get('/openapi.json').json()
        self.assertEqual(data['components']['securitySchemes']['ServiceAccessToken']['scheme'],'bearer')
        self.assertNotIn('IntegrationDevelopmentKey',data['components']['securitySchemes'])
        self.assertIn('/api/v1/connection',data['paths'])

    def test_v1_upload_limit_uses_upload_setting_but_json_stays_small(self):
        async def echo(request: Request):
            body=await request.body()
            return JSONResponse({'received':len(body)})
        echo_app=FastAPI()
        upload_paths = ('/api/v1/files', '/api/v1/files/pdf-range')
        for path in (*upload_paths, '/api/v1/submissions'):
            echo_app.add_api_route(path,echo,methods=['POST'])
        guarded=IntegrationAccessMiddleware(LocalStudyGuard(echo_app))
        with TestClient(guarded,base_url='http://10.0.2.2:8000',client=('127.0.0.1',5000),headers=HEADERS) as c:
            content=b'x'*(160*1024)
            self.assertEqual(c.post('/api/v1/submissions',content=content).status_code,413)
            for path in upload_paths:
                with self.subTest(path=path):
                    self.assertEqual(c.post(path,content=content).json()['received'],len(content))
                    with patch.dict(os.environ,{'UPLOAD_MAX_BYTES':'1024'}):
                        self.assertEqual(c.post(path,content=b'x'*(1024*1024+1025)).status_code,413)
                        self.assertEqual(c.post(path,content=(b'x'*4096 for _ in range(300))).status_code,413)
                    self.assertEqual(c.post(path,content=b'x',headers={'Content-Length':'-1'}).status_code,400)


class ConfigureFlutterTests(unittest.TestCase):
    def test_preserves_database_values_and_writes_private_dart_settings(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            original='DB_HOST=localhost\nDB_PASSWORD="test#${literal}"\nGOOGLE_CLIENT_IDS=google-test\n'
            (root/'.env').write_text(original)
            result=configure(root,'https://api.study.example/api/v1')
            values=dotenv_values(root/'.env',interpolate=False)
            self.assertEqual(values['DB_PASSWORD'],'test#${literal}')
            self.assertEqual(values['GOOGLE_CLIENT_IDS'],'google-test')
            self.assertEqual(Path(result['backup']).read_text(),original)
            data=json.loads((root/'flutter_dev.json').read_text())
            self.assertEqual(set(data),{'API_BASE_URL'})
            self.assertNotIn('STUDY_INTEGRATION_TOKEN',values)
            self.assertIn('https://api.study.example',values['STUDY_ALLOWED_ORIGINS'])
            configure(root,'https://api.study.example/api/v1')
            self.assertEqual(set(json.loads((root/'flutter_dev.json').read_text())),{'API_BASE_URL'})
            with self.assertRaises(ValueError):
                configure(root,'https://api.study.example/api/v1',rotate_token=True)

    def test_invalid_settings_do_not_mutate_environment_file(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);path=root/'.env';path.write_text('DB_PASSWORD=keep-this-test-value\n')
            for url,clients,origins in (
                ('http://user:password@localhost:8000/api/v1',(),()),
                ('http://localhost:8000/api/v1/',(),()),
                ('http://localhost:8000/api/v1',('0.0.0.0/0',),()),
                ('http://localhost:8000/api/v1',(),('http://localhost:5173/path',)),
            ):
                with self.assertRaises((ValueError,DatabaseConfigurationError)):
                    configure(root,url,clients,origins)
                self.assertEqual(path.read_text(),'DB_PASSWORD=keep-this-test-value\n')
                self.assertFalse((root/'backups').exists())


if __name__=='__main__':unittest.main()
