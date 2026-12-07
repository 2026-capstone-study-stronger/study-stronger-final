"""This host's v010 test deployment only. Run after isolated regression tests pass.

Adds a recall-only API/worker behind a new path. Never restarts existing API/BKT
workers or touches the production database. All backups/config stay outside Git.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

import psycopg
from psycopg.rows import dict_row
from dotenv import dotenv_values

ROOT=Path(__file__).resolve().parents[3]
HOST_ROOT=Path('/home/ubuntu/study-stronger-server')
RELEASE=HOST_ROOT/'backups/deployments/recall-bank-20261116'
ARTIFACTS=HOST_ROOT/'backups/recall-bank-20261116'
SOCKET=HOST_ROOT/'backups/deployments/v010-team-test-20261113/.pg-socket'
PYTHON=HOST_ROOT/'.venv/bin/python'
UNITS=['study-v010-recall-bank-api.service','study-v010-recall-bank-worker.service']


def admin():
    return psycopg.connect(host=str(SOCKET),port=5433,dbname='study_rpg_v010',user='ubuntu',
                           autocommit=True,row_factory=dict_row)


def main():
    if RELEASE.exists():
        raise SystemExit('Release already exists; inspect/restart it explicitly instead of replacing it.')
    current=Path(subprocess.check_output(['systemctl','show','study-v010-api.service','-p','WorkingDirectory','--value'],text=True).strip())
    values=dict(dotenv_values(current/'.env',interpolate=False))
    if values.get('DB_NAME')!='study_rpg_v010' or values.get('DB_PORT')!='5433':
        raise SystemExit('Refusing any database except v010 on 5433.')
    ai_repo=Path(values.get('AI_REPO_PATH') or 'ai_model')
    if not ai_repo.is_absolute():ai_repo=current/ai_repo
    if not (ai_repo/'12_코드/pipeline/worker_adapter.py').is_file():
        raise SystemExit('Existing test AI runtime unavailable.')
    ARTIFACTS.mkdir(mode=0o700,parents=True,exist_ok=True)
    os.chmod(ARTIFACTS,0o700)
    with admin() as c:
        if c.execute("SELECT to_regclass('public.recall_bank_questions') AS t").fetchone()['t']:
            raise SystemExit('Recall bank is already installed; inspect migration state.')
        old_counts={t:c.execute('SELECT count(*) AS n FROM public.'+t).fetchone()['n']
                    for t in ('questions','question_versions','evaluation_results','recall_attempts','review_tasks')}
    dump=ARTIFACTS/'before-recall-bank.dump'
    with dump.open('wb') as output:
        os.chmod(dump,0o600)
        subprocess.run(['/usr/lib/postgresql/18/bin/pg_dump','-Fc','-h',str(SOCKET),'-p','5433',
                        '-U','ubuntu','-d','study_rpg_v010'],stdout=output,check=True)
    RELEASE.mkdir(mode=0o700,parents=True)
    archive=subprocess.Popen(['git','archive','HEAD'],cwd=ROOT,stdout=subprocess.PIPE)
    with tarfile.open(fileobj=archive.stdout,mode='r|') as contents:
        contents.extractall(RELEASE,filter='data')
    if archive.wait()!=0:raise RuntimeError('Archive failed')
    values.update(RECALL_BANK_ENABLED='true',RECALL_BANK_AUDIENCE='test',AI_REPO_PATH=str(ai_repo.resolve()))
    env=RELEASE/'.env'
    env.touch(mode=0o600)
    # JSON quoting preserves actual secret bytes without putting them in shell commands.
    env.write_text(''.join(k+'='+json.dumps(v,ensure_ascii=False)+'\n' for k,v in values.items() if v is not None))
    os.chmod(env,0o600)
    sys.path.insert(0,str(RELEASE))
    from recall_bank_import import import_bank
    with admin() as c:
        c.execute((RELEASE/'sql/20261116_recall_bank.sql').read_text(),prepare=False)
        imported=import_bank(c,status='ACTIVE')
        assert imported['inserted']==480 and import_bank(c)['reused']==480
        after={t:c.execute('SELECT count(*) AS n FROM public.'+t).fetchone()['n'] for t in old_counts}
        assert after==old_counts
    commands=[f'{PYTHON} -m uvicorn main:app --host 127.0.0.1 --port 8012 --no-proxy-headers',
              f'{PYTHON} recall_bank_worker.py']
    for unit,command in zip(UNITS,commands):
        path=ARTIFACTS/unit
        path.write_text('[Unit]\nDescription=Study Stronger v010 recall bank\nAfter=network.target study-v010-db.service\n'
            '[Service]\nType=simple\nUser=ubuntu\nWorkingDirectory='+str(RELEASE)+'\nExecStart='+command+
            '\nRestart=on-failure\nRestartSec=3\nUMask=0077\nNoNewPrivileges=true\n'
            '[Install]\nWantedBy=multi-user.target\n')
        subprocess.run(['sudo','-n','install','-m','644',str(path),'/etc/systemd/system/'+unit],check=True)
    subprocess.run(['sudo','-n','systemctl','daemon-reload'],check=True)
    subprocess.run(['sudo','-n','systemctl','enable','--now',*UNITS],check=True)
    import httpx
    import time
    for _ in range(50):
        try:
            if httpx.get('http://127.0.0.1:8012/health',timeout=2).status_code==200:break
        except httpx.TransportError:pass
        time.sleep(.2)
    else:raise RuntimeError('Recall API startup failed')
    caddy=Path('/etc/caddy/Caddyfile')
    original=caddy.read_bytes()
    (ARTIFACTS/'Caddyfile.before').write_bytes(original)
    marker='v010.15-134-69-148.sslip.io {'
    text=original.decode()
    if text.count(marker)!=1:raise RuntimeError('Expected one v010 host')
    text=text.replace(marker,marker+'\n\thandle /api/v1/recall-bank/* {\n\t\treverse_proxy 127.0.0.1:8012\n\t}',1)
    proposed=ARTIFACTS/'Caddyfile.recall-bank'
    proposed.write_text(text)
    subprocess.run(['sudo','-n','caddy','validate','--config',str(proposed),'--adapter','caddyfile'],check=True)
    if caddy.read_bytes()!=original:raise RuntimeError('Caddy config changed concurrently; rebase the recall route.')
    subprocess.run(['sudo','-n','install','-m','644',str(proposed),str(caddy)],check=True)
    try:
        subprocess.run(['sudo','-n','systemctl','reload','caddy'],check=True)
    except Exception:
        subprocess.run(['sudo','-n','install','-m','644',str(ARTIFACTS/'Caddyfile.before'),str(caddy)],check=True)
        subprocess.run(['sudo','-n','systemctl','reload','caddy'],check=True)
        raise
    report={'database':'study_rpg_v010','port':5433,'import':imported,'legacyCountsBefore':old_counts,
            'legacyCountsAfter':after,'productionChanged':False,'existingApiAndBktWorkersChanged':False,
            'sourceCommit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
            'caddyBeforeSha256':hashlib.sha256(original).hexdigest(),'release':str(RELEASE)}
    (ARTIFACTS/'deployment.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':main()
