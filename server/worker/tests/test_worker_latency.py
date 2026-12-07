"""Worker scheduling tests. Storage/provider imports are isolated at the I/O boundary.

Run without PostgreSQL, API keys or third-party dependencies:
    python -m unittest discover -s tests -p test_worker_latency.py -v
These tests do not replace the opt-in PostgreSQL integration suite.
"""
import importlib.util
import hashlib
import tempfile
import json
import os
import sys
import threading
import time
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from worker_runtime import MeteredClient, timed_stage


class ContractError(ValueError):
    pass


class DatabaseConfigurationError(RuntimeError):
    pass


def module(name, **fields):
    result = ModuleType(name)
    result.__dict__.update(fields)
    return result


def load_isolated(filename, imports):
    name = '_latency_test_' + filename.removesuffix('.py')
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    loaded = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {**imports, name: loaded}):
        spec.loader.exec_module(loaded)
    return loaded


CONFIG = load_isolated('worker_config.py', {
    'dotenv': module('dotenv', dotenv_values=lambda *a, **k: {}),
    'database': module('database', DatabaseConfigurationError=DatabaseConfigurationError),
})


def load_worker():
    dependencies = {
        'database': module('database', connect_db=Mock(), DatabaseConfigurationError=DatabaseConfigurationError),
        'local_study_config': module('local_study_config', local_study_settings=Mock()),
        'processing_storage': module('processing_storage', claim_job=Mock(), locked_job=Mock(), finish_job=Mock()),
        'prototype_contracts': module('prototype_contracts', AI='AI_20261027', ContractError=ContractError),
        'prototype_storage': module('prototype_storage', save_transcription=Mock(), lock_submission=Mock()),
        'source_storage': module('source_storage', read_verified_source=Mock()),
        'ai_workflow': module('ai_workflow', NS=None, needs_check=lambda tr: False, queue_job=Mock()),
        'worker_config': module('worker_config', AI_REVISION='test', worker_settings=Mock(), load_adapter=Mock(), make_worker_client=Mock()),
        'worker_evaluation_storage': module('worker_evaluation_storage', read_latest_item_attempts=Mock(),
                                            evaluation_id_for_attempt=Mock(return_value='expected-id'), save_item_attempt=Mock()),
        'worker_images': module('worker_images', persist_images=Mock()),
        'feedback_contracts': module('feedback_contracts', FEEDBACK='FEEDBACK_20261101'),
        'feedback_storage': module('feedback_storage', feedback_source=Mock(), feedback_exists=Mock(), save_feedback=Mock()),
    }
    return load_isolated('worker.py', dependencies)


class RuntimeTests(unittest.TestCase):
    def test_metrics_preserve_request_and_response_identity_without_extra_calls(self):
        output = {'studentContent': 'private-response'}
        info = {'tries': 2, 'usage': {'input_tokens': 100, 'output_tokens': 20,
                'cache_read_input_tokens': 80, 'untrusted': 'secret-key'}}
        underlying = SimpleNamespace(ask_json=Mock(return_value=(output, info)), model='same-model')
        client = MeteredClient(underlying)
        with self.assertLogs('worker.metrics', level='INFO') as captured:
            with timed_stage('transcription_adapter', job={'id': 'job-1', 'job_kind': 'TRANSCRIPTION'}):
                result, metadata = client.ask_json('transcription', 'private-prompt', max_tokens=16000)
        underlying.ask_json.assert_called_once_with('transcription', 'private-prompt', max_tokens=16000)
        self.assertIs(result, output)
        self.assertIs(metadata, info)
        self.assertEqual(client.model, 'same-model')
        self.assertFalse(hasattr(client, 'transcription_concurrency'))
        text = '\n'.join(captured.output)
        for secret in ('private-response', 'private-prompt', 'secret-key'):
            self.assertNotIn(secret, text)
        provider = json.loads(captured.records[0].getMessage())
        self.assertEqual(provider['tries'], 2)
        self.assertEqual(provider['cache_read_input_tokens'], 80)
        self.assertEqual(provider['jobId'], 'job-1')

    def test_provider_failure_is_logged_without_sensitive_error_text(self):
        underlying = SimpleNamespace(ask_json=Mock(side_effect=RuntimeError('secret-key')))
        with self.assertLogs('worker.metrics', level='INFO') as captured, self.assertRaises(RuntimeError):
            MeteredClient(underlying).ask_json('evaluation', 'private-prompt')
        self.assertNotIn('secret-key', '\n'.join(captured.output))
        self.assertEqual(json.loads(captured.records[0].getMessage())['status'], 'error')
        underlying.ask_json.assert_called_once()


