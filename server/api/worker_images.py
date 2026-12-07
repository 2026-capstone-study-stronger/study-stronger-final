"""불변 내용 주소로 쪽 이미지를 저장한다. 공개 정적 디렉터리로 노출하지 않는다."""
import hashlib
import os
import re
import tempfile
from pathlib import Path
from local_study_config import local_study_settings
from prototype_contracts import ContractError

def image_path(key,*,settings=None):
    root=(settings if settings is not None else local_study_settings()).storage_dir
    if not re.fullmatch(r'ai-pages/[0-9a-f]{2}/[0-9a-f]{64}\.(jpg|png)',key):raise ContractError('invalid image key')
    path=root/key
    if not path.resolve().is_relative_to(root):raise ContractError('image path outside storage')
    return path

def same_stored_image(path,size,sha):
    """Reuse content-addressed bytes only after validating existing contents."""
    try:
        if path.stat().st_size!=size:return False
        digest=hashlib.sha256()
        with path.open('rb') as stream:
            remaining=size+1
            while remaining and (chunk:=stream.read(min(1024*1024,remaining))):
                remaining-=len(chunk)
                digest.update(chunk)
        return remaining==1 and digest.hexdigest()==sha
    except OSError:
        return False

def persist_images(images,pages):
    if len(images)!=len(pages):raise ContractError('page image count mismatch')
    settings=local_study_settings()
    records=[]
    for image,page in zip(images,pages):
        if any(image.get(k)!=page[k] for k in ('page','fileId','pageInFile','mimeType')):raise ContractError('page image manifest mismatch')
        content=image['content'];mime=image['imageMimeType']
        if not isinstance(content,bytes) or not content or len(content)>25*1024*1024 or mime not in ('image/jpeg','image/png'):raise ContractError('invalid page image')
        sha=hashlib.sha256(content).hexdigest();ext='jpg' if mime=='image/jpeg' else 'png'
        key=f'ai-pages/{sha[:2]}/{sha}.{ext}';path=image_path(key,settings=settings)
        path.parent.mkdir(parents=True,exist_ok=True)
        if same_stored_image(path,len(content),sha):
            records.append((page['page'],key,mime,len(content),sha))
            continue
        # 키가 digest를 포함하므로 다른 워커의 동일 이미지와도 안전하게 교체된다.
        temporary=None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
                temporary=Path(f.name);os.chmod(temporary,0o600);f.write(content);f.flush();os.fsync(f.fileno())
            os.replace(temporary,path)
        finally:
            if temporary:temporary.unlink(missing_ok=True)
        records.append((page['page'],key,mime,len(content),sha))
    return records

def verified_image(record):
    path=image_path(record['storage_key'])
    if path.stat().st_size!=record['byte_size'] or hashlib.sha256(path.read_bytes()).hexdigest()!=record['sha256'].strip():raise OSError('stored page image changed')
    return path
