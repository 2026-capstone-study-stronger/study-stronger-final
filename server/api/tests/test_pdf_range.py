import io
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject

from main import app
from service_auth import get_current_user


def sample_pdf(count, *, annotated=False, encrypted=False):
    writer = PdfWriter()
    for index in range(count):
        writer.add_blank_page(width=100 + index, height=200)
    if annotated:
        writer.add_annotation(1, DictionaryObject({
            NameObject('/Type'): NameObject('/Annot'),
            NameObject('/Subtype'): NameObject('/Ink'),
            NameObject('/Rect'): ArrayObject([NumberObject(n) for n in (0, 0, 5, 5)]),
            NameObject('/InkList'): ArrayObject([ArrayObject([NumberObject(n) for n in (1, 1, 2, 2)])]),
        }))
        writer.add_annotation(1, Link(rect=(0, 0, 5, 5), target_page_index=0))
    if encrypted:
        writer.encrypt('test-password')
    stream = io.BytesIO()
    writer.write(stream)
    return stream.getvalue()


class PdfRangeTests(unittest.TestCase):
    path = '/api/v1/files/pdf-range'

    def setUp(self):
        # Synthetic files only. The route has no database/storage dependency.
        settings = patch.dict('os.environ', {'STUDY_ACCESS_MODE': 'local'})
        settings.start()
        self.addCleanup(settings.stop)
        self.client = TestClient(app, base_url='http://127.0.0.1:8000', client=('127.0.0.1', 5000))
        self.addCleanup(self.client.close)

    def post(self, data, first=1, last=1):
        return self.client.post(self.path, files={'file': ('synthetic.pdf', data, 'application/pdf')},
                                data={'firstPage': first, 'lastPage': last})

    def post_pages(self, data, pages, **fields):
        return self.client.post(
            self.path,
            files=[
                ('file', ('synthetic.pdf', data, 'application/pdf')),
                *(('pages', (None, str(page))) for page in pages),
                *((key, (None, str(value))) for key, value in fields.items()),
            ],
        )

    def authenticated(self):
        return patch.dict(app.dependency_overrides, {get_current_user: lambda: {'id': 'synthetic'}})

    def test_connection_advertises_effective_crop_limits(self):
        with patch.dict('os.environ', {'UPLOAD_MAX_BYTES': '1048576', 'UPLOAD_MAX_PDF_PAGES': '2'}):
            response = self.client.get('/api/v1/connection')
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.json()['pdfRangeAvailable'])
            self.assertTrue(response.json()['pdfPageSelectionAvailable'])
            self.assertEqual(response.json()['pdfRangeLimits'], {
                'maxSourcePages': 400,
                'maxSourceBytes': 1048576,
                'maxRangePages': 2,
                'maxSubmissionPages': 20,
            })
            with self.authenticated():
                self.assertEqual(self.post(sample_pdf(3), 2, 3).status_code, 200)
                rejected = self.post(sample_pdf(3), 1, 3)
                self.assertEqual(rejected.json()['errorCode'], 'INVALID_PDF_RANGE')
                too_large = self.post(b'%PDF-' + bytes(1048576))
                self.assertEqual(too_large.json()['errorCode'], 'UPLOAD_SIZE_LIMIT')

    def test_route_requires_authentication(self):
        self.assertEqual(self.post(sample_pdf(1)).status_code, 401)

    def test_crops_400_page_pdf_to_exact_ordered_range(self):
        with self.authenticated():
            response = self.post(sample_pdf(400), 381, 400)
        self.assertEqual(response.status_code, 200, response.text[:200])
        self.assertEqual(response.headers['content-type'], 'application/pdf')
        self.assertEqual(response.headers['cache-control'], 'private, no-store')
        pages = PdfReader(io.BytesIO(response.content), strict=True).pages
        self.assertEqual([int(p.mediabox.width) for p in pages], list(range(480, 500)))

    def test_single_and_noncontiguous_selections_keep_source_order(self):
        with self.authenticated():
            for chosen, expected in [([400], [499]), ([400, 2, 384], [101, 483, 499])]:
                with self.subTest(chosen=chosen):
                    response = self.post_pages(sample_pdf(400), chosen)
                    self.assertEqual(response.status_code, 200, response.text[:200])
                    pages = PdfReader(io.BytesIO(response.content), strict=True).pages
                    self.assertEqual([int(p.mediabox.width) for p in pages], expected)

    def test_rejects_ambiguous_or_invalid_page_selection(self):
        source = sample_pdf(25)
        with self.authenticated():
            for pages, fields in [
                ([], {}), ([], {'firstPage': 1}), ([1, 1], {}),
                ([0], {}), ([26], {}), ([1], {'firstPage': 1, 'lastPage': 3}),
                (list(range(1, 22)), {}),
            ]:
                with self.subTest(pages=pages, fields=fields):
                    response = self.post_pages(source, pages, **fields)
                    self.assertEqual(response.status_code, 400, response.text[:200])
            with patch.dict('os.environ', {'UPLOAD_MAX_PDF_PAGES': '2'}):
                response = self.post_pages(source, [1, 3, 5])
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()['errorCode'], 'INVALID_PDF_RANGE')

    def test_preserves_ink_and_drops_links_to_omitted_pages(self):
        with self.authenticated():
            response = self.post(sample_pdf(3, annotated=True), 2, 2)
        self.assertEqual(response.status_code, 200, response.text[:200])
        reader = PdfReader(io.BytesIO(response.content), strict=True)
        self.assertEqual(len(reader.pages), 1)
        self.assertEqual([r.get_object()['/Subtype'] for r in reader.pages[0]['/Annots']], ['/Ink'])

    def test_invalid_inputs_and_configured_page_limit(self):
        with self.authenticated():
            for data, first, last, status, code in [
                (sample_pdf(401), 1, 1, 413, 'PDF_PAGE_LIMIT'),
                (sample_pdf(3), 2, 4, 400, 'INVALID_PDF_RANGE'),
                (sample_pdf(3), 2, 1, 400, 'INVALID_PDF_RANGE'),
                (sample_pdf(21), 1, 21, 400, 'INVALID_PDF_RANGE'),
                (sample_pdf(1, encrypted=True), 1, 1, 415, 'ENCRYPTED_PDF'),
                (b'%PDF-broken', 1, 1, 415, 'INVALID_SOURCE'),
                (b'%PDF-' + bytes(10 * 1024 * 1024), 1, 1, 413, 'UPLOAD_SIZE_LIMIT'),
            ]:
                with self.subTest(code=code, first=first, last=last):
                    response = self.post(data, first, last)
                    self.assertEqual(response.status_code, status, response.text[:200])
                    self.assertEqual(response.json()['errorCode'], code)
            with patch.dict('os.environ', {'UPLOAD_MAX_PDF_PAGES': '2'}):
                response = self.post(sample_pdf(3), 1, 3)
                self.assertEqual(response.status_code, 400, response.text[:200])
                self.assertEqual(response.json()['errorCode'], 'INVALID_PDF_RANGE')
