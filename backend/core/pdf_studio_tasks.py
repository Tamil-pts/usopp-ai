"""Phase 8 — Chopper AI natural-language PDF task execution.

A separate, self-contained module from `backend.core.chopper_actions` (the main Chopper Command
Layer). That registry's slot-filling conversation state machine is built around multi-turn
project-path/metadata-workbook collection (see chopper_actions/registry.py's SlotKind vocabulary:
PROJECT/METADATA/CHOICE/TEXT) and has no concept of "files attached to this chat turn" — the
examples this phase must support ("Merge these PDF files", "Compare these electrical drawings")
need exactly that. Extending the shared registry to support inline file attachments would mean
touching registry.py/router.py's SlotKind enum and state machine while another session is actively
developing chopper_actions/chopper_pipeline in parallel — explicitly out of bounds for this phase.

Instead, this module accepts the instruction and any attached files in ONE request (matching how a
chat composer naturally works: type a message, attach files, send), regex-matches the intent (same
philosophy as chopper_actions/router.py: "the small language model is NOT consulted for dispatch
decisions" — deterministic, auditable routing), and calls the EXISTING Phase 1-7 pdf_studio
functions directly. No PDF processing logic is duplicated here.
"""
from __future__ import annotations

import re
from typing import Any

from backend.core import pdf_studio as core

_INTENTS: list[tuple[str, re.Pattern]] = [
    ('merge', re.compile(r'\bmerge\b', re.I)),
    ('compare', re.compile(r'\bcompare\b', re.I)),
    ('extract_tables', re.compile(r'\b(?:extract|generate)\b.{0,30}\btables?\b|\btables?\b.{0,30}\bexcel\b', re.I)),
    ('extract_pages', re.compile(r'\bextract\b.{0,20}\bpages?\b|\bpages?\b\s*\d+\s*(?:-|to|–|through)\s*\d+', re.I)),
    ('compress', re.compile(r'\bcompress\b', re.I)),
    ('summarize', re.compile(r'\bsummar(?:y|ize|ise)\b', re.I)),
]
_RANGE_RE = re.compile(r'(\d+)\s*(?:-|to|–|through)\s*(\d+)')
_LEVEL_RE = re.compile(r'\b(low|medium|high)\b', re.I)

_HELP = (
    'I could not match that to a PDF Studio action yet. Try one of: '
    '"merge these PDFs", "compress this report", "extract pages 10-20", '
    '"compare these two PDFs", "extract tables to Excel", or "summarize this document".'
)


def match_intent(instruction: str) -> str | None:
    """Deterministic, regex-based intent match — never LLM-driven, same philosophy as the
    Chopper Command Layer's own router so results stay auditable and reproducible."""
    text = (instruction or '').lower()
    for intent, pattern in _INTENTS:
        if pattern.search(text):
            return intent
    return None


def run_task(user: dict, instruction: str, doc_id: str | None = None, files: list[tuple[bytes, str]] | None = None) -> dict[str, Any]:
    """Execute one natural-language PDF Studio instruction. `files` are (raw_bytes, filename)
    pairs attached to this chat turn; `doc_id` is the document already open in the editor, if any."""
    instruction = (instruction or '').strip()
    if not instruction:
        raise ValueError('Describe what you want to do, e.g. "Compress this report" or "Merge these PDFs".')
    files = files or []
    intent = match_intent(instruction)
    if intent is None:
        raise ValueError(_HELP)

    if intent == 'merge':
        if len(files) < 2:
            raise ValueError('Attach at least two PDF files to merge.')
        result = core.merge_many_pdfs(user, files)
        return {
            'intent': intent,
            'summary': f"Merged {len(files)} file(s) into a {result['pageCount']}-page PDF.",
            'docId': result['docId'],
        }

    if intent == 'compare':
        if len(files) < 2:
            raise ValueError('Attach the two PDF files you want to compare.')
        from backend.core import document_comparison
        uploaded = [document_comparison.upload(user, name, raw) for raw, name in files[:2]]
        result = document_comparison.run(user, {'base': {'id': uploaded[0]['id']}, 'compared': {'id': uploaded[1]['id']}})
        summary = result['summary']
        return {
            'intent': intent,
            'summary': (
                f"Compared the two PDFs: {summary['added']} added, {summary['removed']} removed, "
                f"{summary['modified']} modified, {summary['unchanged']} unchanged."
            ),
            'comparisonId': result['id'],
        }

    # Every remaining intent operates on one already-identified document: the one open in the
    # editor (doc_id), or the first attached file if none is open yet.
    target_doc_id = doc_id
    if not target_doc_id and files:
        created = core.save_uploaded_pdf(user, files[0][1], files[0][0])
        target_doc_id = created['docId']
    if not target_doc_id:
        raise ValueError('Open a PDF in the editor or attach one to this message first.')

    if intent == 'compress':
        level_match = _LEVEL_RE.search(instruction)
        level = level_match.group(1).lower() if level_match else 'medium'
        result = core.compress_pdf(user, target_doc_id, level=level)
        return {
            'intent': intent,
            'summary': f"Compressed ({level}): saved {result['savedPercent']}% ({result['imagesCompressed']} image(s) recompressed).",
            'docId': target_doc_id,
        }

    if intent == 'extract_pages':
        match = _RANGE_RE.search(instruction)
        if not match:
            raise ValueError('Tell me which pages, e.g. "Extract pages 10-20".')
        ranges = f'{match.group(1)}-{match.group(2)}'
        out_path = core.extract_pages_pdf(user, target_doc_id, ranges)
        return {
            'intent': intent,
            'summary': f'Extracted pages {ranges} into a new PDF ({out_path.name}).',
            'docId': target_doc_id,
        }

    if intent == 'extract_tables':
        out_path = core.pdf_to_excel(user, target_doc_id)
        return {
            'intent': intent,
            'summary': f'Extracted tables into an Excel workbook ({out_path.name}).',
            'docId': target_doc_id,
        }

    if intent == 'summarize':
        result = core.ai_insights(user, target_doc_id)
        return {'intent': intent, 'summary': result['answer'], 'docId': target_doc_id}

    raise ValueError(_HELP)  # pragma: no cover — unreachable; every matched intent is handled above
