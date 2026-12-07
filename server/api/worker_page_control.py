"""Worker-only provider admission and page recovery; neither holds a transaction during I/O."""
import time
from contextlib import contextmanager


@contextmanager
def provider_slot(limit, remaining, *, connection_factory=None, timeout=90):
    if connection_factory is None:
        from database import connect_db
        connection_factory = connect_db
    end = time.monotonic() + timeout

    def left():
        budget = end - time.monotonic()
        job_budget = remaining()
        if job_budget is not None:
            budget = min(budget, job_budget)
        if budget <= 0:
            raise TimeoutError('provider slot deadline exceeded')
        return budget

    # Dedicated autocommit session. Closing it also releases the slot on process death.
    left()
    with connection_factory() as c:
        while True:
            for slot in range(limit):
                left()
                if c.execute('SELECT pg_try_advisory_lock(%s::int,%s::int) AS acquired',
                             (0x53534149, slot)).fetchone()['acquired']:
                    left()
                    yield
                    return
            time.sleep(min(.1, left()))


class PageCheckpoint:
    def __init__(self, connection, job, revision):
        self.c, self.job = connection, job
        self.key = (job['owner_id'], job['submission_id'], job['input_sha256'], revision)

    def load(self, profile):
        rows = self.c.execute('SELECT page_no,reading FROM public.transcription_page_cache '
                              'WHERE (owner_id,submission_id,input_sha256,ai_revision,profile)=(%s,%s,%s,%s,%s)',
                              (*self.key, profile)).fetchall()
        return {r['page_no']: r['reading'] for r in rows}

    def save(self, profile, number, page):
        from processing_storage import locked_job
        from psycopg.types.json import Jsonb
        with self.c.transaction():
            locked_job(self.c, self.job['owner_id'], self.job['id'], self.job['lease_token'], 'TRANSCRIPTION')
            self.c.execute('INSERT INTO public.transcription_page_cache '
                           '(owner_id,submission_id,input_sha256,ai_revision,profile,page_no,reading) '
                           'VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',
                           (*self.key, profile, number, Jsonb(page)))

    def clear(self):
        self.c.execute('DELETE FROM public.transcription_page_cache WHERE owner_id=%s AND submission_id=%s',
                       self.key[:2])
