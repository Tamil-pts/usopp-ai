"""PDF Studio backend: Search, EPLAN terminal navigation, Scanned->Searchable OCR, PDF->Word, Editing, E-Signature, Encryption, and AI tools."""
from __future__ import annotations

from datetime import datetime
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any
from uuid import uuid4
import zipfile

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


def _parse_page_ranges(ranges: str, page_count: int) -> list[int]:
    """Parse '1,3-6' into a sorted list of unique 1-based page numbers within [1, page_count]."""
    ranges = (ranges or '').strip()
    if not ranges:
        raise ValueError('Enter page numbers such as 1,3-6.')
    pages: set[int] = set()
    for chunk in ranges.split(','):
        chunk = chunk.strip()
        if not chunk:
            continue
        match = re.fullmatch(r'(\d+)(?:\s*-\s*(\d+))?', chunk)
        if not match:
            raise ValueError(f'Invalid page range "{chunk}". Use numbers like 1,3-6.')
        first, last = int(match.group(1)), int(match.group(2) or match.group(1))
        if first > last:
            first, last = last, first
        if first < 1 or last > page_count:
            raise ValueError(f'Page range {first}-{last} is outside the document (1-{page_count}).')
        pages.update(range(first, last + 1))
    if not pages:
        raise ValueError('Enter at least one page number.')
    return sorted(pages)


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


def list_recent_documents(user: dict, limit: int = 12) -> list[dict[str, Any]]:
    """List this user's most recently touched PDF Studio documents, newest first."""
    uid = str(user.get('id') or 'anon')
    base = PDF_STUDIO_ROOT / uid
    if not base.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    for doc_dir in base.iterdir():
        meta_file = doc_dir / 'meta.json'
        if not doc_dir.is_dir() or not meta_file.is_file():
            continue
        try:
            meta = json.loads(meta_file.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError):
            continue
        audit_file = doc_dir / 'audit.json'
        audit = json.loads(audit_file.read_text(encoding='utf-8')) if audit_file.is_file() else []
        last = audit[-1] if audit else None
        mtime = audit_file.stat().st_mtime if audit_file.is_file() else meta_file.stat().st_mtime
        rows.append({
            'docId': meta.get('docId') or doc_dir.name,
            'filename': meta.get('filename') or 'document.pdf',
            'pageCount': meta.get('pageCount') or 0,
            'lastAction': last['action'] if last else 'uploaded',
            'lastDetail': last['detail'] if last else f'Uploaded {meta.get("filename") or "document.pdf"}',
            'lastTimestamp': (last['timestamp'] if last else meta.get('createdAt')) or '',
            '_mtime': mtime,
        })
    rows.sort(key=lambda r: r['_mtime'], reverse=True)
    for row in rows:
        row.pop('_mtime', None)
    return rows[:max(1, min(50, limit))]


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


def make_searchable_pdf(user: dict, doc_id: str, language: str | None = None) -> dict[str, Any]:
    """Convert a scanned PDF into a real searchable PDF with an invisible OCR text layer.

    Phase 7: prefers OCRmyPDF + Tesseract (Linux-compatible, works in any deployment that enables
    the optional Intelligence Worker overlay) over the original Windows-only PowerShell COM engine,
    which now only runs as a desktop-profile fallback when OCRmyPDF isn't installed on this host.
    """
    if shutil.which('ocrmypdf'):
        return _make_searchable_pdf_ocrmypdf(user, doc_id, language)
    return _make_searchable_pdf_windows(user, doc_id)


def _make_searchable_pdf_ocrmypdf(user: dict, doc_id: str, language: str | None = None) -> dict[str, Any]:
    pdf_file = _pdf_path(user, doc_id)
    languages = (language or os.getenv('USOPP_PI_OCR_LANGUAGES', 'eng')).strip() or 'eng'
    with tempfile.TemporaryDirectory(prefix='usopp-ocr-') as folder:
        out_path = Path(folder) / 'searchable.pdf'
        result = subprocess.run(
            ['ocrmypdf', '--skip-text', '--jobs', '2', '--language', languages, '--output-type', 'pdf', str(pdf_file), str(out_path)],
            capture_output=True, text=True, timeout=3600,
        )
        if result.returncode not in (0, 6) or not out_path.is_file():
            message = (result.stderr or result.stdout or 'unknown error').strip()[:400]
            raise ValueError(f'OCR failed: {message}')
        data = out_path.read_bytes()
    tmp_out = pdf_file.with_suffix('.ocr.pdf')
    tmp_out.write_bytes(data)
    tmp_out.replace(pdf_file)
    idx = _extract_index(pdf_file)
    doc = fitz.open(str(pdf_file))
    try:
        recognized_words = sum(len((page.get_text('text') or '').split()) for page in doc)
    finally:
        doc.close()
    audit = _append_audit(user, doc_id, 'ocr_searchable', f'Embedded searchable OCR text layer via OCRmyPDF/Tesseract ({languages}, {recognized_words} words recognized)')
    return {**get_document_info(user, doc_id), **idx, 'recognizedWords': recognized_words, 'engine': 'ocrmypdf', 'audit': audit}


def _make_searchable_pdf_windows(user: dict, doc_id: str) -> dict[str, Any]:
    """Fallback OCR engine for hosts without OCRmyPDF (e.g. a bare Windows desktop deployment)."""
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
    audit = _append_audit(user, doc_id, 'ocr_searchable', f'Embedded searchable OCR text layer via Windows OCR ({recognized_words} words recognized)')
    return {**get_document_info(user, doc_id), **idx, 'recognizedWords': recognized_words, 'engine': 'windows-com', 'audit': audit}


def batch_ocr(user: dict, doc_ids: list[str], language: str | None = None) -> list[dict[str, Any]]:
    """Run OCR across multiple already-uploaded PDF Studio documents sequentially, reporting per-document results."""
    if not doc_ids:
        raise ValueError('Select at least one document to OCR.')
    if len(doc_ids) > 20:
        raise ValueError('OCR up to 20 documents at a time.')
    results = []
    for target_id in doc_ids:
        try:
            result = make_searchable_pdf(user, target_id, language=language)
            results.append({
                'docId': target_id,
                'status': 'completed',
                'pageCount': result.get('pageCount'),
                'recognizedWords': result.get('recognizedWords'),
                'engine': result.get('engine'),
            })
        except Exception as err:
            results.append({'docId': target_id, 'status': 'failed', 'error': str(err)})
    return results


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


