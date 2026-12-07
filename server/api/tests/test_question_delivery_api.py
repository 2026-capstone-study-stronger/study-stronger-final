import unittest
from contextlib import nullcontext
from uuid import uuid4
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from local_study import document_local_header
from service_auth import get_current_user
import question_bank as bank


class Cursor:
    def __init__(self, rows): self.rows = rows
    def fetchone(self): return self.rows[0] if self.rows else None
    def fetchall(self): return self.rows


class Connection:
    def __init__(self, responses): self.responses = iter(responses); self.calls = []
    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        return Cursor(next(self.responses))
    def transaction(self): return nullcontext()
    def __enter__(self): return self
    def __exit__(self, *_): pass


class DeliveryAPITests(unittest.TestCase):
    def setUp(self):
        self.owner = uuid4()
        self.app = FastAPI()
        self.app.include_router(bank.router)
        self.app.dependency_overrides[get_current_user] = lambda: {'id': self.owner}
        self.app.dependency_overrides[document_local_header] = lambda: None
        self.client = TestClient(self.app)

    def test_other_users_review_has_no_questions(self):
        c = Connection([[]])
        with patch.object(bank, 'connect_db', return_value=c):
            response = self.client.get(f'/dev/reviews/{uuid4()}/questions')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(c.calls[0][1][0], self.owner)
        self.assertEqual(len(c.calls), 1)

    def test_recommendations_share_the_published_bank_and_actual_rates(self):
        c = Connection([[]])
        with patch.object(bank, 'connect_db', return_value=c):
            response = self.client.get('/dev/questions/recommendations?conceptCode=C&targetCorrectRate=0.8')
        self.assertEqual(response.status_code, 200)
        sql, params = c.calls[0]
        self.assertIn("q.status='ACTIVE'", sql)
        self.assertIn('v.delivery_ready', sql)
        self.assertIn('max(v2.version_no)', sql)
        self.assertIn('public.review_match_ids', sql)
        self.assertEqual(params, ('C', .8, 3))

    def test_unknown_private_prompt_version_is_not_readable(self):
        c = Connection([[], []])
        with patch.object(bank, 'connect_db', return_value=c), patch.object(bank, 'verified_path') as read:
            response = self.client.get(f'/dev/questions/{uuid4()}/versions/{uuid4()}/prompt/1')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(c.calls[1][1][0], self.owner)
        read.assert_not_called()

    def test_explanation_is_unavailable_before_submission(self):
        c = Connection([[{'id': uuid4(), 'status': 'IN_PROGRESS'}]])
        with patch.object(bank, 'connect_db', return_value=c), patch.object(bank, 'verified_path') as read:
            response = self.client.get(f'/dev/question-runs/{uuid4()}/items/{uuid4()}/explanation/2')
        self.assertEqual(response.status_code, 409)
        read.assert_not_called()

    def test_foreign_submission_does_not_leak_its_weak_concepts(self):
        c = Connection([[], []])
        with patch.object(bank, 'connect_db', return_value=c):
            response = self.client.get(f'/dev/submissions/{uuid4()}/review-questions')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(len(c.calls), 2)
        self.assertIn('REPEATABLE READ READ ONLY', c.calls[0][0])
        self.assertEqual(c.calls[1][1][0], self.owner)


if __name__ == '__main__': unittest.main()
