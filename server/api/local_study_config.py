"""Storage limits and opt-in localhost diagnostics. Legacy IDs are audit-only."""

import os
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from dotenv import dotenv_values

from database import DatabaseConfigurationError

PROJECT_DIR = Path(__file__).resolve().parent
PDF_RANGE_MAX_SOURCE_PAGES = 400
PDF_RANGE_MAX_SOURCE_BYTES = 10 * 1024 * 1024
# Preserved for read-only legacy-data audits and historical test fixtures only.
DEV_USER_ID = UUID('fe4e68be-075e-4bf8-9f22-7c471c95b001')
DEV_NICKNAME = '로컬 학습 개발용'


@dataclass(frozen=True)
class LocalStudySettings:
    enabled: bool
    storage_dir: Path
    max_upload_bytes: int
    max_pdf_pages: int
    max_image_pixels: int


def local_study_settings() -> LocalStudySettings:
    values = dotenv_values(PROJECT_DIR / '.env', interpolate=False)

    def value(key, default):
        return os.environ.get(key, values.get(key) or default)

    def integer(key, default, low, high):
        try:
            result = int(value(key, str(default)))
        except ValueError as error:
            raise DatabaseConfigurationError(f'{key}에는 정수를 입력하세요.') from error
        if not low <= result <= high:
            raise DatabaseConfigurationError(f'{key} 범위를 확인하세요: {low}~{high}.')
        return result

    enabled = value('LOCAL_STUDY_ENABLED', 'false').strip().lower()
    if enabled not in ('true', 'false'):
        raise DatabaseConfigurationError('LOCAL_STUDY_ENABLED는 true 또는 false여야 합니다.')
    storage_dir = Path(value('UPLOAD_STORAGE_DIR', 'storage'))
    if not storage_dir.is_absolute():
        storage_dir = PROJECT_DIR / storage_dir
    return LocalStudySettings(
        enabled=enabled == 'true', storage_dir=storage_dir.resolve(),
        max_upload_bytes=integer('UPLOAD_MAX_BYTES', 20 * 1024 * 1024, 1024, 100 * 1024 * 1024),
        max_pdf_pages=integer('UPLOAD_MAX_PDF_PAGES', 20, 1, 1000),
        max_image_pixels=integer('UPLOAD_MAX_IMAGE_PIXELS', 40_000_000, 1, 80_000_000),
    )
