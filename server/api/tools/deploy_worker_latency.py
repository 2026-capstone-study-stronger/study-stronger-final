"""Guarded server-only update for the inspected v010 grading-fix deployment.

Live evaluation/storage fixes are preserved. AI sources, .env, database schema,
service definitions, production v009 and the recall-bank deployment are unchanged.
"""
from __future__ import annotations
import argparse
import ast
import copy
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import textwrap
import time
from datetime import datetime, timezone
from pathlib import Path

BASE = 'a781286f2d5012afee03884956fba42b15c10ea5'
TARGET = Path('/home/ubuntu/study-stronger-server/backups/deployments/grading-fix-20261118')
REPO = Path('/home/ubuntu/study-stronger-server')
SERVICE = 'study-v010-worker.service'
AI_PATH = '/home/ubuntu/study-stronger-server/backups/deployments/pr-integration-20261116/ai_model'
LIVE = {
    'worker.py': '4887b68d6e4d6ba699a9c5c81206769192749d07',
    'worker_config.py': '2137985ed61e1eaf59505b1cb8997db62902f362',
    'source_storage.py': '426f5a0ec1a9d02ff6336cc8e2d962820d090f32',
    'worker_images.py': '6e42003cb2a2676be50f98e7fe2c20b457ff7d58',
    'processing_storage.py': 'bb9ffb0e6199525dfc5b7e896b01fc6553ce12c1',
    'worker_evaluation_storage.py': '8c592cec5a37375189aa3a404f95a83eed8e89e7',
}
REPLACED_FUNCTIONS = ('claim_next', 'run_once', 'main')
ADDED_FUNCTIONS = ('run_background', 'serve')
UPDATED_FILES = ('worker.py', 'worker_config.py', 'source_storage.py', 'worker_images.py', 'worker_runtime.py')

class DeploymentError(RuntimeError):
    pass

def blob_sha(data):
    return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()

def functions(source):
    return {node.name: node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)}

def structure(node):
    return ast.dump(node, include_attributes=False)

def line_span(source, node):
    lines = source.splitlines(keepends=True)
    first = min([node.lineno, *[d.lineno for d in getattr(node, 'decorator_list', [])]]) - 1
    return sum(map(len, lines[:first])), sum(map(len, lines[:node.end_lineno]))

def replace_spans(source, edits):
    ordered = sorted(edits, reverse=True)
    previous = len(source) + 1
    for start, end, replacement in ordered:
        if not 0 <= start <= end <= len(source) or end > previous:
            raise DeploymentError('overlapping source edits')
        source = source[:start] + replacement + source[end:]
        previous = start
    return source

def wrap_statement(source, function_name, predicate, stage, *, item=False):
    function = functions(source).get(function_name)
    if function is None:
        raise DeploymentError('missing function: ' + function_name)
    hits = [node for node in ast.walk(function) if isinstance(node, ast.stmt) and predicate(node)]
    if len(hits) != 1:
        raise DeploymentError('unrecognized instrumentation location: ' + stage)
    start, end = line_span(source, hits[0])
    statement = source[start:end]
    indent = statement[:len(statement) - len(statement.lstrip(' '))]
    extra = ',item_index=idx' if item else ''
    if function_name == 'generate_feedback':
        extra = ',item_index=item_index'
    replacement = indent + "with timed_stage('" + stage + "',job=job" + extra + "):\n"
    return replace_spans(source, [(start, end, replacement + textwrap.indent(statement, '    '))])

def statement_call(node):
    if isinstance(node, (ast.Assign, ast.AnnAssign, ast.Expr)):
        return node.value if isinstance(node.value, ast.Call) else None
    return None

def calls(node, name, receiver=None):
    call = statement_call(node)
    if call is None:
        return False
    if receiver is None:
        return isinstance(call.func, ast.Name) and call.func.id == name
    return (isinstance(call.func, ast.Attribute) and call.func.attr == name
            and isinstance(call.func.value, ast.Name) and call.func.value.id == receiver)

