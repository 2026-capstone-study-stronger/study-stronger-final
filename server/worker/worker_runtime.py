"""Content-free timing metrics. This module never schedules provider calls."""
import json
import logging
import time
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar

log = logging.getLogger('worker.metrics')
TOKEN_FIELDS = ('input_tokens', 'output_tokens', 'cache_read_input_tokens',
                'cache_creation_input_tokens')
_context = ContextVar('worker_timing_context', default=(None, None))


def emit_timing(stage, seconds, *, status='ok', job=None, item_index=None, **fields):
    context_job, context_item = _context.get()
    job = job if job is not None else context_job
    item_index = item_index if item_index is not None else context_item
    record = {'event': 'ai_timing', 'stage': stage, 'seconds': round(seconds, 4),
              'status': status, **fields}
    if job is not None:
        record['jobId'] = str(job['id'])
        record['jobKind'] = job['job_kind']
    if item_index is not None:
        record['itemIndex'] = item_index
    log.info('%s', json.dumps(record, ensure_ascii=True, separators=(',', ':')))


@contextmanager
def timed_stage(stage, *, job=None, item_index=None):
    started = time.perf_counter()
    status = 'ok'
    previous_job, previous_item = _context.get()
    job = job if job is not None else previous_job
    item_index = item_index if item_index is not None else previous_item
    token = _context.set((job, item_index))
    try:
        yield
    except BaseException:
        status = 'error'
        raise
    finally:
        try:
            emit_timing(stage, time.perf_counter() - started, status=status,
                        job=job, item_index=item_index)
        finally:
            _context.reset(token)


class MeteredClient:
    """Observe the unchanged AI client's calls without scheduling or prefetching."""
    def __init__(self, client, slot=nullcontext):
        self._client = client
        self._slot = slot

    def __getattr__(self, name):
        return getattr(self._client, name)

    def ask_json(self, name, *args, **kwargs):
        started = time.perf_counter()
        info, status = {}, 'ok'
        try:
            with self._slot():
                if self._slot is not nullcontext:
                    emit_timing('provider_slot_wait', time.perf_counter()-started, callKind=name)
                output, info = self._client.ask_json(name, *args, **kwargs)
            return output, info
        except BaseException as error:
            status = 'error'
            info = {'usage': getattr(error, 'usage', {})}
            raise
        finally:
            usage = info.get('usage') or {}
            tokens = {key: usage[key] for key in TOKEN_FIELDS
                      if isinstance(usage.get(key), int) and not isinstance(usage[key], bool)}
            fields = {'callKind': name, **tokens}
            if isinstance(info.get('tries'), int):
                fields['tries'] = info['tries']
            emit_timing('provider', time.perf_counter() - started, status=status, **fields)
