"""Explicit test-only member fixtures; never a runtime authentication bypass."""
import os
from uuid import uuid4

from fastapi.testclient import TestClient
from database import connect_db
from service_auth import issue_session


def member_fixture():
    if not os.environ.get('TEST_ADMIN_DSN') or not os.environ.get('DB_HOST', '').startswith('/tmp/study-auth-tests-'):
        raise RuntimeError('member fixtures require tests/run_account_isolation.py disposable cluster')
    with connect_db() as c, c.transaction():
        user = c.execute('INSERT INTO public.users(id,nickname,status,account_type,signup_completed_at) '
                         "VALUES(%s,'격리 회원 fixture','ACTIVE','MEMBER',now()) RETURNING *", (uuid4(),)).fetchone()
        return user, issue_session(c, user)


def authenticated_client(tokens, **kwargs):
    from main import app
    headers = {'X-Study-Local': '1', 'Authorization': 'Bearer ' + tokens['accessToken'], **kwargs.pop('headers', {})}
    return TestClient(app, base_url=kwargs.pop('base_url', 'http://127.0.0.1:8000'),
                      client=kwargs.pop('client', ('127.0.0.1', 50000)), headers=headers, **kwargs)
