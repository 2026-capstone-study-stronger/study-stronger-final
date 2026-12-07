"""HTTP 계약 경계 테스트. 실제 PostgreSQL 검증을 대체하지 않는다."""

from collections import deque
from contextlib import nullcontext
import unittest
import os
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient

from main import app

SUBJECT_ID = UUID('00000000-0000-4000-8000-000000000001')
UNIT_ID = UUID('00000000-0000-4000-8000-000000000002')


class Rows:
    def __init__(self, data):
        self.data = data

    def fetchone(self):
        return self.data

    def fetchall(self):
        return self.data


class Connection:
    def __init__(self, results):
        self.results = deque(results)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def transaction(self):
        return nullcontext()

    def execute(self, query, params=None):
        if query.startswith('SET TRANSACTION'):
            return Rows(None)
        return Rows(self.results.popleft())


class CatalogTests(unittest.TestCase):
    def setUp(self):
        flags=patch.dict(os.environ, {'LOCAL_STUDY_ENABLED':'true','STUDY_ACCESS_MODE':'local'})
        flags.start();self.addCleanup(flags.stop)
        self.client = TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1',5000), headers={'X-Study-Local':'1'})
        self.addCleanup(self.client.close)

    def test_invalid_uuid_is_rejected_before_database_access(self):
        with patch('catalog.connect_db') as connect:
            response = self.client.get('/dev/catalog/subjects/MATH/units')
        self.assertEqual(response.status_code, 422)
        connect.assert_not_called()

    def test_unregistered_curriculum_is_an_empty_list(self):
        with patch('catalog.connect_db', return_value=Connection([{'id': SUBJECT_ID}, []])):
            response = self.client.get(f'/dev/catalog/subjects/{SUBJECT_ID}/units')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'items': []})

    def test_unknown_or_inactive_subject_is_not_an_empty_success(self):
        with patch('catalog.connect_db', return_value=Connection([None])):
            response = self.client.get(f'/dev/catalog/subjects/{SUBJECT_ID}/units')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()['detail']['errorCode'], 'SUBJECT_NOT_FOUND')

    def test_concept_public_id_is_a_code(self):
        concept = {'conceptId': 'CURRICULUM-TEST-CODE', 'unitId': UNIT_ID,
                   'name': '테스트 개념', 'description': None}
        with patch('catalog.connect_db', return_value=Connection([{'id': UNIT_ID}, [concept]])):
            response = self.client.get(f'/dev/catalog/units/{UNIT_ID}/concepts')
        self.assertEqual(response.status_code, 200)
        item = response.json()['items'][0]
        self.assertEqual(item['conceptId'], 'CURRICULUM-TEST-CODE')
        self.assertEqual(item['unitId'], str(UNIT_ID))
        self.assertNotIn('id', item)

    def test_unknown_or_inactive_unit_is_not_found(self):
        with patch('catalog.connect_db', return_value=Connection([None])):
            response = self.client.get(f'/dev/catalog/units/{UNIT_ID}/concepts')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()['detail']['errorCode'], 'UNIT_NOT_FOUND')

    def test_health_does_not_require_a_database(self):
        with patch('database.psycopg.connect') as connect:
            response = self.client.get('/health')
        self.assertEqual(response.status_code, 200)
        connect.assert_not_called()


if __name__ == '__main__':
    unittest.main()
