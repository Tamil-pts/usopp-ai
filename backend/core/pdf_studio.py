"""PDF Studio backend: Search, EPLAN terminal navigation, Scanned->Searchable OCR, PDF->Word, Editing, E-Signature, Encryption, and AI tools."""
from __future__ import annotations

from datetime import datetime
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Any
from uuid import uuid4

import fitz  # PyMuPDF

from backend.core.runtime import EXPORTS, WORK

PDF_STUDIO_ROOT = WORK / 'pdf_studio'
TERMINAL_RE = re.compile(
    r'(?:[+-][A-Za-z0-9_]+)?(?:-?X[A-Za-z]*\d+(?:[:.]\d+[A-Za-z0-9]*)?|\bTB\d+(?:[:.-]\d+)?\b)',
    re.I,
)


def _doc_dir(user: dict, doc_id: str) -> Path:
    uid = str(user.get('id') or 'anon')
    if not re.fullmatch(r'[A-Za-z0-9_-]{6,64}', doc_id):
        raise ValueError('Invalid PDF document ID.')
    folder = PDF_STUDIO_ROOT / uid / doc_id
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _pdf_path(user: dict, doc_id: str) -> Path:
    return _doc_dir(user, doc_id) / 'document.pdf'


def _audit_path(user: dict, doc_id: str) -> Path:
    return _doc_dir(user, doc_id) / 'audit.json'


def _meta_path(user: dict, doc_id: str) -> Path:
    return _doc_dir(user, doc_id) / 'meta.json'


def _append_audit(user: dict, doc_id: str, action: str, detail: str) -> list[dict]:
    path = _audit_path(user, doc_id)
    entries = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else []
    pdf_file = _pdf_path(user, doc_id)
    sha = hashlib.sha256(pdf_file.read_bytes()).hexdigest()[:16] if pdf_file.is_file() else ''
    entries.append({
        'id': len(entries) + 1,
        'action': action,
        'detail': detail,
        'user': user.get('username') or 'Engineer',
        'timestamp': datetime.now().isoformat(timespec='seconds'),
        'sha256': sha,
    })
    path.write_text(json.dumps(entries, indent=2), encoding='utf-8')
    return entries


def _extract_index(doc_path: Path, password: str | None = None) -> dict[str, Any]:
    doc = fitz.open(str(doc_path))
    try:
        if doc.is_encrypted:
            if password and doc.authenticate(password):
                pass
            else:
                return {
                    'encrypted': True,
                    'pageCount': len(doc),
                    'terminals': [],
                    'pages': [],
                    'isScanned': False,
                    'links': [],
                }
        terminals: list[dict] = []
        links: list[dict] = []
        comments: list[dict] = []
        pages_meta: list[dict] = []
        total_chars = 0
        seen_terms: set[tuple[str, int, int, int]] = set()

        for pno, page in enumerate(doc, start=1):
            rect = page.rect
            text = page.get_text('text') or ''
            total_chars += len(text.strip())
            words = page.get_text('words') or []  # (x0, y0, x1, y1, word, block, line, word_no)
            for w in words:
                word_str = str(w[4] or '').strip()
                for m in TERMINAL_RE.finditer(word_str):
                    term = m.group(0)
                    key = (term.upper(), pno, int(w[0]), int(w[1]))
                    if key in seen_terms:
                        continue
                    seen_terms.add(key)
                    terminals.append({
                        'terminal': term,
                        'page': pno,
                        'x': round(float(w[0]), 2),
                        'y': round(float(w[1]), 2),
                        'w': round(max(8.0, float(w[2] - w[0])), 2),
                        'h': round(max(8.0, float(w[3] - w[1])), 2),
                        'pageWidth': round(float(rect.width), 2),
                        'pageHeight': round(float(rect.height), 2),
                    })
            for lnk in (page.get_links() or []):
                if lnk.get('page') is not None and lnk.get('from'):
                    r = lnk['from']
                    links.append({
                        'fromPage': pno,
                        'toPage': int(lnk['page']) + 1,
                        'x': round(float(r.x0), 2),
                        'y': round(float(r.y0), 2),
                        'w': round(float(r.width), 2),
                        'h': round(float(r.height), 2),
                    })
            for annot in (page.annots() or []):
                info_a = annot.info or {}
                content_a = (info_a.get('content') or '').strip()
                if content_a:
                    ar = annot.rect
                    comments.append({
                        'page': pno,
                        'x': round(float(ar.x0), 2),
                        'y': round(float(ar.y0), 2),
                        'text': content_a,
                        'author': str(info_a.get('title') or 'Engineer'),
                    })
            pages_meta.append({
                'page': pno,
                'width': round(float(rect.width), 2),
                'height': round(float(rect.height), 2),
                'wordCount': len(words),
            })

        return {
            'encrypted': False,
            'pageCount': len(doc),
            'terminals': terminals[:1000],
            'links': links[:500],
            'comments': comments[:500],
            'pages': pages_meta,
            'isScanned': total_chars < max(20, len(doc) * 10),
        }
    finally:
        doc.close()


