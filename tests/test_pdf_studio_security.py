"""Phase 5 — PDF Studio Security tools: redact, fill/list forms, view/set permissions.
Real PyMuPDF processing end-to-end; redaction is verified to actually remove extractable text,
not just visually cover it."""
from io import BytesIO

import fitz
import pytest
from reportlab.pdfgen.canvas import Canvas

from backend.core import pdf_studio as core


def _sample_pdf(n_pages: int = 2) -> bytes:
    buf = BytesIO()
    c = Canvas(buf, pagesize=(595, 842))
    for i in range(1, n_pages + 1):
        c.drawString(72, 760, f'PAGE_MARKER_{i}')
        c.drawString(72, 700, 'SECRET-ACCOUNT-99887766')
        c.showPage()
    c.save()
    return buf.getvalue()


def _pdf_with_form() -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    widget = fitz.Widget()
    widget.field_name = 'full_name'
    widget.field_type = fitz.PDF_WIDGET_TYPE_TEXT
    widget.field_value = ''
    widget.rect = fitz.Rect(100, 100, 300, 130)
    page.add_widget(widget)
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
    return {'id': 1, 'username': 'phase5-tester'}


def _upload(user, raw, name='doc.pdf'):
    return core.save_uploaded_pdf(user, name, raw)['docId']


# --- Redaction: must be TRUE redaction, not a visual overlay --------------------------------

def test_redact_by_search_text_actually_removes_text(user):
    doc_id = _upload(user, _sample_pdf(2))
    result = core.redact_pdf(user, doc_id, search_text='SECRET-ACCOUNT-99887766')
    assert result['redactedCount'] == 2  # one occurrence per page
    assert 'redact' in [a['action'] for a in result['audit']]

    doc = fitz.open(str(core._pdf_path(user, doc_id)))
    try:
        for page in doc:
            assert 'SECRET-ACCOUNT' not in page.get_text('text')
            assert not page.search_for('SECRET-ACCOUNT-99887766')
            assert 'PAGE_MARKER' in page.get_text('text')  # unrelated text survives
    finally:
        doc.close()


def test_redact_by_explicit_area(user):
    doc_id = _upload(user, _sample_pdf(1))
    pdf_path = core._pdf_path(user, doc_id)
    probe = fitz.open(str(pdf_path))
    try:
        rect = probe[0].search_for('SECRET-ACCOUNT-99887766')[0]
    finally:
        probe.close()

    result = core.redact_pdf(user, doc_id, areas=[{'page': 1, 'x': rect.x0, 'y': rect.y0, 'w': rect.width, 'h': rect.height}])
    assert result['redactedCount'] == 1
    doc = fitz.open(str(pdf_path))
    try:
        assert 'SECRET-ACCOUNT' not in doc[0].get_text('text')
    finally:
        doc.close()


def test_redact_requires_something_to_redact(user):
    doc_id = _upload(user, _sample_pdf(1))
    with pytest.raises(ValueError):
        core.redact_pdf(user, doc_id)
    with pytest.raises(ValueError):
        core.redact_pdf(user, doc_id, search_text='text that does not appear anywhere')


def test_redact_invalid_page_rejected(user):
    doc_id = _upload(user, _sample_pdf(1))
    with pytest.raises(ValueError):
        core.redact_pdf(user, doc_id, areas=[{'page': 99, 'x': 0, 'y': 0, 'w': 10, 'h': 10}])


# --- Forms -----------------------------------------------------------------------------------

def test_list_and_fill_form_fields(user):
    doc_id = _upload(user, _pdf_with_form())
    fields = core.list_pdf_form_fields(user, doc_id)
    assert len(fields) == 1
    assert fields[0]['name'] == 'full_name'
    assert fields[0]['type'] == 'text'

    result = core.fill_pdf_form(user, doc_id, {'full_name': 'Tamil Selvan'})
    assert result['filledFields'] == ['full_name']
    assert 'fill_form' in [a['action'] for a in result['audit']]

    fields_after = core.list_pdf_form_fields(user, doc_id)
    assert fields_after[0]['value'] == 'Tamil Selvan'


def test_fill_form_rejects_unknown_fields(user):
    doc_id = _upload(user, _pdf_with_form())
    with pytest.raises(ValueError):
        core.fill_pdf_form(user, doc_id, {'does_not_exist': 'x'})


def test_fill_form_requires_values(user):
    doc_id = _upload(user, _pdf_with_form())
    with pytest.raises(ValueError):
        core.fill_pdf_form(user, doc_id, {})


def test_list_form_fields_empty_document(user):
    doc_id = _upload(user, _sample_pdf(1))
    assert core.list_pdf_form_fields(user, doc_id) == []


# --- Permissions -------------------------------------------------------------------------------

def test_default_encrypt_call_signature_is_backward_compatible(user):
    # The original 2-positional-arg call (no owner password, no permissions) must keep working
    # exactly as before Phase 5 — it must NOT hit the new "needs a distinct owner password" check,
    # since that only applies when the caller explicitly asks for custom permissions.
    doc_id = _upload(user, _sample_pdf(1))
    enc_path = core.encrypt_pdf(user, doc_id, 'Secret123')
    doc = fitz.open(str(enc_path))
    try:
        assert doc.authenticate('Secret123')
    finally:
        doc.close()


def test_get_and_set_custom_permissions(user):
    doc_id = _upload(user, _sample_pdf(1))
    before = core.get_pdf_permissions(user, doc_id)
    assert before['encrypted'] is False
    assert before['permissions']['print'] is True  # unencrypted PDFs report full permissions

    out_path = core.encrypt_pdf(
        user, doc_id, 'Secret123', owner_password='OwnerOnly456',
        permissions={'print': False, 'copy': True, 'modify': False},
    )
    # Open with the restricted USER password — the owner password always has full access regardless
    # of the permission bits (PDF spec), so that is not a valid probe for whether restrictions apply.
    doc = fitz.open(str(out_path))
    try:
        assert doc.authenticate('Secret123')
        mask = doc.permissions
        assert bool(mask & fitz.PDF_PERM_COPY) is True
        assert bool(mask & fitz.PDF_PERM_PRINT) is False
    finally:
        doc.close()


def test_custom_permissions_require_a_distinct_owner_password(user):
    doc_id = _upload(user, _sample_pdf(1))
    with pytest.raises(ValueError, match='Owner password'):
        core.encrypt_pdf(user, doc_id, 'Secret123', permissions={'copy': False})
    with pytest.raises(ValueError, match='Owner password'):
        core.encrypt_pdf(user, doc_id, 'Secret123', owner_password='Secret123', permissions={'copy': False})


def test_view_permissions_on_an_encrypted_document(user):
    doc_id = _upload(user, _sample_pdf(1))
    core.encrypt_pdf(user, doc_id, 'Secret123')
    # Working copy in PDF Studio is unaffected by /encrypt (it exports a separate copy) —
    # confirm the un-encrypted working document still reports open permissions.
    info = core.get_pdf_permissions(user, doc_id)
    assert info['encrypted'] is False