class ConfigurationTests(unittest.TestCase):
    def settings(self, values):
        with patch.dict(os.environ, values, clear=True), patch.object(CONFIG, 'dotenv_values', return_value={}):
            return CONFIG.worker_settings()

    def test_transcription_concurrency_configuration_is_separate_from_item_evaluation(self):
        settings = self.settings({'AI_ITEM_CONCURRENCY': '4', 'AI_TRANSCRIPTION_CONCURRENCY': '3'})
        self.assertFalse(hasattr(settings, 'item_concurrency'))
        self.assertEqual(settings.transcription_concurrency, 3)
        self.assertEqual(self.settings({}).transcription_concurrency, 2)
        self.assertEqual(self.settings({'AI_TRANSCRIPTION_CONCURRENCY':'4'}).transcription_concurrency, 4)
        for value in ('0', '5', '8'):
            with self.subTest(value=value), self.assertRaises(DatabaseConfigurationError):
                self.settings({'AI_TRANSCRIPTION_CONCURRENCY': value})

    def test_invalid_poll_limits_are_rejected(self):
        for value in ('0', '10001', 'NaN'):
            with self.subTest(value=value), self.assertRaises(DatabaseConfigurationError):
                self.settings({'AI_POLL_INTERVAL_MS': value})

    def test_dotenv_and_environment_precedence(self):
        with patch.dict(os.environ, {'AI_POLL_INTERVAL_MS': '500'}, clear=True), patch.object(
                CONFIG, 'dotenv_values', return_value={'AI_POLL_INTERVAL_MS': '1000'}):
            self.assertEqual(CONFIG.worker_settings().poll_interval_ms, 500)

    def test_client_preserves_credentials_workspace_and_model(self):
        settings = self.settings({'ANTHROPIC_API_KEY': 'secret-key',
                'ANTHROPIC_WORKSPACE_ID': 'workspace', 'AI_MODEL': 'same-model'})
        adapter = SimpleNamespace(make_client=Mock(return_value=SimpleNamespace(workspace_id=None)),
                                  TranscriptionOptions=SimpleNamespace)
        client = CONFIG.make_worker_client(adapter, settings)
        adapter.make_client.assert_called_once_with(key='secret-key', mock=False, model='same-model')
        self.assertEqual(client.workspace_id, 'workspace')
        self.assertNotIn('secret-key', repr(settings))


