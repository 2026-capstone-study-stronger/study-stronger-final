"""Real PostgreSQL, RSA-signed social proof, real storage and offline AI worker.

Run with tests/run_account_isolation.py; never targets an existing live database.
"""
import copy
import io
import json
import os
from pathlib import Path
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import jwt
import psycopg
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from psycopg.rows import dict_row

from database import connect_db
from main import app
from service_auth import token_hash
from worker import run_once
from worker_config import WorkerSettings, load_adapter

ROOT = Path(__file__).resolve().parents[1]
POLICY = [{'purposeCode': 'TEST_NOTICE', 'noticeVersion': 'fixture-v1', 'required': True,
           'noticeUrl': 'https://example.invalid/test-only-notice'}]
CONSENTS = [{'purposeCode': 'TEST_NOTICE', 'noticeVersion': 'fixture-v1', 'accepted': True}]


class ServiceBoundaryContractTests(unittest.TestCase):
    def test_every_personal_api_documents_the_service_bearer(self):
        public = {('get', '/api/v1/connection'), ('get', '/api/v1/subjects'),
                  ('get', '/api/v1/subjects/{subject_id}/units'), ('get', '/api/v1/units/{unit_id}/concepts'),
                  ('get', '/api/v1/auth/policy'), ('post', '/api/v1/auth/attempts'),
                  ('post', '/api/v1/auth/social'), ('post', '/api/v1/auth/signup'),
                  ('post', '/api/v1/auth/guest'), ('post', '/api/v1/auth/refresh')}
        checked = 0
        for path, operations in app.openapi()['paths'].items():
            if not path.startswith('/api/v1/'):
                continue
            for method, operation in operations.items():
                if method in ('get', 'post', 'patch') and (method, path) not in public:
                    self.assertIn({'ServiceAccessToken': []}, operation.get('security', []), (method, path))
                    checked += 1
        self.assertGreater(checked, 35)


