"""PDF/PNG/JPEG 원본 검증과 로컬 디스크 저장. 클라이언트 파일명은 경로로 쓰지 않는다."""

import hashlib
import math
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from local_study_config import LocalStudySettings


def fail(status: int, code: str, message: str):
    raise HTTPException(status_code=status, detail={'errorCode': code, 'message': message})


@dataclass(frozen=True)
class SourceInfo:
    mime_type: str
    asset_kind: str
    extension: str
    dimensions: tuple[tuple[int, int], ...]

    @property
    def page_count(self):
        return len(self.dimensions) if self.asset_kind == 'SOURCE_PDF' else None


def inspect_source(path: Path, settings: LocalStudySettings) -> SourceInfo:
    with path.open('rb') as stream:
        signature = stream.read(16)
    try:
        if signature.startswith(b'%PDF-'):
            # 실제 파싱 가능한 PDF만 READY로 만든다. 암호화 PDF는 이 단계에서 제외.
            with path.open('rb') as stream:
                reader = PdfReader(stream, strict=True)
                if reader.is_encrypted:
                    fail(415, 'ENCRYPTED_PDF', '암호를 해제한 PDF를 업로드하세요.')
                count = len(reader.pages)
                if not 1 <= count <= settings.max_pdf_pages:
                    fail(413, 'PDF_PAGE_LIMIT', f'PDF는 1~{settings.max_pdf_pages}페이지까지 가능합니다.')
                dimensions = []
                for page in reader.pages:
                    scale = float(page.user_unit)
                    width = float(page.cropbox.width) * scale
                    height = float(page.cropbox.height) * scale
                    if page.rotation % 180:
                        width, height = height, width
                    if not all(math.isfinite(n) and 0 < n <= 100_000 for n in (width, height)):
                        fail(415, 'INVALID_SOURCE', 'PDF 페이지의 크기를 확인할 수 없습니다.')
                    # PDF 기준 좌표는 표시 방향을 반영한 72dpi point, 이미지는 pixel.
                    dimensions.append((math.ceil(width), math.ceil(height)))
                return SourceInfo('application/pdf', 'SOURCE_PDF', 'pdf', tuple(dimensions))
        if signature.startswith(b'\x89PNG\r\n\x1a\n') or signature.startswith(b'\xff\xd8\xff'):
            with Image.open(path) as image:
                width, height = image.size
                if width * height > settings.max_image_pixels:
                    fail(413, 'IMAGE_PIXEL_LIMIT', '이미지 해상도가 업로드 한도를 초과합니다.')
                if image.format not in ('PNG', 'JPEG') or getattr(image, 'n_frames', 1) != 1:
                    fail(415, 'UNSUPPORTED_IMAGE', '정지 PNG 또는 JPEG 이미지를 사용하세요.')
                fmt = image.format
                image.verify()
            # verify만으로 모든 JPEG 절단 오류가 잡히지는 않으므로 실제 decode도 검사한다.
            with Image.open(path) as image:
                image.load()
                # PNG EXIF 접근도 decode를 유발할 수 있으므로 verify 이후 다시 연다.
                if image.getexif().get(274, 1) in (5, 6, 7, 8):
                    width, height = height, width
            return SourceInfo('image/png' if fmt == 'PNG' else 'image/jpeg',
                              'SOURCE_IMAGE', 'png' if fmt == 'PNG' else 'jpg', ((width, height),))
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        fail(413, 'IMAGE_PIXEL_LIMIT', '이미지 해상도가 업로드 한도를 초과합니다.')
    except (PyPdfError, UnidentifiedImageError, OSError, ValueError, IndexError, KeyError, OverflowError, RecursionError):
        fail(415, 'INVALID_SOURCE', '손상된 파일입니다. 정상적인 PDF·PNG·JPEG 원본을 사용하세요.')
    fail(415, 'UNSUPPORTED_SOURCE', 'PDF·PNG·JPEG만 업로드할 수 있습니다.')