class WithoutServerInstrumentation(ast.NodeTransformer):
    """Undo only the permitted timing and verified-read transformations for audit."""
    def visit_With(self, node):
        if (len(node.items) == 1 and isinstance(node.items[0].context_expr, ast.Call)
                and isinstance(node.items[0].context_expr.func, ast.Name)
                and node.items[0].context_expr.func.id == 'timed_stage'):
            wrapper = ast.Module(body=node.body, type_ignores=[])
            return self.generic_visit(wrapper).body
        return self.generic_visit(node)

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name) and node.func.id == 'read_verified_source':
            return ast.Call(func=ast.Attribute(value=ast.Call(func=ast.Name(id='verified_path', ctx=ast.Load()),
                args=node.args, keywords=node.keywords), attr='read_bytes', ctx=ast.Load()), args=[], keywords=[])
        return self.generic_visit(node)

def normalized(node):
    return structure(WithoutServerInstrumentation().visit(copy.deepcopy(node)))

def build_worker(live, base, optimized):
    """Apply server plumbing while proving all other function ASTs are preserved."""
    current, original, replacement = functions(live), functions(base), functions(optimized)
    for name in REPLACED_FUNCTIONS:
        if name not in current or structure(current[name]) != structure(original[name]):
            raise DeploymentError('local changes require review before replacing ' + name)
    for name in ADDED_FUNCTIONS:
        if name in current:
            raise DeploymentError('local function already exists: ' + name)
    edits = []
    for name in REPLACED_FUNCTIONS:
        start, end = line_span(live, current[name])
        text = ast.get_source_segment(optimized, replacement[name]) + '\n'
        if name == 'main':
            text = '\n\n'.join(ast.get_source_segment(optimized, replacement[n]) for n in ADDED_FUNCTIONS) + '\n\n' + text
        edits.append((start, end, text))
    merged = replace_spans(live, edits)
    function = functions(merged)['transcribe']
    hits = [node for node in ast.walk(function) if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute) and node.func.attr == 'read_bytes'
            and isinstance(node.func.value, ast.Call) and isinstance(node.func.value.func, ast.Name)
            and node.func.value.func.id == 'verified_path']
    if len(hits) != 1:
        raise DeploymentError('unrecognized verified source read')
    old = ast.get_source_segment(merged, hits[0])
    if structure(hits[0]) != structure(ast.parse('verified_path(settings,x).read_bytes()', mode='eval').body):
        raise DeploymentError('custom source read requires review')
    start, end = line_span(merged, function)
    body = merged[start:end]
    if body.count(old) != 1:
        raise DeploymentError('ambiguous verified source read')
    merged = replace_spans(merged, [(start, end, body.replace(old, 'read_verified_source(settings,x)', 1))])
    merged = wrap_statement(merged, 'transcribe', lambda n: isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == 'files' for t in n.targets), 'source_read')
    for function_name, receiver, name, stage, item in (
        ('transcribe','adapter','run_transcription','transcription_adapter',False),
        ('transcribe',None,'persist_images','page_image_save',False),
        ('evaluate','adapter','run_evaluation','evaluation_adapter',True),
        ('evaluate',None,'save_item_attempt','evaluation_save',True),
        ('generate_feedback','adapter','run_feedback','feedback_adapter',True),
    ):
        merged = wrap_statement(merged, function_name,
            lambda n, name=name, receiver=receiver: calls(n, name, receiver), stage, item=item)
    merged = wrap_statement(merged, 'transcribe', lambda n: isinstance(n,ast.With)
        and any(isinstance(child,ast.Call) and isinstance(child.func,ast.Name)
                and child.func.id=='save_transcription' for child in ast.walk(n)), 'transcription_save')
    module = ast.parse(merged)
    insert_line = 0
    for node in module.body:
        if ((isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str))
                or (isinstance(node, ast.ImportFrom) and node.module == '__future__')):
            insert_line = node.end_lineno
        else:
            break
    offset = sum(map(len, merged.splitlines(keepends=True)[:insert_line]))
    imports = ('from contextlib import nullcontext\nfrom uuid import uuid4\n'
               'from source_storage import read_verified_source\nfrom worker_runtime import timed_stage,emit_timing\n')
    merged = merged[:offset] + imports + merged[offset:]
    final = functions(merged)
    for name, node in current.items():
        if name not in REPLACED_FUNCTIONS and normalized(node) != normalized(final[name]):
            raise DeploymentError('preserved function changed unexpectedly: ' + name)
    compile(merged, 'worker.py', 'exec')
    return merged

