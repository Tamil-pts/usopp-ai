"""Phase 4 — PDF Studio Convert tools: Office <-> PDF. Real PyMuPDF/openpyxl/python-pptx
processing end-to-end; LibreOffice-dependent paths are skipped when the optional Intelligence
Worker isn't installed in this environment (matches Decision D1 in the architecture doc)."""
import shutil
from io import BytesIO

import fitz
import pytest
from docx import Document
from openpyxl import Workbook, load_workbook
from pptx import Presentation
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


def _sample_docx_bytes(text='Hello from a Word document.') -> bytes:
    doc = Document()
    doc.add_paragraph(text)
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _sample_xlsx_bytes() -> bytes:
    wb = Workbook()
    wb.active.append(['A', 'B'])
    wb.active.append([1, 2])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _pdf_with_table() -> bytes:
    """A simple PDF whose text layout pdfplumber can read as plain text (no lined table)."""
    buf = BytesIO()
    c = Canvas(buf, pagesize=(595, 842))
    c.drawString(72, 760, 'Row one data')
    c.drawString(72, 740, 'Row two data')
    c.showPage()
    c.save()
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'PDF_STUDIO_ROOT', tmp_path / 'studio')
    monkeypatch.setattr(core, 'EXPORTS', tmp_path / 'exports')


@pytest.fixture
def user():
    return {'id': 1, 'username': 'phase4-tester'}


def _upload_bytes(user, raw, name='doc.pdf'):
    return core.save_uploaded_pdf(user, name, raw)['docId']


# --- Office -> PDF ----------------------------------------------------------------------------

def test_office_to_pdf_rejects_bad_extension(user):
    with pytest.raises(ValueError, match='Word'):
        core.office_file_to_pdf(user, 'notes.txt', b'plain text')


def test_office_to_pdf_rejects_oversized_file(user):
    with pytest.raises(ValueError, match='100 MB'):
        core.office_file_to_pdf(user, 'big.docx', b'x' * (100 * 1024 * 1024 + 2))


def test_office_to_pdf_without_worker_raises_friendly_error(user, monkeypatch):
    monkeypatch.setattr(shutil, 'which', lambda name: None)
    with pytest.raises(ValueError, match='Intelligence Worker|LibreOffice|office'):
        core.office_file_to_pdf(user, 'report.docx', _sample_docx_bytes())


@pytest.mark.skipif(shutil.which('libreoffice') is None and shutil.which('soffice') is None,
                     reason='LibreOffice is only installed via the optional Intelligence Worker image')
def test_office_to_pdf_when_worker_available(user):
    result = core.office_file_to_pdf(user, 'report.docx', _sample_docx_bytes('Converted via LibreOffice.'))
    assert result['pageCount'] >= 1
    assert 'office_to_pdf' in [a['action'] for a in result['audit']]


# --- PDF -> Excel -----------------------------------------------------------------------------

def test_pdf_to_excel_extracts_text_when_no_table(user):
    doc_id = _upload_bytes(user, _pdf_with_table())
    out_path = core.pdf_to_excel(user, doc_id)
    assert out_path.is_file()
    wb = load_workbook(str(out_path))
    assert len(wb.sheetnames) == 1
    rows = [row[0].value for row in wb[wb.sheetnames[0]].iter_rows()]
    assert 'Row one data' in rows
    assert 'Row two data' in rows


def test_pdf_to_excel_empty_page_still_succeeds(user):
    doc = fitz.open()
    doc.new_page()
    buf = BytesIO()
    doc.save(buf)
    doc.close()
    doc_id = _upload_bytes(user, buf.getvalue())
    out_path = core.pdf_to_excel(user, doc_id)
    wb = load_workbook(str(out_path))
    assert len(wb.sheetnames) >= 1  # Falls back to a placeholder sheet rather than crashing.


# --- PDF -> PowerPoint --------------------------------------------------------------------------

def test_pdf_to_pptx_one_slide_per_page(user):
    doc_id = _upload_bytes(user, _sample_pdf(3))
    out_path = core.pdf_to_pptx(user, doc_id)
    assert out_path.is_file()
    prs = Presentation(str(out_path))
    assert len(prs.slides) == 3
    for slide in prs.slides:
        assert len(slide.shapes) == 1  # Exactly one full-slide picture per slide.

    # Original PDF is untouched.
    assert core.get_document_info(user, doc_id)['pageCount'] == 3
