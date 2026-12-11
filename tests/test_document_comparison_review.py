"""Document Compare review state: comments + reviewed/pending per change row. Additive to the
existing, already-working text/PDF comparison engine (document_comparison.py/document_pdf_comparison.py) —
no changes to the diff algorithm itself, only a new per-row review record alongside each result."""
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas
from io import BytesIO

from backend.app import app
from backend.core import accounts, document_comparison as comparison
from backend.core.workhub import store as hub


def _pdf(lines):
    buf = BytesIO()
    c = Canvas(buf, pagesize=(595, 842))
    y = 760
    for line in lines:
        c.drawString(72, y, line)
        y -= 20
    c.showPage()
    c.save()
    return buf.getvalue()


class DocumentCompareReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hash = accounts.password_hash('Review.Fixture.2026')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.stack = ExitStack()
        self.stack.enter_context(patch.object(comparison, 'WORK', Path(self.temp.name) / 'work'))
        self.store = accounts.AccountStore(Path(self.temp.name) / 'accounts.sqlite3')
        self.stack.enter_context(patch.object(accounts, 'store', self.store))
        self.stack.enter_context(patch.object(accounts, 'password_hash', return_value=self.hash))
        self.stack.enter_context(patch.object(hub, 'root', Path(self.temp.name) / 'hub'))
        self.user = self.store.register('review_owner', 'x', 'Engineer', 'Fixture')
        self.client = TestClient(app)
        self.client.cookies.set(accounts.COOKIE, self.store.new_session(self.user['id']))

    def tearDown(self):
        self.client.close()
        self.stack.close()
        self.temp.cleanup()

    def _run_comparison(self):
        a = self.client.post('/api/assist/document-comparisons/uploads', files={'file': ('a.pdf', _pdf(['Line one', 'Line two']))}).json()
        b = self.client.post('/api/assist/document-comparisons/uploads', files={'file': ('b.pdf', _pdf(['Line one', 'Line two changed']))}).json()
        response = self.client.post('/api/assist/document-comparisons/run', json={'base': {'id': a['id']}, 'compared': {'id': b['id']}})
        self.assertEqual(response.status_code, 200, response.text[:500])
        return response.json()

    def test_review_defaults_to_empty(self):
        result = self._run_comparison()
        review = self.client.get(f"/api/assist/document-comparisons/results/{result['id']}/review")
        self.assertEqual(review.status_code, 200, review.text[:500])
        self.assertEqual(review.json(), {})

    def test_set_review_status_and_comment(self):
        result = self._run_comparison()
        changed_row = next(r for r in result['rows'] if r['status'] != 'unchanged')

        response = self.client.post(
            f"/api/assist/document-comparisons/results/{result['id']}/review/{changed_row['id']}",
            json={'status': 'reviewed', 'comment': 'Confirmed with electrical lead.'},
        )
        self.assertEqual(response.status_code, 200, response.text[:500])
        self.assertEqual(response.json()[str(changed_row['id'])], {'status': 'reviewed', 'comment': 'Confirmed with electrical lead.'})

        review = self.client.get(f"/api/assist/document-comparisons/results/{result['id']}/review").json()
        self.assertEqual(review[str(changed_row['id'])]['status'], 'reviewed')

        # Updating only the comment preserves the previously-set status.
        again = self.client.post(
            f"/api/assist/document-comparisons/results/{result['id']}/review/{changed_row['id']}",
            json={'comment': 'Updated note.'},
        )
        self.assertEqual(again.json()[str(changed_row['id'])]['status'], 'reviewed')
        self.assertEqual(again.json()[str(changed_row['id'])]['comment'], 'Updated note.')

    def test_set_review_rejects_invalid_status(self):
        result = self._run_comparison()
        row_id = result['rows'][0]['id']
        response = self.client.post(
            f"/api/assist/document-comparisons/results/{result['id']}/review/{row_id}",
            json={'status': 'archived'},
        )
        self.assertEqual(response.status_code, 400)

    def test_set_review_rejects_unknown_row(self):
        result = self._run_comparison()
        response = self.client.post(
            f"/api/assist/document-comparisons/results/{result['id']}/review/999999",
            json={'status': 'reviewed'},
        )
        self.assertEqual(response.status_code, 400)

    def test_review_is_isolated_per_user(self):
        result = self._run_comparison()
        row_id = next(r for r in result['rows'] if r['status'] != 'unchanged')['id']
        self.client.post(f"/api/assist/document-comparisons/results/{result['id']}/review/{row_id}", json={'status': 'reviewed'})

        other = self.store.register('review_other', 'x', 'Engineer', 'Fixture')
        other_client = TestClient(app)
        other_client.cookies.set(accounts.COOKIE, self.store.new_session(other['id']))
        try:
            response = other_client.get(f"/api/assist/document-comparisons/results/{result['id']}/review")
            # A different account has no uploaded copy under this key, so the record lookup fails closed.
            self.assertEqual(response.status_code, 404)
        finally:
            other_client.close()


if __name__ == '__main__':
    unittest.main()
