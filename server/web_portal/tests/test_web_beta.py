import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
import psycopg

from database import connect_db
from main import app as learner_app
from manage_web_beta import disable_account, issue_invite
from service_auth import token_hash
import web_beta

ORIGIN = 'https://beta.example.test'
PASSWORD = 'synthetic study password'


@unittest.skipUnless(os.environ.get('RUN_ACCOUNT_DB_TESTS') == '1', 'requires disposable account DB')
class WebBetaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ['DB_HOST'].startswith('/tmp/study-auth-tests-'):
            raise RuntimeError('Web beta tests require a disposable database')
        temp = cls.enterClassContext(TemporaryDirectory())
        key_file = Path(temp) / 'key'
        key_file.write_text('12' * 32)
        cls.enterClassContext(patch.dict(os.environ, WEB_BETA_ORIGIN=ORIGIN, WEB_BETA_KEY_FILE=str(key_file)))
        web_beta.settings.cache_clear()
        cls.addClassCleanup(web_beta.settings.cache_clear)

    def browser(self, peer='192.0.2.100'):
        return TestClient(web_beta.app, base_url=ORIGIN, client=('127.0.0.1', 50000),
                          headers={'Origin': ORIGIN, 'X-Study-Beta-Peer': peer})

    def admin(self):
        return psycopg.connect(os.environ['TEST_ADMIN_DSN'])

    def signup_payload(self, **overrides):
        with self.admin() as admin:
            code, _ = issue_invite(admin, 1)
        return {
            'username': 'beta_' + uuid4().hex[:12],
            'password': PASSWORD, 'nickname': '웹 테스트',
            'inviteCode': code, 'noticeVersion': web_beta.NOTICE_VERSION, 'accepted': True,
            **overrides,
        }

    def api_auth(self, browser, method='GET'):
        return browser.get('/_authorize/api', headers={'X-Forwarded-Method': method})

    def learner(self, browser):
        authorization = self.api_auth(browser).headers['Authorization']
        return TestClient(learner_app, base_url='http://127.0.0.1:8000',
                          headers={'Authorization': authorization})

    def test_signup_creates_private_member_and_single_use_invite(self):
        payload = self.signup_payload()
        with self.browser() as browser:
            self.assertFalse(browser.get('/beta-auth/session').json()['authenticated'])
            self.assertEqual(self.api_auth(browser).status_code, 401)
            self.assertEqual(browser.get('/_authorize/app', follow_redirects=False).headers['Location'], '/')
            response = browser.post('/beta-auth/signup', json=payload)
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.json(), {'authenticated': True})
            cookie = response.headers['Set-Cookie']
            for attribute in ('__Host-study_beta=', 'Secure', 'HttpOnly', 'SameSite=strict', 'Path=/'):
                self.assertIn(attribute, cookie)
            self.assertNotIn('Domain=', cookie)
            self.assertEqual(browser.get('/_authorize/app').status_code, 204)
            self.assertTrue(browser.get('/beta-auth/session').json()['authenticated'])
            with self.learner(browser) as learner:
                user = learner.get('/api/v1/me').json()
                self.assertEqual(user['nickname'], payload['nickname'])
                self.assertTrue(user['signupCompleted'])
                self.assertFalse(user['isGuest'])
                opaque_cookie = browser.cookies.get(web_beta.COOKIE_NAME)
                self.assertEqual(learner.get('/api/v1/me', headers={
                    'Authorization': 'Bearer ' + opaque_cookie,
                }).status_code, 401)
            response = browser.post('/beta-auth/signup', json={**payload, 'username': payload['username'] + 'b'})
            self.assertEqual((response.status_code, response.json()['errorCode']), (403, 'INVITE_UNAVAILABLE'))

        with self.admin() as admin:
            digest, redeemed, consent, hashed_password = admin.execute(
                'SELECT i.code_hash,i.redeemed_by,c.notice_version,w.password_hash '
                'FROM public.web_beta_invites i JOIN public.web_beta_credentials w ON w.user_id=i.redeemed_by '
                "JOIN public.user_consents c ON c.user_id=w.user_id AND c.purpose_code='WEB_BETA_NOTICE' "
                'WHERE w.username=%s', (payload['username'],),
            ).fetchone()
        self.assertEqual(digest, token_hash(payload['inviteCode']))
        self.assertEqual(str(redeemed), user['userId'])
        self.assertEqual(consent, web_beta.NOTICE_VERSION)
        self.assertTrue(hashed_password.startswith('$argon2id$'))
        self.assertNotIn(PASSWORD, hashed_password)

    def test_revoke_and_expire_invites(self):
        with self.browser() as browser:
            for reason in ('revoked', 'expired'):
                payload = self.signup_payload()
                with self.admin() as admin:
                    if reason == 'revoked':
                        admin.execute('UPDATE public.web_beta_invites SET revoked_at=clock_timestamp() WHERE code_hash=%s',
                                      (token_hash(payload['inviteCode']),))
                    else:
                        admin.execute("UPDATE public.web_beta_invites SET created_at=now()-interval '2 hour', "
                                      "expires_at=now()-interval '1 hour' WHERE code_hash=%s",
                                      (token_hash(payload['inviteCode']),))
                response = browser.post('/beta-auth/signup', json=payload)
                self.assertEqual((response.status_code, response.json()['errorCode']), (403, 'INVITE_UNAVAILABLE'))

    def test_username_conflict_rolls_back_invite(self):
        first = self.signup_payload()
        second = self.signup_payload(username=first['username'].upper())
        with self.browser() as browser:
            self.assertEqual(browser.post('/beta-auth/signup', json=first).status_code, 201)
            self.assertEqual(browser.post('/beta-auth/signup', json=second).status_code, 409)
            self.assertEqual(browser.post('/beta-auth/signup', json={
                **second, 'username': first['username'] + 'b',
            }).status_code, 201)

    def test_parallel_signup_redeems_exactly_once(self):
        payload = self.signup_payload()

        def attempt(suffix):
            with self.browser() as browser:
                return browser.post('/beta-auth/signup', json={
                    **payload, 'username': payload['username'] + suffix,
                }).status_code

        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(sorted(workers.map(attempt, ('x', 'y'))), [201, 403])

    def test_origin_body_and_notice_are_checked(self):
        payload = self.signup_payload()
        with self.browser() as browser:
            self.assertEqual(browser.post('/beta-auth/signup', json=payload, headers={
                'Origin': 'https://other.example.test',
            }).status_code, 403)
            bad_notice = browser.post('/beta-auth/signup', json={**payload, 'noticeVersion': 'previous'})
            self.assertEqual(bad_notice.json()['errorCode'], 'NOTICE_REQUIRED')
            self.assertEqual(browser.post('/beta-auth/signup', content=b' ' * 8193, headers={
                'Content-Type': 'application/json',
            }).status_code, 413)
            response = browser.post('/beta-auth/signup', json={**payload, 'password': 'short'})
            self.assertEqual(response.status_code, 400)
            self.assertNotIn(payload['inviteCode'], response.text)
            self.assertEqual(browser.post('/beta-auth/signup', json=payload).status_code, 201)
            with TestClient(web_beta.app, base_url=ORIGIN, cookies=browser.cookies) as no_origin:
                self.assertEqual(no_origin.post('/beta-auth/logout').status_code, 403)
                self.assertEqual(self.api_auth(no_origin, 'PATCH').status_code, 403)
            self.assertEqual(self.api_auth(browser, 'PATCH').status_code, 204)

    def test_logout_expiry_and_disable_revoke_api_access(self):
        payload = self.signup_payload()
        login = {'username': payload['username'].upper(), 'password': PASSWORD}
        with self.browser() as browser, self.browser() as old_tab:
            self.assertEqual(browser.post('/beta-auth/signup', json=payload).status_code, 201)
            old_tab.cookies.update(browser.cookies)
            with self.learner(browser) as learner:
                self.assertEqual(browser.post('/beta-auth/logout').status_code, 204)
                self.assertEqual(learner.get('/api/v1/me').status_code, 401)
                self.assertEqual(self.api_auth(old_tab).status_code, 401)
            self.assertEqual(browser.post('/beta-auth/login', json=login).status_code, 200)
            access_hash = token_hash(self.api_auth(browser).headers['Authorization'].split()[1])
            with self.admin() as admin:
                admin.execute("UPDATE public.auth_sessions SET created_at=now()-interval '2 hour', "
                              "access_expires_at=now()-interval '1 hour',expires_at=now()-interval '1 hour' "
                              'WHERE access_token_hash=%s', (access_hash,))
            self.assertEqual(self.api_auth(browser).status_code, 401)
            self.assertEqual(browser.post('/beta-auth/login', json=login).status_code, 200)
            with self.admin() as admin:
                self.assertTrue(disable_account(admin, payload['username']))
            self.assertEqual(self.api_auth(browser).status_code, 401)
            self.assertEqual(browser.post('/beta-auth/login', json=login).status_code, 401)

    def test_failed_password_attempts_are_rate_limited(self):
        username = 'missing_' + uuid4().hex[:12]
        payload = {'username': username, 'password': PASSWORD}
        with self.browser('192.0.2.123') as browser:
            for _ in range(12):
                response = browser.post('/beta-auth/login', json=payload)
                self.assertEqual((response.status_code, response.json()['errorCode']), (401, 'INVALID_LOGIN'))
            response = browser.post('/beta-auth/login', json=payload)
            self.assertEqual((response.status_code, response.json()['errorCode']), (429, 'AUTH_RATE_LIMIT'))
            self.assertIn('Retry-After', response.headers)

    def test_two_web_members_cannot_read_each_others_learning_sessions(self):
        with self.browser() as first, self.browser() as second:
            for browser in (first, second):
                self.assertEqual(browser.post('/beta-auth/signup', json=self.signup_payload()).status_code, 201)
            with self.learner(first) as owner, self.learner(second) as other:
                subject = owner.get('/api/v1/subjects').json()['items'][0]['subjectId']
                response = owner.post('/api/v1/sessions', json={
                    'clientRequestId': str(uuid4()), 'subjectId': subject,
                })
                self.assertEqual(response.status_code, 200)
                session_path = '/api/v1/sessions/' + response.json()['sessionId']
                self.assertEqual(owner.get(session_path).status_code, 200)
                self.assertEqual(other.get(session_path).status_code, 404)

    def test_app_role_cannot_issue_invites(self):
        with connect_db() as connection, self.assertRaises(psycopg.errors.InsufficientPrivilege):
            issue_invite(connection, 1)