@unittest.skipUnless(os.environ.get('RUN_ACCOUNT_DB_TESTS') == '1', 'use tests/run_account_isolation.py')
class AccountIsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get('DB_HOST', '').startswith('/tmp/study-auth-tests-'):
            raise RuntimeError('account tests only run in the disposable runner cluster')
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        with connect_db() as c:
            cls.subject = c.execute("SELECT id FROM public.subjects WHERE code='MATH'").fetchone()['id']
            cls.unit = c.execute("SELECT id FROM public.learning_units WHERE code='MATH-2022-CAL1-DIFF'").fetchone()['id']

    def setUp(self):
        self.owners = []
        flags = patch.dict(os.environ, {'GOOGLE_CLIENT_IDS': 'offline-google', 'KAKAO_CLIENT_IDS': 'offline-kakao',
                                       'AUTH_SIGNUP_CONSENTS_JSON': json.dumps(POLICY), 'GUEST_LOGIN_ENABLED': 'true'})
        flags.start(); self.addCleanup(flags.stop)
        keys = patch('auth_verifier.key_client')
        self.keys = keys.start(); self.addCleanup(keys.stop)
        self.keys.return_value.get_signing_key_from_jwt.return_value = SimpleNamespace(key=self.key.public_key())
        self.http = self.client()

    def tearDown(self):
        if self.owners:
            with self.admin() as c:
                c.execute("UPDATE public.processing_jobs SET status='CANCELLED',lease_token=NULL,lease_expires_at=NULL,finished_at=now() "
                          "WHERE owner_id=ANY(%s) AND status IN ('WAITING_INTEGRATION','QUEUED','RUNNING')", (self.owners,))

    def admin(self):
        return psycopg.connect(os.environ['TEST_ADMIN_DSN'], autocommit=True, row_factory=dict_row)

    def client(self, tokens=None, headers=None):
        combined = {'Authorization': 'Bearer ' + tokens['accessToken']} if tokens else {}
        combined.update(headers or {})
        http = TestClient(app, base_url='http://127.0.0.1:8000', client=('127.0.0.1', 5000), headers=combined)
        self.addCleanup(http.close)
        return http

    def assert_status(self, response, status):
        # Auth responses can contain tokens: assertion errors print only the sanitized error/code.
        self.assertEqual(response.status_code, status, response.json().get('errorCode') if response.content and response.headers.get('content-type', '').startswith('application/json') else response.status_code)
        if response.content and response.headers.get('content-type', '').startswith('application/json'):
            return response.json()
        return None

    def challenge(self, provider='GOOGLE', http=None):
        return self.assert_status((http or self.http).post('/api/v1/auth/attempts', json={'provider': provider}), 201)

    def signed_token(self, challenge, subject, provider='GOOGLE', changes=None, key=None):
        now = int(time.time())
        claims = {'iss': 'https://accounts.google.com' if provider == 'GOOGLE' else 'https://kauth.kakao.com',
                  'aud': 'offline-google' if provider == 'GOOGLE' else 'offline-kakao',
                  'sub': subject, 'iat': now - 1, 'exp': now + 300, 'nonce': challenge['nonce'],
                  'email': 'same-address@example.invalid'}
        claims.update(changes or {})
        return jwt.encode(claims, key or self.key, algorithm='RS256', headers={'kid': 'fixture-key'})

    def social(self, subject=None, provider='GOOGLE', http=None):
        http = http or self.http
        challenge = self.challenge(provider, http)
        return http.post('/api/v1/auth/social', json={'provider': provider,
                         'idToken': self.signed_token(challenge, subject or uuid4().hex, provider),
                         'loginAttemptToken': challenge['loginAttemptToken']})

    def signup(self, ticket, http=None, **extra):
        return (http or self.http).post('/api/v1/auth/signup', json={
            'registrationToken': ticket['registrationToken'], 'nickname': '테스트 회원',
            'consents': CONSENTS, **extra})

    def member(self, subject=None, provider='GOOGLE'):
        ticket = self.assert_status(self.social(subject, provider), 200)
        self.assertTrue(ticket['needsSignup'])
        tokens = self.assert_status(self.signup(ticket), 201)
        self.owners.append(UUID(tokens['user']['userId']))
        return tokens, self.client(tokens)

    def guest(self):
        tokens = self.assert_status(self.http.post('/api/v1/auth/guest', json={}), 201)
        self.owners.append(UUID(tokens['user']['userId']))
        return tokens, self.client(tokens)

    def content(self, kind='png'):
        if kind == 'pdf':
            import pymupdf
            with pymupdf.open() as pdf:
                page = pdf.new_page(width=595, height=842)
                for y in range(60, 780, 30):
                    page.insert_text((60, y), 'f(x)=x^3-3x^2-9x+k; 7+k=10; k=3', fontsize=12)
                return pdf.tobytes(), 'application/pdf'
        im = Image.new('RGB', (1000, 1400), 'white'); draw = ImageDraw.Draw(im)
        for y in range(70, 1300, 45):
            draw.text((90, y), 'f(x)=x^3-3x^2-9x+k; 7+k=10; k=3', fill='black', stroke_width=1)
        b = io.BytesIO(); im.save(b, format='JPEG' if kind == 'jpg' else 'PNG')
        return b.getvalue(), 'image/jpeg' if kind == 'jpg' else 'image/png'

    def upload(self, http, kind='png', request_id=None):
        content, mime = self.content(kind)
        result = http.post('/api/v1/files', files={'file': ('solution.' + kind, content, mime)},
                           data={'clientUploadId': str(request_id or uuid4())})
        return self.assert_status(result, 200), content

    def session(self, http, request_id=None):
        return self.assert_status(http.post('/api/v1/sessions', json={
            'clientRequestId': str(request_id or uuid4()), 'subjectId': str(self.subject), 'unitId': str(self.unit)}), 200)

    def submission(self, http, file=None, session=None, request_id=None, kind='png'):
        file = file or self.upload(http, kind)[0]
        session = session or self.session(http)
        return self.assert_status(http.post('/api/v1/submissions', json={
            'clientRequestId': str(request_id or uuid4()), 'sessionId': session['sessionId'],
            'type': 'PROBLEM_SOLVING', 'inputMethod': 'PDF' if file['mimeType'] == 'application/pdf' else 'GALLERY',
            'fileIds': [file['fileId']]}), 201)

    def test_social_signup_relogin_both_providers_no_email_linking(self):
        subject = uuid4().hex
        google, a = self.member(subject, 'GOOGLE')
        kakao, b = self.member(subject, 'KAKAO')
        self.assertNotEqual(google['user']['userId'], kakao['user']['userId'])
        for provider, tokens, http in [('GOOGLE', google, a), ('KAKAO', kakao, b)]:
            again = self.assert_status(self.social(subject, provider), 200)
            self.assertFalse(again['needsSignup'])
            self.assertEqual(again['user']['userId'], tokens['user']['userId'])
            me = self.assert_status(http.get('/api/v1/me'), 200)
            self.assertTrue(me['signupCompleted']); self.assertFalse(me['isGuest'])

    def test_math_grade_is_optional_on_signup_and_guest_creation(self):
        fields = ('mathGrade', 'mathGradeScale', 'mathExamType', 'mathExamDate')
        for extra in ({}, dict.fromkeys(fields)):
            with self.subTest(extra=extra):
                ticket = self.assert_status(self.social(), 200)
                tokens = self.assert_status(self.signup(ticket, **extra), 201)
                self.owners.append(UUID(tokens['user']['userId']))
                self.assertEqual({key: tokens['user'][key] for key in fields}, dict.fromkeys(fields))
                self.assertEqual(self.client(tokens).get('/api/v1/me').json(), tokens['user'])
        guest, _ = self.guest()
        self.assertEqual({key: guest['user'][key] for key in fields}, dict.fromkeys(fields))
        with self.admin() as c:
            columns = c.execute("SELECT column_name,is_nullable,column_default FROM information_schema.columns "
                                "WHERE table_schema='public' AND table_name='users' AND column_name=ANY(%s)",
                                (['math_grade', 'math_grade_scale', 'math_exam_type', 'math_exam_date'],)).fetchall()
        self.assertEqual(len(columns), 4)
        self.assertTrue(all(row['is_nullable'] == 'YES' and row['column_default'] is None for row in columns))

    def test_math_grade_signup_keeps_original_scale_across_login_and_refresh(self):
        cases = [(5, 'SCHOOL', 3, '2026-10-15'), (9, 'SCHOOL', 8, None),
                 (9, 'MOCK', 6, None), (9, 'CSAT', 1, None)]
        for scale, exam, grade, exam_date in cases:
            with self.subTest(scale=scale, exam=exam):
                subject = uuid4().hex
                ticket = self.assert_status(self.social(subject), 200)
                fields = {'mathGrade': grade, 'mathGradeScale': scale,
                          'mathExamType': exam, 'mathExamDate': exam_date}
                tokens = self.assert_status(self.signup(ticket, **fields), 201)
                self.owners.append(UUID(tokens['user']['userId']))
                again = self.assert_status(self.social(subject), 200)
                refreshed = self.assert_status(self.http.post('/api/v1/auth/refresh',
                                               json={'refreshToken': tokens['refreshToken']}), 200)
                for profile in (tokens['user'], again['user'], refreshed['user'],
                                self.client(refreshed).get('/api/v1/me').json()):
                    self.assertEqual({key: profile[key] for key in fields}, fields)

    def test_math_grade_can_be_added_replaced_and_cleared_without_affecting_other_accounts(self):
        tokens, http = self.member()
        _, other = self.member()
        fields = {'mathGrade': 5, 'mathGradeScale': 5, 'mathExamType': 'SCHOOL', 'mathExamDate': '2026-10-15'}
        response = http.patch('/api/v1/me', json=fields)
        profile = self.assert_status(response, 200)
        self.assertIn('no-store', response.headers['cache-control'])
        self.assertEqual({key: profile[key] for key in fields}, fields)
        self.assertEqual(self.assert_status(http.patch('/api/v1/me', json={}), 200), profile)
        self.assertEqual(http.get('/api/v1/me').json(), profile)
        self.assertIsNone(other.get('/api/v1/me').json()['mathGrade'])
        replacement = {'mathGrade': 9, 'mathGradeScale': 9, 'mathExamType': 'MOCK'}
        profile = self.assert_status(http.patch('/api/v1/me', json=replacement), 200)
        self.assertEqual({key: profile[key] for key in replacement}, replacement)
        self.assertIsNone(profile['mathExamDate'])
        profile = self.assert_status(http.patch('/api/v1/me', json={'mathGrade': None}), 200)
        # Clearing the legacy-selected MOCK must preserve the previously saved SCHOOL.
        self.assertEqual(profile['mathGrades'], {'SCHOOL': {'grade': 5, 'gradeScale': 5, 'examDate': '2026-10-15'},
                                                 'MOCK': None, 'CSAT': None})
        self.assertEqual(profile['mathExamType'], 'SCHOOL')
        self.assertEqual(http.get('/api/v1/me').json(), profile)
        with connect_db() as c:
            stored = c.execute('SELECT school_math_grade,mock_math_grade FROM public.users WHERE id=%s',
                               (UUID(tokens['user']['userId']),)).fetchone()
        self.assertEqual(stored, {'school_math_grade': 5, 'mock_math_grade': None})
        self.assert_status(self.http.patch('/api/v1/me', json=replacement), 401)
        self.assert_status(http.patch('/api/v1/me', json={**replacement, 'userId': str(self.owners[-1])}), 400)

    def test_invalid_math_grade_requests_do_not_overwrite_saved_grade_or_consume_signup_ticket(self):
        _, http = self.member()
        valid = {'mathGrade': 3, 'mathGradeScale': 5, 'mathExamType': 'SCHOOL'}
        profile = self.assert_status(http.patch('/api/v1/me', json=valid), 200)
        ticket = self.assert_status(self.social(), 200)
        invalid = [
            {'mathGrade': 3}, {'mathGradeScale': 5}, {'mathExamType': 'SCHOOL'},
            {'mathExamDate': '2026-10-15'}, {**valid, 'mathGrade': None},
            {**valid, 'mathGrade': 0}, {**valid, 'mathGrade': 6}, {**valid, 'mathGrade': 10},
            {**valid, 'mathGrade': True}, {**valid, 'mathGrade': 3.0}, {**valid, 'mathGrade': '3'},
            {**valid, 'mathGradeScale': 7}, {**valid, 'mathGradeScale': 5.0},
            {**valid, 'mathGradeScale': '5'}, {**valid, 'mathExamType': 'OTHER'},
            {**valid, 'mathExamType': 'MOCK'}, {**valid, 'mathExamType': 'CSAT'},
            {**valid, 'mathExamDate': '2026-02-30'}, {**valid, 'mathExamDate': 0},
        ]
        for body in invalid:
            with self.subTest(body=body):
                self.assert_status(http.patch('/api/v1/me', json=body), 400)
                self.assert_status(self.signup(ticket, **body), 400)
                self.assertEqual(http.get('/api/v1/me').json(), profile)
        registered = self.assert_status(self.signup(ticket, **valid), 201)
        self.owners.append(UUID(registered['user']['userId']))

    def test_math_grade_database_rejects_incomplete_and_invalid_results(self):
        tokens, _ = self.member()
        invalid = [(3, None, None, None), (None, 5, None, None), (None, None, 'SCHOOL', None),
                   (None, None, None, '2026-10-15'), (3, 5, None, None), (3, None, 'SCHOOL', None),
                   (None, 5, 'SCHOOL', None), (0, 5, 'SCHOOL', None), (6, 5, 'SCHOOL', None),
                   (10, 9, 'SCHOOL', None), (3, 7, 'SCHOOL', None), (3, 5, 'MOCK', None),
                   (3, 5, 'CSAT', None), (3, 9, 'OTHER', None)]
        with self.admin() as c:
            for values in invalid:
                with self.subTest(values=values), self.assertRaises(psycopg.errors.CheckViolation):
                    with c.transaction():
                        c.execute('UPDATE public.users SET math_grade=%s,math_grade_scale=%s,math_exam_type=%s,math_exam_date=%s '
                                  'WHERE id=%s', (*values, UUID(tokens['user']['userId'])))

    def test_guest_promotion_preserves_or_explicitly_clears_math_grade(self):
        fields = {'mathGrade': 4, 'mathGradeScale': 5, 'mathExamType': 'SCHOOL', 'mathExamDate': None}
        for extra in ({}, {'mathGrade': None}):
            with self.subTest(extra=extra):
                tokens, guest = self.guest()
                self.assert_status(guest.patch('/api/v1/me', json=fields), 200)
                ticket = self.assert_status(self.social(http=guest), 200)
                promoted = self.assert_status(self.signup(ticket, guest, **extra), 201)
                self.assertEqual(promoted['user']['userId'], tokens['user']['userId'])
                expected = dict.fromkeys(fields) if extra else fields
                self.assertEqual({key: promoted['user'][key] for key in fields}, expected)

    def test_separate_grades_can_be_saved_together_during_signup_login_and_refresh(self):
        subject = uuid4().hex
        ticket = self.assert_status(self.social(subject), 200)
        grades = {'SCHOOL': {'grade': 3, 'gradeScale': 5, 'examDate': '2026-10-15'},
                  'MOCK': {'grade': 7, 'gradeScale': 9, 'examDate': '2026-09-02'},
                  'CSAT': {'grade': 2, 'gradeScale': 9, 'examDate': None}}
        tokens = self.assert_status(self.signup(ticket, mathGrades=grades), 201)
        self.owners.append(UUID(tokens['user']['userId']))
        login = self.assert_status(self.social(subject), 200)
        refreshed = self.assert_status(self.http.post('/api/v1/auth/refresh',
                                      json={'refreshToken': tokens['refreshToken']}), 200)
        for profile in (tokens['user'], login['user'], refreshed['user'],
                        self.client(refreshed).get('/api/v1/me').json()):
            self.assertEqual(profile['mathGrades'], grades)

    def test_separate_grade_update_delete_and_empty_patch_preserve_other_types(self):
        tokens, http = self.member()
        _, other = self.member()
        school = {'grade': 2, 'gradeScale': 5, 'examDate': '2026-10-15'}
        mock = {'grade': 8, 'gradeScale': 9, 'examDate': None}
        self.assert_status(http.patch('/api/v1/me', json={'mathGrades': {'SCHOOL': school, 'MOCK': mock}}), 200)
        mock = {**mock, 'grade': 4}
        profile = self.assert_status(http.patch('/api/v1/me', json={'mathGrades': {'MOCK': mock}}), 200)
        self.assertEqual(profile['mathGrades'], {'SCHOOL': school, 'MOCK': mock, 'CSAT': None})
        self.assertEqual(other.get('/api/v1/me').json()['mathGrades'], dict.fromkeys(('SCHOOL', 'MOCK', 'CSAT')))
        for empty in ({}, {'mathGrades': {}}):
            self.assertEqual(self.assert_status(http.patch('/api/v1/me', json=empty), 200), profile)
        profile = self.assert_status(http.patch('/api/v1/me', json={'mathGrades': {'SCHOOL': None}}), 200)
        self.assertEqual(profile['mathGrades'], {'SCHOOL': None, 'MOCK': mock, 'CSAT': None})
        self.assertEqual(profile['mathGrade'], mock['grade'])
        profile = self.assert_status(http.patch('/api/v1/me', json={'mathGrades': {'MOCK': None}}), 200)
        self.assertTrue(all(value is None for value in profile['mathGrades'].values()))
        self.assertIsNone(profile['mathGrade'])
        self.assertEqual(http.get('/api/v1/me').json(), profile)
        with connect_db() as c:
            row = c.execute('SELECT school_math_grade,mock_math_grade,csat_math_grade FROM public.users WHERE id=%s',
                            (UUID(tokens['user']['userId']),)).fetchone()
        self.assertTrue(all(value is None for value in row.values()))
        self.assert_status(self.http.patch('/api/v1/me', json={'mathGrades': {'MOCK': mock}}), 401)

    def test_separate_grade_validation_is_atomic_and_does_not_consume_signup_ticket(self):
        _, http = self.member()
        valid = {'grade': 3, 'gradeScale': 5, 'examDate': None}
        profile = self.assert_status(http.patch('/api/v1/me', json={'mathGrades': {'SCHOOL': valid}}), 200)
        ticket = self.assert_status(self.social(), 200)
        invalid = [{'mathGrades': None}, {'mathGrades': []}, {'mathGrades': {'OTHER': valid}},
                   {'mathGrades': {'MOCK': valid}}, {'mathGrades': {'CSAT': valid}},
                   {'mathGrades': {'SCHOOL': {'grade': 3}}}, {'mathGrades': {'SCHOOL': {}}},
                   {'mathGrades': {'SCHOOL': {**valid, 'userId': str(self.owners[0])}}},
                   {'mathGrades': {}, 'mathGrade': None}]
        for key, value in [('grade', 0), ('grade', 6), ('grade', True), ('grade', '3'), ('grade', 3.0),
                           ('gradeScale', '5'), ('gradeScale', 5.0), ('gradeScale', True),
                           ('examDate', 0), ('examDate', '2026-02-30')]:
            invalid.append({'mathGrades': {'SCHOOL': {**valid, key: value},
                                          'MOCK': {'grade': 8, 'gradeScale': 9}}})
        for body in invalid:
            with self.subTest(body=body):
                self.assert_status(http.patch('/api/v1/me', json=body), 400)
                self.assert_status(self.signup(ticket, **body), 400)
                self.assertEqual(http.get('/api/v1/me').json(), profile)
        registered = self.assert_status(self.signup(ticket, mathGrades={'SCHOOL': valid}), 201)
        self.owners.append(UUID(registered['user']['userId']))

    def test_concurrent_updates_to_different_exam_types_are_preserved(self):
        tokens, http = self.member()
        grades = {'SCHOOL': {'grade': 1, 'gradeScale': 5, 'examDate': None},
                  'MOCK': {'grade': 9, 'gradeScale': 9, 'examDate': None}}
        def update(exam):
            return self.client(tokens).patch('/api/v1/me', json={'mathGrades': {exam: grades[exam]}})
        with ThreadPoolExecutor(max_workers=2) as pool:
            for response in pool.map(update, grades):
                self.assert_status(response, 200)
        self.assertEqual(http.get('/api/v1/me').json()['mathGrades'], {**grades, 'CSAT': None})

    def test_concurrent_grade_deletion_keeps_legacy_projection_consistent(self):
        tokens, http = self.member()
        grades = {'SCHOOL': {'grade': 1, 'gradeScale': 5},
                  'MOCK': {'grade': 9, 'gradeScale': 9}}
        self.assert_status(http.patch('/api/v1/me', json={'mathGrades': grades}), 200)
        def clear(exam):
            return self.client(tokens).patch('/api/v1/me', json={'mathGrades': {exam: None}})
        with ThreadPoolExecutor(max_workers=2) as pool:
            for response in pool.map(clear, grades):
                self.assert_status(response, 200)
        profile = http.get('/api/v1/me').json()
        self.assertEqual(profile['mathGrades'], {'SCHOOL': None, 'MOCK': None, 'CSAT': None})
        for key in ('mathGrade', 'mathGradeScale', 'mathExamType', 'mathExamDate'):
            self.assertIsNone(profile[key])

    def test_guest_promotion_preserves_other_grades_when_one_is_cleared(self):
        for extra in ({}, {'mathGrades': {'MOCK': None}}):
            with self.subTest(extra=extra):
                tokens, guest = self.guest()
                grades = {'SCHOOL': {'grade': 4, 'gradeScale': 5, 'examDate': None},
                          'MOCK': {'grade': 6, 'gradeScale': 9, 'examDate': None}, 'CSAT': None}
                self.assert_status(guest.patch('/api/v1/me', json={'mathGrades': grades}), 200)
                ticket = self.assert_status(self.social(http=guest), 200)
                promoted = self.assert_status(self.signup(ticket, guest, **extra), 201)
                self.assertEqual(promoted['user']['userId'], tokens['user']['userId'])
                self.assertEqual(promoted['user']['mathGrades'], {**grades, 'MOCK': None} if extra else grades)

    def test_database_rejects_invalid_separate_grades(self):
        tokens, _ = self.member()
        with self.admin() as c:
            for prefix in ('school_math', 'mock_math', 'csat_math'):
                values = [(0, 9, None), (10, 9, None), (3, None, None), (None, 9, None),
                          (None, None, '2026-10-15'), (3, 7, None)]
                values += [(6, 5, None)] if prefix == 'school_math' else [(3, 5, None)]
                for grade, scale, exam_date in values:
                    with self.subTest(prefix=prefix, grade=grade, scale=scale), self.assertRaises(psycopg.errors.CheckViolation):
                        with c.transaction():
                            c.execute('UPDATE public.users SET '+prefix+'_grade=%s,'+prefix+'_grade_scale=%s,'+
                                      prefix+'_exam_date=%s WHERE id=%s',
                                      (grade, scale, exam_date, UUID(tokens['user']['userId'])))

    def test_social_rejects_bad_signature_claims_nonce_and_cross_provider(self):
        cases = [({'nonce': 'client-invented'}, None), ({'exp': int(time.time()) - 1}, None),
                 ({'aud': 'other-app'}, None), ({'iss': 'https://attacker.invalid'}, None), ({}, self.other_key)]
        for changes, key in cases:
            challenge = self.challenge()
            token = self.signed_token(challenge, uuid4().hex, changes=changes, key=key)
            result = self.http.post('/api/v1/auth/social', json={'provider': 'GOOGLE', 'idToken': token,
                                    'loginAttemptToken': challenge['loginAttemptToken']})
            self.assert_status(result, 401); self.assertNotIn(token, result.text)
        challenge = self.challenge('KAKAO')
        self.assert_status(self.http.post('/api/v1/auth/social', json={'provider': 'KAKAO',
                           'idToken': self.signed_token(challenge, uuid4().hex),
                           'loginAttemptToken': challenge['loginAttemptToken']}), 401)

    def test_server_attempt_is_required_one_use_and_expires(self):
        challenge = self.challenge()
        body = {'provider': 'GOOGLE', 'idToken': self.signed_token(challenge, uuid4().hex),
                'loginAttemptToken': challenge['loginAttemptToken']}
        self.assert_status(self.http.post('/api/v1/auth/social', json={**body, 'expectedNonce': challenge['nonce']}), 400)
        self.assert_status(self.http.post('/api/v1/auth/social', json=body), 200)
        self.assert_status(self.http.post('/api/v1/auth/social', json=body), 401)
        challenge = self.challenge()
        with self.admin() as c:
            c.execute("UPDATE public.auth_login_attempts SET expires_at=now()-interval '1 second' WHERE token_hash=%s",
                      (token_hash(challenge['loginAttemptToken']),))
        self.assert_status(self.http.post('/api/v1/auth/social', json={'provider': 'GOOGLE',
                           'idToken': self.signed_token(challenge, uuid4().hex),
                           'loginAttemptToken': challenge['loginAttemptToken']}), 401)

    def test_signup_policy_versions_and_self_attestation_are_persisted(self):
        ticket = self.assert_status(self.social(), 200)
        for consents in ([], [{**CONSENTS[0], 'accepted': False}], [{**CONSENTS[0], 'noticeVersion': 'old'}],
                         CONSENTS * 2, [{**CONSENTS[0], 'purposeCode': 'client-invented'}]):
            self.assert_status(self.signup(ticket, consents=consents), 400)
        tokens = self.assert_status(self.signup(ticket), 201)
        self.owners.append(UUID(tokens['user']['userId']))
        with connect_db() as c:
            consent = c.execute('SELECT * FROM public.user_consents WHERE user_id=%s', (self.owners[-1],)).fetchone()
        self.assertEqual((consent['purpose_code'], consent['notice_version'], consent['actor_type'], consent['status']),
                         ('TEST_NOTICE', 'fixture-v1', 'SELF', 'VERIFIED'))
        self.assertEqual(consent['verification_method'], 'SELF_ATTESTATION')
        self.assertIsNotNone(consent['consented_at']); self.assertIsNotNone(consent['verified_at'])
        policy = self.http.get('/api/v1/auth/policy')
        self.assert_status(policy, 200); self.assertEqual(policy.headers['cache-control'], 'no-store')
        with patch.dict(os.environ, {'AUTH_SIGNUP_CONSENTS_JSON': ''}):
            self.assert_status(self.http.get('/api/v1/auth/policy'), 503)
            self.assert_status(self.signup(ticket), 503)

    def test_registration_ticket_reuse_expiry_and_no_user_id_selection(self):
        ticket = self.assert_status(self.social(), 200)
        self.assert_status(self.signup(ticket, userId=str(uuid4())), 400)
        result = self.assert_status(self.signup(ticket), 201)
        self.owners.append(UUID(result['user']['userId']))
        self.assert_status(self.signup(ticket), 401)
        ticket = self.assert_status(self.social(), 200)
        with self.admin() as c:
            c.execute("UPDATE public.auth_registration_tickets SET expires_at=now()-interval '1 second' WHERE token_hash=%s",
                      (token_hash(ticket['registrationToken']),))
        self.assert_status(self.signup(ticket), 401)

    def test_concurrent_signup_same_ticket_creates_one_member(self):
        ticket = self.assert_status(self.social(), 200)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.signup(ticket), range(2)))
        self.assertEqual(sorted(r.status_code for r in results), [201, 401])
        self.owners.extend(UUID(r.json()['user']['userId']) for r in results if r.status_code == 201)

    def test_concurrent_distinct_tickets_for_same_provider_subject(self):
        subject = uuid4().hex
        tickets = [self.assert_status(self.social(subject), 200) for _ in range(2)]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.signup, tickets))
        self.assertEqual(sorted(r.status_code for r in results), [201, 409])
        with connect_db() as c:
            rows = c.execute("SELECT user_id FROM public.auth_identities WHERE provider='GOOGLE' AND provider_subject=%s", (subject,)).fetchall()
        self.assertEqual(len(rows), 1); self.owners.append(rows[0]['user_id'])

    def test_access_refresh_lifetimes_and_only_token_hashes_are_stored(self):
        tokens, http = self.member()
        self.assertEqual(tokens['tokenType'], 'Bearer'); self.assertEqual(tokens['expiresIn'], 900)
        self.assertEqual(tokens['refreshExpiresIn'], 30 * 86400)
        with connect_db() as c:
            session = c.execute('SELECT * FROM public.auth_sessions WHERE access_token_hash=%s', (token_hash(tokens['accessToken']),)).fetchone()
            rt = c.execute('SELECT * FROM public.auth_refresh_tokens WHERE token_hash=%s', (token_hash(tokens['refreshToken']),)).fetchone()
        self.assertEqual(session['id'], rt['session_id'])
        for raw in (tokens['accessToken'], tokens['refreshToken']):
            self.assertNotIn(raw, repr(session)); self.assertNotIn(raw, repr(rt))
        self.assertEqual(http.get('/api/v1/me').headers['cache-control'], 'no-store')

    def test_access_expiry_refresh_rotation_and_logout_immediately_revoke(self):
        tokens, http = self.member()
        with self.admin() as c:
            c.execute("UPDATE public.auth_sessions SET access_expires_at=now()-interval '1 second' WHERE access_token_hash=%s",
                      (token_hash(tokens['accessToken']),))
        self.assert_status(http.get('/api/v1/me'), 401)
        new = self.assert_status(self.http.post('/api/v1/auth/refresh', json={'refreshToken': tokens['refreshToken']}), 200)
        self.assertNotEqual(tokens['accessToken'], new['accessToken']); self.assertNotEqual(tokens['refreshToken'], new['refreshToken'])
        authenticated = self.client(new)
        self.assert_status(authenticated.get('/api/v1/me'), 200)
        self.assert_status(authenticated.post('/api/v1/auth/logout'), 204)
        self.assert_status(authenticated.get('/api/v1/me'), 401)
        self.assert_status(self.http.post('/api/v1/auth/refresh', json={'refreshToken': new['refreshToken']}), 401)

    def test_logout_revokes_only_the_current_session(self):
        subject = uuid4().hex
        tokens, first = self.member(subject)
        second_tokens = self.assert_status(self.social(subject), 200)
        second = self.client(second_tokens)
        self.assertEqual(tokens['user']['userId'], second_tokens['user']['userId'])
        self.assert_status(first.post('/api/v1/auth/logout'), 204)
        denied = first.get('/api/v1/me')
        self.assert_status(denied, 401); self.assertEqual(denied.headers['www-authenticate'], 'Bearer')
        self.assert_status(second.get('/api/v1/me'), 200)

    def test_refresh_reuse_revokes_replacement_session_and_commits(self):
        tokens, http = self.member()
        refreshed = self.assert_status(self.http.post('/api/v1/auth/refresh', json={'refreshToken': tokens['refreshToken']}), 200)
        self.assert_status(http.get('/api/v1/me'), 401)
        replay = self.http.post('/api/v1/auth/refresh', json={'refreshToken': tokens['refreshToken']})
        self.assertEqual(self.assert_status(replay, 401)['errorCode'], 'REFRESH_TOKEN_REUSED')
        self.assert_status(self.client(refreshed).get('/api/v1/me'), 401)
        with connect_db() as c:
            self.assertEqual(c.execute('SELECT revoke_reason FROM public.auth_sessions WHERE access_token_hash=%s',
                                      (token_hash(refreshed['accessToken']),)).fetchone()['revoke_reason'], 'REFRESH_REUSE')

    def test_refresh_and_session_expiry_cannot_be_extended(self):
        tokens, http = self.member()
        with self.admin() as c:
            c.execute("UPDATE public.auth_refresh_tokens SET expires_at=now()-interval '1 second' WHERE token_hash=%s",
                      (token_hash(tokens['refreshToken']),))
        self.assert_status(self.http.post('/api/v1/auth/refresh', json={'refreshToken': tokens['refreshToken']}), 401)
        self.assert_status(http.get('/api/v1/me'), 200)
        with self.admin() as c:
            c.execute("UPDATE public.auth_sessions SET created_at=now()-interval '3 days',access_expires_at=now()-interval '2 days',"
                      "expires_at=now()-interval '1 day' WHERE access_token_hash=%s", (token_hash(tokens['accessToken']),))
        self.assert_status(http.get('/api/v1/me'), 401)
        self.assert_status(self.http.post('/api/v1/auth/refresh', json={'refreshToken': tokens['refreshToken']}), 401)
        guest_tokens, _ = self.guest()
        refreshed = self.assert_status(self.http.post('/api/v1/auth/refresh', json={'refreshToken': guest_tokens['refreshToken']}), 200)
        self.assertEqual(refreshed['refreshExpiresAt'], guest_tokens['refreshExpiresAt'])

    def test_existing_pending_provider_identity_completes_signup_without_new_user(self):
        subject = uuid4().hex
        with self.admin() as c:
            uid = c.execute("INSERT INTO public.users(nickname) VALUES('legacy pending fixture') RETURNING id").fetchone()['id']
            c.execute("INSERT INTO public.auth_identities(user_id,provider,provider_subject) VALUES(%s,'GOOGLE',%s)", (uid, subject))
        ticket = self.assert_status(self.social(subject), 200)
        tokens = self.assert_status(self.signup(ticket), 201)
        self.assertEqual(tokens['user']['userId'], str(uid)); self.owners.append(uid)

    def test_guest_cannot_promote_with_an_unbound_registration_ticket(self):
        ticket = self.assert_status(self.social(), 200)
        _, guest = self.guest()
        self.assert_status(self.signup(ticket, guest), 401)

    def test_auth_maintenance_dry_run_and_revocation_keep_guest_data(self):
        from manage_auth_sessions import maintain
        tokens, guest = self.guest(); file, _ = self.upload(guest)
        uid = UUID(tokens['user']['userId'])
        with self.admin() as c:
            c.execute("UPDATE public.users SET guest_expires_at=now()-interval '1 second' WHERE id=%s", (uid,))
            dry = maintain(c)
            self.assertTrue(dry['dryRun']); self.assertGreaterEqual(dry['sessionsToRevoke'], 1)
            self.assertIsNone(c.execute('SELECT revoked_at FROM public.auth_sessions WHERE user_id=%s', (uid,)).fetchone()['revoked_at'])
        with connect_db() as c:
            applied = maintain(c, apply=True)
            self.assertFalse(applied['dryRun'])
            with self.assertRaises(ValueError):
                from datetime import timedelta
                maintain(c, apply=True, purge_before=datetime.now(timezone.utc) - timedelta(days=31))
        with self.admin() as c:
            self.assertIsNotNone(c.execute('SELECT revoked_at FROM public.auth_sessions WHERE user_id=%s', (uid,)).fetchone()['revoked_at'])
            self.assertIsNotNone(c.execute('SELECT id FROM public.file_assets WHERE id=%s', (UUID(file['fileId']),)).fetchone())
            c.execute("UPDATE public.auth_sessions SET created_at=now()-interval '90 days',expires_at=now()-interval '60 days',"
                      "access_expires_at=now()-interval '60 days',revoked_at=now()-interval '45 days' WHERE user_id=%s", (uid,))
            c.execute("UPDATE public.auth_refresh_tokens r SET expires_at=now()-interval '60 days' FROM public.auth_sessions s WHERE s.id=r.session_id AND s.user_id=%s", (uid,))
            from datetime import timedelta
            cutoff = datetime.now(timezone.utc) - timedelta(days=31)
            self.assertGreaterEqual(maintain(c, purge_before=cutoff)['expiredAuthRows']['auth_sessions'], 1)
            maintain(c, apply=True, purge_before=cutoff)
            self.assertIsNone(c.execute('SELECT id FROM public.auth_sessions WHERE user_id=%s', (uid,)).fetchone())
            self.assertIsNotNone(c.execute('SELECT id FROM public.users WHERE id=%s', (uid,)).fetchone())
            self.assertIsNotNone(c.execute('SELECT id FROM public.file_assets WHERE id=%s', (UUID(file['fileId']),)).fetchone())
        self.assert_status(self.http.post('/api/v1/auth/guest', json={'timezone': 'not/a/timezone'}), 400)

    def test_concurrent_refresh_serializes_and_replay_revokes_family(self):
        tokens, _ = self.member()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.http.post('/api/v1/auth/refresh', json={'refreshToken': tokens['refreshToken']}), range(2)))
        self.assertEqual(sorted(r.status_code for r in results), [200, 401])
        replacement = next(r.json() for r in results if r.status_code == 200)
        self.assert_status(self.client(replacement).get('/api/v1/me'), 401)

    def test_disabled_and_deletion_requested_users_cannot_login_or_refresh(self):
        for status in ('DISABLED', 'DELETION_REQUESTED'):
            subject = uuid4().hex
            tokens, http = self.member(subject)
            with self.admin() as c:
                c.execute('UPDATE public.users SET status=%s WHERE id=%s', (status, UUID(tokens['user']['userId'])))
            self.assert_status(http.get('/api/v1/me'), 401)
            self.assert_status(self.social(subject), 401)
            self.assert_status(self.http.post('/api/v1/auth/refresh', json={'refreshToken': tokens['refreshToken']}), 401)

    def test_missing_bad_provider_and_shared_development_tokens_never_authorize(self):
        challenge = self.challenge()
        provider_token = self.signed_token(challenge, uuid4().hex)
        for headers in ({}, {'X-Study-Local': '1', 'X-Study-Token': 'shared-development-key'},
                        {'Authorization': 'Bearer ' + provider_token}, {'Authorization': 'Bearer ' + str(uuid4())}):
            with self.client(headers=headers) as http:
                for path in ('me', 'files', 'sessions', 'submissions', 'recalls', 'reviews', 'question-runs'):
                    self.assert_status(http.get('/api/v1/' + path), 401)
        self.assert_status(self.client(headers={'Authorization': 'Bearer bad'}).post('/api/v1/auth/attempts', json={'provider': 'GOOGLE'}), 401)
        for path in ('/dev/files', '/dev/sessions', '/dev/submissions', '/dev/recalls'):
            self.assertEqual(self.client(headers={'X-Study-Local': '1'}).get(path).status_code, 401)

    def test_guest_flag_is_respected_and_each_guest_is_independent(self):
        with patch.dict(os.environ, {'GUEST_LOGIN_ENABLED': 'false'}):
            self.assert_status(self.http.post('/api/v1/auth/guest', json={}), 403)
        one, g1 = self.guest(); two, g2 = self.guest()
        self.assertNotEqual(one['user']['userId'], two['user']['userId'])
        self.assertTrue(one['user']['isGuest']); self.assertFalse(one['user']['signupCompleted'])
        self.assertLessEqual(one['refreshExpiresIn'], 7 * 86400)
        self.assertGreater(one['refreshExpiresIn'], 7 * 86400 - 5)
        self.assertEqual(self.assert_status(g1.get('/api/v1/me'), 200)['userId'], one['user']['userId'])
        self.assertEqual(self.assert_status(g2.get('/api/v1/me'), 200)['userId'], two['user']['userId'])
        self.assert_status(self.http.post('/api/v1/auth/guest', json={'deviceId': 'shared-device'}), 400)

    def test_guest_cannot_be_assigned_an_operator_role_even_by_fixture_sql(self):
        tokens, _ = self.guest()
        with self.admin() as c:
            with self.assertRaises(psycopg.errors.CheckViolation):
                with c.transaction():
                    c.execute("UPDATE public.users SET role='OPERATOR' WHERE id=%s", (UUID(tokens['user']['userId']),))

    def test_four_accounts_upload_all_formats_and_same_request_keys_stay_independent(self):
        accounts = [self.member(), self.member(), self.guest(), self.guest()]
        upload_id, session_id, submit_id = uuid4(), uuid4(), uuid4()
        fids, sids, submissions = [], [], []
        for index, (tokens, http) in enumerate(accounts):
            kind = ('pdf', 'png', 'jpg', 'png')[index]
            file, raw = self.upload(http, kind, upload_id)
            session = self.session(http, session_id)
            self.assertEqual((session['timerStatus'], session['activeSeconds']), ('CREATED', 0))
            sub = self.submission(http, file, session, submit_id)
            self.assertEqual(http.get(file['contentUrl']).content, raw)
            listed = http.get('/api/v1/files')
            self.assertIn('no-store', listed.headers['cache-control'])
            self.assertEqual([f['fileId'] for f in listed.json()['items']], [file['fileId']])
            self.assertEqual([s['submissionId'] for s in http.get('/api/v1/submissions').json()['items']], [sub['submissionId']])
            fids.append(file['fileId']); sids.append(session['sessionId']); submissions.append(sub['submissionId'])
        self.assertEqual(len(set(fids)), 4); self.assertEqual(len(set(sids)), 4); self.assertEqual(len(set(submissions)), 4)

    def test_foreign_files_sessions_submissions_jobs_are_hidden_and_cannot_be_combined(self):
        _, a = self.member(); _, b = self.member(); _, guest = self.guest()
        file, _ = self.upload(a); sa = self.session(a); sub = self.submission(a, file, sa)
        job = self.assert_status(a.post('/api/v1/submissions/' + sub['submissionId'] + '/jobs',
                                      json={'clientRequestId': str(uuid4()), 'jobKind': 'TRANSCRIPTION'}), 200)
        for http in (b, guest):
            for path in ('/files/' + file['fileId'], file['contentUrl'].removeprefix('/api/v1'),
                         '/sessions/' + sa['sessionId'], '/sessions/' + sa['sessionId'] + '/detail',
                         '/submissions/' + sub['submissionId'], '/submissions/' + sub['submissionId'] + '/transcription',
                         '/submissions/' + sub['submissionId'] + '/result', '/submissions/' + sub['submissionId'] + '/status',
                         '/submissions/' + sub['submissionId'] + '/pages/1/image', '/jobs/' + job['jobId']):
                self.assert_status(http.get('/api/v1' + path), 404)
            self.assert_status(http.post('/api/v1/jobs/' + job['jobId'] + '/cancel'), 404)
            self.assert_status(http.post('/api/v1/sessions/' + sa['sessionId'] + '/start'), 404)
            self.assert_status(http.post('/api/v1/submissions/' + sub['submissionId'] + '/evaluate'), 404)
            self.assert_status(http.post('/api/v1/submissions/' + sub['submissionId'] + '/transcription/confirm',
                                        json={'version': 1, 'edits': [], 'answers': []}), 404)
            ownfile, _ = self.upload(http); ownsession = self.session(http)
            for session, asset in ((ownsession, file), (sa, ownfile)):
                body = {'clientRequestId': str(uuid4()), 'sessionId': session['sessionId'], 'type': 'MIXED',
                        'inputMethod': 'GALLERY', 'fileIds': [asset['fileId']]}
                self.assert_status(http.post('/api/v1/submissions', json=body), 404)
                self.assert_status(http.post('/api/v1/submissions', json={**body, 'ownerId': str(uuid4())}), 400)
            self.assertNotIn(file['fileId'], http.get('/api/v1/files?ownerId=' + str(self.owners[0])).text)

    def test_guest_promotion_keeps_id_records_and_revokes_old_guest_session(self):
        tokens, guest = self.guest(); file, raw = self.upload(guest); sub = self.submission(guest, file)
        ticket = self.assert_status(self.social(http=guest), 200)
        self.assert_status(self.signup(ticket), 401)
        _, other = self.guest(); self.assert_status(self.signup(ticket, other), 401)
        promoted = self.assert_status(self.signup(ticket, guest), 201)
        self.assertEqual(promoted['user']['userId'], tokens['user']['userId']); self.assertFalse(promoted['user']['isGuest'])
        self.assert_status(guest.get('/api/v1/me'), 401)
        member = self.client(promoted)
        self.assertEqual(member.get(file['contentUrl']).content, raw)
        self.assert_status(member.get('/api/v1/submissions/' + sub['submissionId']), 200)
        self.assert_status(self.http.post('/api/v1/auth/refresh', json={'refreshToken': tokens['refreshToken']}), 401)

    def test_existing_member_login_does_not_merge_guest_data(self):
        subject = uuid4().hex
        member, _ = self.member(subject); guest_tokens, guest = self.guest()
        file, _ = self.upload(guest)
        logged = self.assert_status(self.social(subject, http=guest), 200)
        self.assertEqual(logged['user']['userId'], member['user']['userId'])
        self.assertNotEqual(logged['user']['userId'], guest_tokens['user']['userId'])
        self.assert_status(self.client(logged).get(file['contentUrl']), 404)
        self.assert_status(guest.get(file['contentUrl']), 200)

    def test_guest_expiry_blocks_access_and_refresh_without_deleting_data(self):
        tokens, guest = self.guest(); file, _ = self.upload(guest)
        with self.admin() as c:
            c.execute("UPDATE public.users SET guest_expires_at=now()-interval '1 second' WHERE id=%s", (UUID(tokens['user']['userId']),))
        self.assert_status(guest.get('/api/v1/me'), 401)
        self.assert_status(self.http.post('/api/v1/auth/refresh', json={'refreshToken': tokens['refreshToken']}), 401)
        with self.admin() as c:
            self.assertIsNotNone(c.execute('SELECT id FROM public.file_assets WHERE id=%s', (UUID(file['fileId']),)).fetchone())

    def test_guest_creation_and_parallel_upload_quotas_are_atomic(self):
        with patch.dict(os.environ, {'GUEST_CREATIONS_PER_HOUR_IP': '1'}), TestClient(
                app, base_url='http://127.0.0.1:8000', client=('127.0.0.123', 5000)) as quota_http:
            first = self.assert_status(quota_http.post('/api/v1/auth/guest', json={}), 201)
            self.owners.append(UUID(first['user']['userId']))
            self.assert_status(quota_http.post('/api/v1/auth/guest', json={}), 429)
        _, guest = self.guest()
        content, mime = self.content()
        def upload(_):
            return guest.post('/api/v1/files', files={'file': ('a.png', content, mime)}, data={'clientUploadId': str(uuid4())})
        with patch.dict(os.environ, {'GUEST_UPLOADS_PER_DAY': '1'}), ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(upload, range(2)))
        self.assertEqual(sorted(r.status_code for r in results), [200, 429])
        self.assertEqual(len(guest.get('/api/v1/files').json()['items']), 1)

    def test_guest_upload_bytes_and_ai_quota_respect_idempotency(self):
        _, guest = self.guest()
        content, mime = self.content()
        with patch.dict(os.environ, {'GUEST_UPLOAD_BYTES_PER_DAY': '1'}):
            self.assert_status(guest.post('/api/v1/files', files={'file': ('a.png', content, mime)}, data={'clientUploadId': str(uuid4())}), 429)
        upload_id = uuid4()
        with patch.dict(os.environ, {'GUEST_UPLOADS_PER_DAY': '1'}):
            file, _ = self.upload(guest, request_id=upload_id)
            again, _ = self.upload(guest, request_id=upload_id)
            self.assertEqual(file['fileId'], again['fileId'])
        first = self.submission(guest, file); second = self.submission(guest, file)
        request_id = str(uuid4())
        with patch.dict(os.environ, {'GUEST_AI_REQUESTS_PER_DAY': '1', 'AI_WORKER_ENABLED': 'true', 'AI_MOCK': '1'}):
            path = '/api/v1/submissions/' + first['submissionId'] + '/evaluate'
            self.assert_status(guest.post(path, json={'clientRequestId': request_id}), 202)
            self.assert_status(guest.post(path, json={'clientRequestId': request_id}), 202)
            self.assert_status(guest.post('/api/v1/submissions/' + second['submissionId'] + '/evaluate'), 429)

    def test_worker_transcription_confirmation_results_images_and_aggregates_for_four_accounts(self):
        accounts = [self.member(), self.member(), self.guest(), self.guest()]
        repo=Path(os.environ.get('TEST_AI_REPO',str(ROOT/'ai_model')))
        adapter = load_adapter(repo); mock = adapter.make_client(mock=True)
        settings = WorkerSettings(True, repo, True, '', feedback_enabled=True)
        submissions = []
        with patch.dict(os.environ, {'AI_WORKER_ENABLED': 'true', 'AI_MOCK': '1'}):
            for index, (_, http) in enumerate(accounts):
                sub = self.submission(http, kind='pdf' if index % 2 == 0 else 'jpg'); submissions.append(sub)
                queued = self.assert_status(http.post('/api/v1/submissions/' + sub['submissionId'] + '/evaluate',
                                           json={'clientRequestId': 'a1f2d300-0000-4000-8000-000000000001'}), 202)
                self.assertTrue(run_once(settings, adapter, mock, use_heartbeat=False))
                url = '/api/v1/submissions/' + sub['submissionId']
                self.assertEqual(http.get(url + '/status').json()['status'], 'WAITING_CONFIRM')
                tr = self.assert_status(http.get(url + '/transcription'), 200)
                for page in tr['pages']:
                    self.assert_status(http.get(page['imageUrl']), 200)
                    for _, foreign in accounts:
                        if foreign is not http:
                            self.assert_status(foreign.get(page['imageUrl']), 404)
                confirmed = self.assert_status(http.post(url + '/transcription/confirm', json={'version': 1, 'edits': [], 'answers': []}), 202)
                for _, foreign in accounts:
                    if foreign is not http:
                        self.assert_status(foreign.get('/api/v1/jobs/' + confirmed['jobId']), 404)
                self.assertTrue(run_once(settings, adapter, mock, use_heartbeat=False))
                result = self.assert_status(http.get(url + '/result'), 200)
                self.assertEqual(result['status'], 'COMPLETED')
                self.assertEqual(result['items'][0]['result']['evaluation']['scoreScale'], 'LEVEL_3')
                self.assertEqual(result['reward']['status'], 'NOT_APPLIED')
                for _, foreign in accounts:
                    if foreign is not http:
                        self.assert_status(foreign.get(url + '/result'), 404)
        dates = [datetime.fromisoformat(s['submittedAt']).astimezone(ZoneInfo('Asia/Seoul')).date() for s in submissions]
        query = f'?startDate={min(dates).isoformat()}&endDate={max(dates).isoformat()}'
        for (_, http), sub in zip(accounts, submissions):
            stats = self.assert_status(http.get('/api/v1/statistics' + query), 200)
            self.assertEqual(stats['totals']['submissionCount'], 1); self.assertEqual(stats['totals']['evaluationCount'], 1)
            calendar = self.assert_status(http.get('/api/v1/calendar' + query), 200)
            self.assertEqual(sum(day['submissionCount'] for day in calendar['items']), 1)
            history = self.assert_status(http.get('/api/v1/history' + query), 200)
            self.assertIn(sub['submissionId'], json.dumps(history))
            for foreign in submissions:
                if foreign is not sub:
                    self.assertNotIn(foreign['submissionId'], json.dumps(history))
            foreign_index = (submissions.index(sub) + 1) % len(accounts)
            foreign_tr = accounts[foreign_index][1].get('/api/v1/submissions/' + submissions[foreign_index]['submissionId'] + '/transcription').json()
            self.assert_status(http.post('/api/v1/submissions/' + sub['submissionId'] + '/jobs', json={
                'clientRequestId': str(uuid4()), 'jobKind': 'EVALUATION', 'transcriptionId': foreign_tr['transcriptionId']}), 404)
        with self.admin() as c:
            for tokens, _ in accounts:
                owner = UUID(tokens['user']['userId'])
                rows = c.execute('SELECT j.owner_id AS job_owner,t.owner_id AS transcription_owner,e.owner_id AS result_owner '
                                 'FROM public.processing_jobs j JOIN public.evaluation_results e ON e.job_id=j.id '
                                 'JOIN public.transcriptions t ON t.id=e.transcription_id WHERE j.owner_id=%s', (owner,)).fetchall()
                self.assertTrue(rows); self.assertTrue(all(set(row.values()) == {owner} for row in rows))

    def test_worker_helpers_do_not_complete_foreign_jobs_or_accept_wrong_leases(self):
        from processing_storage import activate_job, claim_job, finish_job, locked_job, store_transcription
        a_tokens, a = self.member(); b_tokens, _ = self.member()
        a_owner, b_owner = UUID(a_tokens['user']['userId']), UUID(b_tokens['user']['userId'])
        sub = self.submission(a)
        job = self.assert_status(a.post('/api/v1/submissions/' + sub['submissionId'] + '/jobs',
                                json={'clientRequestId': str(uuid4()), 'jobKind': 'TRANSCRIPTION'}), 200)
        jid = UUID(job['jobId'])
        with connect_db() as c:
            activate_job(c, a_owner, jid); lease = claim_job(c, a_owner, jid)
            for action in (lambda: activate_job(c, b_owner, jid), lambda: claim_job(c, b_owner, jid),
                           lambda: store_transcription(c, b_owner, jid, lease['lease_token'], 'TEST', {})):
                with self.assertRaises(HTTPException) as error:
                    action()
                self.assertEqual(error.exception.status_code, 404)
            with c.transaction():
                finish_job(c, jid, owner=b_owner)
            self.assertEqual(c.execute('SELECT status FROM public.processing_jobs WHERE id=%s', (jid,)).fetchone()['status'], 'RUNNING')
            with self.assertRaises(HTTPException) as error:
                with c.transaction():
                    locked_job(c, a_owner, jid, uuid4(), 'TRANSCRIPTION')
            self.assertEqual(error.exception.status_code, 409)
            with c.transaction():
                locked_job(c, a_owner, jid, lease['lease_token'], 'TRANSCRIPTION')
                finish_job(c, jid, owner=a_owner)

    def test_recalls_reviews_and_question_answers_are_owner_scoped(self):
        from import_questions import QuestionImport, import_question
        accounts = [self.member(), self.member(), self.guest(), self.guest()]
        question = {'sourceKey': 'account-test:' + uuid4().hex, 'sourceType': 'TEST_FIXTURE', 'format': 'INTEGER',
                    'unitCode': 'MATH-2022-CM1-POLY', 'prompt': '[fixture] 2+3', 'correctAnswer': '5'}
        with self.admin() as c, c.transaction():
            vid = import_question(c, QuestionImport.model_validate(question))
            qid = c.execute('SELECT question_id FROM public.question_versions WHERE id=%s', (vid,)).fetchone()['question_id']
            c.execute("UPDATE public.questions SET status='ACTIVE' WHERE id=%s", (qid,))
            concept = c.execute("SELECT id FROM public.concepts ORDER BY code LIMIT 1").fetchone()['id']
        recalls, reviews, runs = [], [], []
        for tokens, http in accounts:
            owner = UUID(tokens['user']['userId']); sub = self.submission(http)
            with self.admin() as c:
                recall = c.execute('INSERT INTO public.recall_attempts(owner_id,submission_id,client_request_id) '
                                   'VALUES(%s,%s,%s) RETURNING id', (owner, UUID(sub['submissionId']), uuid4())).fetchone()['id']
                c.execute("INSERT INTO public.recall_answers(owner_id,recall_id,question_no,question_text) VALUES(%s,%s,1,'fixture question')", (owner, recall))
                review = c.execute("INSERT INTO public.review_tasks(owner_id,concept_id,policy_version,stage_index,due_at) VALUES(%s,%s,'TEST_ONLY',0,now()) RETURNING id", (owner, concept)).fetchone()['id']
            run = self.assert_status(http.post('/api/v1/question-runs', json={'clientRequestId': 'a1f2d300-0000-4000-8000-000000000002', 'questionIds': [str(qid)]}), 200)
            recalls.append(str(recall)); reviews.append(str(review)); runs.append(run)
        for index, (_, http) in enumerate(accounts):
            self.assertEqual([x['recallId'] for x in http.get('/api/v1/recalls').json()['items']], [recalls[index]])
            self.assertEqual([x['reviewId'] for x in http.get('/api/v1/reviews').json()['items']], [reviews[index]])
            for other in range(4):
                if index == other:
                    continue
                self.assert_status(http.get('/api/v1/recalls/' + recalls[other]), 404)
                self.assert_status(http.post('/api/v1/recalls/' + recalls[other] + '/answers', json={'answers': [{'questionNo': 1, 'answer': 'a'}]}), 404)
                self.assert_status(http.get('/api/v1/question-runs/' + runs[other]['runId']), 404)
                self.assert_status(http.post('/api/v1/question-runs/' + runs[other]['runId'] + '/answers', json={'answers': [{'itemId': runs[other]['items'][0]['itemId'], 'answer': '5'}]}), 404)
            self.assert_status(http.post('/api/v1/recalls/' + recalls[index] + '/answers', json={'answers': [{'questionNo': 1, 'answer': 'my answer'}]}), 200)
            self.assert_status(http.post('/api/v1/question-runs/' + runs[index]['runId'] + '/answers', json={'answers': [{'itemId': runs[index]['items'][0]['itemId'], 'answer': '5'}]}), 200)

    def test_database_role_cannot_change_role_or_delete_auth_or_learning_data(self):
        with connect_db() as c:
            for statement in ("UPDATE public.users SET role='OPERATOR'", "UPDATE public.users SET age_group='AGE_14_PLUS'",
                              'DELETE FROM public.users', 'DELETE FROM public.auth_sessions',
                              'TRUNCATE public.auth_refresh_tokens', 'CREATE TABLE public.not_allowed(id int)',
                              'UPDATE public.file_assets SET owner_id=gen_random_uuid()',
                              'UPDATE public.evaluation_results SET score_value=5'):
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    with c.transaction():
                        c.execute(statement)

    def test_authorization_cors_and_no_legacy_header_requirement(self):
        tokens, http = self.member()
        for enabled in ('false', 'true'):
            with patch.dict(os.environ, {'LOCAL_STUDY_ENABLED': enabled}):
                self.assert_status(http.get('/api/v1/me'), 200)
        preflight = self.http.options('/api/v1/files', headers={'Origin': 'http://localhost:5173',
                                     'Access-Control-Request-Method': 'POST', 'Access-Control-Request-Headers': 'authorization,content-type'})
        self.assertEqual(preflight.status_code, 200)
        self.assertEqual(preflight.headers['access-control-allow-origin'], 'http://localhost:5173')
        with patch.dict(os.environ, {'LOCAL_STUDY_ENABLED': 'false', 'AUTH_DEV_ROUTES_ENABLED': 'false'}):
            self.assertEqual(self.http.get('/dev/files').status_code, 404)
            self.assertEqual(self.http.get('/dev/auth/providers').status_code, 404)


if __name__ == '__main__':
    unittest.main()