def merge_many_pdfs(user: dict, parts: list[tuple[bytes, str]]) -> dict[str, Any]:
    """Merge two or more uploaded PDFs (in the given order) into one brand-new document."""
    if len(parts) < 2:
        raise ValueError('Select at least two PDF files to merge.')
    doc = fitz.open()
    names: list[str] = []
    try:
        for raw, name in parts:
            extra = fitz.open(stream=raw, filetype='pdf')
            try:
                doc.insert_pdf(extra)
            finally:
                extra.close()
            names.append(name)
        buf = BytesIO()
        doc.save(buf, garbage=3, deflate=True)
    finally:
        doc.close()
    created = save_uploaded_pdf(user, 'merged.pdf', buf.getvalue())
    doc_id = created['docId']
    audit = _append_audit(user, doc_id, 'merge_many', f'Merged {len(parts)} file(s): ' + ', '.join(names))
    return {**get_document_info(user, doc_id), 'audit': audit}


def extract_pages_pdf(user: dict, doc_id: str, ranges: str) -> Path:
    """Extract selected pages (e.g. '1,3-6') into a new standalone PDF. The original is untouched."""
    pdf_file = _pdf_path(user, doc_id)
    meta = json.loads(_meta_path(user, doc_id).read_text(encoding='utf-8'))
    stem = Path(meta.get('filename') or 'document').stem
    src = fitz.open(str(pdf_file))
    try:
        pages = _parse_page_ranges(ranges, len(src))
        out_dir = EXPORTS / 'pdf_studio' / uuid4().hex
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f'{stem}_extracted.pdf'
        dst = fitz.open()
        try:
            for page_no in pages:
                dst.insert_pdf(src, from_page=page_no - 1, to_page=page_no - 1)
            dst.save(str(out_path), garbage=3, deflate=True)
        finally:
            dst.close()
    finally:
        src.close()
    _append_audit(user, doc_id, 'extract_pages', f'Extracted {len(pages)} page(s) ({ranges}) to {out_path.name}')
    return out_path


def remove_pages(user: dict, doc_id: str, ranges: str) -> dict[str, Any]:
    """Delete selected pages (e.g. '2,4-5') from the working document. At least one page must remain."""
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    try:
        pages = _parse_page_ranges(ranges, len(doc))
        if len(pages) >= len(doc):
            raise ValueError('Cannot remove every page from the document.')
        for page_no in sorted(pages, reverse=True):
            doc.delete_page(page_no - 1)
        tmp_out = pdf_file.with_suffix('.removepages.pdf')
        doc.save(str(tmp_out), garbage=3, deflate=True)
    finally:
        doc.close()
    tmp_out.replace(pdf_file)
    audit = _append_audit(user, doc_id, 'remove_pages', f'Removed {len(pages)} page(s): {ranges}')
    return {**get_document_info(user, doc_id), 'audit': audit}


def reorder_pages(user: dict, doc_id: str, order: list[int]) -> dict[str, Any]:
    """Reorder pages into the given 1-based sequence (e.g. [3,1,2]); must include every page exactly once."""
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    try:
        count = len(doc)
        if sorted(order) != list(range(1, count + 1)):
            raise ValueError(f'The new order must include every page exactly once (1-{count}).')
        doc.select([page_no - 1 for page_no in order])
        tmp_out = pdf_file.with_suffix('.reorder.pdf')
        doc.save(str(tmp_out), garbage=3, deflate=True)
    finally:
        doc.close()
    tmp_out.replace(pdf_file)
    audit = _append_audit(user, doc_id, 'reorder_pages', f'Reordered {count} page(s)')
    return {**get_document_info(user, doc_id), 'audit': audit}


def rotate_pages(user: dict, doc_id: str, pages: list[int] | None, angle: int) -> dict[str, Any]:
    """Rotate the given 1-based pages (or every page, when pages is empty/None) by a relative angle."""
    if angle not in (90, 180, 270):
        raise ValueError('Choose a rotation of 90, 180 or 270 degrees.')
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    try:
        targets = pages if pages else list(range(1, len(doc) + 1))
        for page_no in targets:
            if page_no < 1 or page_no > len(doc):
                raise ValueError(f'Page {page_no} is outside the document (1-{len(doc)}).')
            page = doc[page_no - 1]
            page.set_rotation((page.rotation + angle) % 360)
        tmp_out = pdf_file.with_suffix('.rotatepages.pdf')
        doc.save(str(tmp_out), garbage=3, deflate=True)
    finally:
        doc.close()
    tmp_out.replace(pdf_file)
    audit = _append_audit(user, doc_id, 'rotate_pages', f'Rotated {len(targets)} page(s) by {angle}°')
    return {**get_document_info(user, doc_id), 'audit': audit}


_PAGE_NUMBER_POSITIONS = {'bottom-left', 'bottom-center', 'bottom-right', 'top-left', 'top-center', 'top-right'}


def add_page_numbers(user: dict, doc_id: str, position: str = 'bottom-center', start_at: int = 1, font_size: float = 10) -> dict[str, Any]:
    """Stamp sequential page numbers onto every page of the working document."""
    if position not in _PAGE_NUMBER_POSITIONS:
        raise ValueError('Choose a valid page number position.')
    start_at = max(1, int(start_at or 1))
    font_size = max(6.0, min(24.0, float(font_size or 10)))
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    try:
        margin = 24.0
        for index, page in enumerate(doc):
            label = str(start_at + index)
            rect = page.rect
            y = rect.height - margin if position.startswith('bottom') else margin + font_size
            if position.endswith('left'):
                x = margin
            elif position.endswith('right'):
                x = rect.width - margin - len(label) * font_size * 0.5
            else:
                x = rect.width / 2 - len(label) * font_size * 0.25
            page.insert_text((x, y), label, fontsize=font_size, color=(0.1, 0.1, 0.1))
        tmp_out = pdf_file.with_suffix('.pagenum.pdf')
        doc.save(str(tmp_out), garbage=3, deflate=True)
    finally:
        doc.close()
    tmp_out.replace(pdf_file)
    audit = _append_audit(user, doc_id, 'page_numbers', f'Added page numbers ({position}, starting at {start_at})')
    return {**get_document_info(user, doc_id), 'audit': audit}


