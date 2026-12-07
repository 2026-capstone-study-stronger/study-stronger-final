"""Offline regression checks for source identity, answer selection and deduplication."""
import unittest
import tempfile
import io
from pathlib import Path

import pymupdf as fitz

from collect_kice_math import (answer_tables, classify, content_fingerprint,
                               parse_listing, repair_hangul)
from question_assets import QuestionAssets, file_hash


class Page:
    rect = fitz.Rect(0, 0, 600, 800)

    def __init__(self, left='', right=''):
        self.left, self.right = left, right

    def get_text(self, clip=None, sort=None):
        return self.left if clip.x0 == 0 else self.right


class Doc(list):
    name = 'synthetic-test.pdf'


def table(start, end, value):
    return '\n'.join(f'{n:02d}. {value}' for n in range(start, end + 1))


class KiceCollectionTests(unittest.TestCase):
    def test_selects_each_elective_and_right_column(self):
        doc = Doc([Page(table(1, 22, '①'), table(23, 30, '②')),
                   Page(table(23, 30, '➂')), Page('', table(23, 30, '⓸'))])
        for track, expected in [('PROB', '2'), ('CAL2', '3'), ('GEO', '4')]:
            answers, evidence = answer_tables(doc, track)
            self.assertEqual(set(answers), set(range(1, 31)))
            self.assertEqual(answers[23], expected)
            self.assertEqual(answers[1], '1')
            self.assertEqual(evidence[30]['electiveTableCount'], 3)

    def test_partial_table_is_not_guessed(self):
        answers, _ = answer_tables(Doc([Page(table(1, 21, '①'))]), 'GA')
        self.assertEqual(answers, {})

    def test_ordered_table_rejects_prose(self):
        text = table(1, 22, '①') + '\n1. 출제의도: 합을 구할 수 있는가?\n2. 3'
        answers, _ = answer_tables(Doc([Page(text)]), 'PROB')
        self.assertEqual(len(answers), 22)

    def test_ambiguous_elective_tables_fail_closed(self):
        with self.assertRaises(ValueError):
            answer_tables(Doc([Page(table(23, 30, '①')), Page(table(23, 30, '②'))]), 'PROB')

    def test_source_month_and_actual_date_are_separate(self):
        row = '''<em class="tot">1개</em><div class="qus_box math">
        <div class="qus_tit">2021학년도 대학수학능력시험 수학가형 홀수형</div>
        <button onclick="goDownLoadP('/20201203/go3/a.pdf', 'path', '202012033', '302', '4', '61001', '0', 'a', '42');"></button>
        <button onclick="goDownLoadH('/20201203/go3/b.pdf', 'path');"></button>'''
        parsed = parse_listing(row, 2020)[0]
        self.assertEqual(parsed['month'], 11)
        self.assertEqual(parsed['examDate'], '2020-12-03')
        self.assertEqual(parsed['schoolYear'], 2021)

    def test_even_form_is_excluded(self):
        row = '''<em class="tot">1개</em><div class="qus_box math">
        <div class="qus_tit">2021학년도 대학수학능력시험 수학가형 짝수형</div>
        <button onclick="goDownLoadP('/20201203/go3/a.pdf', 'path', '202012033', '302', '4', '61001', '1', 'a', '42');"></button>'''
        self.assertEqual(parse_listing(row, 2020), [])

    def test_repair_observed_hangul_offset(self):
        self.assertEqual(repair_hangul('㱲㛲㘮⊚ 㢖ヮ⭫㴯'), '출제의도 지수법칙')
        self.assertEqual(repair_hangul('정상 텍스트 ①'), '정상 텍스트 ①')

    def test_classification_keeps_different_calculus_courses(self):
        self.assertEqual(classify('다항함수의 미분계수를 구할 수 있는가?', '', 'PROB', True)['unitCode'],
                         'MATH-2022-CAL1-DIFF')
        self.assertEqual(classify('매개변수로 나타낸 함수의 도함수를 구할 수 있는가?', '', 'CAL2', False)['unitCode'],
                         'MATH-2022-CAL2-DIFF')
        self.assertEqual(classify('명제의 충분조건을 구할 수 있는가?', '', 'NA', False)['unitCode'],
                         'MATH-2022-CM2-SET')

    def test_same_text_with_different_diagrams_is_not_merged(self):
        doc = fitz.open()
        for extent in (40, 80):
            page = doc.new_page(width=600, height=800)
            page.insert_text((70, 150), '1. Synthetic question with graph. Find the value.')
            page.draw_line((90, 200), (90 + extent, 260))
        seg = dict(number=1, crop=[.05, .1, .49, .8],
                   rawText='1. Synthetic question with graph. Find the value.')
        self.assertNotEqual(content_fingerprint(doc[0], seg), content_fingerprint(doc[1], seg))
        doc.close()

    def test_embedded_raster_graph_is_part_of_duplicate_identity(self):
        from PIL import Image
        doc = fitz.open()
        for color in ('red', 'blue'):
            page = doc.new_page(width=600, height=800)
            stream = io.BytesIO()
            Image.new('RGB', (20, 20), color).save(stream, format='PNG')
            page.insert_image(fitz.Rect(90, 200, 170, 280), stream=stream.getvalue())
        segment = dict(number=1, crop=[.05, .1, .49, .8],
                       rawText='1. Synthetic identical text and choices with different image graph.')
        self.assertEqual(content_fingerprint(doc[0], segment), content_fingerprint(doc[1], segment))
        self.assertNotEqual(content_fingerprint(doc[0], segment, include_raster=True),
                            content_fingerprint(doc[1], segment, include_raster=True))
        doc.close()

    def test_page_header_and_question_number_do_not_make_duplicates(self):
        doc = fitz.open(); page = doc.new_page(width=600, height=800)
        a = dict(number=3, crop=[.05, .1, .49, .8], rawText='3. Synthetic algebra question 2+3= ?')
        b = dict(number=7, crop=a['crop'], rawText='4\n홀수형\n7. Synthetic algebra question 2+3= ?')
        self.assertEqual(content_fingerprint(page, a), content_fingerprint(page, b))
        doc.close()

    def test_public_empty_password_pdf_keeps_original_bytes(self):
        from pypdf import PdfWriter
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); path = root / 'public.pdf'
            writer = PdfWriter(); writer.add_blank_page(width=200, height=300)
            writer.encrypt(user_password='', owner_password='synthetic-test-owner')
            with path.open('wb') as f:
                writer.write(f)
            digest = file_hash(path)
            manifest = {'originals': [{'file': path.name, 'sha256': digest, 'pages': 1}]}
            assets = QuestionAssets(root, root / 'storage', manifest)
            self.assertEqual(assets.verify_all(), 1)
            self.assertEqual(file_hash(path), digest)

    def test_password_required_pdf_still_rejected(self):
        from pypdf import PdfWriter
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); path = root / 'locked.pdf'
            writer = PdfWriter(); writer.add_blank_page(width=200, height=300)
            writer.encrypt(user_password='synthetic-required-password')
            with path.open('wb') as f:
                writer.write(f)
            manifest = {'originals': [{'file': path.name, 'sha256': file_hash(path), 'pages': 1}]}
            with self.assertRaises(ValueError):
                QuestionAssets(root, root / 'storage', manifest).verify_all()


if __name__ == '__main__':
    unittest.main()