class SummaryTests(unittest.TestCase):
    def test_summary_separates_provider_kinds_and_counts_validation_retries(self):
        spec = importlib.util.spec_from_file_location('latency_summary', ROOT / 'tools/summarize_ai_latency.py')
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
        lines = ['unrelated log line\n']
        for seconds, kind, tries in [(1, 'evaluation', 1), (3, 'evaluation', 2), (2, 'feedback', 1)]:
            lines.append('INFO:worker.metrics:' + json.dumps({'event': 'ai_timing', 'stage': 'provider',
                'seconds': seconds, 'callKind': kind, 'tries': tries}, separators=(',', ':')))
        rows = loaded.summarize(lines)['groups']
        evaluation = next(row for row in rows if row['callKind'] == 'evaluation')
        self.assertEqual((evaluation['count'], evaluation['p50Seconds'], evaluation['p95Seconds']), (2, 2, 3))
        self.assertEqual(evaluation['extraValidationAttempts'], 1)

    def test_summary_ignores_malformed_negative_and_nonfinite_timings(self):
        spec = importlib.util.spec_from_file_location('latency_summary', ROOT / 'tools/summarize_ai_latency.py')
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
        lines = ['{"event":"ai_timing",bad-json',
                 '{"event":"ai_timing","seconds":-1}',
                 '{"event":"ai_timing","seconds":NaN}',
                 '{"event":"ai_timing","seconds":true}']
        self.assertEqual(loaded.summarize(lines), {'groups': []})

    def test_summary_counts_cached_and_uncached_input_tokens_separately(self):
        spec = importlib.util.spec_from_file_location('latency_summary', ROOT / 'tools/summarize_ai_latency.py')
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
        line=json.dumps({'event':'ai_timing','stage':'provider','seconds':1,
                         'input_tokens':10,'cache_read_input_tokens':20,'cache_creation_input_tokens':30},
                        separators=(',', ':'))
        row=loaded.summarize([line])['groups'][0]
        self.assertEqual(row['totalInputTokens'],60)
        self.assertEqual((row['uncachedInputTokens'],row['cacheReadTokens'],row['cacheCreationTokens']),(10,20,30))


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.worker = load_worker()
        self.events, self.saved, self.previous = [], {}, []
        self.tr = {'items': [{}, {}, {}]}
        self.job = {'id': 'job', 'job_kind': 'EVALUATION', 'owner_id': 'owner',
                    'submission_id': 'submission', 'transcription_version_id': 'version', 'lease_token': 'lease'}
        def execute(sql, args):
            if 'transcription_versions' in sql:
                return SimpleNamespace(fetchone=lambda: {'api_payload': self.tr})
            return SimpleNamespace(fetchone=lambda: {'artifact_type': 'PROBLEM_SOLVING', 'unit_code': 'unit'})
        self.c = SimpleNamespace(execute=execute, transaction=lambda: nullcontext())
        self.settings = SimpleNamespace()
        self.worker.read_latest_item_attempts.side_effect = lambda *a: self.previous + list(self.saved.values())
        def save(c, owner, job, lease, **kwargs):
            index = kwargs['item_index']
            self.events.append(('save', index))
            self.saved[index] = {'itemIndex': index, 'status': kwargs['payload']['status']}
        self.worker.save_item_attempt.side_effect = save
        self.worker.generate_feedback = Mock(side_effect=lambda c, job, tr, idx, *a, **kw: self.events.append(('feedback', idx)))
        self.worker.fail_current = Mock()
        learning = patch.dict(sys.modules, {'learning_ai': module('learning_ai', enqueue_classification=Mock())})
        learning.start()
        self.addCleanup(learning.stop)

    def response(self, idx):
        return {'results': [{'itemIndex': idx, 'attemptNo': 1, 'status': 'COMPLETED',
                'evaluation': {'status': 'COMPLETED'}, 'rawOutput': {'original': idx}}]}

    def evaluate(self, call):
        self.worker.evaluate(self.c, self.job, SimpleNamespace(run_evaluation=call), None, self.settings)

    def test_provider_calls_overlap_and_each_item_saves_before_feedback(self):
        barrier = threading.Barrier(3)
        def call(tr, **kwargs):
            idx = kwargs['only_items'][0]
            barrier.wait(timeout=4)
            self.assertEqual(kwargs['meta'], {'jobId': 'job', 'attempt': 1})
            self.assertIs(tr, self.tr)
            return self.response(idx)
        self.evaluate(call)
        self.assertEqual({idx:r['status'] for idx,r in self.saved.items()}, {0:'COMPLETED',1:'COMPLETED',2:'COMPLETED'})
        for idx in range(3):
            self.assertLess(self.events.index(('save', idx)), self.events.index(('feedback', idx)))
        self.worker.finish_job.assert_called_once_with(self.c, 'job', owner='owner')

    def test_completed_items_are_not_re_evaluated(self):
        self.previous = [{'itemIndex': 1, 'status': 'COMPLETED'}]
        called = []
        def call(tr, **kwargs):
            idx = kwargs['only_items'][0]
            called.append(idx)
            return self.response(idx)
        self.evaluate(call)
        self.assertCountEqual(called, [0, 2])
        self.assertCountEqual([idx for kind,idx in self.events if kind=='feedback'], [0, 1, 2])

    def test_failed_saved_item_is_not_retried(self):
        self.previous = [{'itemIndex': 0, 'status': 'FAILED'}]
        called = []
        def call(tr, **kwargs):
            idx = kwargs['only_items'][0]
            called.append(idx)
            return self.response(idx)
        self.evaluate(call)
        self.assertCountEqual(called, [1, 2])
        self.worker.fail_current.assert_not_called()
        self.worker.finish_job.assert_called_once()

    def test_failed_provider_result_is_saved_without_blocking_other_items(self):
        def call(tr, **kwargs):
            idx = kwargs['only_items'][0]
            result = self.response(idx)
            if idx==0:
                item=result['results'][0]
                item['status']=item['evaluation']['status']='FAILED'
                item['evaluation']['error']={'errorCode':'PROVIDER_ERROR'}
            return result
        self.evaluate(call)
        self.assertEqual({idx:r['status'] for idx,r in self.saved.items()}, {0:'FAILED',1:'COMPLETED',2:'COMPLETED'})
        self.assertNotIn(('feedback', 0), self.events)
        self.worker.finish_job.assert_called_once()
        self.worker.fail_current.assert_not_called()

    def test_provider_exception_is_saved_as_a_public_item_failure(self):
        def call(tr, **kwargs):
            idx = kwargs['only_items'][0]
            if idx == 1:
                raise RuntimeError('provider unavailable')
            return self.response(idx)
        self.evaluate(call)
        self.assertEqual({idx:r['status'] for idx,r in self.saved.items()}, {0:'COMPLETED',1:'FAILED',2:'COMPLETED'})
        self.worker.finish_job.assert_called_once()

    def test_lost_lease_stops_before_external_call(self):
        self.worker.locked_job.side_effect = ContractError('expired')
        call = Mock()
        with self.assertRaises(ContractError):
            self.evaluate(call)
        call.assert_not_called()

    def test_mismatched_item_identity_is_saved_as_a_failure_for_the_expected_item(self):
        self.evaluate(lambda tr, **kwargs: self.response(99))
        self.assertEqual({idx:r['status'] for idx,r in self.saved.items()}, {0:'FAILED',1:'FAILED',2:'FAILED'})
        self.assertEqual([call.kwargs['payload']['evaluationId'] for call in self.worker.save_item_attempt.call_args_list],
                         ['expected-id'] * 3)
        self.worker.finish_job.assert_called_once()

    def test_all_completed_items_only_recover_feedback(self):
        self.previous = [{'itemIndex': idx, 'status': 'COMPLETED'} for idx in range(3)]
        call = Mock()
        self.evaluate(call)
        call.assert_not_called()
        self.assertCountEqual(self.events, [('feedback', 0), ('feedback', 1), ('feedback', 2)])
        self.worker.finish_job.assert_called_once()