def crop_pdf(user: dict, doc_id: str, margins: dict, pages: list[int] | None = None) -> dict[str, Any]:
    """Crop page margins (points inset from each edge) on the given pages, or every page."""
    top = max(0.0, float(margins.get('top') or 0))
    bottom = max(0.0, float(margins.get('bottom') or 0))
    left = max(0.0, float(margins.get('left') or 0))
    right = max(0.0, float(margins.get('right') or 0))
    if top == bottom == left == right == 0:
        raise ValueError('Enter at least one non-zero margin to crop.')
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    try:
        targets = pages if pages else list(range(1, len(doc) + 1))
        for page_no in targets:
            if page_no < 1 or page_no > len(doc):
                raise ValueError(f'Page {page_no} is outside the document (1-{len(doc)}).')
            page = doc[page_no - 1]
            rect = page.rect
            new_rect = fitz.Rect(rect.x0 + left, rect.y0 + top, rect.x1 - right, rect.y1 - bottom)
            if new_rect.width < 36 or new_rect.height < 36:
                raise ValueError('These crop margins leave too little page area (minimum 0.5 inch).')
            page.set_cropbox(new_rect)
        tmp_out = pdf_file.with_suffix('.crop.pdf')
        doc.save(str(tmp_out), garbage=3, deflate=True)
    finally:
        doc.close()
    tmp_out.replace(pdf_file)
    audit = _append_audit(user, doc_id, 'crop', f'Cropped {len(targets)} page(s) (L{left:g} T{top:g} R{right:g} B{bottom:g})')
    return {**get_document_info(user, doc_id), 'audit': audit}


def split_pdf(user: dict, doc_id: str, mode: str, pages_per_file: int | None = None, ranges: str | None = None) -> Path:
    """Split the document into multiple PDFs, zipped together.

    Modes: 'every_page' (one file per page), 'every_n' (chunks of pages_per_file pages),
    'ranges' (each ';'-separated group, e.g. '1-3;5-6;8', becomes one output file).
    """
    pdf_file = _pdf_path(user, doc_id)
    meta = json.loads(_meta_path(user, doc_id).read_text(encoding='utf-8'))
    stem = Path(meta.get('filename') or 'document').stem
    src = fitz.open(str(pdf_file))
    try:
        count = len(src)
        if mode == 'every_page':
            groups = [[page_no] for page_no in range(1, count + 1)]
        elif mode == 'every_n':
            n = max(1, int(pages_per_file or 1))
            groups = [list(range(i, min(i + n, count + 1))) for i in range(1, count + 1, n)]
        elif mode == 'ranges':
            if not ranges or not ranges.strip():
                raise ValueError('Enter at least one page range group, e.g. 1-3;5-6;8.')
            groups = [_parse_page_ranges(group, count) for group in ranges.split(';') if group.strip()]
        else:
            raise ValueError('Choose a split mode: every page, every N pages, or custom ranges.')
        if not groups:
            raise ValueError('No pages to split.')
        if len(groups) > 200:
            raise ValueError('Split into at most 200 files at a time.')

        out_dir = EXPORTS / 'pdf_studio' / uuid4().hex
        out_dir.mkdir(parents=True, exist_ok=True)
        zip_path = out_dir / f'{stem}_split.zip'
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as archive:
            for index, group in enumerate(groups, start=1):
                part = fitz.open()
                try:
                    for page_no in group:
                        part.insert_pdf(src, from_page=page_no - 1, to_page=page_no - 1)
                    buf = BytesIO()
                    part.save(buf, garbage=3, deflate=True)
                finally:
                    part.close()
                archive.writestr(f'{stem}_part{index}.pdf', buf.getvalue())
    finally:
        src.close()
    _append_audit(user, doc_id, 'split', f'Split into {len(groups)} file(s) ({mode})')
    return zip_path


# --- Phase 3: Optimize PDF (compress, repair, flatten, PDF/A, metadata) ---------------------

_COMPRESSION_LEVELS = {
    'low': {'max_dimension': 2000, 'quality': 85},
    'medium': {'max_dimension': 1400, 'quality': 70},
    'high': {'max_dimension': 900, 'quality': 45},
}


def compress_pdf(user: dict, doc_id: str, level: str = 'medium') -> dict[str, Any]:
    """Recompress embedded images (opaque only) and clean up PDF structure to reduce file size."""
    from PIL import Image

    if level not in _COMPRESSION_LEVELS:
        raise ValueError('Choose a compression level: low, medium or high.')
    settings = _COMPRESSION_LEVELS[level]
    pdf_file = _pdf_path(user, doc_id)
    original_size = pdf_file.stat().st_size
    doc = fitz.open(str(pdf_file))
    images_compressed = 0
    try:
        seen_xrefs: set[int] = set()
        for page in doc:
            for img in page.get_images(full=True):
                xref, smask = img[0], img[1]
                if xref in seen_xrefs or smask:
                    continue
                seen_xrefs.add(xref)
                try:
                    base = doc.extract_image(xref)
                    if not base or not base.get('image'):
                        continue
                    with Image.open(BytesIO(base['image'])) as im:
                        im = im.convert('RGB')
                        w, h = im.size
                        scale = min(1.0, settings['max_dimension'] / max(w, h, 1))
                        if scale < 1.0:
                            im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
                        out = BytesIO()
                        im.save(out, format='JPEG', quality=settings['quality'], optimize=True)
                        new_bytes = out.getvalue()
                except Exception:
                    continue
                if len(new_bytes) >= len(base['image']):
                    continue  # Keep the original when recompression would not actually shrink it.
                try:
                    page.replace_image(xref, stream=new_bytes)
                    images_compressed += 1
                except Exception:
                    continue
        tmp_out = pdf_file.with_suffix('.compress.pdf')
        doc.save(str(tmp_out), garbage=4, deflate=True, clean=True)
    finally:
        doc.close()
    tmp_out.replace(pdf_file)
    compressed_size = pdf_file.stat().st_size
    saved_pct = round((1 - compressed_size / original_size) * 100, 1) if original_size else 0.0
    audit = _append_audit(
        user, doc_id, 'compress',
        f'Compressed ({level}): {original_size:,} -> {compressed_size:,} bytes ({saved_pct}% saved, {images_compressed} image(s) recompressed)',
    )
    return {
        **get_document_info(user, doc_id),
        'audit': audit,
        'originalSizeBytes': original_size,
        'compressedSizeBytes': compressed_size,
        'savedPercent': saved_pct,
        'imagesCompressed': images_compressed,
    }


