"""Build the allowlisted UI/API handoff; never includes credentials or backups."""
import hashlib
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/'docs/RECALL_BANK_UI_API_HANDOFF_20261116.zip'
FILES={
    'README.md':'docs/handoff/recall-bank/README.md',
    'ui/UI_PREVIEW.html':'docs/handoff/recall-bank/UI_PREVIEW.html',
    'flutter/recall_bank_api.dart':'flutter_example/recall_bank_api.dart',
    'flutter/recall_bank_page.dart':'flutter_example/recall_bank_page.dart',
    'api/RECALL_BANK.openapi.json':'docs/api/RECALL_BANK.openapi.json',
    'api/requests.http':'docs/handoff/recall-bank/requests.http',
    'docs/RECALL_BANK_INTEGRATION.md':'docs/RECALL_BANK_INTEGRATION.md',
    'docs/RECALL_BANK_LIVE_20261116.md':'docs/RECALL_BANK_LIVE_20261116.md',
    'docs/RECALL_BANK_VALIDATION.json':'docs/RECALL_BANK_VALIDATION.json',
}


def build():
    files={name:(ROOT/path).read_bytes() for name,path in FILES.items()}
    for path in sorted((ROOT/'docs/handoff/recall-bank/examples').glob('*')):
        if path.is_file():files['api/examples/'+path.name]=path.read_bytes()
    manifest={'apiBaseUrl':'https://v010.15-134-69-148.sslip.io/api/v1',
        'serverImplementationCommit':'11ffdd626f0de6865f4536f2bff0d56d6dabdcff',
        'containsCredentials':False,'uiSamplesAreSynthetic':True,
        'files':{name:hashlib.sha256(content).hexdigest() for name,content in files.items()}}
    files['manifest.json']=(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode()
    with zipfile.ZipFile(OUTPUT,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for name,content in files.items():
            info=zipfile.ZipInfo('recall-bank-handoff/'+name,date_time=(2026,11,16,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            info.external_attr=0o100644<<16
            archive.writestr(info,content)
    with zipfile.ZipFile(OUTPUT) as archive:
        assert archive.testzip() is None
        assert len(archive.namelist())==len(files)
    print(json.dumps({'file':str(OUTPUT),'entries':len(files),'bytes':OUTPUT.stat().st_size,
                      'sha256':hashlib.sha256(OUTPUT.read_bytes()).hexdigest()},ensure_ascii=False))


if __name__=='__main__':build()
