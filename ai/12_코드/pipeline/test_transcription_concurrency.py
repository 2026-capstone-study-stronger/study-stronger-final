"""Chunk scheduling tests using deterministic transcription responses; no API calls."""
import copy
import sys
import threading
import time
import unittest
from contextvars import ContextVar
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import transcribe as transcription


class ChunkConcurrencyTests(unittest.TestCase):
    def preps(self, count):
        return [{'index': i, 'jpeg': b'image', 'quality_flags': ['LOW_CONTRAST'],
                 'tokens_before': 100, 'tokens_after': 50} for i in range(count)]

    def output(self, preps, *, continuation=False):
        start = preps[0]['index']
        block = {'block_id': 'p1-b1', 'page': 1, 'content': 'x = 1\n\n',
                 'bbox': [0.1, 0.2, 0.8, 0.9]}
        result = {'quality_flags': [], 'items': [{'item_label': None if continuation and start else str(start),
                'printed_blocks': [], 'student_blocks': [block]}]}
        return result, {'usage': {'input_tokens': 10, 'output_tokens': 20}, 'tries': 1, 'mode': 'mock'}

    def transcribe(self, client, preps, call):
        with patch.object(transcription, 'SCHEMA', SimpleNamespace(read_text=lambda **k: '{}')), patch.object(
                transcription, 'make_validator', return_value=lambda output: []), patch.object(
                transcription, '_transcribe_chunk', side_effect=call):
            return transcription.transcribe([b'image'] * len(preps), client, preps=preps)

    def test_chunks_overlap_and_continuations_keep_original_page_order_and_bbox(self):
        barrier = threading.Barrier(2)
        def call(preps, *args):
            barrier.wait(timeout=3)
            if preps[0]['index'] == 0:
                time.sleep(0.02)
            return self.output(preps, continuation=True)
        result, _, info = self.transcribe(SimpleNamespace(transcription_concurrency=2), self.preps(6), call)
        self.assertEqual(len(result['items']), 1)
        blocks = result['items'][0]['student_blocks']
        self.assertEqual([b['page'] for b in blocks], [1, 6])
        self.assertEqual([b['block_id'] for b in blocks], ['p1-b1', 'p6-b1'])
        self.assertEqual(blocks[1]['bbox'], [0.1, 0.2, 0.8, 0.9])
        self.assertEqual(result['quality_flags'], ['LOW_CONTRAST'])
        self.assertEqual((info['calls'], info['usage']['input_tokens'], info['usage']['output_tokens']), (2, 20, 40))

    def test_parallel_and_serial_outputs_match(self):
        preps = self.preps(20)
        call = lambda preps, *args: self.output(preps)
        serial = self.transcribe(SimpleNamespace(transcription_concurrency=1), copy.deepcopy(preps), call)
        parallel = self.transcribe(SimpleNamespace(transcription_concurrency=2), copy.deepcopy(preps), call)
        self.assertEqual(serial, parallel)
        self.assertEqual(serial[0]['page_count'], 20)
        self.assertEqual(serial[2]['tokens_image_saved'], 1000)

    def test_job_timing_context_is_forwarded_to_chunk_threads(self):
        context = ContextVar('test_job_context', default=None)
        token = context.set('same-job')
        contexts = []
        def call(preps, *args):
            contexts.append(context.get())
            return self.output(preps)
        try:
            self.transcribe(SimpleNamespace(transcription_concurrency=2), self.preps(6), call)
        finally:
            context.reset(token)
        self.assertEqual(contexts, ['same-job', 'same-job'])

    def test_legacy_client_and_single_chunk_run_on_calling_thread(self):
        for client, count in [(SimpleNamespace(), 6), (SimpleNamespace(transcription_concurrency=2), 5)]:
            called = []
            def call(preps, *args):
                called.append(threading.get_ident())
                return self.output(preps)
            self.transcribe(client, self.preps(count), call)
            self.assertEqual(set(called), {threading.get_ident()})

    def test_concurrency_is_bounded_for_twenty_pages(self):
        lock = threading.Lock()
        active = peak = 0
        def call(preps, *args):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.02)
            with lock:
                active -= 1
            return self.output(preps)
        self.transcribe(SimpleNamespace(transcription_concurrency=2), self.preps(20), call)
        self.assertEqual(peak, 2)

    def test_provider_failure_does_not_return_partial_transcription(self):
        active = 0
        lock = threading.Lock()
        def call(preps, *args):
            nonlocal active
            with lock:
                active += 1
            try:
                if preps[0]['index'] == 0:
                    raise RuntimeError('provider unavailable')
                time.sleep(0.02)
                return self.output(preps)
            finally:
                with lock:
                    active -= 1
        with self.assertRaises(RuntimeError):
            self.transcribe(SimpleNamespace(transcription_concurrency=2), self.preps(20), call)
        self.assertEqual(active, 0)

    def test_invalid_concurrency_is_rejected(self):
        for value in (0, 5, True, '2'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.transcribe(SimpleNamespace(transcription_concurrency=value), self.preps(6), lambda *a: None)


if __name__ == '__main__':
    unittest.main()