def repair_pdf(user: dict, doc_id: str) -> dict[str, Any]:
    """Detect and recover a damaged/corrupted PDF (QPDF-backed), rewriting it cleanly in place."""
    import warnings as _warnings

    import pikepdf

    pdf_file = _pdf_path(user, doc_id)
    original_size = pdf_file.stat().st_size
    tmp_out = pdf_file.with_suffix('.repair.pdf')
    try:
        with _warnings.catch_warnings(record=True) as caught:
            _warnings.simplefilter('always')
            with pikepdf.open(str(pdf_file), attempt_recovery=True, suppress_warnings=False) as pdf:
                issues = [str(w.message) for w in caught]
                pdf.save(str(tmp_out), fix_metadata_version=True)
    except pikepdf.PasswordError as err:
        raise ValueError('This PDF is password-protected. Unlock it first in the Security tab.') from err
    except pikepdf.PdfError as err:
        raise ValueError(f'This PDF could not be repaired: {err}') from err
    tmp_out.replace(pdf_file)
    # Confirm the repaired file now opens cleanly with our primary rendering engine too.
    doc = fitz.open(str(pdf_file))
    doc.close()
    repaired_size = pdf_file.stat().st_size
    detail = f'Repaired PDF ({len(issues)} issue(s) fixed)' if issues else 'Validated PDF structure (no issues found)'
    audit = _append_audit(user, doc_id, 'repair', detail)
    return {
        **get_document_info(user, doc_id),
        'audit': audit,
        'issuesFixed': issues,
        'originalSizeBytes': original_size,
        'repairedSizeBytes': repaired_size,
    }


def flatten_pdf(user: dict, doc_id: str) -> dict[str, Any]:
    """Flatten annotations and form fields into static page content, preserving the visual appearance."""
    pdf_file = _pdf_path(user, doc_id)
    src = fitz.open(str(pdf_file))
    out = fitz.open()
    flattened_pages = 0
    try:
        had_form = src.is_form_pdf
        for index, page in enumerate(src):
            widgets = list(page.widgets() or [])
            annots = list(page.annots() or [])
            if not widgets and not annots:
                out.insert_pdf(src, from_page=index, to_page=index)
                continue
            pix = page.get_pixmap(matrix=fitz.Matrix(2.0, 2.0), alpha=False, annots=True)
            new_page = out.new_page(width=page.rect.width, height=page.rect.height)
            new_page.insert_image(new_page.rect, pixmap=pix)
            flattened_pages += 1
        if flattened_pages and had_form:
            out.xref_set_key(out.pdf_catalog(), 'AcroForm', 'null')
        tmp_out = pdf_file.with_suffix('.flatten.pdf')
        out.save(str(tmp_out), garbage=4, deflate=True)
    finally:
        out.close()
        src.close()
    tmp_out.replace(pdf_file)
    detail = f'Flattened annotations/form fields on {flattened_pages} page(s)' if flattened_pages else 'No annotations or form fields found to flatten'
    audit = _append_audit(user, doc_id, 'flatten', detail)
    return {**get_document_info(user, doc_id), 'audit': audit, 'flattenedPages': flattened_pages}


def convert_to_pdfa(user: dict, doc_id: str) -> dict[str, Any]:
    """Convert to a PDF/A archival document via the optional Intelligence Worker's OCRmyPDF/Ghostscript pipeline."""
    command = shutil.which('ocrmypdf')
    if not command:
        raise ValueError(
            'PDF/A conversion needs the optional Intelligence Worker deployment (OCRmyPDF + Ghostscript) to be '
            'enabled on this server. Ask an administrator to enable it, then try again.'
        )
    pdf_file = _pdf_path(user, doc_id)
    with tempfile.TemporaryDirectory(prefix='usopp-pdfa-') as folder:
        out_path = Path(folder) / 'pdfa.pdf'
        languages = os.getenv('USOPP_PI_OCR_LANGUAGES', 'eng')
        result = subprocess.run(
            [command, '--skip-text', '--output-type', 'pdfa', '--language', languages, str(pdf_file), str(out_path)],
            capture_output=True, text=True, timeout=1800,
        )
        if result.returncode not in (0, 6) or not out_path.is_file():
            message = (result.stderr or result.stdout or 'unknown error').strip()[:400]
            raise ValueError(f'PDF/A conversion failed: {message}')
        data = out_path.read_bytes()
    tmp_out = pdf_file.with_suffix('.pdfa.pdf')
    tmp_out.write_bytes(data)
    tmp_out.replace(pdf_file)
    # A real PDF/A file declares its conformance level in XMP metadata; use that as the validation check.
    doc = fitz.open(str(pdf_file))
    try:
        xml_meta = doc.get_xml_metadata() or ''
    finally:
        doc.close()
    is_valid = 'pdfaid' in xml_meta.lower()
    audit = _append_audit(user, doc_id, 'pdfa', f'Converted to PDF/A ({"validated" if is_valid else "conversion completed, conformance unverified"})')
    return {**get_document_info(user, doc_id), 'audit': audit, 'pdfaValid': is_valid}


_METADATA_FIELDS = ('title', 'author', 'subject', 'keywords', 'creator', 'producer')


def get_pdf_metadata(user: dict, doc_id: str) -> dict[str, Any]:
    """Return the document's standard metadata fields plus whether XMP metadata is present."""
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    try:
        meta = {key: doc.metadata.get(key) or '' for key in _METADATA_FIELDS}
        meta['creationDate'] = doc.metadata.get('creationDate') or ''
        meta['modDate'] = doc.metadata.get('modDate') or ''
        meta['hasXmlMetadata'] = bool(doc.get_xml_metadata())
    finally:
        doc.close()
    return meta