class QueueRoutingTests(unittest.TestCase):
    def setUp(self):
        self.worker = load_worker()
        self.settings = SimpleNamespace(enabled=True, repo=Path('.'), lease_seconds=300, max_job_claims=3,
                                        poll_interval_ms=250)
        self.adapter, self.client = object(), object()
        self.connection = SimpleNamespace(transaction=lambda: nullcontext())
        self.worker.claim_next = Mock(return_value=None)
        self.worker.run_background = Mock(return_value=True)

    def test_pipeline_lane_never_starts_background_work(self):
        result = self.worker.run_once(self.settings,self.adapter,self.client,queue='pipeline',
                                      connection=self.connection,use_heartbeat=False)
        self.assertFalse(result)
        self.worker.claim_next.assert_called_once_with(self.connection,self.settings)
        self.worker.run_background.assert_not_called()

    def test_background_lane_never_claims_submission_jobs(self):
        self.assertTrue(self.worker.run_once(self.settings,self.adapter,self.client,queue='background',
                                             connection=self.connection,use_heartbeat=False))
        self.worker.claim_next.assert_not_called()
        self.worker.run_background.assert_called_once()

    def test_legacy_all_lane_still_processes_background_work(self):
        self.assertTrue(self.worker.run_once(self.settings,self.adapter,self.client,connection=self.connection))
        self.worker.run_background.assert_called_once()

    def test_invalid_lane_is_rejected_before_database_use(self):
        factory = Mock()
        with self.assertRaises(ValueError):
            self.worker.run_once(self.settings,self.adapter,self.client,factory,queue='unknown')
        factory.assert_not_called()

    def test_loop_reuses_connection_and_never_sleeps_between_busy_jobs(self):
        contexts = []
        class OwnedConnection:
            def __enter__(context):
                contexts.append('open')
                return self.connection
            def __exit__(context,*args):
                contexts.append('close')
        factory = Mock(return_value=OwnedConnection())
        self.worker.run_once = Mock(side_effect=[True,True,False])
        class StopLoop(Exception):pass
        sleep = Mock(side_effect=StopLoop())
        with self.assertRaises(StopLoop):
            self.worker.serve(self.settings,self.adapter,self.client,queue='pipeline',
                              connection_factory=factory,sleep=sleep)
        factory.assert_called_once()
        self.assertEqual(contexts, ['open','close'])
        self.assertEqual(self.worker.run_once.call_count,3)
        for call in self.worker.run_once.call_args_list:
            self.assertIs(call.kwargs['connection'],self.connection)
        sleep.assert_called_once_with(0.25)

    def test_supplied_connection_is_not_closed_by_one_poll(self):
        connection = MagicMock()
        self.worker.run_once(self.settings,self.adapter,self.client,queue='pipeline',connection=connection)
        connection.__enter__.assert_not_called()
        connection.__exit__.assert_not_called()


