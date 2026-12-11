"""Phase 6 — Chopper AI PDF Intelligence: chat, key info, structured data, translate, report,
explain, AI table description. Covers both code paths for real: the deterministic fallback
(exercised with no local AI configured, as in this environment) and the local-AI path (exercised
by mocking workhub_intelligence.local_ai, since no real model is available in CI/dev here)."""
from io import BytesIO
from unittest.mock import patch

import pytest
from reportlab.pdfgen.canvas import Canvas

from backend.core import pdf_studio as core
from backend.core.workhub_intelligence import local_ai


def _sample_pdf(n_pages: int = 2) -> bytes:
    buf = BytesIO()
    c = Canvas(buf, pagesize=(595, 842))
    for i in range(1, n_pages + 1):
        c.drawString(72, 760, f'Technical section {i}: motor interlock and safety circuit description.')
        c.showPage()
    c.save()
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'PDF_STUDIO_ROOT', tmp_path / 'studio')
    monkeypatch.setattr(core, 'EXPORTS', tmp_path / 'exports')


@pytest.fixture
def user():
    return {'id': 1, 'username': 'phase6-tester'}


def _upload(user, raw=None, name='doc.pdf'):
    return core.save_uploaded_pdf(user, name, raw or _sample_pdf())['docId']


def _mock_local_ai(response: dict):
    """Context manager patching local_ai so _call_local_ai takes the real local-AI branch."""
    return patch.multiple(local_ai, configured=lambda: True, llm_json=lambda instruction, payload, check=lambda: None: response)


# --- Deterministic fallback path (no local AI configured, matching this environment) ----------

def test_chat_with_pdf_fallback_and_history(user):
    doc_id = _upload(user)
    first = core.chat_with_pdf(user, doc_id, 'What is this document about?')
    assert first['mode'] == 'Structured Extraction'
    assert first['sourcePages']
    assert 'chat' in [a['action'] for a in core.get_document_info(user, doc_id)['audit']]

    history = core.get_chat_history(user, doc_id)
    assert len(history) == 2
    assert history[0]['role'] == 'user'
    assert history[1]['role'] == 'assistant'

    second = core.chat_with_pdf(user, doc_id, 'And what about safety?')
    assert len(core.get_chat_history(user, doc_id)) == 4


def test_chat_requires_a_message(user):
    doc_id = _upload(user)
    with pytest.raises(ValueError):
        core.chat_with_pdf(user, doc_id, '   ')


def test_extract_key_information_fallback(user):
    doc_id = _upload(user)
    result = core.extract_key_information(user, doc_id)
    assert result['mode'] == 'Structured Extraction'
    assert any(f['label'] == 'Pages' for f in result['fields'])


def test_extract_structured_data_fallback(user):
    doc_id = _upload(user)
    result = core.extract_structured_data(user, doc_id)
    assert result['mode'] == 'Structured Extraction'
    assert result['data']['pageCount'] == 2


def test_translate_without_local_ai_is_honestly_unavailable(user):
    doc_id = _upload(user)
    result = core.translate_pdf_content(user, doc_id, 'French')
    assert result['mode'] == 'Unavailable'
    assert result['translatedText'] == ''


def test_translate_requires_target_language(user):
    doc_id = _upload(user)
    with pytest.raises(ValueError):
        core.translate_pdf_content(user, doc_id, '')


def test_explain_technical_document_fallback(user):
    doc_id = _upload(user)
    result = core.explain_technical_document(user, doc_id)
    assert result['mode'] == 'Structured Extraction'
    assert 'page' in result['answer'].lower()


def test_generate_report_reuses_ai_insights_and_ai_create_pdf(user):
    doc_id = _upload(user)
    created = core.generate_report_from_pdf(user, doc_id, report_title='My Report')
    assert created['docId'] != doc_id  # a brand-new document was created
    assert created['pageCount'] >= 1
    original_audit = [a['action'] for a in core.get_document_info(user, doc_id)['audit']]
    assert 'generate_report' in original_audit
    assert 'ai_insights' in original_audit  # confirms it reused ai_insights rather than re-deriving a summary


def test_extract_tables_ai_no_tables(user):
    doc_id = _upload(user)
    result = core.extract_tables_ai(user, doc_id)
    assert result['tableCount'] == 0
    assert 'no tables' in result['description'].lower()


# --- Local-AI path, verified via a mocked model (no real LLM available in this environment) ----

def test_chat_with_pdf_uses_local_ai_when_configured(user):
    doc_id = _upload(user)
    with _mock_local_ai({'answer': 'The interlock is described on [Page 1] and safety on [Page 2].'}):
        result = core.chat_with_pdf(user, doc_id, 'Summarize the safety content.')
    assert result['mode'] == 'Local AI Model'
    assert result['sourcePages'] == [1, 2]


def test_extract_key_information_uses_local_ai_when_configured(user):
    doc_id = _upload(user)
    with _mock_local_ai({'fields': [{'label': 'Document Type', 'value': 'Safety Manual'}], 'answer': 'ok'}):
        result = core.extract_key_information(user, doc_id)
    assert result['mode'] == 'Local AI Model'
    assert result['fields'] == [{'label': 'Document Type', 'value': 'Safety Manual'}]


def test_extract_structured_data_uses_local_ai_when_configured(user):
    doc_id = _upload(user)
    with _mock_local_ai({'data': {'title': 'Safety Manual', 'sections': 2}, 'answer': 'ok'}):
        result = core.extract_structured_data(user, doc_id, schema_hint='{title, sections}')
    assert result['mode'] == 'Local AI Model'
    assert result['data']['title'] == 'Safety Manual'


def test_translate_uses_local_ai_when_configured(user):
    doc_id = _upload(user)
    with _mock_local_ai({'translated': 'Contenu traduit.', 'answer': 'ok'}):
        result = core.translate_pdf_content(user, doc_id, 'French')
    assert result['mode'] == 'Local AI Model'
    assert result['translatedText'] == 'Contenu traduit.'


def test_explain_uses_local_ai_when_configured(user):
    doc_id = _upload(user)
    with _mock_local_ai({'explanation': 'This document covers motor safety interlocks in plain terms.'}):
        result = core.explain_technical_document(user, doc_id)
    assert result['mode'] == 'Local AI Model'
    assert 'motor safety' in result['answer']