def update_pdf_metadata(user: dict, doc_id: str, fields: dict | None = None, remove_all: bool = False) -> dict[str, Any]:
    """Edit specific metadata fields, or remove all document + XMP metadata when remove_all is set."""
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    try:
        if remove_all:
            doc.set_metadata({})
            doc.del_xml_metadata()
            detail = 'Removed all document metadata'
        else:
            fields = fields or {}
            current = dict(doc.metadata)
            changed = [key for key in _METADATA_FIELDS if key in fields]
            for key in changed:
                current[key] = str(fields.get(key) or '')
            if not changed:
                raise ValueError('Choose at least one metadata field to update.')
            doc.set_metadata(current)
            detail = 'Updated metadata: ' + ', '.join(changed)
        tmp_out = pdf_file.with_suffix('.metadata.pdf')
        doc.save(str(tmp_out), garbage=3, deflate=True)
    finally:
        doc.close()
    tmp_out.replace(pdf_file)
    audit = _append_audit(user, doc_id, 'metadata', detail)
    return {**get_document_info(user, doc_id), 'audit': audit}


# --- Phase 4: Convert PDF - Office <-> PDF ---------------------------------------------------

_OFFICE_EXTENSIONS = {'.docx': 'Word', '.xlsx': 'Excel', '.pptx': 'PowerPoint'}


def office_file_to_pdf(user: dict, filename: str, raw_bytes: bytes) -> dict[str, Any]:
    """Convert an uploaded Word/Excel/PowerPoint file into a brand-new PDF Studio document, via
    the optional Intelligence Worker's LibreOffice headless pipeline."""
    suffix = Path(filename or '').suffix.lower()
    if suffix not in _OFFICE_EXTENSIONS:
        raise ValueError('Upload a Word (.docx), Excel (.xlsx) or PowerPoint (.pptx) file.')
    if not raw_bytes or len(raw_bytes) > 100 * 1024 * 1024:
        raise ValueError('Upload a file up to 100 MB.')
    from backend.core.workhub_intelligence.documents import office_convert
    from backend.core.workhub_intelligence.local_ai import ServiceUnavailable

    with tempfile.TemporaryDirectory(prefix='usopp-office-in-') as folder:
        input_path = Path(folder) / ('source' + suffix)
        input_path.write_bytes(raw_bytes)
        try:
            pdf_bytes = office_convert(input_path, 'pdf')
        except ServiceUnavailable as err:
            raise ValueError(str(err)) from err
        except Exception as err:
            raise ValueError(f'{_OFFICE_EXTENSIONS[suffix]} to PDF conversion failed: {err}') from err
    stem = Path(filename).stem or 'document'
    created = save_uploaded_pdf(user, f'{stem}.pdf', pdf_bytes)
    doc_id = created['docId']
    audit = _append_audit(user, doc_id, 'office_to_pdf', f'Converted {filename} ({_OFFICE_EXTENSIONS[suffix]}) to PDF')
    return {**get_document_info(user, doc_id), 'audit': audit}


def _extract_tables_by_page(pdf_file: Path) -> list[dict[str, Any]]:
    """Shared table extraction (pdfplumber), reused by the Excel export and the AI table-extraction tool."""
    import pdfplumber

    results: list[dict[str, Any]] = []
    with pdfplumber.open(str(pdf_file)) as plumber:
        for index, page in enumerate(plumber.pages, start=1):
            for t_index, table in enumerate(page.extract_tables() or [], start=1):
                if not table or not table[0]:
                    continue
                results.append({
                    'page': index,
                    'index': t_index,
                    'rows': [[('' if cell is None else str(cell)) for cell in row] for row in table],
                })
    return results


def pdf_to_excel(user: dict, doc_id: str) -> Path:
    """Extract tables (or page text, where no tables are found) into an Excel workbook."""
    from openpyxl import Workbook

    pdf_file = _pdf_path(user, doc_id)
    meta = json.loads(_meta_path(user, doc_id).read_text(encoding='utf-8'))
    out_dir = EXPORTS / 'pdf_studio' / uuid4().hex
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(meta.get('filename') or 'document').stem
    out_path = out_dir / f'{stem}_converted.xlsx'

    workbook = Workbook()
    workbook.remove(workbook.active)
    tables = _extract_tables_by_page(pdf_file)
    for table in tables:
        sheet = workbook.create_sheet(f"Page{table['page']}_Table{table['index']}"[:31])
        for row in table['rows']:
            sheet.append([_xml_safe(cell) for cell in row])
    if not tables:
        import pdfplumber
        with pdfplumber.open(str(pdf_file)) as plumber:
            for index, page in enumerate(plumber.pages, start=1):
                text = (page.extract_text() or '').strip()
                if not text:
                    continue
                sheet = workbook.create_sheet(f'Page{index}'[:31])
                for line in text.splitlines():
                    sheet.append([_xml_safe(line)])
    if not workbook.sheetnames:
        workbook.create_sheet('Page1').append(['No extractable text or tables found.'])
    workbook.save(str(out_path))
    _append_audit(user, doc_id, 'pdf_to_excel', f'Exported Excel workbook ({len(tables)} table(s) found, {out_path.name})')
    return out_path


def pdf_to_pptx(user: dict, doc_id: str) -> Path:
    """Render each page as a full-slide image in a new PowerPoint presentation."""
    from pptx import Presentation
    from pptx.util import Emu

    pdf_file = _pdf_path(user, doc_id)
    meta = json.loads(_meta_path(user, doc_id).read_text(encoding='utf-8'))
    out_dir = EXPORTS / 'pdf_studio' / uuid4().hex
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(meta.get('filename') or 'document').stem
    out_path = out_dir / f'{stem}_converted.pptx'

    doc = fitz.open(str(pdf_file))
    page_count = len(doc)
    try:
        prs = Presentation()
        emu_per_point = 12700  # 1 PDF point = 1/72 inch = 12700 EMU.
        first_rect = doc[0].rect
        prs.slide_width = Emu(int(first_rect.width * emu_per_point))
        prs.slide_height = Emu(int(first_rect.height * emu_per_point))
        blank_layout = prs.slide_layouts[6]
        for page in doc:
            slide = prs.slides.add_slide(blank_layout)
            pix = page.get_pixmap(matrix=fitz.Matrix(2.0, 2.0), alpha=False)
            slide.shapes.add_picture(BytesIO(pix.tobytes('png')), 0, 0, width=prs.slide_width, height=prs.slide_height)
        prs.save(str(out_path))
    finally:
        doc.close()
    _append_audit(user, doc_id, 'pdf_to_pptx', f'Exported PowerPoint presentation ({page_count} slide(s), {out_path.name})')
    return out_path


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


# --- Phase 5: PDF Security (redact, forms, permissions) --------------------------------------

