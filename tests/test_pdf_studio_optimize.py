"""Phase 3 — PDF Studio Optimize tools: compress, repair, flatten, PDF/A, metadata.
Each test exercises real PyMuPDF/pikepdf processing end-to-end, not mocks."""
import shutil
from io import BytesIO

import fitz
import pytest
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

from backend.core import pdf_studio as core


def _sample_pdf(n_pages: int = 2) -> bytes:
    buf = BytesIO()
    c = Canvas(buf, pagesize=(595, 842))
    for i in range(1, n_pages + 1):
        c.drawString(72, 760, f'PAGE_MARKER_{i}')
        c.showPage()
    c.save()
    return buf.getvalue()


def _photo_bytes(w=1600, h=1200) -> bytes:
    buf = BytesIO()
    # A noisy-ish gradient compresses poorly as PNG, giving compression something real to shrink.
    img = Image.new('RGB', (w, h))
    pixels = img.load()
    for x in range(0, w, 4):
        for y in range(0, h, 4):
            pixels[x, y] = ((x * 37) % 255, (y * 59) % 255, (x * y) % 255)
    img.save(buf, format='PNG')
    return buf.getvalue()


def _pdf_with_photo() -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(fitz.Rect(20, 20, 575, 500), stream=_photo_bytes())
    buf = BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'PDF_STUDIO_ROOT', tmp_path / 'studio')
    monkeypatch.setattr(core, 'EXPORTS', tmp_path / 'exports')


@pytest.fixture
def user():
    return {'id': 1, 'username': 'phase3-tester'}


def _upload_bytes(user, raw, name='doc.pdf'):
    return core.save_uploaded_pdf(user, name, raw)['docId']


# --- Compress -----------------------------------------------------------------------------

def test_compress_pdf_reduces_size_with_image(user):
    doc_id = _upload_bytes(user, _pdf_with_photo(), 'photo.pdf')
    original_size = core._pdf_path(user, doc_id).stat().st_size

    result = core.compress_pdf(user, doc_id, level='high')
    assert result['originalSizeBytes'] == original_size
    assert result['compressedSizeBytes'] < original_size
    assert result['savedPercent'] > 0
    assert result['imagesCompressed'] == 1
    assert 'compress' in [a['action'] for a in result['audit']]

    # The document still opens and renders correctly after recompression.
    doc = fitz.open(str(core._pdf_path(user, doc_id)))
    try:
        assert len(doc) == 1
        assert len(doc[0].get_images(full=True)) == 1
    finally:
        doc.close()


def test_compress_invalid_level(user):
    doc_id = _upload_bytes(user, _sample_pdf())
    with pytest.raises(ValueError):
        core.compress_pdf(user, doc_id, level='ultra')


def test_compress_text_only_pdf_still_succeeds(user):
    doc_id = _upload_bytes(user, _sample_pdf(3))
    result = core.compress_pdf(user, doc_id, level='low')
    assert result['imagesCompressed'] == 0
    assert result['pageCount'] == 3


# --- Repair ---------------------------------------------------------------------------------

def test_repair_pdf_recovers_truncated_file(user):
    raw = _sample_pdf(2)
    doc_id = _upload_bytes(user, raw)
    pdf_path = core._pdf_path(user, doc_id)
    # Corrupt the saved working copy by truncating its tail (simulates a damaged download/upload).
    original = pdf_path.read_bytes()
    pdf_path.write_bytes(original[: len(original) - 200])

    result = core.repair_pdf(user, doc_id)
    assert result['pageCount'] >= 1
    assert 'repair' in [a['action'] for a in result['audit']]
    # The repaired file must now be a fully valid, openable PDF.
    doc = fitz.open(str(pdf_path))
    try:
        assert len(doc) >= 1
    finally:
        doc.close()


def test_repair_pdf_clean_file_reports_no_issues(user):
    doc_id = _upload_bytes(user, _sample_pdf(1))
    result = core.repair_pdf(user, doc_id)
    assert result['issuesFixed'] == []


# --- Flatten --------------------------------------------------------------------------------

def test_flatten_pdf_removes_annotations_preserves_untouched_pages(user):
    doc_id = _upload_bytes(user, _sample_pdf(2))
    core.edit_pdf(user, doc_id, 'add_comment', {'page': 1, 'x': 100, 'y': 100, 'text': 'Review this'})

    before = fitz.open(str(core._pdf_path(user, doc_id)))
    try:
        assert len(list(before[0].annots() or [])) == 1
        assert len(list(before[1].annots() or [])) == 0
    finally:
        before.close()

    result = core.flatten_pdf(user, doc_id)
    assert result['flattenedPages'] == 1
    assert result['pageCount'] == 2

    after = fitz.open(str(core._pdf_path(user, doc_id)))
    try:
        assert len(list(after[0].annots() or [])) == 0
        # Page 2 had nothing to flatten; it should be copied through untouched.
        assert 'PAGE_MARKER_2' in after[1].get_text('text')
    finally:
        after.close()


def test_flatten_pdf_with_no_annotations_is_a_no_op_success(user):
    doc_id = _upload_bytes(user, _sample_pdf(2))
    result = core.flatten_pdf(user, doc_id)
    assert result['flattenedPages'] == 0
    assert result['pageCount'] == 2


# --- PDF/A ----------------------------------------------------------------------------------

def test_pdfa_without_ocrmypdf_raises_friendly_error(user, monkeypatch):
    monkeypatch.setattr(shutil, 'which', lambda name: None)
    doc_id = _upload_bytes(user, _sample_pdf(1))
    with pytest.raises(ValueError, match='Intelligence Worker'):
        core.convert_to_pdfa(user, doc_id)


@pytest.mark.skipif(shutil.which('ocrmypdf') is None, reason='ocrmypdf is only installed via the optional Intelligence Worker image')
def test_pdfa_conversion_when_ocrmypdf_available(user):
    doc_id = _upload_bytes(user, _sample_pdf(1))
    result = core.convert_to_pdfa(user, doc_id)
    assert result['pdfaValid'] is True


# --- Metadata ---------------------------------------------------------------------------------

def test_view_and_update_metadata(user):
    doc_id = _upload_bytes(user, _sample_pdf(1))
    meta = core.get_pdf_metadata(user, doc_id)
    assert meta['title'] == 'untitled'  # reportlab's own default for a Canvas without setTitle()

    updated = core.update_pdf_metadata(user, doc_id, fields={'title': 'Commissioning Report', 'author': 'Tamil'})
    assert 'metadata' in [a['action'] for a in updated['audit']]
    meta_after = core.get_pdf_metadata(user, doc_id)
    assert meta_after['title'] == 'Commissioning Report'
    assert meta_after['author'] == 'Tamil'


def test_remove_all_metadata(user):
    doc_id = _upload_bytes(user, _sample_pdf(1))
    core.update_pdf_metadata(user, doc_id, fields={'title': 'Secret Project', 'author': 'Someone'})
    core.update_pdf_metadata(user, doc_id, remove_all=True)
    meta = core.get_pdf_metadata(user, doc_id)
    assert meta['title'] == ''
    assert meta['author'] == ''
    assert meta['hasXmlMetadata'] is False


def test_update_metadata_requires_a_field(user):
    doc_id = _upload_bytes(user, _sample_pdf(1))
    with pytest.raises(ValueError):
        core.update_pdf_metadata(user, doc_id, fields={})