def save_uploaded_pdf(user: dict, filename: str, raw_bytes: bytes) -> dict[str, Any]:
    doc_id = uuid4().hex[:16]
    pdf_file = _pdf_path(user, doc_id)
    pdf_file.write_bytes(raw_bytes)
    idx = _extract_index(pdf_file)
    meta = {
        'docId': doc_id,
        'filename': filename or 'document.pdf',
        'createdAt': datetime.now().isoformat(timespec='seconds'),
        'pageCount': idx['pageCount'],
        'encrypted': idx['encrypted'],
        'isScanned': idx['isScanned'],
    }
    _meta_path(user, doc_id).write_text(json.dumps(meta, indent=2), encoding='utf-8')
    audit = _append_audit(user, doc_id, 'uploaded', f'Uploaded {meta["filename"]} ({idx["pageCount"]} page(s))')
    return {**meta, **idx, 'audit': audit}


def get_document_info(user: dict, doc_id: str, password: str | None = None) -> dict[str, Any]:
    pdf_file = _pdf_path(user, doc_id)
    if not pdf_file.is_file():
        raise FileNotFoundError('PDF document not found.')
    meta = json.loads(_meta_path(user, doc_id).read_text(encoding='utf-8'))
    idx = _extract_index(pdf_file, password=password)
    audit = json.loads(_audit_path(user, doc_id).read_text(encoding='utf-8')) if _audit_path(user, doc_id).is_file() else []
    return {**meta, **idx, 'audit': audit}


def render_page_png(user: dict, doc_id: str, page_num: int, zoom: float = 1.6) -> bytes:
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    try:
        if page_num < 1 or page_num > len(doc):
            raise ValueError('Page number out of range.')
        page = doc[page_num - 1]
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        return pix.tobytes('png')
    finally:
        doc.close()


def search_pdf(user: dict, doc_id: str, query: str) -> list[dict]:
    q = (query or '').strip()
    if not q:
        return []
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    matches: list[dict] = []
    try:
        for pno, page in enumerate(doc, start=1):
            rect = page.rect
            rects = page.search_for(q)
            for r in rects:
                matches.append({
                    'page': pno,
                    'text': q,
                    'x': round(float(r.x0), 2),
                    'y': round(float(r.y0), 2),
                    'w': round(max(8.0, float(r.width)), 2),
                    'h': round(max(8.0, float(r.height)), 2),
                    'pageWidth': round(float(rect.width), 2),
                    'pageHeight': round(float(rect.height), 2),
                })
        return matches[:300]
    finally:
        doc.close()


