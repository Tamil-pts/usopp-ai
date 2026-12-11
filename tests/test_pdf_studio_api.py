"""End-to-end HTTP verification of the PDF Studio API — real uploads through the production
FastAPI app and TestClient, exercising both Phase 1 (dashboard upload/recent) and Phase 2
(organize tools) over the wire, not just as core-function unit calls."""
import io
import tempfile
import unittest
import zipfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import fitz
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

from backend.app import app
from backend.core import accounts, pdf_studio as core


def _sample_pdf(n_pages: int) -> bytes:
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=(595, 842))
    for i in range(1, n_pages + 1):
        c.drawString(72, 760, f'PAGE_MARKER_{i}')
        c.showPage()
    c.save()
    return buf.getvalue()


class PdfStudioApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hash = accounts.password_hash('PdfStudio.Fixture.2026')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.stack = ExitStack()
        self.stack.enter_context(patch.object(core, 'PDF_STUDIO_ROOT', Path(self.temp.name) / 'studio'))
        self.stack.enter_context(patch.object(core, 'EXPORTS', Path(self.temp.name) / 'exports'))
        self.store = accounts.AccountStore(Path(self.temp.name) / 'accounts.sqlite3')
        self.stack.enter_context(patch.object(accounts, 'store', self.store))
        self.stack.enter_context(patch.object(accounts, 'password_hash', return_value=self.hash))
        self.user = self.store.register('pdf_owner', 'x', 'Engineer', 'Fixture')
        self.client = TestClient(app)
        self.client.cookies.set(accounts.COOKIE, self.store.new_session(self.user['id']))

    def tearDown(self):
        self.client.close()
        self.stack.close()
        self.temp.cleanup()

    def upload(self, name='doc.pdf', n_pages=5, status=200):
        response = self.client.post(
            '/api/assist/pdf-studio/upload',
            files={'file': (name, _sample_pdf(n_pages), 'application/pdf')},
        )
        self.assertEqual(response.status_code, status, response.text[:500])
        return response.json()

    # --- Phase 1 re-verification over real HTTP -----------------------------------------

    def test_upload_and_recent_history_over_http(self):
        doc = self.upload('eplan.pdf', 3)
        self.assertEqual(doc['pageCount'], 3)

        # An action should move this document to the top of /recent with the right detail.
        rotate = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/rotate-pages", json={'angle': 90})
        self.assertEqual(rotate.status_code, 200, rotate.text[:500])

        recent = self.client.get('/api/assist/pdf-studio/recent')
        self.assertEqual(recent.status_code, 200, recent.text[:500])
        items = recent.json()['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['docId'], doc['docId'])
        self.assertEqual(items[0]['filename'], 'eplan.pdf')
        self.assertEqual(items[0]['lastAction'], 'rotate_pages')

        # Reopening by docId (dashboard "recent processing history" click) returns full doc info.
        reopened = self.client.get(f"/api/assist/pdf-studio/{doc['docId']}")
        self.assertEqual(reopened.status_code, 200)
        self.assertEqual(reopened.json()['pageCount'], 3)

    # --- Phase 2: organize tools, over real HTTP -----------------------------------------

    def test_merge_many_over_http(self):
        response = self.client.post(
            '/api/assist/pdf-studio/merge-many',
            files=[
                ('files', ('a.pdf', _sample_pdf(2), 'application/pdf')),
                ('files', ('b.pdf', _sample_pdf(3), 'application/pdf')),
            ],
        )
        self.assertEqual(response.status_code, 200, response.text[:500])
        data = response.json()
        self.assertEqual(data['pageCount'], 5)

        # A single file is rejected.
        single = self.client.post(
            '/api/assist/pdf-studio/merge-many',
            files=[('files', ('solo.pdf', _sample_pdf(1), 'application/pdf'))],
        )
        self.assertEqual(single.status_code, 400)

    def test_extract_pages_over_http(self):
        doc = self.upload(n_pages=5)
        response = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/extract-pages", json={'ranges': '1,3-4'})
        self.assertEqual(response.status_code, 200, response.text[:500])
        part = fitz.open(stream=response.content, filetype='pdf')
        try:
            self.assertEqual(len(part), 3)
        finally:
            part.close()
        # Original untouched.
        info = self.client.get(f"/api/assist/pdf-studio/{doc['docId']}").json()
        self.assertEqual(info['pageCount'], 5)

    def test_remove_pages_over_http(self):
        doc = self.upload(n_pages=5)
        response = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/remove-pages", json={'ranges': '2,4'})
        self.assertEqual(response.status_code, 200, response.text[:500])
        self.assertEqual(response.json()['pageCount'], 3)

        bad = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/remove-pages", json={'ranges': '1-3'})
        self.assertEqual(bad.status_code, 400)

    def test_reorder_pages_over_http(self):
        doc = self.upload(n_pages=3)
        response = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/reorder-pages", json={'order': [3, 1, 2]})
        self.assertEqual(response.status_code, 200, response.text[:500])

        bad = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/reorder-pages", json={'order': 'not-a-list'})
        self.assertEqual(bad.status_code, 400)

    def test_rotate_pages_over_http(self):
        doc = self.upload(n_pages=3)
        response = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/rotate-pages", json={'pages': [1, 2], 'angle': 90})
        self.assertEqual(response.status_code, 200, response.text[:500])

        bad = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/rotate-pages", json={'angle': 7})
        self.assertEqual(bad.status_code, 400)

    def test_page_numbers_over_http(self):
        doc = self.upload(n_pages=2)
        response = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/page-numbers", json={'position': 'bottom-center', 'startAt': 1})
        self.assertEqual(response.status_code, 200, response.text[:500])

        bad = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/page-numbers", json={'position': 'nowhere'})
        self.assertEqual(bad.status_code, 400)

    def test_crop_over_http(self):
        doc = self.upload(n_pages=2)
        response = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/crop", json={'margins': {'left': 20, 'right': 20, 'top': 10, 'bottom': 10}})
        self.assertEqual(response.status_code, 200, response.text[:500])

        bad = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/crop", json={'margins': {}})
        self.assertEqual(bad.status_code, 400)

    def test_split_over_http(self):
        doc = self.upload(n_pages=5)
        response = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/split", json={'mode': 'every_n', 'pagesPerFile': 2})
        self.assertEqual(response.status_code, 200, response.text[:500])
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            self.assertEqual(len(archive.namelist()), 3)

        bad = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/split", json={'mode': 'bogus'})
        self.assertEqual(bad.status_code, 400)

    def test_audit_trail_records_every_organize_action(self):
        doc = self.upload(n_pages=4)
        doc_id = doc['docId']
        self.client.post(f'/api/assist/pdf-studio/{doc_id}/rotate-pages', json={'angle': 90})
        self.client.post(f'/api/assist/pdf-studio/{doc_id}/page-numbers', json={})
        response = self.client.post(f'/api/assist/pdf-studio/{doc_id}/remove-pages', json={'ranges': '1'})
        actions = [a['action'] for a in response.json()['audit']]
        self.assertIn('uploaded', actions)
        self.assertIn('rotate_pages', actions)
        self.assertIn('page_numbers', actions)
        self.assertIn('remove_pages', actions)

    # --- Phase 3: optimize tools, over real HTTP -----------------------------------------

    def test_compress_over_http(self):
        doc = self.upload(n_pages=2)
        response = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/compress", json={'level': 'medium'})
        self.assertEqual(response.status_code, 200, response.text[:500])
        self.assertIn('savedPercent', response.json())

        bad = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/compress", json={'level': 'bogus'})
        self.assertEqual(bad.status_code, 400)

    def test_repair_over_http(self):
        doc = self.upload(n_pages=2)
        response = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/repair")
        self.assertEqual(response.status_code, 200, response.text[:500])
        self.assertIn('issuesFixed', response.json())

    def test_flatten_over_http(self):
        doc = self.upload(n_pages=2)
        self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/edit", json={'op': 'add_comment', 'page': 1, 'x': 50, 'y': 50, 'text': 'note'})
        response = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/flatten")
        self.assertEqual(response.status_code, 200, response.text[:500])
        self.assertEqual(response.json()['flattenedPages'], 1)

    def test_pdfa_over_http_without_worker(self):
        doc = self.upload(n_pages=1)
        with patch('backend.core.pdf_studio.shutil.which', return_value=None):
            response = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/pdfa")
        self.assertEqual(response.status_code, 400)
        self.assertIn('Intelligence Worker', response.json()['detail'])

    def test_metadata_view_and_update_over_http(self):
        doc = self.upload(n_pages=1)
        got = self.client.get(f"/api/assist/pdf-studio/{doc['docId']}/metadata")
        self.assertEqual(got.status_code, 200, got.text[:500])

        updated = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/metadata", json={'fields': {'title': 'Report'}})
        self.assertEqual(updated.status_code, 200, updated.text[:500])

        got_again = self.client.get(f"/api/assist/pdf-studio/{doc['docId']}/metadata")
        self.assertEqual(got_again.json()['title'], 'Report')

        removed = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/metadata", json={'removeAll': True})
        self.assertEqual(removed.status_code, 200, removed.text[:500])
        self.assertEqual(self.client.get(f"/api/assist/pdf-studio/{doc['docId']}/metadata").json()['title'], '')

    # --- Phase 4: Office <-> PDF, over real HTTP -----------------------------------------

    def test_pdf_to_excel_over_http(self):
        doc = self.upload(n_pages=2)
        response = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/to-excel")
        self.assertEqual(response.status_code, 200, response.text[:500])
        self.assertTrue(response.content.startswith(b'PK'))  # xlsx is a zip container

    def test_pdf_to_pptx_over_http(self):
        doc = self.upload(n_pages=2)
        response = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/to-pptx")
        self.assertEqual(response.status_code, 200, response.text[:500])
        self.assertTrue(response.content.startswith(b'PK'))  # pptx is a zip container

    def test_office_to_pdf_rejects_bad_extension_over_http(self):
        response = self.client.post(
            '/api/assist/pdf-studio/office-to-pdf',
            files={'file': ('notes.txt', b'plain text', 'text/plain')},
        )
        self.assertEqual(response.status_code, 400)

    # --- Phase 5: Security, over real HTTP ------------------------------------------------

    def test_redact_over_http(self):
        doc = self.upload(n_pages=1)
        response = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/redact", json={'searchText': 'PAGE_MARKER_1'})
        self.assertEqual(response.status_code, 200, response.text[:500])
        self.assertEqual(response.json()['redactedCount'], 1)

        bad = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/redact", json={})
        self.assertEqual(bad.status_code, 400)

    def test_form_fields_and_fill_over_http(self):
        doc = self.upload(n_pages=1)
        empty = self.client.get(f"/api/assist/pdf-studio/{doc['docId']}/form-fields")
        self.assertEqual(empty.status_code, 200, empty.text[:500])
        self.assertEqual(empty.json()['fields'], [])

        bad_fill = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/fill-form", json={'values': {'x': 'y'}})
        self.assertEqual(bad_fill.status_code, 400)

    def test_permissions_view_and_set_over_http(self):
        doc = self.upload(n_pages=1)
        view = self.client.get(f"/api/assist/pdf-studio/{doc['docId']}/permissions")
        self.assertEqual(view.status_code, 200, view.text[:500])
        self.assertIn('permissions', view.json())

        needs_owner = self.client.post(
            f"/api/assist/pdf-studio/{doc['docId']}/encrypt",
            json={'password': 'Secret123', 'permissions': {'copy': False}},
        )
        self.assertEqual(needs_owner.status_code, 400)

        ok = self.client.post(
            f"/api/assist/pdf-studio/{doc['docId']}/encrypt",
            json={'password': 'Secret123', 'ownerPassword': 'Owner999', 'permissions': {'copy': False}},
        )
        self.assertEqual(ok.status_code, 200, ok.text[:500])

    # --- Phase 6: AI Intelligence, over real HTTP -----------------------------------------

    def test_chat_over_http(self):
        doc = self.upload(n_pages=1)
        response = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/chat", json={'message': 'What is this?'})
        self.assertEqual(response.status_code, 200, response.text[:500])
        self.assertIn('answer', response.json())

        history = self.client.get(f"/api/assist/pdf-studio/{doc['docId']}/chat")
        self.assertEqual(len(history.json()['history']), 2)

    def test_key_info_structured_data_tables_translate_explain_report_over_http(self):
        doc = self.upload(n_pages=1)
        doc_id = doc['docId']
        for path, payload in [
            ('extract-key-info', None),
            ('structured-data', {}),
            ('extract-tables-ai', None),
            ('explain', None),
        ]:
            response = self.client.post(f'/api/assist/pdf-studio/{doc_id}/{path}', json=payload) if payload is not None else self.client.post(f'/api/assist/pdf-studio/{doc_id}/{path}')
            self.assertEqual(response.status_code, 200, f'{path}: {response.text[:500]}')

        translate_missing = self.client.post(f'/api/assist/pdf-studio/{doc_id}/translate', json={})
        self.assertEqual(translate_missing.status_code, 400)
        translate_ok = self.client.post(f'/api/assist/pdf-studio/{doc_id}/translate', json={'targetLanguage': 'French'})
        self.assertEqual(translate_ok.status_code, 200, translate_ok.text[:500])
        self.assertEqual(translate_ok.json()['mode'], 'Unavailable')

        report = self.client.post(f'/api/assist/pdf-studio/{doc_id}/generate-report', json={'title': 'Weekly Report'})
        self.assertEqual(report.status_code, 200, report.text[:500])
        self.assertNotEqual(report.json()['docId'], doc_id)

    # --- Phase 7: OCR dispatch + batch, over real HTTP ------------------------------------

    def test_make_searchable_accepts_optional_language_over_http(self):
        doc = self.upload(n_pages=1)
        with patch('backend.core.pdf_studio.shutil.which', return_value=None), \
             patch.object(core, '_win_ocr_image', return_value=[]):
            response = self.client.post(f"/api/assist/pdf-studio/{doc['docId']}/make-searchable", json={'language': 'eng'})
        self.assertEqual(response.status_code, 200, response.text[:500])
        self.assertEqual(response.json()['engine'], 'windows-com')

    def test_batch_ocr_over_http(self):
        doc_a = self.upload(n_pages=1)
        doc_b = self.upload(n_pages=1)
        with patch('backend.core.pdf_studio.shutil.which', return_value=None), \
             patch.object(core, '_win_ocr_image', return_value=[]):
            response = self.client.post('/api/assist/pdf-studio/batch-ocr', json={'docIds': [doc_a['docId'], doc_b['docId']]})
        self.assertEqual(response.status_code, 200, response.text[:500])
        self.assertEqual(len(response.json()['items']), 2)

        bad = self.client.post('/api/assist/pdf-studio/batch-ocr', json={'docIds': 'not-a-list'})
        self.assertEqual(bad.status_code, 400)


if __name__ == '__main__':
    unittest.main()
