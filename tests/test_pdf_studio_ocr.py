"""Phase 7 — OCR engine dispatch (OCRmyPDF/Tesseract preferred, Windows COM fallback) and batch OCR.
Real OCRmyPDF/Tesseract binaries aren't installed in this dev environment (they ship only with the
optional Intelligence Worker image), so the ocrmypdf branch is verified by mocking subprocess.run
with a realistic command/response contract rather than skipping it outright — this still catches
command-construction and response-handling bugs without needing the real binary. The Windows COM
branch is verified the same way the original pre-Phase-7 code already treated it (mocking
_win_ocr_image), since depending on real Windows.Media.Ocr language packs would be environment
flaky, matching the precedent of never exercising it in tests/test_pdf_studio.py either."""
import shutil
import subprocess
from io import BytesIO
from unittest.mock import patch

import fitz
import pytest
from reportlab.pdfgen.canvas import Canvas

from backend.core import pdf_studio as core


def _scanned_like_pdf() -> bytes:
    """A PDF with no extractable text (as if it were a scanned image), so OCR has something to do."""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    img = BytesIO()
    from PIL import Image
    Image.new('RGB', (400, 200), (255, 255, 255)).save(img, format='PNG')
    page.insert_image(fitz.Rect(50, 50, 450, 250), stream=img.getvalue())
    buf = BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def _sample_pdf(n_pages: int = 2) -> bytes:
    buf = BytesIO()
    c = Canvas(buf, pagesize=(595, 842))
    for i in range(1, n_pages + 1):
        c.drawString(72, 760, f'PAGE_MARKER_{i}')
        c.showPage()
    c.save()
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'PDF_STUDIO_ROOT', tmp_path / 'studio')
    monkeypatch.setattr(core, 'EXPORTS', tmp_path / 'exports')


@pytest.fixture
def user():
    return {'id': 1, 'username': 'phase7-tester'}


def _upload(user, raw, name='doc.pdf'):
    return core.save_uploaded_pdf(user, name, raw)['docId']


def test_dispatch_falls_back_to_windows_when_ocrmypdf_missing(user, monkeypatch):
    monkeypatch.setattr(shutil, 'which', lambda name: None)
    monkeypatch.setattr(core, '_win_ocr_image', lambda path: [{'text': 'HELLO', 'x': 50, 'y': 50, 'w': 80, 'h': 14}])
    doc_id = _upload(user, _scanned_like_pdf())
    result = core.make_searchable_pdf(user, doc_id)
    assert result['engine'] == 'windows-com'
    assert result['recognizedWords'] == 1
    assert 'ocr_searchable' in [a['action'] for a in result['audit']]


def test_dispatch_prefers_ocrmypdf_when_available(user, monkeypatch):
    doc_id = _upload(user, _sample_pdf(1))
    pdf_bytes = core._pdf_path(user, doc_id).read_bytes()

    def fake_run(cmd, capture_output, text, timeout):
        assert cmd[0] == 'ocrmypdf'
        assert '--language' in cmd
        out_path = cmd[-1]
        with open(out_path, 'wb') as f:
            f.write(pdf_bytes)  # simulate ocrmypdf writing a (already-text) searchable PDF
        return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='')

    monkeypatch.setattr(shutil, 'which', lambda name: '/usr/bin/ocrmypdf' if name == 'ocrmypdf' else None)
    monkeypatch.setattr(subprocess, 'run', fake_run)
    result = core.make_searchable_pdf(user, doc_id, language='eng+tam')
    assert result['engine'] == 'ocrmypdf'
    assert result['pageCount'] == 1


def test_ocrmypdf_failure_raises_clear_error(user, monkeypatch):
    doc_id = _upload(user, _sample_pdf(1))

    def fake_run(cmd, capture_output, text, timeout):
        return subprocess.CompletedProcess(cmd, 1, stdout='', stderr='tesseract language data not found')

    monkeypatch.setattr(shutil, 'which', lambda name: '/usr/bin/ocrmypdf' if name == 'ocrmypdf' else None)
    monkeypatch.setattr(subprocess, 'run', fake_run)
    with pytest.raises(ValueError, match='language data not found'):
        core.make_searchable_pdf(user, doc_id)


def test_batch_ocr_runs_sequentially_and_reports_per_document(user, monkeypatch):
    monkeypatch.setattr(shutil, 'which', lambda name: None)
    monkeypatch.setattr(core, '_win_ocr_image', lambda path: [])
    doc_a = _upload(user, _sample_pdf(1), 'a.pdf')
    doc_b = _upload(user, _sample_pdf(1), 'b.pdf')

    results = core.batch_ocr(user, [doc_a, doc_b, 'does-not-exist-000000'])
    by_id = {r['docId']: r for r in results}
    assert by_id[doc_a]['status'] == 'completed'
    assert by_id[doc_b]['status'] == 'completed'
    assert by_id['does-not-exist-000000']['status'] == 'failed'
    assert 'error' in by_id['does-not-exist-000000']


def test_batch_ocr_requires_at_least_one_document(user):
    with pytest.raises(ValueError):
        core.batch_ocr(user, [])


def test_batch_ocr_caps_at_twenty_documents(user):
    with pytest.raises(ValueError):
        core.batch_ocr(user, [f'doc{i}' for i in range(21)])
