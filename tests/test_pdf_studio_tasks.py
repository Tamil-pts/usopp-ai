"""Phase 8 — Chopper AI natural-language PDF task execution (backend.core.pdf_studio_tasks).
Every intent calls a real, already-tested Phase 1-7 pdf_studio function — no new PDF processing
logic is introduced here, only deterministic regex-based intent routing."""
from io import BytesIO

import pytest
from reportlab.pdfgen.canvas import Canvas

from backend.core import document_comparison, pdf_studio as core, pdf_studio_tasks as tasks


def _sample_pdf(n_pages: int = 1, marker: str = 'MARKER') -> bytes:
    buf = BytesIO()
    c = Canvas(buf, pagesize=(595, 842))
    for i in range(1, n_pages + 1):
        c.drawString(72, 760, f'{marker}_{i}')
        c.showPage()
    c.save()
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'PDF_STUDIO_ROOT', tmp_path / 'studio')
    monkeypatch.setattr(core, 'EXPORTS', tmp_path / 'exports')
    monkeypatch.setattr(document_comparison, 'WORK', tmp_path / 'doc-compare-work')


@pytest.fixture
def user():
    return {'id': 1, 'username': 'phase8-tester'}


# --- Intent matching ---------------------------------------------------------------------------

@pytest.mark.parametrize('instruction,expected', [
    ('Merge these PDF files', 'merge'),
    ('Compress this project report', 'compress'),
    ('Extract pages 10-20', 'extract_pages'),
    ('Please extract pages 10 to 20 for me', 'extract_pages'),
    ('Compare these electrical drawings', 'compare'),
    ('Extract all tables and generate an Excel workbook', 'extract_tables'),
    ('Summarize this technical manual', 'summarize'),
    ('What time is it', None),
])
def test_match_intent(instruction, expected):
    assert tasks.match_intent(instruction) == expected


# --- Execution: each intent reuses an existing, already-tested pdf_studio function -------------

def test_run_task_requires_an_instruction(user):
    with pytest.raises(ValueError):
        tasks.run_task(user, '')


def test_run_task_unmatched_instruction_gives_actionable_help(user):
    with pytest.raises(ValueError, match='merge these PDFs'):
        tasks.run_task(user, 'Do something clever with my documents')


def test_merge_task_requires_two_files(user):
    with pytest.raises(ValueError, match='at least two'):
        tasks.run_task(user, 'Merge these PDF files', files=[(_sample_pdf(1), 'a.pdf')])


def test_merge_task(user):
    files = [(_sample_pdf(2, 'A'), 'a.pdf'), (_sample_pdf(3, 'B'), 'b.pdf')]
    result = tasks.run_task(user, 'Merge these PDF files please', files=files)
    assert result['intent'] == 'merge'
    assert core.get_document_info(user, result['docId'])['pageCount'] == 5


def test_compress_task_on_already_open_document(user):
    doc_id = core.save_uploaded_pdf(user, 'report.pdf', _sample_pdf(2))['docId']
    result = tasks.run_task(user, 'Compress this project report at high quality', doc_id=doc_id)
    assert result['intent'] == 'compress'
    assert result['docId'] == doc_id
    assert 'compress' in [a['action'] for a in core.get_document_info(user, doc_id)['audit']]


def test_compress_task_on_newly_attached_file(user):
    result = tasks.run_task(user, 'Compress this report', files=[(_sample_pdf(2), 'report.pdf')])
    assert result['intent'] == 'compress'
    assert core.get_document_info(user, result['docId'])['pageCount'] == 2


def test_extract_pages_task(user):
    doc_id = core.save_uploaded_pdf(user, 'manual.pdf', _sample_pdf(25))['docId']
    result = tasks.run_task(user, 'Extract pages 10-20', doc_id=doc_id)
    assert result['intent'] == 'extract_pages'
    assert '10-20' in result['summary']


def test_extract_pages_task_without_a_range_asks_for_one(user):
    doc_id = core.save_uploaded_pdf(user, 'manual.pdf', _sample_pdf(5))['docId']
    with pytest.raises(ValueError, match='which pages'):
        tasks.run_task(user, 'Extract pages please', doc_id=doc_id)


def test_extract_tables_task(user):
    doc_id = core.save_uploaded_pdf(user, 'data.pdf', _sample_pdf(3))['docId']
    result = tasks.run_task(user, 'Extract all tables and generate an Excel workbook', doc_id=doc_id)
    assert result['intent'] == 'extract_tables'
    assert '.xlsx' in result['summary']


def test_summarize_task(user):
    doc_id = core.save_uploaded_pdf(user, 'manual.pdf', _sample_pdf(2))['docId']
    result = tasks.run_task(user, 'Summarize this technical manual', doc_id=doc_id)
    assert result['intent'] == 'summarize'
    assert result['summary']


def test_operations_requiring_a_document_fail_clearly_without_one(user):
    with pytest.raises(ValueError, match='Open a PDF'):
        tasks.run_task(user, 'Compress this report')


def test_compare_task_reuses_the_existing_document_comparison_module(user):
    files = [
        (_sample_pdf(1, 'BASE'), 'drawing_v1.pdf'),
        (_sample_pdf(1, 'CHANGED'), 'drawing_v2.pdf'),
    ]
    result = tasks.run_task(user, 'Compare these electrical drawings', files=files)
    assert result['intent'] == 'compare'
    assert 'comparisonId' in result
    assert 'added' in result['summary'] or 'modified' in result['summary']


def test_compare_task_requires_two_files(user):
    with pytest.raises(ValueError, match='two PDF files'):
        tasks.run_task(user, 'Compare these drawings', files=[(_sample_pdf(1), 'a.pdf')])
