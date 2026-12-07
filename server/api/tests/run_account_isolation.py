"""Run all tests in a new PostgreSQL cluster and temporary private storage.

Never connects to .env's database. Requires local PostgreSQL binaries and the
requirements-dev/worker dependencies. No sudo, AWS or paid provider calls.
"""
import argparse
import hashlib
import io
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def apply(c, path):
    c.execute(path.read_text(encoding='utf-8'), prepare=False)


def migration_upgrade(admin, connection_options, directory, *, include_learning=False):
    admin.execute('CREATE DATABASE auth_upgrade TEMPLATE study_rpg')
    with psycopg.connect(**connection_options, dbname='auth_upgrade', autocommit=True, row_factory=dict_row) as c:
        # Synthetic legacy data only. UUIDs, metadata, FK owners and bytes must survive.
        user = c.execute("INSERT INTO public.users(nickname,status) VALUES('upgrade fixture','ACTIVE') RETURNING id").fetchone()['id']
        c.execute("INSERT INTO public.auth_identities(user_id,provider,provider_subject,verified_at) VALUES(%s,'GOOGLE','upgrade-fixture',now())", (user,))
        from PIL import Image
        image = io.BytesIO(); Image.new('RGB', (8, 8), 'white').save(image, format='PNG')
        content = image.getvalue()
        original = directory/'upgrade-storage/legacy/unchanged.png'
        original.parent.mkdir(parents=True); original.write_bytes(content)
        fid = c.execute("INSERT INTO public.file_assets(owner_id,visibility,asset_kind,storage_key,mime_type,byte_size,sha256,status,verified_at) "
                        "VALUES(%s,'PRIVATE','SOURCE_IMAGE','legacy/unchanged.png','image/png',%s,%s,'READY',now()) RETURNING id",
                        (user, len(content), hashlib.sha256(content).hexdigest())).fetchone()['id']
        tables = ['users', 'auth_identities', 'user_consents', 'file_assets', 'learning_sessions', 'artifact_submissions']
        before = {name: c.execute(sql.SQL('SELECT * FROM public.{} ORDER BY id').format(sql.Identifier(name))).fetchall() for name in tables}
        apply(c, ROOT / 'sql/013_auth_account_isolation.sql')
        for name, rows in before.items():
            after = c.execute(sql.SQL('SELECT * FROM public.{} ORDER BY id').format(sql.Identifier(name))).fetchall()
            assert len(rows) == len(after), f'013 changed legacy count: {name}'
            for old, new in zip(rows, after):
                # Existing updated_at trigger may fire for the documented active-member backfill.
                assert all(new[key] == value for key, value in old.items() if key != 'updated_at'), f'013 changed legacy data: {name}'
        preserved = c.execute('SELECT owner_id,storage_key,sha256 FROM public.file_assets WHERE id=%s', (fid,)).fetchone()
        assert preserved['owner_id'] == user and preserved['storage_key'] == 'legacy/unchanged.png'
        assert original.read_bytes() == content
        legacy = c.execute("SELECT account_type,status FROM public.users WHERE id='fe4e68be-075e-4bf8-9f22-7c471c95b001'").fetchone()
        assert legacy == {'account_type': 'LEGACY', 'status': 'PENDING'}
        assert c.execute('SELECT account_type FROM public.users WHERE id=%s', (user,)).fetchone()['account_type'] == 'MEMBER'
        if include_learning:
            preserved_tables=['users','auth_identities','file_assets','learning_sessions','artifact_submissions',
                              'questions','question_versions','exp_ledger','user_growth']
            before_014={name:c.execute(sql.SQL('SELECT * FROM public.{} ORDER BY 1').format(sql.Identifier(name))).fetchall()
                        for name in preserved_tables}
            apply(c,ROOT/'sql/014_learning_context_recall_review.sql')
            for name,rows in before_014.items():
                assert rows==c.execute(sql.SQL('SELECT * FROM public.{} ORDER BY 1').format(sql.Identifier(name))).fetchall(),f'014 changed {name}'
            assert original.read_bytes()==content
            print('014 upgrade: legacy rows, private bytes and EXP/Rating inputs preserved: PASS',flush=True)
        before_015 = c.execute('SELECT * FROM public.users ORDER BY id').fetchall()
        apply(c, ROOT / 'sql/015_optional_math_grade.sql')
        apply(c, ROOT / 'sql/016_detailed_feedback.sql')
        if include_learning:
            apply(c, ROOT / 'sql/017_learner_model.sql')
            apply(c, ROOT / 'sql/018_learner_observation_context.sql')
        after_015 = c.execute('SELECT * FROM public.users ORDER BY id').fetchall()
        assert len(before_015) == len(after_015)
        for old, new in zip(before_015, after_015):
            assert all(new[key] == value for key, value in old.items()), '015 changed existing user data'
            assert all(new[key] is None for key in ('math_grade', 'math_grade_scale', 'math_exam_type', 'math_exam_date'))
        assert original.read_bytes() == content
        try:
            apply(c, ROOT / 'sql/015_optional_math_grade.sql')
        except psycopg.Error:
            c.execute('ROLLBACK')
        else:
            raise AssertionError('015 unexpectedly reapplied')
        assert c.execute('SELECT * FROM public.users ORDER BY id').fetchall() == after_015
        print('015 upgrade: nullable math fields, legacy users and rerun rollback preserved: PASS', flush=True)
        from math_grades import EXAM_PREFIXES
        cases = [('SCHOOL', 3, 5), ('MOCK', 7, 9), ('CSAT', 2, 9)]
        for exam, grade, scale in cases:
            c.execute("INSERT INTO public.users(nickname,status,math_grade,math_grade_scale,math_exam_type,math_exam_date) "
                      "VALUES('grade upgrade fixture','ACTIVE',%s,%s,%s,'2026-10-15')", (grade, scale, exam))
        before_grades = c.execute('SELECT * FROM public.users ORDER BY id').fetchall()
        apply(c, ROOT / 'sql/20261116_separate_math_grades.sql')
        after_grades = c.execute('SELECT * FROM public.users ORDER BY id').fetchall()
        for old, new in zip(before_grades, after_grades):
            assert all(new[key] == value for key, value in old.items() if key != 'updated_at')
            if old['math_grade'] is None:
                assert new['updated_at'] == old['updated_at']
            for exam, prefix in EXAM_PREFIXES.items():
                expected = ((old['math_grade'], old['math_grade_scale'], old['math_exam_date'])
                            if old['math_exam_type'] == exam else (None, None, None))
                assert tuple(new[prefix + suffix] for suffix in ('_grade', '_grade_scale', '_exam_date')) == expected
        try:
            apply(c, ROOT / 'sql/20261116_separate_math_grades.sql')
        except psycopg.Error:
            c.execute('ROLLBACK')
        else:
            raise AssertionError('separate math grades migration unexpectedly reapplied')
        assert c.execute('SELECT * FROM public.users ORDER BY id').fetchall() == after_grades
        assert original.read_bytes() == content
        print('Separate grades migration: existing grades preserved in matching exam; rerun rolls back: PASS', flush=True)
        preserved_tables=['users','learning_sessions','artifact_submissions','questions','question_versions',
                          'evaluation_results','recall_attempts','review_tasks','exp_ledger','user_growth']
        before_recall={name:c.execute(sql.SQL('SELECT * FROM public.{} ORDER BY 1').format(sql.Identifier(name))).fetchall()
                       for name in preserved_tables}
        apply(c,ROOT/'sql/20261116_recall_bank.sql')
        from recall_bank_import import import_bank
        assert import_bank(c)['inserted']==480
        assert import_bank(c)['reused']==480
        for name,rows in before_recall.items():
            assert c.execute(sql.SQL('SELECT * FROM public.{} ORDER BY 1').format(sql.Identifier(name))).fetchall()==rows
        try:
            apply(c,ROOT/'sql/20261116_recall_bank.sql')
        except psycopg.Error:
            c.execute('ROLLBACK')
        else:
            raise AssertionError('recall migration unexpectedly reapplied')
        print('Recall migration: legacy rows preserved, 480 imported once, rerun rollback: PASS',flush=True)
        try:
            apply(c, ROOT / 'sql/013_auth_account_isolation.sql')
        except psycopg.Error:
            c.execute('ROLLBACK')
        else:
            raise AssertionError('013 unexpectedly reapplied')
    admin.execute('CREATE DATABASE grades_without_015 TEMPLATE study_rpg')
    with psycopg.connect(**connection_options, dbname='grades_without_015', autocommit=True, row_factory=dict_row) as c:
        apply(c, ROOT / 'sql/013_auth_account_isolation.sql')
        before = c.execute('SELECT * FROM public.users ORDER BY id').fetchall()
        apply(c, ROOT / 'sql/20261116_separate_math_grades.sql')
        after = c.execute('SELECT * FROM public.users ORDER BY id').fetchall()
        assert all(all(row[key] == value for key, value in old.items()) for old, row in zip(before, after))
        assert len(before) == len(after)
        assert all(row[key] is None for row in after for key in row if key.startswith(('school_math_', 'mock_math_', 'csat_math_')))
    print('Separate grades migration without legacy 015: existing users unchanged: PASS', flush=True)
    print('Migration upgrade and legacy preservation: PASS', flush=True)


