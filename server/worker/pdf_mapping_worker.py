"""Dedicated queue consumer: python pdf_mapping_worker.py [--once]. Linux worker only."""
import argparse
import json
import logging
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from database import connect_db
from local_study import ready_asset
from local_study_config import PDF_RANGE_MAX_SOURCE_BYTES, PDF_RANGE_MAX_SOURCE_PAGES, local_study_settings
from pdf_page_mapping import VERSION
from source_storage import read_verified_source

TIMEOUT = 180
log = logging.getLogger(__name__)


def claim(c):
    # Same SKIP LOCKED / expiring-token pattern as the AI queue, disjoint table.
    return c.execute("""
        WITH next AS (
            SELECT owner_id,file_id,sha256,algorithm_version FROM public.pdf_mapping_jobs
            WHERE algorithm_version=%s AND (status='QUEUED' OR
                (status='RUNNING' AND lease_until <= clock_timestamp()))
            ORDER BY created_at,file_id LIMIT 1 FOR UPDATE SKIP LOCKED
        ) UPDATE public.pdf_mapping_jobs j SET status='RUNNING',lease_token=%s,
            lease_until=clock_timestamp()+(%s*interval '1 second'),
            attempts=attempts+1,updated_at=now()
          FROM next WHERE (j.owner_id,j.file_id,j.sha256,j.algorithm_version)=
                    (next.owner_id,next.file_id,next.sha256,next.algorithm_version)
          RETURNING j.*
    """, (VERSION, uuid4(), TIMEOUT + 60)).fetchone()


def bounded_analysis(content, count, timeout=TIMEOUT):
    script = Path(__file__).with_name('pdf_page_analysis.py')
    with subprocess.Popen([sys.executable, script, str(count)], start_new_session=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        try:
            output, _ = proc.communicate(content, timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)  # also stop this parser's OCR child
            proc.communicate()
            raise
        if proc.returncode:
            raise ValueError('parser failed')
    result = json.loads(output)
    if len(result['pages']) != count:
        raise ValueError('incomplete result')
    return result


def run_once(c):
    with c.transaction():
        job = claim(c)
    if not job:
        return False
    result, error = None, None
    if job['attempts'] > 3:
        error = 'CLAIM_LIMIT'
    else:
        try:
            asset = ready_asset(c, job['file_id'], owner=job['owner_id'])
            settings = local_study_settings()
            if (asset['asset_kind'] != 'SOURCE_PDF' or asset['sha256'] != job['sha256']
                    or not 1 <= asset['page_count'] <= PDF_RANGE_MAX_SOURCE_PAGES
                    or not 1 <= asset['byte_size'] <= min(settings.max_upload_bytes, PDF_RANGE_MAX_SOURCE_BYTES)):
                error = 'SOURCE_MISMATCH'
            else:
                result = bounded_analysis(read_verified_source(settings, asset), asset['page_count'])
        except HTTPException:
            error = 'SOURCE_UNAVAILABLE'
        except subprocess.TimeoutExpired:
            error = 'MAPPING_TIMEOUT'
        except (OSError, ValueError):
            error = 'ANALYSIS_FAILED'
    with c.transaction():
        saved = c.execute("""
            UPDATE public.pdf_mapping_jobs SET status=%s,result=%s,error_code=%s,
                lease_token=NULL,lease_until=NULL,updated_at=now()
            WHERE owner_id=%s AND file_id=%s AND sha256=%s AND algorithm_version=%s
                AND lease_token=%s AND lease_until>clock_timestamp()
        """, ('FAILED' if error else 'READY', Jsonb(result) if result is not None else None, error,
              job['owner_id'], job['file_id'], job['sha256'], VERSION, job['lease_token']))
        if not saved.rowcount:
            log.warning('Mapping lease expired; discarded result')
        elif error:
            log.warning('Mapping job failed: %s', error)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args()
    while True:
        with connect_db() as c:
            worked = run_once(c)
        if args.once:
            break
        if not worked:
            time.sleep(2)


if __name__ == '__main__':
    main()
