"""Private, content-addressed question files. Run only from the administrator importer."""
import hashlib
import os
import shutil
import tempfile
from pathlib import Path, PurePosixPath
from uuid import NAMESPACE_URL, uuid5

from PIL import Image
from psycopg.types.json import Jsonb

COLLECTION_OWNER_ID = uuid5(NAMESPACE_URL, 'study-stronger:question-collection-owner')


def relative_file(value):
    p = PurePosixPath(value)
    if not value or p.is_absolute() or '..' in p.parts or '\\' in value or '\x00' in value:
        raise ValueError('자산은 루트 안의 상대경로여야 합니다.')
    return p


def file_hash(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda: f.read(1024*1024), b''):
            h.update(b)
    return h.hexdigest()


class QuestionAssets:
    def __init__(self, root, storage, manifest):
        self.root, self.storage = Path(root).resolve(), Path(storage).resolve()
        entries = manifest.get('images', []) + manifest.get('originals', [])
        self.entries = {e['file']: e for e in entries}
        if len(self.entries) != len(entries):
            raise ValueError('중복된 자산 manifest 경로입니다.')
        self.checked = {}

    def verify(self, name, digest):
        relative_file(name)
        p = (self.root / name).resolve()
        if not p.is_relative_to(self.root):
            raise ValueError('자산이 루트 밖을 가리킵니다.')
        metadata = self.entries.get(name)
        if not metadata or metadata['sha256'] != digest:
            raise ValueError('자산과 manifest SHA-256이 다릅니다: ' + name)
        if name in self.checked:
            return self.checked[name]
        if not p.is_file() or file_hash(p) != digest:
            raise ValueError('자산이 없거나 SHA-256이 다릅니다: ' + name)
        if p.suffix.lower() == '.png':
            with Image.open(p) as image:
                if image.format != 'PNG' or image.size != (metadata['width'], metadata['height']):
                    raise ValueError('이미지 크기/형식이 manifest와 다릅니다: ' + name)
                image.verify()
            mime, suffix = 'image/png', '.png'
        elif p.suffix.lower() == '.pdf':
            from pypdf import PdfReader
            with p.open('rb') as f:
                reader = PdfReader(f)
                # Some public EBS PDFs set an owner password but open with an
                # empty user password. Keep the original bytes/hash; only read
                # their page count. Password-protected files still fail closed.
                if reader.is_encrypted and not reader.decrypt(''):
                    raise ValueError('비밀번호가 필요한 PDF는 문항 자산으로 등록할 수 없습니다: ' + name)
                if len(reader.pages) != metadata['pages']:
                    raise ValueError('PDF 쪽 수/암호화를 확인하세요: ' + name)
            mime, suffix = 'application/pdf', '.pdf'
        else:
            raise ValueError('문항 자산은 PNG 또는 PDF만 지원합니다.')
        ident = uuid5(NAMESPACE_URL, 'study-stronger:question-asset:' + digest + suffix)
        storage_key = f'assets/{str(ident)[:2]}/{ident}{suffix}'
        result = dict(path=p, id=ident, storage_key=storage_key, byte_size=p.stat().st_size,
                      sha256=digest, mime_type=mime, page_count=metadata.get('pages'), metadata=metadata)
        self.checked[name] = result
        return result

    def verify_all(self):
        for name, metadata in self.entries.items():
            self.verify(name, metadata['sha256'])
        return len(self.checked)

    def register_all(self, c):
        # Keep also original answer-key PDFs that are not an individual explanation asset.
        for name, metadata in self.entries.items():
            self.register(c, name, metadata['sha256'])

    def register(self, c, name, digest):
        item = self.verify(name, digest)
        target = self.storage / item['storage_key']
        if not target.resolve().is_relative_to(self.storage):
            raise ValueError('저장 경로가 루트 밖을 가리킵니다.')
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            if file_hash(target) != digest:
                raise ValueError('기존 비공개 저장 파일의 해시가 다릅니다.')
        else:
            # Immutable hash keys make a retry safe. A DB rollback may leave an unreferenced file.
            fd, tmp = tempfile.mkstemp(dir=target.parent, suffix='.part')
            try:
                with os.fdopen(fd, 'wb') as out, item['path'].open('rb') as src:
                    shutil.copyfileobj(src, out)
                    out.flush(); os.fsync(out.fileno())
                os.replace(tmp, target)
            finally:
                Path(tmp).unlink(missing_ok=True)
        old = c.execute('SELECT * FROM public.file_assets WHERE id=%s', (item['id'],)).fetchone()
        if old:
            if (old['sha256'].strip() != digest or old['storage_key'] != item['storage_key']
                    or old['asset_kind'] != 'QUESTION_ASSET' or old['visibility'] != 'PRIVATE'
                    or old['status'] != 'READY' or old['owner_id'] != COLLECTION_OWNER_ID
                    or old['byte_size'] != item['byte_size'] or old['mime_type'] != item['mime_type']
                    or old['page_count'] != item['page_count']):
                raise ValueError('기존 자산 ID의 메타데이터가 다릅니다.')
        else:
            c.execute("INSERT INTO public.file_assets(id,owner_id,visibility,asset_kind,storage_key,mime_type,byte_size,sha256,page_count,status,verified_at) "
                      "VALUES(%s,%s,'PRIVATE','QUESTION_ASSET',%s,%s,%s,%s,%s,'READY',now())",
                      (item['id'], COLLECTION_OWNER_ID, item['storage_key'], item['mime_type'], item['byte_size'], digest, item['page_count']))
        return item['id']

    def link(self, c, version_id, body, inventory):
        refs = [(i, a.role, a.file, a.sha256) for i, a in enumerate(body.assets, 1)]
        for key, role in [('questionOriginal', 'QUESTION_SOURCE'), ('explanationOriginal', 'EXPLANATION_SOURCE')]:
            a = inventory.get(key)
            if a:
                refs.append((1, role, a['file'], a['sha256']))
        for position, role, name, digest in refs:
            asset_id = self.register(c, name, digest)
            c.execute('INSERT INTO public.question_version_assets(question_version_id,position_no,file_asset_id,role,original_path,provenance) '
                      'VALUES(%s,%s,%s,%s,%s,%s)',
                      (version_id, position, asset_id, role, name, Jsonb(self.entries[name])))