class HTTPError(Exception):
    def __init__(self,status_code,detail):
        self.status_code,self.detail=status_code,detail


def load_source():
    return load_isolated('source_storage.py', {
        'fastapi':module('fastapi',HTTPException=HTTPError),
        'PIL':module('PIL',Image=SimpleNamespace(),UnidentifiedImageError=ValueError),
        'pypdf':module('pypdf',PdfReader=Mock()),
        'pypdf.errors':module('pypdf.errors',PyPdfError=ValueError),
        'local_study_config':module('local_study_config',LocalStudySettings=SimpleNamespace),
    })


class SourceReadTests(unittest.TestCase):
    def setUp(self):
        self.source=load_source()
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.settings=SimpleNamespace(storage_dir=self.root)
        self.content=b'original source bytes'
        self.key='assets/aa/aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa.pdf'
        self.path=self.root/self.key
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(self.content)
        self.asset={'storage_key':self.key,'byte_size':len(self.content),
                    'sha256':hashlib.sha256(self.content).hexdigest()}

    def test_one_disk_read_returns_the_exact_verified_bytes(self):
        opens=[]
        original=Path.open
        def tracked(path,*args,**kwargs):
            opens.append(path)
            return original(path,*args,**kwargs)
        with patch.object(Path,'open',tracked):
            result=self.source.read_verified_source(self.settings,self.asset)
        self.assertEqual(result,self.content)
        self.assertEqual(opens,[self.path])

    def test_changed_contents_of_equal_length_are_rejected(self):
        self.path.write_bytes(b'x'*len(self.content))
        with self.assertRaises(HTTPError) as error:
            self.source.read_verified_source(self.settings,self.asset)
        self.assertEqual(error.exception.status_code,503)

    def test_missing_or_resized_file_is_rejected(self):
        for contents in (b'',b'truncated'):
            self.path.write_bytes(contents)
            with self.assertRaises(HTTPError):
                self.source.read_verified_source(self.settings,self.asset)
        self.path.unlink()
        with self.assertRaises(HTTPError):
            self.source.read_verified_source(self.settings,self.asset)

    def test_growth_after_size_check_is_rejected(self):
        self.path.write_bytes(self.content+b'extra')
        with patch.object(self.source.os,'fstat',return_value=SimpleNamespace(st_size=len(self.content))):
            with self.assertRaises(HTTPError):
                self.source.read_verified_source(self.settings,self.asset)

    def test_invalid_storage_key_is_rejected(self):
        self.asset['storage_key']='../../outside.pdf'
        with self.assertRaises(HTTPError):
            self.source.read_verified_source(self.settings,self.asset)


class ImageReuseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        settings=SimpleNamespace(storage_dir=Path(self.tmp.name).resolve())
        self.images=load_isolated('worker_images.py',{
            'local_study_config':module('local_study_config',local_study_settings=Mock(return_value=settings)),
            'prototype_contracts':module('prototype_contracts',ContractError=ContractError),
        })
        self.page={'page':1,'fileId':'file','pageInFile':1,'mimeType':'image/jpeg'}
        self.image={**self.page,'imageMimeType':'image/jpeg','content':b'image bytes'}
        self.settings=settings

    def test_repeated_page_reuses_verified_contents_without_rewriting(self):
        first=self.images.persist_images([self.image],[self.page])
        with patch.object(self.images.os,'replace') as replace,patch.object(self.images.os,'fsync') as fsync:
            second=self.images.persist_images([self.image],[self.page])
        self.assertEqual(first,second)
        replace.assert_not_called()
        fsync.assert_not_called()

    def test_corrupt_existing_page_is_repaired(self):
        first=self.images.persist_images([self.image],[self.page])
        path=self.settings.storage_dir/first[0][1]
        path.write_bytes(b'x'*len(self.image['content']))
        second=self.images.persist_images([self.image],[self.page])
        self.assertEqual(first,second)
        self.assertEqual(path.read_bytes(),self.image['content'])

    def test_config_is_loaded_once_per_image_batch_and_manifest_is_preserved(self):
        second_page={**self.page,'page':2}
        self.images.persist_images([self.image,{**self.image,'page':2}],[self.page,second_page])
        self.images.local_study_settings.assert_called_once()

    def test_manifest_mismatch_still_rejects(self):
        with self.assertRaises(ContractError):
            self.images.persist_images([self.image],[{**self.page,'page':2}])


if __name__ == '__main__':
    unittest.main()
