import io
import shutil
import unittest
from unittest.mock import patch
from subprocess import TimeoutExpired

import pymupdf
from PIL import Image, ImageDraw, ImageFont

from pdf_mapping_worker import bounded_analysis
from pdf_page_analysis import analyze
from pdf_page_mapping import convert_range, effective_pages


def textbook(numbers, *, labels=None, scan=False, top=False):
    """No third-party documents: blank/numbered sheets, body and margin distractors."""
    with pymupdf.open() as doc:
        for i, value in enumerate(numbers):
            page = doc.new_page(width=500, height=700)
            x = 40 if i % 2 else 440
            y = 36 if top else 674
            if scan:
                image = Image.new('L', (1000, 1400), 255)
                draw = ImageDraw.Draw(image)
                if value:
                    draw.text((x * 2, y * 2 - 32), str(value), fill=0, font=ImageFont.load_default(size=40))
                out = io.BytesIO()
                image.save(out, format='PNG')
                page.insert_image(page.rect, stream=out.getvalue())
            else:
                page.insert_text((35, 68 if not top else 650), 'Chapter 8  |  2026  |  Problem 12.')
                page.insert_text((60, 240), '333')
                if isinstance(value, tuple):
                    for pos, n in zip((40, 440), value):
                        page.insert_text((pos, y), str(n))
                elif value:
                    page.insert_text((x, y), str(value))
        if labels:
            doc.set_page_labels(labels)
        return doc.tobytes(deflate=True)


def mapping(numbers, **kwargs):
    return effective_pages(analyze(textbook(numbers, **kwargs), len(numbers))['pages'], {})


class MappingTests(unittest.TestCase):
    def test_front_matter_and_alternating_headers(self):
        rows = mapping([None] * 6 + list(range(1, 46)), top=True)
        result = convert_range(rows, 32, 45)
        self.assertEqual(result['pdfPages'], list(range(38, 52)))
        self.assertFalse(result['needsConfirmation'])
        self.assertFalse(any(r['bookPages'] for r in rows[:6]))

    def test_labels_prefix_roman_verified_and_conflicting(self):
        rules = [{'startpage': 0, 'prefix': 'Cover'}, {'startpage': 1, 'style': 'r'},
                 {'startpage': 2, 'style': 'D', 'firstpagenum': 1}]
        rows = mapping([None, None, 1, None, 9], labels=rules)
        self.assertEqual([r['label'] for r in rows], ['Cover', 'i', '1', '2', '3'])
        self.assertEqual(rows[1]['bookPages'], [])
        self.assertFalse(rows[2]['needsConfirmation'])
        self.assertEqual(rows[3]['reason'], 'UNVERIFIED_LABEL')
        self.assertEqual((rows[4]['bookPages'], rows[4]['reason']), ([9], 'LABEL_CONFLICT'))

    def test_empty_labels_do_not_suppress_alternating_printed_numbers(self):
        rows = mapping([None, 1, 2, 3], labels=[{'startpage': 0, 'prefix': ''}])
        self.assertEqual([row['bookPages'] for row in rows], [[], [1], [2], [3]])
        self.assertFalse(convert_range(rows, 1, 3)['needsConfirmation'])

    def test_bounded_gap_not_insert_or_missing_sheet(self):
        rows = mapping([1, 2, None, 4, 5, None, 6, 7, 9, 10])
        self.assertEqual((rows[2]['method'], rows[2]['bookPages']), ('CONTINUITY', [3]))
        self.assertEqual(rows[5]['bookPages'], [])
        result = convert_range(rows, 4, 10)
        self.assertTrue(result['needsConfirmation'])
        self.assertEqual(result['missingBookPages'], [8])
        self.assertEqual(result['pdfPages'], [4, 5, 7, 8, 9, 10])
        self.assertEqual([s['firstBookPage'] for s in result['segments']], [4, 6, 9])

    def test_duplicates_resets_spreads_and_unknown(self):
        rows = mapping([10, 11, 11, 12, None, 1, 2, (3, 4), (5, 6), 1])
        self.assertEqual(convert_range(rows, 10, 11)['ambiguousBookPages'], {'11': [2, 3]})
        self.assertIsNone(convert_range(rows, 1, 2)['firstPdfPage'])
        self.assertEqual(rows[7]['bookPages'], [3, 4])
        self.assertTrue(convert_range(rows, 3, 6)['needsConfirmation'])
        self.assertEqual(rows[4]['bookPages'], [])

    def test_manual_intervals_and_unnumbered_sheet(self):
        rows = mapping([None] * 9)
        corrected = effective_pages(rows, {1: [10], 4: [13], 5: [], 6: [14], 8: [16], 9: [17, 18]})
        self.assertEqual([r['bookPages'] for r in corrected], [[10], [11], [12], [13], [], [14], [15], [16], [17, 18]])
        self.assertEqual(corrected[1]['method'], 'ANCHOR_INTERVAL')
        self.assertTrue(corrected[1]['needsConfirmation'])
        self.assertFalse(convert_range(corrected, 17, 18)['needsConfirmation'])
        self.assertTrue(convert_range(corrected, 18, 18)['needsConfirmation'])
        self.assertEqual(rows[0]['bookPages'], [])

    def test_manual_interval_corrects_consistent_but_wrong_automatic_offset(self):
        rows = mapping([20, 21, 22, 23, 24])
        corrected = effective_pages(rows, {1: [80], 5: [84]})
        self.assertEqual([r['bookPages'] for r in corrected], [[n] for n in range(80, 85)])
        self.assertTrue(corrected[2]['needsConfirmation'])

    def test_worker_deadline(self):
        with self.assertRaises(TimeoutExpired):
            bounded_analysis(textbook([3]), 1, timeout=0.001)

    def test_real_scan_uses_only_local_margin_ocr(self):
        if not shutil.which('tesseract'):
            self.skipTest('tesseract executable missing')
        result = bounded_analysis(textbook([31, 32, 33], scan=True), 3)
        self.assertEqual(result['warnings'], [])
        self.assertEqual([(r['bookPages'], r['method']) for r in result['pages']],
                         [([n], 'OCR') for n in (31, 32, 33)])

    def test_scan_degrades_without_engine_or_budget(self):
        source = textbook([33], scan=True)
        with patch('pdf_page_analysis.shutil.which', return_value=None):
            result = analyze(source, 1)
        self.assertEqual(result['warnings'], ['OCR_UNAVAILABLE'])
        self.assertTrue(result['pages'][0]['needsConfirmation'])
        with patch('pdf_page_analysis.shutil.which', return_value='/missing/tesseract'):
            self.assertEqual(analyze(source, 1)['warnings'], ['OCR_FAILED'])
            self.assertEqual(analyze(source, 1, ocr_seconds=0)['warnings'], ['OCR_BUDGET_REACHED'])
