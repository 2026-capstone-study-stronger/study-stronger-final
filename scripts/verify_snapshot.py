"""Check every included original-source file against the frozen manifest."""
import hashlib
import json
from pathlib import Path
import sys
root=Path(__file__).resolve().parents[1]
entries=json.loads((root/'provenance/files.json').read_text(encoding='utf-8'))
errors=[]
for row in entries:
    path=(root/row['path']).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        errors.append(row['path']+': missing or invalid path'); continue
    data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=row['sha256']:
        errors.append(row['path']+': SHA-256 mismatch')
    blob=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
    if blob!=row['gitBlob']:
        errors.append(row['path']+': Git blob mismatch')
if errors:
    print('\n'.join(errors)); sys.exit(1)
print(f'PASS: {len(entries)} original source files match SHA-256 and Git blob IDs.')
