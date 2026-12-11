"""Phase 2 — PDF Studio Organize tools: split, merge, extract/remove/reorder/rotate pages,
add page numbers, crop. Each test exercises real PyMuPDF processing end-to-end, not mocks."""
import zipfile
from io import BytesIO

import fitz
import pytest
from reportlab.pdfgen.canvas import Canvas

from backend.core import pdf_studio as core


def _sample_pdf(n_pages: int) -> bytes:
    """An n-page PDF where page i contains the unique marker text 'PAGE_MARKER_i'."""
    buf = BytesIO()
    c = Canvas(buf, pagesize=(595, 842))
    for i in range(1, n_pages + 1):
        c.drawString(72, 760, f'PAGE_MARKER_{i}')
        c.showPage()
    c.save()
    return buf.getvalue()


def _page_markers(pdf_path) -> list[str]:
    doc = fitz.open(str(pdf_path))
    try:
        markers = []
        for page in doc:
            text = page.get_text('text')
            markers.append(next(tok for tok in text.split() if tok.startswith('PAGE_MARKER_')))
        return markers
    finally:
        doc.close()


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'PDF_STUDIO_ROOT', tmp_path / 'studio')
    monkeypatch.setattr(core, 'EXPORTS', tmp_path / 'exports')


@pytest.fixture
def user():
    return {'id': 1, 'username': 'phase2-tester'}


def _upload(user, n_pages=5):
    info = core.save_uploaded_pdf(user, f'doc_{n_pages}p.pdf', _sample_pdf(n_pages))
    return info['docId']


def test_merge_many_pdfs_combines_in_order(user):
    parts = [(_sample_pdf(2), 'a.pdf'), (_sample_pdf(3), 'b.pdf')]
    result = core.merge_many_pdfs(user, parts)
    assert result['pageCount'] == 5
    actions = [a['action'] for a in result['audit']]
    assert 'merge_many' in actions
    markers = _page_markers(core._pdf_path(user, result['docId']))
    # Each source file's own page numbering restarts at 1, so markers repeat — only the count/order of inserts matters.
    assert markers == ['PAGE_MARKER_1', 'PAGE_MARKER_2', 'PAGE_MARKER_1', 'PAGE_MARKER_2', 'PAGE_MARKER_3']

    with pytest.raises(ValueError):
        core.merge_many_pdfs(user, [(_sample_pdf(1), 'only.pdf')])


def test_extract_pages_preserves_original(user):
    doc_id = _upload(user, 5)
    out_path = core.extract_pages_pdf(user, doc_id, '2,4-5')
    assert out_path.is_file()
    assert _page_markers(out_path) == ['PAGE_MARKER_2', 'PAGE_MARKER_4', 'PAGE_MARKER_5']
    # Original untouched.
    assert core.get_document_info(user, doc_id)['pageCount'] == 5

    with pytest.raises(ValueError):
        core.extract_pages_pdf(user, doc_id, '9')


def test_remove_pages(user):
    doc_id = _upload(user, 5)
    result = core.remove_pages(user, doc_id, '2,4')
    assert result['pageCount'] == 3
    markers = _page_markers(core._pdf_path(user, doc_id))
    assert markers == ['PAGE_MARKER_1', 'PAGE_MARKER_3', 'PAGE_MARKER_5']
    assert 'remove_pages' in [a['action'] for a in result['audit']]

    with pytest.raises(ValueError):
        core.remove_pages(user, doc_id, '1-3')  # would remove every remaining page


def test_reorder_pages(user):
    doc_id = _upload(user, 3)
    result = core.reorder_pages(user, doc_id, [3, 1, 2])
    assert result['pageCount'] == 3
    assert _page_markers(core._pdf_path(user, doc_id)) == ['PAGE_MARKER_3', 'PAGE_MARKER_1', 'PAGE_MARKER_2']

    with pytest.raises(ValueError):
        core.reorder_pages(user, doc_id, [1, 1, 2])  # not a permutation
    with pytest.raises(ValueError):
        core.reorder_pages(user, doc_id, [1, 2])  # missing a page