def stage_source(stream: BinaryIO, filename: str | None, declared_mime: str | None,
                 settings: LocalStudySettings):
    staging = settings.storage_dir / 'staging'
    staging.mkdir(parents=True, exist_ok=True)
    tmp_path = None
    try:
        digest = hashlib.sha256()
        size = 0
        with tempfile.NamedTemporaryFile(dir=staging, suffix='.part', delete=False) as target:
            tmp_path = Path(target.name)
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    fail(413, 'UPLOAD_SIZE_LIMIT', '파일 크기가 업로드 한도를 초과합니다.')
                digest.update(chunk)
                target.write(chunk)
            target.flush()
            os.fsync(target.fileno())
        if size == 0:
            fail(415, 'EMPTY_SOURCE', '빈 파일은 업로드할 수 없습니다.')
        info = inspect_source(tmp_path, settings)
        extension = Path(filename or '').suffix.lower()
        allowed = {'.pdf'} if info.extension == 'pdf' else ({'.png'} if info.extension == 'png' else {'.jpg', '.jpeg'})
        if extension not in allowed:
            fail(415, 'SOURCE_TYPE_MISMATCH', '확장자와 실제 파일 형식이 일치해야 합니다.')
        if declared_mime and declared_mime.split(';', 1)[0].lower() not in (info.mime_type, 'application/octet-stream'):
            fail(415, 'SOURCE_TYPE_MISMATCH', '전송한 파일 형식과 실제 파일 내용이 다릅니다.')
        return tmp_path, size, digest.hexdigest(), info
    except BaseException:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise


def source_path(settings: LocalStudySettings, storage_key: str) -> Path:
    if not re.fullmatch(r'assets/[0-9a-f]{2}/[0-9a-f-]{36}\.(pdf|png|jpg)', storage_key):
        fail(503, 'STORAGE_UNAVAILABLE', '저장된 파일의 위치를 확인할 수 없습니다.')
    path = settings.storage_dir / storage_key
    # DB 키라도 신뢰하지 않는다. 심볼릭 링크를 포함해 root 밖으로 나가지 못한다.
    if not path.resolve().is_relative_to(settings.storage_dir):
        fail(503, 'STORAGE_UNAVAILABLE', '저장된 파일의 위치를 확인할 수 없습니다.')
    return path


def verified_path(settings: LocalStudySettings, asset: dict) -> Path:
    path = source_path(settings, asset['storage_key'])
    try:
        if path.stat().st_size != asset['byte_size']:
            fail(503, 'STORAGE_UNAVAILABLE', '저장된 원본이 없거나 변경되었습니다. 파일 저장소를 확인하세요.')
        digest = hashlib.sha256()
        with path.open('rb') as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        if digest.hexdigest() != asset['sha256'].strip():
            fail(503, 'STORAGE_UNAVAILABLE', '저장된 원본이 변경되었습니다. 파일 저장소를 확인하세요.')
        return path
    except OSError:
        fail(503, 'STORAGE_UNAVAILABLE', '저장된 원본이 없습니다. 파일 저장소를 확인하세요.')


def read_verified_source(settings: LocalStudySettings, asset: dict) -> bytes:
    """Read once and verify the exact bytes that will be passed to the adapter.

    Keep verified_path for download endpoints. The worker needs bytes, so reading
    the file again after verified_path would duplicate disk I/O and allow the
    checked bytes to differ from the bytes actually submitted to the adapter.
    """
    path = source_path(settings, asset['storage_key'])
    expected = asset['byte_size']
    if isinstance(expected, bool) or not isinstance(expected, int) or expected < 1:
        fail(503, 'STORAGE_UNAVAILABLE', '저장된 원본의 크기를 확인할 수 없습니다.')
    try:
        with path.open('rb') as stream:
            if os.fstat(stream.fileno()).st_size != expected:
                fail(503, 'STORAGE_UNAVAILABLE', '저장된 원본이 없거나 변경되었습니다. 파일 저장소를 확인하세요.')
            # One extra byte detects growth after fstat without an unbounded read.
            content = stream.read(expected + 1)
        if len(content) != expected or hashlib.sha256(content).hexdigest() != asset['sha256'].strip():
            fail(503, 'STORAGE_UNAVAILABLE', '저장된 원본이 변경되었습니다. 파일 저장소를 확인하세요.')
        return content
    except OSError:
        fail(503, 'STORAGE_UNAVAILABLE', '저장된 원본이 없습니다. 파일 저장소를 확인하세요.')