_PERMISSION_FLAGS = {
    'print': fitz.PDF_PERM_PRINT,
    'print_hq': fitz.PDF_PERM_PRINT_HQ,
    'copy': fitz.PDF_PERM_COPY,
    'modify': fitz.PDF_PERM_MODIFY,
    'annotate': fitz.PDF_PERM_ANNOTATE,
    'form': fitz.PDF_PERM_FORM,
    'assemble': fitz.PDF_PERM_ASSEMBLE,
    'accessibility': fitz.PDF_PERM_ACCESSIBILITY,
}

_DEFAULT_PERMISSIONS = {'print': True, 'accessibility': True}

_WIDGET_TYPE_NAMES = {
    fitz.PDF_WIDGET_TYPE_TEXT: 'text',
    fitz.PDF_WIDGET_TYPE_CHECKBOX: 'checkbox',
    fitz.PDF_WIDGET_TYPE_RADIOBUTTON: 'radiobutton',
    fitz.PDF_WIDGET_TYPE_COMBOBOX: 'combobox',
    fitz.PDF_WIDGET_TYPE_LISTBOX: 'listbox',
    fitz.PDF_WIDGET_TYPE_SIGNATURE: 'signature',
    fitz.PDF_WIDGET_TYPE_BUTTON: 'button',
}


def redact_pdf(user: dict, doc_id: str, areas: list[dict] | None = None, search_text: str = '') -> dict[str, Any]:
    """Permanently remove sensitive text/images — either explicit rectangles or every match of search_text.
    Uses real PDF redaction (add_redact_annot + apply_redactions), which strips the underlying content;
    this is not a visual black-box overlay, which would leave the original text extractable."""
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    redacted_count = 0
    try:
        search_text = (search_text or '').strip()
        if search_text:
            for page in doc:
                for rect in page.search_for(search_text):
                    page.add_redact_annot(rect, fill=(0, 0, 0))
                    redacted_count += 1
        for area in (areas or []):
            page_no = int(area.get('page') or 0)
            if page_no < 1 or page_no > len(doc):
                raise ValueError(f'Page {page_no} is outside the document (1-{len(doc)}).')
            x, y = float(area.get('x') or 0), float(area.get('y') or 0)
            w, h = float(area.get('w') or 0), float(area.get('h') or 0)
            if w <= 0 or h <= 0:
                raise ValueError('Each redaction area needs a positive width and height.')
            doc[page_no - 1].add_redact_annot(fitz.Rect(x, y, x + w, y + h), fill=(0, 0, 0))
            redacted_count += 1
        if redacted_count == 0:
            raise ValueError('Select at least one area, or enter text to redact.')
        for page in doc:
            page.apply_redactions()
        tmp_out = pdf_file.with_suffix('.redact.pdf')
        doc.save(str(tmp_out), garbage=4, deflate=True)
    finally:
        doc.close()
    tmp_out.replace(pdf_file)
    audit = _append_audit(user, doc_id, 'redact', f'Permanently redacted {redacted_count} area(s)')
    return {**get_document_info(user, doc_id), 'audit': audit, 'redactedCount': redacted_count}


def list_pdf_form_fields(user: dict, doc_id: str) -> list[dict[str, Any]]:
    """Enumerate every AcroForm field (name, type, current value, page) for the Fill Forms tool."""
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    try:
        fields = []
        for page_no, page in enumerate(doc, start=1):
            for widget in page.widgets() or []:
                fields.append({
                    'name': widget.field_name or '',
                    'type': _WIDGET_TYPE_NAMES.get(widget.field_type, 'text'),
                    'value': str(widget.field_value or ''),
                    'page': page_no,
                    'choices': list(widget.choice_values or []),
                })
        return fields
    finally:
        doc.close()


def fill_pdf_form(user: dict, doc_id: str, values: dict[str, str]) -> dict[str, Any]:
    """Fill AcroForm fields by name; unknown names are ignored (the filled list reports what matched)."""
    if not values:
        raise ValueError('Provide at least one field value to fill.')
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    filled: list[str] = []
    try:
        for page in doc:
            for widget in page.widgets() or []:
                name = widget.field_name or ''
                if name in values:
                    widget.field_value = str(values[name])
                    widget.update()
                    filled.append(name)
        if not filled:
            raise ValueError('None of the given field names were found on this document.')
        tmp_out = pdf_file.with_suffix('.form.pdf')
        doc.save(str(tmp_out), garbage=3, deflate=True)
    finally:
        doc.close()
    tmp_out.replace(pdf_file)
    audit = _append_audit(user, doc_id, 'fill_form', f'Filled {len(filled)} form field(s): ' + ', '.join(filled[:10]))
    return {**get_document_info(user, doc_id), 'audit': audit, 'filledFields': filled}


def get_pdf_permissions(user: dict, doc_id: str) -> dict[str, Any]:
    """Report whether the document is encrypted and which permissions are currently granted."""
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    try:
        mask = doc.permissions
        return {
            'encrypted': doc.is_encrypted,
            'permissions': {name: bool(mask & flag) for name, flag in _PERMISSION_FLAGS.items()},
        }
    finally:
        doc.close()