def http_smoke(env,directory):
    """A real Uvicorn process and TCP requests, against the disposable DB only."""
    import httpx
    with socket.socket() as probe:
        probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
    with (directory/'http-smoke.log').open('w') as log:
        process=subprocess.Popen([sys.executable,'-m','uvicorn','main:app','--host','127.0.0.1','--port',str(port)],
                                 cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        try:
            with httpx.Client(base_url=f'http://127.0.0.1:{port}',timeout=5) as client:
                for _ in range(100):
                    if process.poll() is not None:raise RuntimeError('Uvicorn startup failed')
                    try:
                        if client.get('/health').status_code==200:break
                    except httpx.TransportError:pass
                    time.sleep(.1)
                else:raise RuntimeError('Uvicorn startup timed out')
                assert client.get('/health/db').json()['username']=='study_rpg_app'
                response=client.post('/api/v1/auth/guest',json={});assert response.status_code==201
                token=response.json()['accessToken']
                client.headers['Authorization']='Bearer '+token
                assert client.get('/api/v1/me').status_code==200
                subject=client.get('/api/v1/subjects').json()['items'][0]['subjectId']
                from uuid import uuid4
                response=client.post('/api/v1/sessions',json={'clientRequestId':str(uuid4()),'subjectId':subject})
                assert response.status_code==200
                sid=response.json()['sessionId']
                assert client.get(f'/api/v1/sessions/{sid}/learning-context').json()['status']=='NOT_CLASSIFIED'
                assert client.post('/api/v1/recalls',json={'clientRequestId':str(uuid4()),'sessionId':sid}).status_code==409
                assert client.get(f'/api/v1/sessions/{sid}/review-candidates').json()['availableCount']==0
        finally:
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
    print('Real Uvicorn/TCP auth + session + learning-context + recall/review unavailable flow: PASS',flush=True)


def main(*, include_learning=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, help='write detailed output to this private path')
    parser.add_argument('--summary', type=Path, help='write a sanitized JSON verification summary')
    parser.add_argument('--accounts-only', action='store_true')
    parser.add_argument('--learning-only', action='store_true')
    parser.add_argument('--pdf-mapping-only', action='store_true', help='run only textbook mapping and PDF range suites')
    parser.add_argument('--transcription-only', action='store_true', help='mapping, transcription and worker integration')
    parser.add_argument('--keep', action='store_true', help='retain isolated cluster files after stopping PostgreSQL')
    args = parser.parse_args()
    if (args.pdf_mapping_only or args.transcription_only) and sum((args.accounts_only,args.learning_only,args.pdf_mapping_only,args.transcription_only))>1:
        parser.error('choose one suite selector')
    bindir = Path(os.environ.get('PG_BINDIR') or subprocess.check_output(['pg_config', '--bindir'], text=True).strip())
    directory = Path(tempfile.mkdtemp(prefix='study-auth-tests-'))
    data, sock = directory / 'data', directory / 'socket'
    sock.mkdir(mode=0o700)
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    started = False
    try:
        subprocess.run([str(bindir/'initdb'), '-D', str(data), '-U', 'auth_test_admin', '--auth=trust', '--no-locale', '-E', 'UTF8'],
                       check=True, stdout=subprocess.DEVNULL)
        subprocess.run([str(bindir/'pg_ctl'), '-D', str(data), '-l', str(directory/'postgres.log'), '-w', 'start', '-o',
                        f"-F -k {sock} -p {port} -c listen_addresses=''"], check=True, stdout=subprocess.DEVNULL)
        started = True
        options = dict(host=str(sock), port=port, user='auth_test_admin')
        with psycopg.connect(**options, dbname='postgres', autocommit=True) as admin:
            admin.execute('CREATE ROLE study_rpg_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS')
            admin.execute('CREATE DATABASE study_rpg')
            with psycopg.connect(**options, dbname='study_rpg', autocommit=True, row_factory=dict_row) as c:
                apply(c, ROOT/'tests/fixtures/013_foundation.sql')
                c.execute("INSERT INTO public.subjects(code,name) VALUES('MATH','수학')")
                for number in (3, 6, 7, 8, 9, 10, 11, 12):
                    apply(c, next((ROOT/'sql').glob(f'{number:03}_*.sql')))
                from initialize_curriculum import initialize
                with c.transaction():
                    initialize(c)
            migration_upgrade(admin, options, directory,include_learning=include_learning)
            with psycopg.connect(**options, dbname='study_rpg', autocommit=True,row_factory=dict_row) as c:
                apply(c, ROOT/'sql/013_auth_account_isolation.sql')
                if include_learning:
                    apply(c, ROOT/'sql/014_learning_context_recall_review.sql')
                apply(c, ROOT/'sql/015_optional_math_grade.sql')
                apply(c, ROOT/'sql/016_detailed_feedback.sql')
                apply(c, ROOT/'sql/20261116_separate_math_grades.sql')
                if include_learning:
                    apply(c, ROOT/'sql/017_learner_model.sql')
                    apply(c, ROOT/'sql/018_learner_observation_context.sql')
                apply(c, ROOT/'sql/019_subject_rating.sql')
                apply(c, ROOT/'sql/020_pdf_page_mapping.sql')
                apply(c, ROOT/'sql/021_transcription_page_cache.sql')
                apply(c, ROOT/'sql/20261115_question_review_links.sql')
                apply(c, ROOT/'sql/022_evaluation_immediate_review.sql')
                apply(c, ROOT/'sql/023_practice_recommendation_pool.sql')
                apply(c, ROOT/'sql/20261116_recall_bank.sql')
                from recall_bank_import import import_bank
                assert import_bank(c)['inserted']==480
            if include_learning:
                import json
                from tools.bkt_schema_audit import snapshot
                with psycopg.connect(**options, dbname='study_rpg',autocommit=True,row_factory=dict_row) as reference:
                    tables={"public.users","public.recall_attempts"}
                    for migration in ('014_learning_context_recall_review.sql','016_detailed_feedback.sql','017_learner_model.sql','20261116_recall_bank.sql'):
                        tables.update(re.findall(r'CREATE TABLE ([a-z_]+\.[a-z_]+)', (ROOT/'sql'/migration).read_text()))
                    (directory/'expected-schema.json').write_text(json.dumps(snapshot(reference, table_names=sorted(tables)),indent=2,default=str)+'\n')
            print('Clean foundation + 003,006–013'+(',014' if include_learning else '')+',015,016 migrations: PASS', flush=True)
            for name in ('test_auth_pipeline', 'test_auth_attempts'):
                admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))

        env = {**os.environ, 'DB_HOST': str(sock), 'DB_PORT': str(port), 'DB_NAME': 'study_rpg',
               'DB_USER': 'study_rpg_app', 'DB_PASSWORD': 'isolated-test-only',
               'TEST_ADMIN_DSN': make_conninfo(**options, dbname='study_rpg'),
               'STUDY_ACCESS_MODE': 'local', 'LOCAL_STUDY_ENABLED': 'true', 'AUTH_DEV_ROUTES_ENABLED': 'true',
               'AI_WORKER_ENABLED': 'false', 'AI_MOCK': '1', 'AI_REPO_PATH': str(ROOT/'ai_model'), 'ANTHROPIC_API_KEY': '',
               'TEST_AI_REPO': str(ROOT/'ai_model'), 'AUTH_SIGNUP_CONSENTS_JSON': '[]',
               'GUEST_LOGIN_ENABLED': 'true', 'GUEST_CREATIONS_PER_HOUR_GLOBAL': '10000',
               'GUEST_CREATIONS_PER_HOUR_IP': '10000', 'AUTH_ATTEMPTS_PER_HOUR_IP': '10000',
               'AUTH_ATTEMPTS_PER_HOUR_GLOBAL': '10000', 'GUEST_UPLOADS_PER_DAY': '10000',
               'GUEST_AI_REQUESTS_PER_DAY': '10000',
               'UPLOAD_STORAGE_DIR': str(directory/'storage'), 'TEST_SHARED_STORAGE_DIR': str(directory/'legacy-storage'),
               'TEST_WORKER_DB_DSN': make_conninfo(**options, dbname='postgres'),
               'TEST_DELIVERY_DB_DSN': make_conninfo(**options, dbname='postgres'), 'RUN_ACCOUNT_DB_TESTS': '1', 'RUN_STUDY_DB_TESTS': '1', 'RUN_FEATURE_DB_TESTS': '1',
               'RUN_PROTOTYPE_DB_TESTS': '1', 'RUN_QUESTION_IMPORT_DB_TESTS': '1',
               'RUN_AI_PIPELINE_DB_TESTS': '0', 'RUN_EVAL_ATTEMPT_DB_TESTS': '0'}
        env.update(RUN_RECALL_BANK_DB_TESTS='1',RECALL_BANK_ENABLED='true',RECALL_BANK_AUDIENCE='test',
                   AI_REPO_PATH=env['TEST_AI_REPO'],
                   TEST_DELIVERY_DB_DSN=make_conninfo(**options,dbname='postgres'))
        env['RUN_LEARNING_LINK_DB_TESTS']='1' if include_learning else '0'
        env['RUN_LEARNER_DB_TESTS']='1' if include_learning else '0'
        env['LEARNING_CLASSIFICATION_ENABLED']='false'
        env['RECALL_SEMANTIC_ENABLED']='false'
        if include_learning:http_smoke(env,directory)
        commands = []
        base = [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v']
        if not args.learning_only and not args.pdf_mapping_only and not args.transcription_only:
            commands.append(('accounts', [*base, '-p', 'test_account_isolation.py'], env))
        if not args.accounts_only:
            # Run the other existing tests separately from the new account suite.
            for path in sorted((ROOT/'tests').glob('test_*.py')):
                if path.name == 'test_account_isolation.py':
                    continue
                if args.pdf_mapping_only and path.name not in ('test_pdf_mapping.py', 'test_pdf_mapping_db.py', 'test_pdf_range.py'):
                    continue
                if args.transcription_only and not (path.name.startswith(('test_pdf_', 'test_worker_')) or path.name=='test_ai_pipeline.py'):
                    continue
                if args.learning_only and path.name not in (
                    'test_learning_link.py', 'test_review_difficulty.py', 'test_learner_model.py',
                    'test_recall_bank.py', 'test_question_delivery_db.py', 'test_question_delivery_api.py',
                    'test_recommendations.py', 'test_question_discovery.py',
                ):
                    continue
                runenv = env.copy()
                if path.name == 'test_question_delivery_db.py':
                    runenv['TEST_DELIVERY_DB_DSN'] = make_conninfo(**options, dbname='postgres')
                if path.name in ('test_ai_pipeline.py', 'test_worker_evaluation_storage.py'):
                    pipeline = path.name == 'test_ai_pipeline.py'
                    runenv['RUN_AI_PIPELINE_DB_TESTS' if pipeline else 'RUN_EVAL_ATTEMPT_DB_TESTS'] = '1'
                    runenv['TEST_EVAL_ATTEMPTS_DSN'] = make_conninfo(**options, dbname='test_auth_pipeline' if pipeline else 'test_auth_attempts')
                commands.append((path.stem, [*base, '-p', path.name], runenv))
        results = []
        for name, command, runenv in commands:
            log = directory / (name + '.log')
            with log.open('w') as output:
                result = subprocess.run(command, cwd=ROOT, env=runenv, stdout=output, stderr=subprocess.STDOUT)
            lines = log.read_text().splitlines()
            print(f'{name}: exit={result.returncode}', flush=True)
            print('\n'.join(lines[-5:]), flush=True)
            if result.returncode:
                print(log.read_text(), flush=True)
            results.append(result.returncode)
        # Keep a non-secret verification log in the workspace, independent of temporary data.
        report = args.report or (directory/'mapping-report.txt' if args.pdf_mapping_only or args.transcription_only else
                                 ROOT / ('docs/LEARNING_LINK_TEST_RESULTS.txt' if include_learning else 'docs/AUTH_ACCOUNT_ISOLATION_TEST_RESULTS.txt'))
        total = sum(int(re.search(r'Ran (\d+) tests?', (directory/(name+'.log')).read_text()).group(1)) for name, _, _ in commands)
        runner='tests/run_learning_link.py' if include_learning else 'tests/run_account_isolation.py'
        report.write_text('Command: .venv/bin/python '+runner + (' --accounts-only' if args.accounts_only else '') + (' --learning-only' if args.learning_only else '') + (' --pdf-mapping-only' if args.pdf_mapping_only else '') + (' --transcription-only' if args.transcription_only else '') + '\n'
                          'Completed (Asia/Seoul): ' + datetime.now(ZoneInfo('Asia/Seoul')).isoformat() + '\n'
                          'Isolated local PostgreSQL; no live DB writes or provider calls.\n'
                          'Migration upgrade/legacy rows and bytes preservation: PASS\nClean migrations: PASS\n'
                          '015 optional math grade migration/legacy preservation/rerun rollback: PASS\n'
                          +('014 upgrade preservation: PASS\nReal Uvicorn/TCP smoke: PASS\n' if include_learning else '')+
                          f'Total tests: {total}; all passed: {not any(results)}\n\n' +
                          '\n\n'.join((directory/(name+'.log')).read_text() for name, _, _ in commands))
        if args.summary:
            import json
            suites=[]
            for (name, _, _), code in zip(commands, results):
                content=(directory/(name+'.log')).read_text()
                count=re.search(r'Ran (\d+) tests?',content)
                skipped=sum(1 for line in content.splitlines() if ' ... skipped ' in line)
                suites.append({'suite':name,'tests':int(count.group(1)) if count else 0,'skipped':skipped,'passed':code==0})
            args.summary.write_text(json.dumps({'completedAt':datetime.now(ZoneInfo('Asia/Seoul')).isoformat(),'isolatedDatabase':True,'migrations':['013','014','015','016','017','018','019','020','021','022','023','20261115_question_review_links','20261116_recall_bank','20261116_separate_math_grades'],'total':total,'passed':not any(results),'skipped':sum(x['skipped'] for x in suites),'suites':suites},indent=2)+'\n')
        return 0 if not any(results) else 1
    finally:
        if started:
            subprocess.run([str(bindir/'pg_ctl'), '-D', str(data), '-w', '-m', 'fast', 'stop'], stdout=subprocess.DEVNULL, check=True)
        if args.keep:
            print(f'Isolated stopped cluster and logs: {directory}')
        else:
            shutil.rmtree(directory)


if __name__ == '__main__':
    raise SystemExit(main())
