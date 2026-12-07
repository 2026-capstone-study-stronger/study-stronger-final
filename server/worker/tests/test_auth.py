"""Offline signature/claims and HTTP boundary tests using an ephemeral RSA key."""
import os
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from auth_verifier import (
    AuthConfigurationError, InvalidIdentityToken, Provider, verify_identity_token,
)
from main import app


class AuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        self.env = patch.dict(os.environ, {
            'GOOGLE_CLIENT_IDS': 'google-web-client,google-native-client',
            'KAKAO_CLIENT_IDS': 'kakao-native-key', 'AUTH_DEV_ROUTES_ENABLED': 'true', 'STUDY_ACCESS_MODE': 'local',
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.key_lookup = patch('auth_verifier.key_client')
        self.lookup = self.key_lookup.start()
        self.addCleanup(self.key_lookup.stop)
        self.lookup.return_value.get_signing_key_from_jwt.return_value = SimpleNamespace(
            key=self.key.public_key())
        self.client = TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1',5000))

    def claims(self, provider=Provider.GOOGLE):
        now = int(time.time())
        return {'iss': 'https://accounts.google.com' if provider == Provider.GOOGLE
                else 'https://kauth.kakao.com',
                'aud': 'google-web-client' if provider == Provider.GOOGLE else 'kakao-native-key',
                'sub': 'member-123', 'iat': now - 10, 'exp': now + 300}

    def token(self, claims=None, headers=None):
        return jwt.encode(self.claims() if claims is None else claims, self.key,
                          algorithm='RS256', headers={'kid': 'test-key', **(headers or {})})

    def test_google_and_kakao_valid_signatures(self):
        for provider in Provider:
            with self.subTest(provider=provider):
                identity = verify_identity_token(provider, self.token(self.claims(provider)))
                self.assertEqual(identity.provider, provider)
                self.assertEqual(identity.subject, 'member-123')
                self.assertFalse(identity.nonce_checked)

    def test_google_legacy_issuer_and_owned_native_authorized_party(self):
        claims = self.claims()
        claims.update(iss='accounts.google.com', azp='google-native-client')
        self.assertEqual(verify_identity_token(Provider.GOOGLE, self.token(claims)).subject, 'member-123')

    def test_invalid_claims_rejected(self):
        now = int(time.time())
        bad_values = [
            {'iss': 'https://attacker.example'}, {'aud': 'another-app'},
            {'aud': ['google-web-client', 'another-app']}, {'azp': 'another-app'},
            {'exp': now - 1}, {'iat': now + 60}, {'nbf': now + 60},
            {'exp': 10**30}, {'exp': str(now + 300)}, {'iat': True},
            {'sub': 123}, {'sub': ''}, {'sub': ' '}, {'sub': 'x' * 257},
        ]
        for values in bad_values:
            with self.subTest(values=values):
                claims = self.claims()
                claims.update(values)
                with self.assertRaises(InvalidIdentityToken):
                    verify_identity_token(Provider.GOOGLE, self.token(claims))
        for required in ('iss', 'aud', 'sub', 'iat', 'exp'):
            with self.subTest(missing=required):
                claims = self.claims()
                del claims[required]
                with self.assertRaises(InvalidIdentityToken):
                    verify_identity_token(Provider.GOOGLE, self.token(claims))

    def test_invalid_signature_rejected(self):
        other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        token = jwt.encode(self.claims(), other_key, algorithm='RS256', headers={'kid': 'test-key'})
        with self.assertRaises(InvalidIdentityToken):
            verify_identity_token(Provider.GOOGLE, token)

    def test_unsafe_algorithms_and_malformed_tokens_rejected_before_key_fetch(self):
        tokens = [jwt.encode(self.claims(), key='', algorithm='none', headers={'kid': 'test-key'}),
                  jwt.encode(self.claims(), key='x' * 32, algorithm='HS256', headers={'kid': 'test-key'}),
                  jwt.encode(self.claims(), self.key, algorithm='RS256'), 'not-a-token', 'x' * 16385]
        for token in tokens:
            with self.subTest(token_length=len(token)):
                with self.assertRaises(InvalidIdentityToken):
                    verify_identity_token(Provider.GOOGLE, token)
        self.lookup.assert_not_called()

    def test_nonce_checked_only_against_explicit_expected_value(self):
        claims = self.claims()
        claims['nonce'] = 'server-challenge'
        self.assertTrue(verify_identity_token(Provider.GOOGLE, self.token(claims), 'server-challenge').nonce_checked)
        for claims_to_use, expected in [(claims, 'wrong'), (self.claims(), 'server-challenge'), (claims, '')]:
            with self.subTest(expected=expected):
                with self.assertRaises(InvalidIdentityToken):
                    verify_identity_token(Provider.GOOGLE, self.token(claims_to_use), expected)

    def test_cross_provider_token_rejected(self):
        with self.assertRaises(InvalidIdentityToken):
            verify_identity_token(Provider.KAKAO, self.token())

    def test_unknown_key_and_network_error_have_distinct_http_status(self):
        cases = [(jwt.PyJWKClientError('unknown key'), 401),
                 (jwt.PyJWKClientConnectionError('network details'), 503)]
        token = self.token()
        for error, expected_status in cases:
            with self.subTest(error=type(error).__name__):
                self.lookup.return_value.get_signing_key_from_jwt.side_effect = error
                response = self.client.post('/dev/auth/verify', json={'provider': 'GOOGLE', 'idToken': token})
                self.assertEqual(response.status_code, expected_status)
                self.assertNotIn(token, response.text)
                self.assertNotIn('network details', response.text)

    def test_config_required_and_development_route_disabled_by_default(self):
        with patch.dict(os.environ, {'GOOGLE_CLIENT_IDS': ''}):
            with self.assertRaises(AuthConfigurationError):
                verify_identity_token(Provider.GOOGLE, self.token())
            response = self.client.post('/dev/auth/verify', json={'provider': 'GOOGLE', 'idToken': self.token()})
            self.assertEqual(response.status_code, 503)
        with patch.dict(os.environ, {'AUTH_DEV_ROUTES_ENABLED': ''}):
            response = self.client.post('/dev/auth/verify', json={'provider': 'GOOGLE', 'idToken': self.token()})
            self.assertEqual(response.status_code, 404)

    def test_readiness_returns_no_client_values(self):
        response = self.client.get('/dev/auth/providers')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(all(item['configured'] for item in response.json()['items']))
        self.assertNotIn('google-web-client', response.text)
        self.assertNotIn('kakao-native-key', response.text)

    def test_token_errors_and_validation_never_echo_input(self):
        token = self.token()
        requests = [
            ({'provider': 'OTHER', 'idToken': token}, 422),
            ({'provider': 'GOOGLE', 'idToken': token, 'userId': token}, 422),
            ({'provider': 'GOOGLE', 'idToken': token * 40}, 422),
            ({'provider': 'GOOGLE', 'idToken': token, 'expectedNonce': 'wrong'}, 401),
        ]
        for body, status in requests:
            with self.subTest(status=status, keys=list(body)):
                response = self.client.post('/dev/auth/verify', json=body)
                self.assertEqual(response.status_code, status)
                self.assertNotIn(token, response.text)
                self.assertEqual(set(response.json()), {'errorCode', 'message'})
        response = self.client.post('/dev/auth/verify', content=token, headers={'content-type': 'application/json'})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn(token, response.text)

    def test_verification_does_not_touch_database_or_issue_session(self):
        token = self.token(headers={'jku': 'https://attacker.example/jwks'})
        with patch('database.psycopg.connect', side_effect=AssertionError('DB access forbidden')) as connect:
            response = self.client.post('/dev/auth/verify', json={'provider': 'GOOGLE', 'idToken': token})
            connect.assert_not_called()
        self.lookup.assert_called_once_with(Provider.GOOGLE)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['scope'], 'ID_TOKEN_VERIFICATION_ONLY')
        self.assertNotIn(token, response.text)
        self.assertNotIn('userId', response.json())
        self.assertNotIn('accessToken', response.json())
        self.assertFalse(response.cookies)


if __name__ == '__main__':
    unittest.main()