def encrypt_pdf(user: dict, doc_id: str, user_password: str, owner_password: str = '', permissions: dict[str, bool] | None = None) -> Path:
    """Export an AES-256 password-protected copy. `permissions` lets the caller grant/deny print/copy/edit/etc.
    individually; omitting it preserves the original default (print + accessibility only)."""
    if not user_password:
        raise ValueError('Enter a password to encrypt the PDF.')
    if permissions and (not owner_password or owner_password == user_password):
        # Per the PDF spec, whoever supplies the owner password gets full access regardless of the
        # permission bits — restrictions are only enforced against the (distinct) user password.
        # Silently accepting this would produce a file that looks restricted but isn't.
        raise ValueError('Set an Owner password different from the open password to enforce custom permissions.')
    pdf_file = _pdf_path(user, doc_id)
    meta = json.loads(_meta_path(user, doc_id).read_text(encoding='utf-8'))
    out_dir = EXPORTS / 'pdf_studio' / uuid4().hex
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(meta.get('filename') or 'document').stem
    out_path = out_dir / f'{stem}_encrypted.pdf'

    granted = {**_DEFAULT_PERMISSIONS, **(permissions or {})}
    perm = 0
    for name, flag in _PERMISSION_FLAGS.items():
        if granted.get(name):
            perm |= flag

    doc = fitz.open(str(pdf_file))
    try:
        doc.save(
            str(out_path),
            encryption=fitz.PDF_ENCRYPT_AES_256,
            user_pw=user_password,
            owner_pw=owner_password or user_password,
            permissions=int(perm),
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


def _doc_pages_text(user: dict, doc_id: str, max_pages: int = 25, max_chars: int = 14000) -> tuple[str, int, list[dict]]:
    """Shared page-tagged text extraction used by every AI tool, so a page's content can be cited as [Page N]."""
    pdf_file = _pdf_path(user, doc_id)
    doc = fitz.open(str(pdf_file))
    try:
        pages_text = [f'[Page {i + 1}]\n{(p.get_text("text") or "").strip()}' for i, p in enumerate(doc[:max_pages])]
        page_count = len(doc)
    finally:
        doc.close()
    combined = '\n\n'.join(t for t in pages_text if len(t) > 12)[:max_chars]
    terminals = get_document_info(user, doc_id).get('terminals') or []
    return combined, page_count, terminals


def _call_local_ai(instruction: str, payload: dict) -> dict | None:
    """Best-effort local-AI call; returns None (never raises) so every caller always has a deterministic fallback."""
    try:
        from backend.core.workhub_intelligence import local_ai
        if not local_ai.configured():
            return None
        res = local_ai.llm_json(instruction, payload)
        return res if isinstance(res, dict) else None
    except Exception:
        return None


_PAGE_REF_RE = re.compile(r'\[Page (\d+)\]')


def _page_refs(text: str) -> list[int]:
    """Pull out ordered, de-duplicated [Page N] citations from AI/text output for source-page linking."""
    seen: list[int] = []
    for match in _PAGE_REF_RE.finditer(text or ''):
        n = int(match.group(1))
        if n not in seen:
            seen.append(n)
    return seen


def ai_insights(user: dict, doc_id: str, question: str = '') -> dict[str, Any]:
    """Generate AI-powered summary & insights from the PDF using local AI when configured, or deterministic extraction."""
    combined, page_count, terminals = _doc_pages_text(user, doc_id)
    prompt = (
        question.strip()
        or 'Provide a concise executive summary, key technical points, and action items for this PDF document.'
    )

    res = _call_local_ai(
        'Analyze this engineering/business PDF text and answer the user request. Return {"summary":"...","insights":["..."],"answer":"..."}.',
        {'question': prompt, 'page_count': page_count, 'terminal_count': len(terminals), 'text': combined[:10000]},
    ) if combined else None
    if res and (res.get('summary') or res.get('answer')):
        ai_answer = str(res.get('answer') or res.get('summary') or '')
        insights = [str(x) for x in (res.get('insights') or []) if str(x).strip()]
        _append_audit(user, doc_id, 'ai_insights', 'Generated AI insights (Local AI Model)')
        return {'mode': 'Local AI Model', 'summary': str(res.get('summary') or ai_answer), 'insights': insights, 'answer': ai_answer}

    # Deterministic structured summary fallback
    mode = 'Structured Extraction'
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

    if user_prompt:
        res = _call_local_ai(
            'Generate structured PDF document sections. Return {"title":"...","sections":[{"heading":"...","body":"..."}]}.',
            {'title': doc_title, 'prompt': user_prompt},
        )
        if res and isinstance(res.get('sections'), list) and res['sections']:
            doc_title = str(res.get('title') or doc_title)
            sections = [{'heading': str(s.get('heading') or 'Section'), 'body': str(s.get('body') or '')} for s in res['sections'][:10]]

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


# --- Phase 6: Chopper AI PDF Intelligence ----------------------------------------------------

def _chat_path(user: dict, doc_id: str) -> Path:
    return _doc_dir(user, doc_id) / 'chat.json'


def get_chat_history(user: dict, doc_id: str) -> list[dict]:
    chat_file = _chat_path(user, doc_id)
    return json.loads(chat_file.read_text(encoding='utf-8')) if chat_file.is_file() else []


def chat_with_pdf(user: dict, doc_id: str, message: str) -> dict[str, Any]:
    """Multi-turn chat about a PDF's content, citing [Page N] so answers can be traced to source pages."""
    message = (message or '').strip()
    if not message:
        raise ValueError('Enter a question or message.')
    chat_file = _chat_path(user, doc_id)
    history = get_chat_history(user, doc_id)
    if len(history) >= 100:
        raise ValueError('This chat has reached its 100-message limit. Start a new document session.')

    combined, page_count, _terminals = _doc_pages_text(user, doc_id)
    transcript = '\n'.join(f'{turn["role"]}: {turn["content"]}' for turn in history[-6:])
    res = _call_local_ai(
        'Answer the user message about this PDF using only the provided page-tagged text. Cite the pages you '
        'used inline like [Page 3]. Return {"answer":"..."}.',
        {'message': message, 'conversation_so_far': transcript, 'page_count': page_count, 'text': combined[:10000]},
    ) if combined else None

    if res and res.get('answer'):
        answer = str(res['answer'])
        mode = 'Local AI Model'
    else:
        lines = [ln.strip() for ln in combined.splitlines() if len(ln.strip()) > 15]
        answer = (
            ('\n'.join(lines[:6]) if lines else 'No readable text found. Run "Scanned → Searchable PDF" first.')
            + f'\n\n[Page 1] (first readable lines of a {page_count}-page document shown; '
            'configure a local AI model in Settings for a grounded conversational answer.)'
        )
        mode = 'Structured Extraction'

    source_pages = _page_refs(answer) or (_page_refs(combined[:200]) or [1])
    now = datetime.now().isoformat(timespec='seconds')
    history.append({'role': 'user', 'content': message, 'timestamp': now})
    history.append({'role': 'assistant', 'content': answer, 'timestamp': now, 'sourcePages': source_pages, 'mode': mode})
    chat_file.write_text(json.dumps(history, indent=2), encoding='utf-8')
    _append_audit(user, doc_id, 'chat', f'Chat message answered ({mode})')
    return {'history': history, 'answer': answer, 'sourcePages': source_pages, 'mode': mode}


def extract_key_information(user: dict, doc_id: str) -> dict[str, Any]:
    """Extract key facts as short labeled fields (document number, dates, parties, key figures, references)."""
    combined, page_count, terminals = _doc_pages_text(user, doc_id)
    res = _call_local_ai(
        'Extract the key facts from this document as short labeled fields (e.g. document number, dates, '
        'parties/signatories, key figures, references). Return {"fields":[{"label":"...","value":"..."}],"answer":"..."}.',
        {'page_count': page_count, 'text': combined[:10000]},
    ) if combined else None
    if res and isinstance(res.get('fields'), list) and res['fields']:
        fields = [{'label': str(f.get('label') or ''), 'value': str(f.get('value') or '')} for f in res['fields'][:30] if f.get('label')]
        mode = 'Local AI Model'
        answer = str(res.get('answer') or '')
    else:
        fields = [{'label': 'Pages', 'value': str(page_count)}]
        if terminals:
            fields.append({'label': 'Terminal/EPLAN references', 'value': ', '.join(sorted({t['terminal'] for t in terminals})[:20])})
        mode = 'Structured Extraction'
        answer = 'Configure a local AI model in Settings for richer key-information extraction.'
    _append_audit(user, doc_id, 'extract_key_info', f'Extracted {len(fields)} key field(s) ({mode})')
    return {'mode': mode, 'fields': fields, 'answer': answer}


def extract_structured_data(user: dict, doc_id: str, schema_hint: str = '') -> dict[str, Any]:
    """Extract the document's content into a single JSON object, optionally shaped by a schema hint."""
    combined, page_count, terminals = _doc_pages_text(user, doc_id)
    res = _call_local_ai(
        'Convert this document into a single structured JSON object capturing its content. If a schema hint '
        'is given, follow its field names. Return {"data":{...},"answer":"..."}.',
        {'schema_hint': schema_hint, 'page_count': page_count, 'text': combined[:10000]},
    ) if combined else None
    if res and isinstance(res.get('data'), dict):
        data = res['data']
        mode = 'Local AI Model'
        answer = str(res.get('answer') or '')
    else:
        data = {'pageCount': page_count, 'terminals': sorted({t['terminal'] for t in terminals})[:50]}
        mode = 'Structured Extraction'
        answer = 'Configure a local AI model in Settings for full structured-data extraction.'
    _append_audit(user, doc_id, 'structured_data', f'Extracted structured data ({mode})')
    return {'mode': mode, 'data': data, 'answer': answer}


def extract_tables_ai(user: dict, doc_id: str) -> dict[str, Any]:
    """Extract tables as structured grids, plus a short AI-written description of what they contain."""
    pdf_file = _pdf_path(user, doc_id)
    tables = _extract_tables_by_page(pdf_file)
    description = ''
    mode = 'Structured Extraction'
    if tables:
        res = _call_local_ai(
            'Briefly describe what these extracted PDF tables contain (1-2 sentences). Return {"description":"..."}.',
            {'table_count': len(tables), 'first_table_preview': tables[0]['rows'][:5]},
        )
        if res and res.get('description'):
            description = str(res['description'])
            mode = 'Local AI Model'
    if not description:
        description = f'Found {len(tables)} table(s) across the document.' if tables else 'No tables were detected in this document.'
    _append_audit(user, doc_id, 'extract_tables', f'Extracted {len(tables)} table(s) ({mode})')
    return {'mode': mode, 'tableCount': len(tables), 'tables': tables[:20], 'description': description}


def translate_pdf_content(user: dict, doc_id: str, target_language: str) -> dict[str, Any]:
    """Translate the document's text. Requires a configured local AI model — there is no safe deterministic
    fallback for translation, unlike the other tools in this file."""
    target_language = (target_language or '').strip()
    if not target_language:
        raise ValueError('Choose a target language.')
    combined, page_count, _terminals = _doc_pages_text(user, doc_id)
    res = _call_local_ai(
        f'Translate this document into {target_language}, preserving technical terms, units and PLC tags. '
        'Return {"translated":"...","answer":"..."}.',
        {'target_language': target_language, 'page_count': page_count, 'text': combined[:8000]},
    ) if combined else None
    if res and res.get('translated'):
        translated = str(res['translated'])
        mode = 'Local AI Model'
        answer = translated
    else:
        translated = ''
        mode = 'Unavailable'
        answer = f'Translation to {target_language} needs a configured local AI model (see Settings).'
    _append_audit(user, doc_id, 'translate', f'Translated to {target_language} ({mode})')
    return {'mode': mode, 'targetLanguage': target_language, 'translatedText': translated, 'answer': answer}


def explain_technical_document(user: dict, doc_id: str) -> dict[str, Any]:
    """Explain a technical/engineering document in plain language for a non-specialist reader."""
    combined, page_count, terminals = _doc_pages_text(user, doc_id)
    res = _call_local_ai(
        'Explain this technical/engineering document in plain language: what it covers, key technical terms '
        'defined simply, and why it matters. Return {"explanation":"...","answer":"..."}.',
        {'page_count': page_count, 'terminal_count': len(terminals), 'text': combined[:10000]},
    ) if combined else None
    if res and (res.get('explanation') or res.get('answer')):
        answer = str(res.get('explanation') or res.get('answer'))
        mode = 'Local AI Model'
    else:
        lines = [ln.strip() for ln in combined.splitlines() if len(ln.strip()) > 15]
        answer = (
            (' '.join(lines[:6])[:800] if lines else 'No readable text found.')
            + f'\n\nThis {page_count}-page document contains {len(terminals)} terminal/EPLAN reference(s). '
            'Configure a local AI model in Settings for a full plain-language explanation.'
        )
        mode = 'Structured Extraction'
    _append_audit(user, doc_id, 'explain', f'Explained document in plain language ({mode})')
    return {'mode': mode, 'answer': answer}


def generate_report_from_pdf(user: dict, doc_id: str, report_title: str = '') -> dict[str, Any]:
    """Summarize this PDF, then publish the summary as a new formatted report PDF — reuses ai_insights
    (for the summary) and ai_create_pdf (for layout) rather than a third document-generation path."""
    insights = ai_insights(user, doc_id)
    meta = json.loads(_meta_path(user, doc_id).read_text(encoding='utf-8'))
    title = (report_title or f'Report — {meta.get("filename", "Document")}').strip()
    created = ai_create_pdf(user, title, f'Summarize the following into a formatted report:\n\n{insights["answer"]}')
    _append_audit(user, doc_id, 'generate_report', f'Generated report PDF from this document (new doc {created["docId"]})')
    return created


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
