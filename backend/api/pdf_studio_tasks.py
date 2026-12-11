"""API route for PDF Studio's Phase 8 Chopper AI natural-language task execution.

Kept as its own small router (not added to backend/api/pdf_studio.py) so this phase's surface is
easy to review independently, mirroring how backend/core/pdf_studio_tasks.py is its own module.
"""
from __future__ import annotations

from fastapi import APIRouter, Form, HTTPException, Request, UploadFile

from backend.core import pdf_studio_tasks as tasks

router = APIRouter(prefix='/api/assist/pdf-studio', tags=['PDF Studio'])

MAX_FILES = 10
MAX_FILE_BYTES = 100 * 1024 * 1024


@router.post('/task')
async def run_task(
    request: Request,
    instruction: str = Form(...),
    doc_id: str = Form(''),
    files: list[UploadFile] = Form(default=[]),
):
    if len(files) > MAX_FILES:
        raise HTTPException(400, f'Attach up to {MAX_FILES} files at a time.')
    parts: list[tuple[bytes, str]] = []
    try:
        for f in files:
            raw = await f.read(MAX_FILE_BYTES + 1)
            if not raw or len(raw) > MAX_FILE_BYTES:
                raise HTTPException(400, f'"{f.filename}" must be a file up to 100 MB.')
            parts.append((raw, f.filename or 'document.pdf'))
        return tasks.run_task(request.state.user, instruction, doc_id=doc_id or None, files=parts)
    except HTTPException:
        raise
    except ValueError as err:
        raise HTTPException(400, str(err))
    except Exception as err:
        raise HTTPException(500, str(err))
    finally:
        for f in files:
            await f.close()
