"""Chopper Task Pipeline — status polling and output download.

Proposing/confirming the pipeline plan goes through the existing chat
endpoint (POST /api/assist) via the registered 'task_pipeline' Chopper
action (backend/core/chopper_actions/actions/task_pipeline.py); this
router only exposes the long-poll status and file download endpoints the
chat UI needs once a pipeline is running.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from backend.core.runtime import WORK

router = APIRouter(tags=['Chopper Task Pipeline'])

_MEDIA_TYPES = {
    '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    '.pdf': 'application/pdf',
}


def _media_type(filename: str) -> str:
    return _MEDIA_TYPES.get(Path(filename).suffix.lower(), 'application/octet-stream')


@router.get('/api/assist/pipeline/{pipeline_id}')
def pipeline_status(pipeline_id: str):
    from backend.core.chopper_pipeline.jobs import get_pipeline
    job = get_pipeline(pipeline_id)
    if job is None:
        raise HTTPException(404, 'Pipeline not found.')
    return JSONResponse(job)


@router.post('/api/assist/pipeline/{pipeline_id}/resume')
def pipeline_resume(pipeline_id: str):
    """Engineer-approved override: continue steps 2-5 past a failed byte-packet
    check, using the result already on record. Same permission gate as
    starting the pipeline; the decision is written to the Chopper audit log.
    """
    from backend.core.chopper_actions.permissions import module_permitted, user_has_permission
    from backend.core.chopper_pipeline.jobs import resume_pipeline
    from backend.core.run_history import current_user

    user = current_user.get() or {}
    if not user_has_permission(user):
        raise HTTPException(403, 'You do not have permission to run Chopper actions.')
    if not module_permitted(user, 'bytemap'):
        raise HTTPException(403, 'The bytemap module is not enabled for your account.')

    return JSONResponse(resume_pipeline(pipeline_id, user))


@router.get('/api/assist/pipeline/{pipeline_id}/download/{filename}')
def pipeline_download(pipeline_id: str, filename: str):
    if (
        '/' in pipeline_id or '\\' in pipeline_id or '..' in pipeline_id
        or '/' in filename or '\\' in filename or '..' in filename
    ):
        raise HTTPException(400, 'Invalid download path')
    path = WORK / pipeline_id / filename
    if not path.exists():
        raise HTTPException(404, 'File not found')
    return FileResponse(path, filename=filename, media_type=_media_type(filename))
