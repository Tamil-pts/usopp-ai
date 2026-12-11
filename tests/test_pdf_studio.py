from io import BytesIO
from pathlib import Path
from PIL import Image
from docx import Document
import fitz
from reportlab.pdfgen.canvas import Canvas

from backend.core import pdf_studio as core


def _sample_eplan_pdf() -> bytes:
    buf = BytesIO()
    c = Canvas(buf, pagesize=(595, 842))
    c.drawString(72, 760, 'EPLAN Schematic Sheet 1')
    c.drawString(120, 620, 'Motor Terminal -X1:12 X7')
    c.showPage()
    c.drawString(72, 760, 'EPLAN Schematic Sheet 2')
    c.drawString(180, 500, 'Return Terminal +A1-X2:3 X7')
    c.save()
    return buf.getvalue()


def test_pdf_studio_full_workflow(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'PDF_STUDIO_ROOT', tmp_path / 'studio')
    monkeypatch.setattr(core, 'EXPORTS', tmp_path / 'exports')
    user = {'id': 99, 'username': 'tester'}

    # 1. Upload & EPLAN terminal detection
    info = core.save_uploaded_pdf(user, 'eplan_test.pdf', _sample_eplan_pdf())
    doc_id = info['docId']
    assert info['pageCount'] == 2
    terms = [t['terminal'] for t in info['terminals']]
    assert '-X1:12' in terms
    assert '+A1-X2:3' in terms
    assert 'X7' in terms

    linked_pdf = core.export_linked_terminal_pdf(user, doc_id)
    linked_doc = fitz.open(str(linked_pdf))
    assert len(linked_doc[0].get_links()) >= 1
    linked_doc.close()

    wm = core.edit_pdf(user, doc_id, 'watermark', {'text': 'DRAFT'})
    assert wm['pageCount'] == 2

    # 2. Search
    hits = core.search_pdf(user, doc_id, '-X1:12')
    assert len(hits) == 1 and hits[0]['page'] == 1

    # 3. PDF -> Word
    docx_path = core.convert_pdf_to_word(user, doc_id)
    assert docx_path.is_file()
    doc = Document(str(docx_path))
    assert any('-X1:12' in p.text for p in doc.paragraphs)

    # 4. Edit (add_text, add_comment, extract_single_page) & E-Signature + Audit trail
    edited = core.edit_pdf(user, doc_id, 'add_text', {'page': 1, 'x': 100, 'y': 200, 'text': 'Checked OK'})
    assert edited['pageCount'] == 2
    commented = core.edit_pdf(user, doc_id, 'add_comment', {'page': 1, 'x': 120, 'y': 220, 'text': 'Verify terminal X1:12'})
    assert len(commented.get('comments') or []) == 1
    single_pdf = core.extract_single_page_pdf(user, doc_id, 2)
    single_doc = fitz.open(str(single_pdf))
    assert len(single_doc) == 1
    single_doc.close()
    assert core._xml_safe('Hello\x00\x0bWorld\x1f!') == 'HelloWorld!'
    signed = core.sign_pdf(user, doc_id, 'Tamil', 1, 72, 700)
    actions = [a['action'] for a in signed['audit']]
    assert 'uploaded' in actions
    assert 'pdf_to_word' in actions
    assert 'edit:add_text' in actions
    assert 'e_signature' in actions

    # 5. Encrypt & verify password protection
    enc_path = core.encrypt_pdf(user, doc_id, 'Secret123')
    enc_doc = fitz.open(str(enc_path))
    assert enc_doc.is_encrypted
    assert enc_doc.authenticate('Secret123')
    enc_doc.close()

    # 6. AI Insights & AI PDF Creation
    insights = core.ai_insights(user, doc_id, 'Summarize terminals')
    assert 'summary' in insights and len(insights['insights']) >= 1
    ai_doc = core.ai_create_pdf(user, 'Safety SOP', 'Check emergency stop and motor interlocks.')
    assert ai_doc['pageCount'] >= 1

    # 7. Image background removal tool
    im_buf = BytesIO()
    Image.new('RGB', (20, 20), (255, 255, 255)).save(im_buf, format='PNG')
    out_png = core.process_image_tool(im_buf.getvalue(), 'remove_bg')
    with Image.open(BytesIO(out_png)) as res_im:
        assert res_im.mode == 'RGBA'
        assert res_im.getpixel((5, 5))[3] == 0

    # 8. Recent processing history (PDF Studio dashboard) — ai_create_pdf above made a 2nd document
    recent = core.list_recent_documents(user)
    assert len(recent) == 2
    entry = next(r for r in recent if r['docId'] == doc_id)
    assert entry['filename'] == 'eplan_test.pdf'
    assert entry['lastAction'] == 'ai_insights'