def verify_live(target, expected=LIVE):
    for name, expected_sha in expected.items():
        path = target / name
        if path.is_symlink() or path.resolve().parent != target.resolve():
            raise DeploymentError('unexpected runtime file location: ' + name)
        if not path.is_file() or blob_sha(path.read_bytes()) != expected_sha:
            raise DeploymentError('runtime changed since inspection: ' + name)

def git_file(repo, revision, name):
    result = subprocess.run(['git','-C',str(repo),'show',revision+':'+name], capture_output=True)
    if result.returncode:
        raise DeploymentError('required reviewed git object is unavailable: ' + name)
    return result.stdout

def prepare_files(repo, revision, target):
    verify_live(target)
    base = git_file(repo, BASE, 'worker.py').decode('utf-8')
    optimized = git_file(repo, revision, 'worker.py').decode('utf-8')
    merged = build_worker((target/'worker.py').read_text(encoding='utf-8'),base,optimized)
    prepared = {name:git_file(repo,revision,name) for name in UPDATED_FILES}
    prepared['worker.py'] = merged.encode('utf-8')
    for name, data in prepared.items():
        path=target/name
        if path.is_symlink() or path.resolve().parent!=target.resolve():
            raise DeploymentError('unexpected update file location: '+name)
        if name not in LIVE and path.exists() and path.read_bytes()!=data:
            raise DeploymentError('an unrecognized runtime module already exists: '+name)
        compile(data, name, 'exec')
    return prepared

def command(arguments, *, allow_failure=False):
    result = subprocess.run(arguments, capture_output=True, text=True)
    if result.returncode and not allow_failure:
        raise DeploymentError('command failed: ' + ' '.join(arguments[:4]))
    return result

def unit_value(name):
    return command(['systemctl','show',SERVICE,'--property='+name,'--value']).stdout.strip()

def service_environment(pid):
    # Credentials remain in memory; validation uses the actual service environment.
    try:
        entries = (Path('/proc')/str(pid)/'environ').read_bytes().split(b'\0')
        return {**os.environ, **{os.fsdecode(k):os.fsdecode(v) for entry in entries if b'=' in entry
                                for k,v in [entry.split(b'=',1)]}, 'PYTHONDONTWRITEBYTECODE':'1'}
    except OSError:
        raise DeploymentError('cannot read the worker environment; no deployment performed') from None

PROBE = """
import json
try:
    import worker
    from worker_config import worker_settings
    from database import connect_db
    from prototype_contracts import AI
    s=worker_settings()
    with connect_db() as c:
        active=c.execute("SELECT count(*) AS n FROM public.processing_jobs WHERE pipeline_version=%s "
            "AND status='RUNNING' AND lease_expires_at>clock_timestamp()",(AI,)).fetchone()['n']
        # The legacy combined worker may also be inside classification or recall.
        # Avoid interrupting those provider calls even when no submission is active.
        for table,predicate in (
            ('learning_classifications',"status='PENDING' AND lease_expires_at>clock_timestamp()"),
            ('recall_attempts',"grading_status='RUNNING' AND grading_lease_expires_at>clock_timestamp()"),
            ('recall_bank_items',"grading_status='RUNNING' AND lease_expires_at>clock_timestamp()"),
        ):
            if c.execute('SELECT to_regclass(%s) AS table_name',('public.'+table,)).fetchone()['table_name']:
                active+=c.execute('SELECT count(*) AS n FROM public.'+table+' WHERE '+predicate).fetchone()['n']
    print(json.dumps({'aiPath':str(s.repo),'mock':s.mock,'enabled':s.enabled,'activeJobs':active}))
except Exception as error:
    print(json.dumps({'errorType':type(error).__name__}))
    raise SystemExit(1)
"""

def probe(target, environment):
    result = subprocess.run([str(target/'.venv/bin/python'),'-c',PROBE], cwd=target, env=environment,
                            capture_output=True,text=True,timeout=30)
    if result.returncode:
        raise DeploymentError('worker import/DB probe failed; provider calls were not made')
    try:
        value = json.loads(result.stdout)
    except ValueError:
        raise DeploymentError('unexpected worker probe output') from None
    if value.get('aiPath') != AI_PATH or value.get('mock') is not False or value.get('enabled') is not True:
        raise DeploymentError('worker configuration differs from the inspected deployment')
    return value

