"""Run one frozen component; never applies SQL or changes a remote service."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
from dotenv import dotenv_values

root=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('component',choices=['api','worker','background','portal'])
p.add_argument('--env',default='config/local.env')
a=p.parse_args()
file=(root/a.env).resolve()
if not file.is_file():
    p.error('Copy the corresponding config/*.env.example and fill your local settings first.')
env=os.environ.copy()
env.update({k:v for k,v in dotenv_values(file,interpolate=False).items() if v is not None})
env.setdefault('AI_REPO_PATH',str(root/'ai'))
env.setdefault('UPLOAD_STORAGE_DIR',str(root/'runtime/uploads'))
env.setdefault('PYTHONUTF8','1')
env.setdefault('PYTHONDONTWRITEBYTECODE','1')
paths={'api':'server/api','worker':'server/worker','background':'server/worker','portal':'server/web_portal'}
args={'api':['-m','uvicorn','main:app','--host','127.0.0.1','--port','8000'],
      'worker':['worker.py','--queue','pipeline'],
      'background':['worker.py','--queue','background'],
      'portal':['-m','uvicorn','web_beta:app','--host','127.0.0.1','--port','8013']}
sys.exit(subprocess.call([sys.executable,*args[a.component]],cwd=root/paths[a.component],env=env))