def test_rotate_pages_selected_and_all(user):
    doc_id = _upload(user, 3)
    result = core.rotate_pages(user, doc_id, [2], 90)
    assert result['pageCount'] == 3
    doc = fitz.open(str(core._pdf_path(user, doc_id)))
    try:
        rotations = [p.rotation for p in doc]
    finally:
        doc.close()
    assert rotations == [0, 90, 0]

    core.rotate_pages(user, doc_id, None, 90)  # rotate all pages
    doc = fitz.open(str(core._pdf_path(user, doc_id)))
    try:
        rotations = [p.rotation for p in doc]
    finally:
        doc.close()
    assert rotations == [90, 180, 90]

    with pytest.raises(ValueError):
        core.rotate_pages(user, doc_id, None, 45)


def test_add_page_numbers(user):
    doc_id = _upload(user, 3)
    result = core.add_page_numbers(user, doc_id, position='bottom-right', start_at=5)
    assert result['pageCount'] == 3
    doc = fitz.open(str(core._pdf_path(user, doc_id)))
    try:
        labels = [page.get_text('text') for page in doc]
    finally:
        doc.close()
    assert '5' in labels[0] and '6' in labels[1] and '7' in labels[2]

    with pytest.raises(ValueError):
        core.add_page_numbers(user, doc_id, position='middle-of-nowhere')


def test_crop_pdf(user):
    doc_id = _upload(user, 2)
    before = fitz.open(str(core._pdf_path(user, doc_id)))
    try:
        original_rect = before[0].rect
    finally:
        before.close()

    result = core.crop_pdf(user, doc_id, {'left': 50, 'right': 50, 'top': 20, 'bottom': 20})
    assert result['pageCount'] == 2
    doc = fitz.open(str(core._pdf_path(user, doc_id)))
    try:
        cropped_rect = doc[0].rect
    finally:
        doc.close()
    assert round(cropped_rect.width) == round(original_rect.width) - 100
    assert round(cropped_rect.height) == round(original_rect.height) - 40

    with pytest.raises(ValueError):
        core.crop_pdf(user, doc_id, {})  # all-zero margins
    with pytest.raises(ValueError):
        core.crop_pdf(user, doc_id, {'left': 1000})  # leaves no usable page area


def test_split_pdf_every_page(user):
    doc_id = _upload(user, 3)
    zip_path = core.split_pdf(user, doc_id, mode='every_page')
    with zipfile.ZipFile(zip_path) as archive:
        names = sorted(archive.namelist())
        assert len(names) == 3
        for name in names:
            with archive.open(name) as entry:
                part = fitz.open(stream=entry.read(), filetype='pdf')
                try:
                    assert len(part) == 1
                finally:
                    part.close()
    # Original document is untouched.
    assert core.get_document_info(user, doc_id)['pageCount'] == 3


def test_split_pdf_every_n(user):
    doc_id = _upload(user, 5)
    zip_path = core.split_pdf(user, doc_id, mode='every_n', pages_per_file=2)
    with zipfile.ZipFile(zip_path) as archive:
        sizes = []
        for name in sorted(archive.namelist()):
            with archive.open(name) as entry:
                part = fitz.open(stream=entry.read(), filetype='pdf')
                try:
                    sizes.append(len(part))
                finally:
                    part.close()
    assert sizes == [2, 2, 1]


def test_split_pdf_ranges(user):
    doc_id = _upload(user, 5)
    zip_path = core.split_pdf(user, doc_id, mode='ranges', ranges='1-2;3;4-5')
    with zipfile.ZipFile(zip_path) as archive:
        groups = []
        for name in sorted(archive.namelist()):
            with archive.open(name) as entry:
                part = fitz.open(stream=entry.read(), filetype='pdf')
                try:
                    groups.append([p.get_text('text').split()[0] for p in part])
                finally:
                    part.close()
    assert groups == [
        ['PAGE_MARKER_1', 'PAGE_MARKER_2'],
        ['PAGE_MARKER_3'],
        ['PAGE_MARKER_4', 'PAGE_MARKER_5'],
    ]

    with pytest.raises(ValueError):
        core.split_pdf(user, doc_id, mode='ranges', ranges='')
    with pytest.raises(ValueError):
        core.split_pdf(user, doc_id, mode='not_a_mode')