def atomic_write(path, content, mode=0o644):
    descriptor, temporary = tempfile.mkstemp(prefix='.latency-',dir=path.parent)
    try:
        with os.fdopen(descriptor,'wb') as stream:
            os.chmod(temporary,mode)
            stream.write(content);stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,path)
    finally:
        Path(temporary).unlink(missing_ok=True)

def install_files(target, prepared, originals):
    for name, content in prepared.items():
        path=target/name
        if path.is_symlink() or path.resolve().parent != target.resolve():
            raise DeploymentError('unsafe update location: '+name)
        mode=originals[name][1] if originals[name] is not None else 0o644
        atomic_write(path,content,mode)

def restore_files(target, originals):
    for name, original in originals.items():
        path=target/name
        if original is None:
            path.unlink(missing_ok=True)
        else:
            atomic_write(path,*original)

def apply_update(target, prepared, environment):
    originals = {name:((target/name).read_bytes(),stat.S_IMODE((target/name).stat().st_mode))
                 if (target/name).is_file() else None for name in prepared}
    protected={name:(target/name).read_bytes() for name in ('.env','worker_evaluation_storage.py','processing_storage.py')}
    backup=target.parent/('latency-backup-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    backup.mkdir(mode=0o700)
    for name, original in originals.items():
        if original is not None:atomic_write(backup/name,original[0],0o600)
    manifest={name:{'old':blob_sha(originals[name][0]) if originals[name] is not None else None,
                    'new':blob_sha(content)} for name,content in prepared.items()}
    atomic_write(backup/'manifest.json',json.dumps(manifest,indent=2).encode(),0o600)
    print('Backup: '+str(backup),flush=True)
    stopped=False
    modified=False
    try:
        verify_live(target)
        if probe(target,environment)['activeJobs']:
            raise DeploymentError('worker is busy; retry after the current job completes')
        stopped=True
        command(['sudo','-n','systemctl','stop',SERVICE])
        if probe(target,environment)['activeJobs']:
            raise DeploymentError('a job started during the stop window; original worker retained')
        modified=True
        install_files(target,prepared,originals)
        if any((target/name).read_bytes()!=data for name,data in protected.items()):
            raise DeploymentError('a protected runtime file changed')
        probe(target,environment)
        command(['sudo','-n','systemctl','start',SERVICE])
        time.sleep(3)
        if unit_value('ActiveState')!='active' or int(unit_value('MainPID') or '0')<=0:
            raise DeploymentError('updated worker did not stay active')
        print('PASS: '+SERVICE+' is active; live grading/storage fixes and AI path preserved.',flush=True)
        print('Only the v010 worker was restarted. No AI requests were made by validation.',flush=True)
    except BaseException:
        if stopped:
            command(['sudo','-n','systemctl','stop',SERVICE],allow_failure=True)
            if modified:restore_files(target,originals)
            restarted=command(['sudo','-n','systemctl','start',SERVICE],allow_failure=True)
            print('Restored original server files; restart exit code: '+str(restarted.returncode),flush=True)
        raise

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--revision',required=True,help='Reviewed full commit SHA already fetched into the server repository')
    parser.add_argument('--apply',action='store_true',help='Back up and apply to the inspected v010 worker')
    args=parser.parse_args()
    if not re.fullmatch('[0-9a-f]{40}',args.revision):
        raise DeploymentError('a full reviewed commit SHA is required')
    target=TARGET.resolve(strict=True)
    if target!=TARGET or unit_value('WorkingDirectory')!=str(TARGET) or unit_value('ActiveState')!='active':
        raise DeploymentError('the v010 worker location/state changed')
    prepared=prepare_files(REPO,args.revision,target)
    environment=service_environment(int(unit_value('MainPID')))
    state=probe(target,environment)
    print('Target: '+str(target))
    print('Prepared: '+', '.join(prepared))
    print('Preserved: live evaluation logic, evaluation storage, processing storage, .env and AI path')
    print('Active jobs: '+str(state['activeJobs']),flush=True)
    if not args.apply:
        print('Check complete. No files or services changed.')
        return
    if state['activeJobs']:
        raise DeploymentError('worker is busy; retry after the current job completes')
    command(['sudo','-n','true'])
    import fcntl
    with (target.parent/'.worker-latency-deploy.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        apply_update(target,prepared,environment)

if __name__=='__main__':
    try:
        main()
    except DeploymentError as error:
        raise SystemExit(str(error)) from None