def _win_ocr_image(image_path: Path) -> list[dict]:
    """Run built-in Windows.Media.Ocr on a PNG image and return word bounding boxes."""
    ps_script = (
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
        "$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]; "
        "$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]; "
        "$null = [Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType=WindowsRuntime]; "
        "function Await($op, $type) { "
        "  $m = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.IsGenericMethod } | Select-Object -First 1; "
        "  $t = $m.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(); return $t.Result "
        "}; "
        f"$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync('{str(image_path)}')) ([Windows.Storage.StorageFile]); "
        "$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream]); "
        "$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder]); "
        "$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap]); "
        "$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages(); "
        "$ocr = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult]); "
        "$out = @(); foreach ($line in $ocr.Lines) { foreach ($w in $line.Words) { "
        "  $out += [pscustomobject]@{ text=$w.Text; x=$w.BoundingRect.X; y=$w.BoundingRect.Y; w=$w.BoundingRect.Width; h=$w.BoundingRect.Height } "
        "} }; $out | ConvertTo-Json -Compress"
    )
    proc = subprocess.run(
        ['powershell', '-NoProfile', '-Command', ps_script],
        capture_output=True, text=True, timeout=45,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return []
    parsed = json.loads(proc.stdout.strip())
    if isinstance(parsed, dict):
        return [parsed]
    return parsed if isinstance(parsed, list) else []


def make_searchable_pdf(user: dict, doc_id: str) -> dict[str, Any]:
    """Convert a scanned PDF into a real searchable PDF with invisible OCR text layer."""
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    recognized_words = 0
    try:
        with tempfile.TemporaryDirectory() as tmp:
            scale = 2.0
            for idx, page in enumerate(doc):
                if len((page.get_text('text') or '').strip()) >= 25:
                    continue
                pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                img_path = Path(tmp) / f'page_{idx}.png'
                pix.save(str(img_path))
                words = _win_ocr_image(img_path)
                for w in words:
                    txt = str(w.get('text') or '').strip()
                    if not txt:
                        continue
                    x = float(w.get('x') or 0) / scale
                    y = (float(w.get('y') or 0) + float(w.get('h') or 12) * 0.85) / scale
                    fontsize = max(6.0, min(24.0, float(w.get('h') or 12) / scale))
                    page.insert_text((x, y), txt, fontsize=fontsize, render_mode=3)
                    recognized_words += 1
        tmp_out = pdf_file.with_suffix('.ocr.pdf')
        doc.save(str(tmp_out), garbage=3, deflate=True)
    finally:
        doc.close()
    tmp_out.replace(pdf_file)
    idx = _extract_index(pdf_file)
    audit = _append_audit(user, doc_id, 'ocr_searchable', f'Embedded searchable OCR text layer ({recognized_words} words recognized)')
    return {**get_document_info(user, doc_id), **idx, 'recognizedWords': recognized_words, 'audit': audit}


def _xml_safe(value: str) -> str:
    """Strip NULL bytes and XML-incompatible control characters before writing to DOCX."""
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', value or '')


def convert_pdf_to_word(user: dict, doc_id: str) -> Path:
    """Convert PDF pages into a faithful editable Word (.docx) document (preserving drawings, tables, and text)."""
    from docx import Document
    from docx.shared import Inches, Pt
    import pdfplumber

    pdf_file = _pdf_path(user, doc_id)
    meta = json.loads(_meta_path(user, doc_id).read_text(encoding='utf-8'))
    out_dir = EXPORTS / 'pdf_studio' / uuid4().hex
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(meta.get('filename') or 'document').stem
    out_path = out_dir / f'{stem}_converted.docx'

    doc_pdf = fitz.open(str(pdf_file))
    word = Document()
    try:
        with pdfplumber.open(str(pdf_file)) as plumber:
            for pno, page in enumerate(doc_pdf, start=1):
                if pno > 1:
                    word.add_page_break()
                h = word.add_heading(f'Page {pno}', level=2)
                h.runs[0].font.size = Pt(11)

                has_graphics = len(page.get_drawings() or []) > 8 or len(page.get_images() or []) > 0
                if has_graphics:
                    pix = page.get_pixmap(matrix=fitz.Matrix(2.0, 2.0), alpha=False)
                    word.add_picture(BytesIO(pix.tobytes('png')), width=Inches(6.4))

                # Extract tables via pdfplumber when present
                try:
                    p_page = plumber.pages[pno - 1]
                    tables = p_page.extract_tables() or []
                except Exception:
                    tables = []

                if tables and not has_graphics:
                    for tbl in tables:
                        if not tbl or not tbl[0]:
                            continue
                        w_tbl = word.add_table(rows=len(tbl), cols=len(tbl[0]))
                        w_tbl.style = 'Table Grid'
                        for r_i, row in enumerate(tbl):
                            for c_i, val in enumerate(row):
                                if c_i < len(w_tbl.rows[r_i].cells):
                                    w_tbl.rows[r_i].cells[c_i].text = _xml_safe(str(val or '')).strip()

                blocks = page.get_text('blocks') or []
                text_blocks = [b for b in blocks if len(b) >= 5 and _xml_safe(str(b[4])).strip()]
                if text_blocks and not has_graphics:
                    for b in sorted(text_blocks, key=lambda item: (round(item[1], 1), round(item[0], 1))):
                        for line in _xml_safe(str(b[4])).splitlines():
                            cleaned = line.strip()
                            if cleaned:
                                word.add_paragraph(cleaned)
                elif text_blocks and has_graphics:
                    extracted = ' | '.join(
                        _xml_safe(str(b[4])).replace('\n', ' ').strip()
                        for b in sorted(text_blocks, key=lambda item: (round(item[1], 1), round(item[0], 1)))[:30]
                    )
                    if extracted:
                        p_note = word.add_paragraph()
                        r_lbl = p_note.add_run('Extracted Text / Labels: ')
                        r_lbl.bold = True
                        r_lbl.font.size = Pt(8.5)
                        r_txt = p_note.add_run(extracted[:1500])
                        r_txt.font.size = Pt(8.5)
        word.save(str(out_path))
    finally:
        doc_pdf.close()

    _append_audit(user, doc_id, 'pdf_to_word', f'Exported Word document ({out_path.name})')
    return out_path


def edit_pdf(user: dict, doc_id: str, op: str, params: dict) -> dict[str, Any]:
    """Perform advanced PDF edits: add_text, rotate_page, delete_page, watermark, split."""
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    detail = op
    try:
        page_num = int(params.get('page') or 1)
        if op == 'add_text':
            page = doc[page_num - 1]
            x = float(params.get('x') or 72)
            y = float(params.get('y') or 72)
            text = str(params.get('text') or '').strip()
            size = float(params.get('fontSize') or 12)
            color_hex = str(params.get('color') or '#0f172a').lstrip('#')
            rgb = tuple(int(color_hex[i:i+2], 16) / 255.0 for i in (0, 2, 4)) if len(color_hex) == 6 else (0.06, 0.09, 0.16)
            if text:
                page.insert_text((x, y), text, fontsize=size, color=rgb)
            detail = f'Added text on page {page_num}: "{text[:40]}"'
        elif op == 'rotate_page':
            angle = int(params.get('angle') or 90)
            page = doc[page_num - 1]
            page.set_rotation((page.rotation + angle) % 360)
            detail = f'Rotated page {page_num} by {angle}°'
        elif op == 'delete_page':
            if len(doc) <= 1:
                raise ValueError('Cannot delete the only remaining page.')
            doc.delete_page(page_num - 1)
            detail = f'Deleted page {page_num}'
        elif op == 'watermark':
            wm = str(params.get('text') or 'CONFIDENTIAL').strip()
            for page in doc:
                rect = page.rect
                center = fitz.Point(rect.width * 0.5, rect.height * 0.5)
                page.insert_text(
                    (rect.width * 0.18, rect.height * 0.52),
                    wm,
                    fontsize=36,
                    color=(0.75, 0.78, 0.82),
                    morph=(center, fitz.Matrix(30)),
                )
            detail = f'Applied watermark "{wm}" across {len(doc)} page(s)'
        elif op == 'insert_image':
            import base64
            img_b64 = str(params.get('imageDataUrl') or '')
            if ',' in img_b64:
                img_b64 = img_b64.split(',', 1)[1]
            raw = base64.b64decode(img_b64)
            page = doc[page_num - 1]
            x = float(params.get('x') or 72)
            y = float(params.get('y') or 72)
            w = float(params.get('width') or 180)
            h = float(params.get('height') or 120)
            page.insert_image(fitz.Rect(x, y, x + w, y + h), stream=raw)
            detail = f'Inserted image on page {page_num}'
        elif op == 'add_comment':
            page = doc[page_num - 1]
            x = float(params.get('x') or 72)
            y = float(params.get('y') or 72)
            text = str(params.get('text') or '').strip()
            if not text:
                raise ValueError('Enter comment text.')
            annot = page.add_text_annot((x, y), text, icon='Comment')
            annot.set_info(title=str(user.get('username') or 'Engineer'))
            annot.update()
            detail = f'Added comment on page {page_num}: "{text[:40]}"'
        else:
            raise ValueError(f'Unsupported edit operation: {op}')

        tmp_out = pdf_file.with_suffix('.edit.pdf')
        doc.save(str(tmp_out), garbage=3, deflate=True)
    finally:
        doc.close()
    tmp_out.replace(pdf_file)
    audit = _append_audit(user, doc_id, f'edit:{op}', detail)
    return {**get_document_info(user, doc_id), 'audit': audit}


def merge_pdfs(user: dict, doc_id: str, extra_bytes: bytes, extra_name: str) -> dict[str, Any]:
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    extra = fitz.open(stream=extra_bytes, filetype='pdf')
    try:
        added_pages = len(extra)
        doc.insert_pdf(extra)
        tmp_out = pdf_file.with_suffix('.merge.pdf')
        doc.save(str(tmp_out), garbage=3, deflate=True)
    finally:
        extra.close()
        doc.close()
    tmp_out.replace(pdf_file)
    audit = _append_audit(user, doc_id, 'merge', f'Merged {extra_name} (+{added_pages} page(s))')
    return {**get_document_info(user, doc_id), 'audit': audit}


def sign_pdf(user: dict, doc_id: str, signer: str, page_num: int, x: float, y: float, signature_data_url: str = '') -> dict[str, Any]:
    """Apply a visual e-signature stamp with signer identity, timestamp, and SHA-256 hash."""
    import base64
    from PIL import Image, ImageDraw

    pdf_file = _pdf_path(user, doc_id)
    doc_hash = hashlib.sha256(pdf_file.read_bytes()).hexdigest()[:12]
    signer_name = (signer or user.get('username') or 'Authorized Signer').strip()
    stamp_time = datetime.now().strftime('%Y-%m-%d %H:%M')

    img_bytes = None
    if signature_data_url and ',' in signature_data_url:
        try:
            img_bytes = base64.b64decode(signature_data_url.split(',', 1)[1])
        except Exception:
            img_bytes = None

    if not img_bytes:
        im = Image.new('RGBA', (360, 110), (255, 255, 255, 0))
        d = ImageDraw.Draw(im)
        d.rectangle((2, 2, 357, 107), outline=(13, 148, 136, 255), width=2)
        d.text((14, 14), f'Digitally Signed: {signer_name}', fill=(15, 23, 42, 255))
        d.text((14, 42), f'Date: {stamp_time}', fill=(51, 65, 85, 255))
        d.text((14, 70), f'Doc SHA256: {doc_hash}', fill=(13, 148, 136, 255))
        buf = BytesIO()
        im.save(buf, format='PNG')
        img_bytes = buf.getvalue()

    doc = fitz.open(str(pdf_file))
    try:
        pno = max(1, min(len(doc), int(page_num or 1)))
        page = doc[pno - 1]
        rect = fitz.Rect(x, y, x + 170, y + 54)
        page.insert_image(rect, stream=img_bytes)
        if signature_data_url:
            page.insert_text((x + 4, y + 62), f'Signed by {signer_name} | {stamp_time} | #{doc_hash}', fontsize=7, color=(0.05, 0.58, 0.53))
        tmp_out = pdf_file.with_suffix('.sign.pdf')
        doc.save(str(tmp_out), garbage=3, deflate=True)
    finally:
        doc.close()
    tmp_out.replace(pdf_file)
    audit = _append_audit(user, doc_id, 'e_signature', f'Signed by {signer_name} on page {pno} (pre-sign #{doc_hash})')
    return {**get_document_info(user, doc_id), 'audit': audit}


def encrypt_pdf(user: dict, doc_id: str, user_password: str, owner_password: str = '') -> Path:
    if not user_password:
        raise ValueError('Enter a password to encrypt the PDF.')
    pdf_file = _pdf_path(user, doc_id)
    meta = json.loads(_meta_path(user, doc_id).read_text(encoding='utf-8'))
    out_dir = EXPORTS / 'pdf_studio' / uuid4().hex
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(meta.get('filename') or 'document').stem
    out_path = out_dir / f'{stem}_encrypted.pdf'

    doc = fitz.open(str(pdf_file))
    try:
        perm = int(fitz.PDF_PERM_ACCESSIBILITY | fitz.PDF_PERM_PRINT)
        doc.save(
            str(out_path),
            encryption=fitz.PDF_ENCRYPT_AES_256,
            user_pw=user_password,
            owner_pw=owner_password or user_password,
            permissions=perm,
        )
    finally:
        doc.close()
    _append_audit(user, doc_id, 'encrypt', f'Encrypted copy exported with AES-256 ({out_path.name})')
    return out_path


def decrypt_pdf(user: dict, doc_id: str, password: str) -> dict[str, Any]:
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    try:
        if doc.is_encrypted and not doc.authenticate(password):
            raise ValueError('Incorrect PDF password.')
        tmp_out = pdf_file.with_suffix('.dec.pdf')
        doc.save(str(tmp_out), encryption=fitz.PDF_ENCRYPT_NONE)
    finally:
        doc.close()
    tmp_out.replace(pdf_file)
    audit = _append_audit(user, doc_id, 'decrypt', 'Unlocked PDF security')
    return {**get_document_info(user, doc_id), 'audit': audit}


def ai_insights(user: dict, doc_id: str, question: str = '') -> dict[str, Any]:
    """Generate AI-powered summary & insights from the PDF using local AI when configured, or deterministic extraction."""
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    try:
        pages_text = [f'[Page {i+1}]\n{(p.get_text("text") or "").strip()}' for i, p in enumerate(doc[:25])]
        page_count = len(doc)
    finally:
        doc.close()

    combined = '\n\n'.join(t for t in pages_text if len(t) > 12)[:14000]
    info = get_document_info(user, doc_id)
    terminals = info.get('terminals') or []

    prompt = (
        question.strip()
        or 'Provide a concise executive summary, key technical points, and action items for this PDF document.'
    )

    ai_answer = ''
    mode = 'Structured Extraction'
    try:
        from backend.core.workhub_intelligence import local_ai
        if local_ai.configured() and combined:
            res = local_ai.generate_json(
                'Analyze this engineering/business PDF text and answer the user request. Return {"summary":"...","insights":["..."],"answer":"..."}.',
                {'question': prompt, 'page_count': page_count, 'terminal_count': len(terminals), 'text': combined[:10000]},
            )
            if isinstance(res, dict) and (res.get('summary') or res.get('answer')):
                ai_answer = str(res.get('answer') or res.get('summary') or '')
                insights = [str(x) for x in (res.get('insights') or []) if str(x).strip()]
                mode = 'Local AI Model'
                _append_audit(user, doc_id, 'ai_insights', f'Generated AI insights ({mode})')
                return {'mode': mode, 'summary': str(res.get('summary') or ai_answer), 'insights': insights, 'answer': ai_answer}
    except Exception:
        pass

    # Deterministic structured summary fallback
    lines = [ln.strip() for ln in combined.splitlines() if len(ln.strip()) > 15]
    summary = ' '.join(lines[:4])[:600] if lines else 'Scanned or image-only PDF. Run "Convert Scanned -> Searchable PDF" first to extract text.'
    insights = [
        f'Total pages: {page_count}',
        f'Detected EPLAN / terminal references: {len(terminals)}' + (f" (e.g. {', '.join(t['terminal'] for t in terminals[:5])})" if terminals else ''),
        *(lines[:4]),
    ]
    _append_audit(user, doc_id, 'ai_insights', f'Generated document summary ({mode})')
    return {
        'mode': mode,
        'summary': summary,
        'insights': insights,
        'answer': f'{summary}\n\nKey points:\n' + '\n'.join(f'• {pt}' for pt in insights),
    }


def ai_create_pdf(user: dict, title: str, prompt_text: str) -> dict[str, Any]:
    """Create a new formatted PDF using Generative AI (or structured template fallback) and open it in PDF Studio."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    doc_title = (title or 'Generated Document').strip()
    user_prompt = (prompt_text or '').strip()
    sections = [
        {'heading': '1. Purpose & Scope', 'body': user_prompt or f'Technical document for {doc_title}.'},
        {'heading': '2. Key Requirements & Specifications', 'body': f'Prepared by {user.get("username") or "Engineer"} on {datetime.now().strftime("%Y-%m-%d")}.'},
        {'heading': '3. Verification & Sign-off', 'body': 'Review all sections, apply e-signature, and archive.'},
    ]

    try:
        from backend.core.workhub_intelligence import local_ai
        if local_ai.configured() and user_prompt:
            res = local_ai.generate_json(
                'Generate structured PDF document sections. Return {"title":"...","sections":[{"heading":"...","body":"..."}]}.',
                {'title': doc_title, 'prompt': user_prompt},
            )
            if isinstance(res, dict) and isinstance(res.get('sections'), list) and res['sections']:
                doc_title = str(res.get('title') or doc_title)
                sections = [{'heading': str(s.get('heading') or 'Section'), 'body': str(s.get('body') or '')} for s in res['sections'][:10]]
    except Exception:
        pass

    buf = BytesIO()
    styles = getSampleStyleSheet()
    h_style = ParagraphStyle('ai_h', parent=styles['Heading2'], textColor=colors.HexColor('#073B4C'), spaceBefore=8, spaceAfter=4)
    b_style = ParagraphStyle('ai_b', parent=styles['BodyText'], fontSize=10, leading=14)
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18*mm, rightMargin=18*mm, topMargin=18*mm, bottomMargin=18*mm)
    story = [Paragraph(f'<b>{doc_title}</b>', styles['Title']), Spacer(1, 8)]
    for sec in sections:
        story.append(Paragraph(sec['heading'], h_style))
        story.append(Paragraph(sec['body'].replace('\n', '<br/>'), b_style))
        story.append(Spacer(1, 6))
    doc.build(story)
    return save_uploaded_pdf(user, f"{re.sub(r'[^A-Za-z0-9_-]+', '_', doc_title)}.pdf", buf.getvalue())


def export_linked_terminal_pdf(user: dict, doc_id: str) -> Path:
    """Embed clickable PDF GoTo hyperlinks on every repeated terminal/connector (e.g. X7 -> next X7) and return the exported PDF."""
    pdf_file = _pdf_path(user, doc_id)
    meta = json.loads(_meta_path(user, doc_id).read_text(encoding='utf-8'))
    out_dir = EXPORTS / 'pdf_studio' / uuid4().hex
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(meta.get('filename') or 'document').stem
    out_path = out_dir / f'{stem}_linked_terminals.pdf'

    idx = _extract_index(pdf_file)
    by_term: dict[str, list[dict]] = {}
    for t in (idx.get('terminals') or []):
        by_term.setdefault(str(t['terminal']).upper(), []).append(t)

    doc = fitz.open(str(pdf_file))
    link_count = 0
    try:
        for hits in by_term.values():
            if len(hits) < 2:
                continue
            for i, cur in enumerate(hits):
                nxt = hits[(i + 1) % len(hits)]
                page = doc[cur['page'] - 1]
                r = fitz.Rect(cur['x'], cur['y'], cur['x'] + cur['w'], cur['y'] + cur['h'])
                page.insert_link({
                    'kind': fitz.LINK_GOTO,
                    'from': r,
                    'page': nxt['page'] - 1,
                    'to': fitz.Point(nxt['x'], nxt['y']),
                })
                link_count += 1
        doc.save(str(out_path), garbage=3, deflate=True)
    finally:
        doc.close()
    _append_audit(user, doc_id, 'export_linked_pdf', f'Exported clickable terminal PDF ({link_count} cross-reference links)')
    return out_path


def extract_single_page_pdf(user: dict, doc_id: str, page_num: int) -> Path:
    """Extract a single page as a standalone PDF file."""
    pdf_file = _pdf_path(user, doc_id)
    meta = json.loads(_meta_path(user, doc_id).read_text(encoding='utf-8'))
    out_dir = EXPORTS / 'pdf_studio' / uuid4().hex
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(meta.get('filename') or 'document').stem
    out_path = out_dir / f'{stem}_page_{page_num}.pdf'

    src = fitz.open(str(pdf_file))
    dst = fitz.open()
    try:
        if page_num < 1 or page_num > len(src):
            raise ValueError('Page number out of range.')
        dst.insert_pdf(src, from_page=page_num - 1, to_page=page_num - 1)
        dst.save(str(out_path))
    finally:
        dst.close()
        src.close()
    _append_audit(user, doc_id, 'extract_page', f'Extracted single page {page_num}')
    return out_path


def process_image_tool(image_bytes: bytes, action: str, width: int = 800, height: int = 600) -> bytes:
    """Generative/utility image editing: resize or remove light background."""
    from PIL import Image

    with Image.open(BytesIO(image_bytes)) as im:
        img = im.convert('RGBA')
        if action == 'remove_bg':
            pixels = img.getdata()
            new_pixels = [
                (r, g, b, 0) if (r > 235 and g > 235 and b > 235) else (r, g, b, a)
                for (r, g, b, a) in pixels
            ]
            img.putdata(new_pixels)
        elif action == 'resize':
            img = img.resize((max(32, min(4000, int(width))), max(32, min(4000, int(height)))), Image.Resampling.LANCZOS)
        out = BytesIO()
        img.save(out, format='PNG')
        return out.getvalue()
