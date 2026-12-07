"""Source-merge and rollback tests for the inspected v010 deployment helper."""
import ast
import contextlib
import importlib.util
import io
import json
import tempfile
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace, ModuleType
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('worker_deployment',ROOT/'tools/deploy_worker_latency.py')
deploy=importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)
BASE=(ROOT/'tests/fixtures/worker_latency_base.py.txt').read_text(encoding='utf-8')
OPTIMIZED=(ROOT/'worker.py').read_text(encoding='utf-8')

class SourceMergeTests(unittest.TestCase):
    def test_base_merge_compiles_and_preserves_every_non_plumbing_function(self):
        result=deploy.build_worker(BASE,BASE,OPTIMIZED)
        before,after=deploy.functions(BASE),deploy.functions(result)
        for name in before:
            if name not in deploy.REPLACED_FUNCTIONS:
                self.assertEqual(deploy.normalized(before[name]),deploy.normalized(after[name]),name)
        for name in deploy.REPLACED_FUNCTIONS+deploy.ADDED_FUNCTIONS:
            self.assertEqual(deploy.structure(after[name]),deploy.structure(deploy.functions(OPTIMIZED)[name]),name)
        compile(result,'worker.py','exec')

    def test_unknown_live_grading_fix_and_comments_are_preserved(self):
        live=BASE.replace("if item['status']=='COMPLETED':",
                          "if item['status'] in ('COMPLETED','NEEDS_REVIEW'):")
        live=live.replace("if r['status']!='COMPLETED':",
                          "# 현재 배포의 채점 수정\n        if r['status'] not in ('COMPLETED','NEEDS_REVIEW'):")
        self.assertNotEqual(deploy.normalized(deploy.functions(live)['evaluate']),
                            deploy.normalized(deploy.functions(BASE)['evaluate']))
        result=deploy.build_worker(live,BASE,OPTIMIZED)
        self.assertIn('# 현재 배포의 채점 수정',result)
        self.assertEqual(deploy.normalized(deploy.functions(live)['evaluate']),
                         deploy.normalized(deploy.functions(result)['evaluate']))
        loop=deploy.functions(result)['evaluate']
        self.assertFalse(any(isinstance(n,ast.Call) and isinstance(n.func,ast.Name)
                            and n.func.id in ('ordered_calls','ThreadPoolExecutor') for n in ast.walk(loop)))

    def test_local_changes_in_replaced_plumbing_abort_instead_of_overwrite(self):
        live=BASE.replace('settings=settings or worker_settings()', 'settings=worker_settings()')
        with self.assertRaisesRegex(deploy.DeploymentError,'local changes require review'):
            deploy.build_worker(live,BASE,OPTIMIZED)

    def test_existing_custom_serve_function_is_not_overwritten(self):
        live=BASE+'\ndef serve():\n    return 99\n'
        with self.assertRaisesRegex(deploy.DeploymentError,'already exists'):
            deploy.build_worker(live,BASE,OPTIMIZED)

    def test_custom_source_read_arguments_abort(self):
        live=BASE.replace('verified_path(settings,x).read_bytes()',
                          'verified_path(settings,custom_asset).read_bytes()')
        with self.assertRaisesRegex(deploy.DeploymentError,'custom source read'):
            deploy.build_worker(live,BASE,OPTIMIZED)

    def test_future_imports_remain_before_runtime_imports(self):
        live='from __future__ import annotations\n'+BASE
        result=deploy.build_worker(live,BASE,OPTIMIZED)
        compile(result,'worker.py','exec')
        self.assertLess(result.index('from __future__'),result.index('from worker_runtime'))

class FileGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()

    def test_changed_live_fingerprint_aborts(self):
        (self.root/'worker.py').write_bytes(b'local change')
        with self.assertRaisesRegex(deploy.DeploymentError,'runtime changed'):
            deploy.verify_live(self.root,{'worker.py':deploy.blob_sha(b'reviewed')})

    def test_matching_live_fingerprint_is_accepted(self):
        (self.root/'worker.py').write_bytes(b'reviewed')
        deploy.verify_live(self.root,{'worker.py':deploy.blob_sha(b'reviewed')})

    def test_install_and_restore_preserve_originals_and_remove_new_module(self):
        (self.root/'worker.py').write_bytes(b'old')
        originals={'worker.py':(b'old',0o644),'worker_runtime.py':None}
        deploy.install_files(self.root,{'worker.py':b'new','worker_runtime.py':b'runtime'},originals)
        self.assertEqual((self.root/'worker.py').read_bytes(),b'new')
        deploy.restore_files(self.root,originals)
        self.assertEqual((self.root/'worker.py').read_bytes(),b'old')
        self.assertFalse((self.root/'worker_runtime.py').exists())

class DeploymentTransactionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()/'grading-fix'
        self.root.mkdir()
        for name,content in {'worker.py':b'old-worker','.env':b'private-key-do-not-log',
                'processing_storage.py':b'processing-fix',
                'worker_evaluation_storage.py':b'live-grading-fix'}.items():
            (self.root/name).write_bytes(content)
        self.prepared={'worker.py':b'new-worker','worker_runtime.py':b'new-runtime'}
        self.commands=[]
        def command(args,**kwargs):
            self.commands.append(args)
            return SimpleNamespace(returncode=0)
        patches=[patch.object(deploy,'verify_live'),patch.object(deploy,'command',side_effect=command),
                 patch.object(deploy.time,'sleep'),patch.object(deploy,'probe',return_value={'activeJobs':0}),
                 patch.object(deploy,'unit_value',side_effect=lambda key:'active' if key=='ActiveState' else '123')]
        self.started=[p.start() for p in patches]
        for p in patches:self.addCleanup(p.stop)

    def run_update(self):
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            deploy.apply_update(self.root,self.prepared,{})
        self.assertNotIn('private-key-do-not-log',out.getvalue())
        return out.getvalue()

    def assert_protected(self):
        self.assertEqual((self.root/'.env').read_bytes(),b'private-key-do-not-log')
        self.assertEqual((self.root/'worker_evaluation_storage.py').read_bytes(),b'live-grading-fix')
        self.assertEqual((self.root/'processing_storage.py').read_bytes(),b'processing-fix')

    def test_success_backs_up_and_updates_only_the_target_worker(self):
        output=self.run_update()
        self.assertIn('PASS:',output)
        self.assertEqual((self.root/'worker.py').read_bytes(),b'new-worker')
        self.assert_protected()
        backups=list(self.root.parent.glob('latency-backup-*'))
        self.assertEqual(len(backups),1)
        self.assertEqual((backups[0]/'worker.py').read_bytes(),b'old-worker')
        manifest=json.loads((backups[0]/'manifest.json').read_text())
        self.assertEqual(manifest['worker.py']['old'],deploy.blob_sha(b'old-worker'))
        self.assertTrue(all(args[-1]==deploy.SERVICE for args in self.commands))
        self.assertEqual([args[-2] for args in self.commands],['stop','start'])

    def test_failed_restart_restores_files_and_starts_original(self):
        self.started[4].side_effect=lambda key:'failed' if key=='ActiveState' else '0'
        with contextlib.redirect_stdout(io.StringIO()),self.assertRaises(deploy.DeploymentError):
            deploy.apply_update(self.root,self.prepared,{})
        self.assertEqual((self.root/'worker.py').read_bytes(),b'old-worker')
        self.assertFalse((self.root/'worker_runtime.py').exists())
        self.assert_protected()
        self.assertEqual([args[-2] for args in self.commands],['stop','start','stop','start'])

    def test_busy_worker_is_not_stopped_or_changed(self):
        self.started[3].return_value={'activeJobs':1}
        with contextlib.redirect_stdout(io.StringIO()),self.assertRaisesRegex(deploy.DeploymentError,'busy'):
            deploy.apply_update(self.root,self.prepared,{})
        self.assertEqual(self.commands,[])
        self.assertEqual((self.root/'worker.py').read_bytes(),b'old-worker')
        self.assert_protected()

    def test_claim_during_stop_window_keeps_original_and_restarts_it(self):
        self.started[3].side_effect=[{'activeJobs':0},{'activeJobs':1}]
        with contextlib.redirect_stdout(io.StringIO()),self.assertRaisesRegex(deploy.DeploymentError,'stop window'):
            deploy.apply_update(self.root,self.prepared,{})
        self.assertEqual((self.root/'worker.py').read_bytes(),b'old-worker')
        self.assertFalse((self.root/'worker_runtime.py').exists())
        self.assert_protected()
        self.assertEqual([args[-2] for args in self.commands],['stop','stop','start'])

    def test_interrupted_stop_still_starts_original_worker(self):
        def interrupted(args,**kwargs):
            self.commands.append(args)
            if len(self.commands)==1:
                raise KeyboardInterrupt()
            return SimpleNamespace(returncode=0)
        self.started[1].side_effect=interrupted
        with contextlib.redirect_stdout(io.StringIO()),self.assertRaises(KeyboardInterrupt):
            deploy.apply_update(self.root,self.prepared,{})
        self.assertEqual((self.root/'worker.py').read_bytes(),b'old-worker')
        self.assert_protected()
        self.assertEqual([args[-2] for args in self.commands],['stop','stop','start'])

class ProbeTests(unittest.TestCase):
    def test_probe_counts_submission_classification_and_recall_calls_without_invoking_ai(self):
        def execute(sql,args=()):
            if 'to_regclass' in sql:
                return SimpleNamespace(fetchone=lambda:{'table_name':args[0]})
            count=next(value for name,value in [('processing_jobs',2),('learning_classifications',1),
                       ('recall_attempts',0),('recall_bank_items',3)] if 'public.'+name+' ' in sql)
            return SimpleNamespace(fetchone=lambda:{'n':count})
        database=ModuleType('database')
        database.connect_db=lambda:contextlib.nullcontext(SimpleNamespace(execute=execute))
        config=ModuleType('worker_config')
        config.worker_settings=lambda:SimpleNamespace(repo=deploy.AI_PATH,mock=False,enabled=True)
        contracts=ModuleType('prototype_contracts')
        contracts.AI='AI_20261027'
        output=io.StringIO()
        with patch.dict(sys.modules,{'worker':ModuleType('worker'),'database':database,
                'worker_config':config,'prototype_contracts':contracts}),contextlib.redirect_stdout(output):
            exec(deploy.PROBE,{})
        self.assertEqual(json.loads(output.getvalue())['activeJobs'],6)

if __name__=='__main__':
    unittest.main()
