"""Background job runner for the Chopper Task Pipeline.

Runs the fixed 5-step chain — Check Byte Packet, Generate Metadata,
Correction Notes, Validation Report, Project Closure — as one background
thread per run, so the chat UI polls progress instead of blocking on one
long request (same shape as COMPARE_JOBS in backend/api/comparison.py and
TASK_JOBS in backend/api/chopper_tasks.py).

The chain needs two projects: Developed (the one being checked, metadata'd
and released — "root" below) and Base (the reference version Correction
Notes diffs against). Steps 1, 2, 4 and 5 all run against Developed only;
step 3 is the real SOP_MEC_CL_015 diff note between Base and Developed,
reusing the existing MatchView action (chopper_actions/actions/matchview.py)
and docx exporter (backend/core/correction_note_export.py) unchanged.

Gating: step 2 onward only run when step 1 reports zero FAIL and zero
ERROR. A failing check stops the chain and marks the remaining steps
'skipped'. The engineer can either fix the project and run the pipeline
again, or — on their own authority — call resume_pipeline() to proceed
past the gate anyway with the already-recorded check result; that override
is written to the audit log same as every other step.
"""
from __future__ import annotations

import threading
import time
from datetime import date
from pathlib import Path
from typing import Any

from backend.core.runtime import WORK, log

PIPELINE_JOBS: dict[str, dict] = {}
_LOCK = threading.Lock()

STEP_DEFS: list[dict[str, str]] = [
    {'id': 'check_byte_packet', 'title': 'Check Byte Packet'},
    {'id': 'generate_metadata', 'title': 'Generate Metadata Workbook'},
    {'id': 'correction_notes', 'title': 'Create Correction Notes'},
    {'id': 'validation_report', 'title': 'Generate Validation Report'},
    {'id': 'project_closure', 'title': 'Create Project Closure Report'},
]


def _blank_steps() -> list[dict]:
    return [{**step, 'status': 'pending', 'startedAt': None, 'finishedAt': None, 'detail': ''} for step in STEP_DEFS]


def get_pipeline(pipeline_id: str) -> dict | None:
    with _LOCK:
        job = PIPELINE_JOBS.get(pipeline_id)
        return dict(job) if job is not None else None


def _set(pipeline_id: str, **fields: Any) -> None:
    with _LOCK:
        job = PIPELINE_JOBS.get(pipeline_id)
        if job is not None:
            job.update(fields)


def _set_step(pipeline_id: str, step_id: str, **fields: Any) -> None:
    with _LOCK:
        job = PIPELINE_JOBS.get(pipeline_id)
        if job is None:
            return
        for step in job['steps']:
            if step['id'] == step_id:
                step.update(fields)
                break


def _add_output(pipeline_id: str, step_title: str, file_path: Path, kind: str, download_url: str | None = None) -> None:
    with _LOCK:
        job = PIPELINE_JOBS.get(pipeline_id)
        if job is None:
            return
        job['outputs'].append({
            'stepTitle': step_title,
            'fileName': file_path.name,
            'type': kind,
            'status': 'Ready',
            'downloadUrl': download_url or f'/api/assist/pipeline/{pipeline_id}/download/{file_path.name}',
        })


def _extract_issues(result: dict) -> list[dict]:
    issues: list[dict] = []
    for group in (result.get('results') or []):
        for issue in (group.get('issues') or []):
            sev = str(issue.get('severity') or '').upper()
            if sev not in {'FAIL', 'WARNING', 'WARN'}:
                continue
            issues.append({
                'severity': 'WARNING' if sev == 'WARN' else sev,
                'groupCode': group.get('group_code', ''),
                'parameter': issue.get('parameter', ''),
                'message': issue.get('message') or issue.get('check') or '',
                'location': (
                    f"{issue['file']}:{issue['line']}"
                    if issue.get('file') and issue.get('line')
                    else issue.get('file') or ''
                ),
            })
    return issues


# ---------------------------------------------------------------------------
# Entry point — called from chopper_actions/actions/task_pipeline.py::_run
# ---------------------------------------------------------------------------

def start_pipeline(slots: dict, user: dict) -> dict:
    """Validate slots, create the job record, and launch the background thread.

    Returns immediately with the pipelineId and initial (pending) steps —
    mirrors how chopper_actions/actions/bytecheck.py resolves its slots,
    but never blocks on the engine itself.
    """
    from backend.core.chopper_actions.plan_security import validate_metadata_path, validate_project_path

    developed_root = validate_project_path(slots['developed_path'])
    base_root = validate_project_path(slots['base_path'])
    meta = validate_metadata_path(slots.get('metadata_path') or '')
    department = str(slots.get('machine_department') or '').strip()
    if not department or department.casefold() == 'all':
        from fastapi import HTTPException
        raise HTTPException(400, 'Select a specific machine department before running the task pipeline.')

    from backend.core.runtime import _local_session
    pipeline_id, _work = _local_session()
    steps = _blank_steps()
    job = {
        'pipelineId': pipeline_id,
        'status': 'running',
        'projectName': developed_root.name,
        'baseProjectName': base_root.name,
        'department': department,
        'rootPath': str(developed_root),
        'basePath': str(base_root),
        'metadataPath': str(meta) if meta else '',
        'steps': steps,
        'outputs': [],
        'startedAt': time.time(),
        'finishedAt': None,
        'counts': None,
        'stopReason': '',
        'canResume': False,
        'checkContext': None,
    }
    with _LOCK:
        PIPELINE_JOBS[pipeline_id] = job

    thread = threading.Thread(
        target=_run_pipeline,
        args=(pipeline_id, developed_root, base_root, meta, department, dict(user or {})),
        daemon=True,
    )
    thread.start()

    return {'pipelineId': pipeline_id, 'projectName': developed_root.name, 'steps': steps}


# ---------------------------------------------------------------------------
# Resume — engineer-approved override past a failed gate
# ---------------------------------------------------------------------------

def resume_pipeline(pipeline_id: str, user: dict) -> dict:
    """Continue steps 2-5 using the step-1 result already on record.

    Only valid while the job is 'stopped-for-correction'. Re-running step 1
    is deliberately skipped — the engineer is approving the existing check
    result, not asking for a re-check. The override is audited exactly like
    every other step so there is a record of who approved it and when.
    """
    job = get_pipeline(pipeline_id)
    if job is None:
        from fastapi import HTTPException
        raise HTTPException(404, 'Pipeline not found.')
    if job.get('status') != 'stopped-for-correction' or not job.get('canResume'):
        from fastapi import HTTPException
        raise HTTPException(409, 'This pipeline is not waiting for an approval to continue.')

    root = Path(job['rootPath'])
    base_root = Path(job['basePath'])
    department = str(job.get('department') or '')
    ctx = dict(job.get('checkContext') or {})

    for step in STEP_DEFS[1:]:
        _set_step(pipeline_id, step['id'], status='pending', startedAt=None, finishedAt=None, detail='')
    _set(pipeline_id, status='running', finishedAt=None, stopReason='', canResume=False)

    from backend.core.chopper_actions.audit import write_audit
    uid = str((user or {}).get('id') or (user or {}).get('username') or 'anonymous')
    write_audit(
        user_id=uid, action_id='task_pipeline:resume_after_correction',
        input_summary={'pipelineId': pipeline_id, 'project': root.name, 'department': department,
                       'counts': ctx.get('counts')},
        result_id=pipeline_id, status='ok',
    )

    thread = threading.Thread(
        target=_continue_from_metadata,
        args=(pipeline_id, root, base_root, department, ctx, dict(user or {})),
        daemon=True,
    )
    thread.start()

    return {'pipelineId': pipeline_id, 'status': 'running'}


# ---------------------------------------------------------------------------
# Background worker
# ---------------------------------------------------------------------------

def _run_pipeline(pipeline_id: str, root: Path, base_root: Path, meta: Path | None, department: str, user: dict) -> None:
    from backend.api.validation import _execute

    def audit(step_id: str, status: str, error: str = '') -> None:
        _audit(pipeline_id, root, department, user, step_id, status, error)

    # --- Step 1: Check Byte Packet (Developed project) ----------------------
    _set_step(pipeline_id, 'check_byte_packet', status='running', startedAt=time.time())
    try:
        result = _execute(
            sid=pipeline_id, root=root, project_name=root.name, metadata_path=meta,
            generate=False, local=True, machine_department=department, bool_metadata_mode='BOOL',
        )
    except Exception as exc:
        log.exception('CHOPPER_PIPELINE_CHECK_BYTE_PACKET_ERROR pipeline=%s', pipeline_id)
        _set_step(pipeline_id, 'check_byte_packet', status='error', finishedAt=time.time(), detail=str(exc))
        _set(pipeline_id, status='error', finishedAt=time.time())
        audit('check_byte_packet', 'error', str(exc))
        return

    today = date.today().isoformat()
    counts = result.get('counts') or {}
    ctx: dict[str, Any] = {
        'projectName': root.name, 'baseProjectName': base_root.name, 'department': department,
        'sessionId': pipeline_id, 'date': today, 'engineVersion': '1.71', 'outputs': [],
        'counts': counts, 'score': result.get('score'), 'issues': _extract_issues(result),
    }
    _set_step(
        pipeline_id, 'check_byte_packet', status='complete', finishedAt=time.time(),
        detail=f"{counts.get('pass', 0)} pass / {counts.get('fail', 0)} fail / {counts.get('warning', 0)} warning",
    )
    _set(pipeline_id, counts=counts)
    audit('check_byte_packet', 'ok')

    all_pass = int(counts.get('fail', 0)) == 0 and int(counts.get('error', 0)) == 0
    if not all_pass:
        for step in STEP_DEFS[1:]:
            _set_step(pipeline_id, step['id'], status='skipped', detail='Skipped — byte-packet check did not pass.')
        _set(
            pipeline_id, status='stopped-for-correction', finishedAt=time.time(), canResume=True, checkContext=ctx,
            stopReason='Byte-packet check reported failing items. Fix the project and run the pipeline again, '
                       'or approve continuing with the current result.',
        )
        return

    _continue_from_metadata(pipeline_id, root, base_root, department, ctx, user)


def _continue_from_metadata(pipeline_id: str, root: Path, base_root: Path, department: str, ctx: dict, user: dict) -> None:
    """Steps 2-5. Shared by the normal (all-pass) path and resume_pipeline()."""
    from backend.api.validation import _execute
    from backend.core.chopper_pipeline import reports

    def audit(step_id: str, status: str, error: str = '') -> None:
        _audit(pipeline_id, root, department, user, step_id, status, error)

    work = WORK / pipeline_id

    # --- Step 2: Generate Metadata Workbook (Developed project) ------------
    _set_step(pipeline_id, 'generate_metadata', status='running', startedAt=time.time())
    try:
        meta_result = _execute(
            sid=pipeline_id, root=root, project_name=root.name, metadata_path=None,
            generate=True, local=True, machine_department=department, bool_metadata_mode='BOOL',
        )
    except Exception as exc:
        log.exception('CHOPPER_PIPELINE_GENERATE_METADATA_ERROR pipeline=%s', pipeline_id)
        _set_step(pipeline_id, 'generate_metadata', status='error', finishedAt=time.time(), detail=str(exc))
        _set(pipeline_id, status='error', finishedAt=time.time())
        audit('generate_metadata', 'error', str(exc))
        return

    # _execute(generate=True) copies the workbook to the shared EXPORTS/metadata
    # folder (backend/api/validation.py), not into this pipeline's own WORK/<id>
    # folder — reuse its own already-correct download URL rather than assuming
    # the file lives where the other three report steps write theirs.
    workbook_path = Path(meta_result.get('workbookPath') or '')
    ctx['metadataGenerated'] = True
    ctx['metadataWorkbookName'] = workbook_path.name
    _set_step(
        pipeline_id, 'generate_metadata', status='complete', finishedAt=time.time(),
        detail=workbook_path.name or 'Metadata workbook generated.',
    )
    if workbook_path.name and workbook_path.exists():
        _add_output(
            pipeline_id, 'Generate Metadata Workbook', workbook_path, 'Metadata',
            download_url=meta_result.get('downloadExcelUrl'),
        )
        ctx['outputs'].append({'stepTitle': 'Generate Metadata Workbook', 'fileName': workbook_path.name, 'status': 'Ready'})
    audit('generate_metadata', 'ok')

    # --- Step 3: Correction Notes (Base vs Developed diff) ------------------
    ok = _run_correction_notes_step(pipeline_id, base_root, root, work, f'{root.name}_Correction_Notes.docx', ctx, user, audit)
    if not ok:
        return

    # --- Steps 4-5: report generators ---------------------------------------
    report_steps = [
        ('validation_report', 'Generate Validation Report', f'{root.name}_Validation_Report.pdf',
         reports.write_validation_report_pdf, 'Validation Report'),
        ('project_closure', 'Create Project Closure Report', f'{root.name}_Project_Closure.pdf',
         reports.write_project_closure_pdf, 'Project Closure'),
    ]
    for step_id, step_title, file_name, generator, output_kind in report_steps:
        ok = _run_report_step(pipeline_id, ctx, work, step_id, step_title, file_name, generator, output_kind, audit)
        if not ok:
            return

    _set(pipeline_id, status='complete', finishedAt=time.time())


def _audit(pipeline_id: str, root: Path, department: str, user: dict, step_id: str, status: str, error: str = '') -> None:
    from backend.core.chopper_actions.audit import write_audit
    uid = str((user or {}).get('id') or (user or {}).get('username') or 'anonymous')
    write_audit(
        user_id=uid, action_id=f'task_pipeline:{step_id}',
        input_summary={'pipelineId': pipeline_id, 'project': root.name, 'department': department},
        result_id=pipeline_id, status=status, error=error,
    )


def _run_correction_notes_step(
    pipeline_id: str, base_root: Path, developed_root: Path, work: Path, file_name: str,
    ctx: dict, user: dict, audit: Any,
) -> bool:
    """The real SOP_MEC_CL_015 Correction Note: diff Base vs Developed through
    the existing MatchView action, then render with the existing exporter —
    no new comparison or document logic, both are reused as-is.
    """
    _set_step(pipeline_id, 'correction_notes', status='running', startedAt=time.time())
    try:
        from backend.core.chopper_actions.actions.matchview import _run as run_matchview
        compare_result = run_matchview({'base_path': str(base_root), 'new_path': str(developed_root)}, user)
    except Exception as exc:
        log.exception('CHOPPER_PIPELINE_CORRECTION_NOTES_COMPARE_ERROR pipeline=%s', pipeline_id)
        detail = str(getattr(exc, 'detail', exc))
        _set_step(pipeline_id, 'correction_notes', status='error', finishedAt=time.time(), detail=detail)
        _set(pipeline_id, status='error', finishedAt=time.time())
        audit('correction_notes', 'error', detail)
        return False

    out_path = work / file_name
    try:
        from backend.core import correction_note_export
        work.mkdir(parents=True, exist_ok=True)  # export_correction_note_docx does not create it itself
        correction_note_export.export_correction_note_docx(compare_result, out_path, None, None)
    except Exception as exc:
        log.exception('CHOPPER_PIPELINE_CORRECTION_NOTES_EXPORT_ERROR pipeline=%s', pipeline_id)
        _set_step(pipeline_id, 'correction_notes', status='error', finishedAt=time.time(), detail=str(exc))
        _set(pipeline_id, status='error', finishedAt=time.time())
        audit('correction_notes', 'error', str(exc))
        return False

    _set_step(pipeline_id, 'correction_notes', status='complete', finishedAt=time.time(), detail=file_name)
    _add_output(pipeline_id, 'Create Correction Notes', out_path, 'Correction Notes')
    ctx['outputs'].append({'stepTitle': 'Create Correction Notes', 'fileName': file_name, 'status': 'Ready'})
    ctx['compareSummary'] = compare_result.get('summary')
    audit('correction_notes', 'ok')
    return True


def _run_report_step(
    pipeline_id: str, ctx: dict, work: Path, step_id: str, step_title: str, file_name: str,
    generator: Any, output_kind: str, audit: Any,
) -> bool:
    _set_step(pipeline_id, step_id, status='running', startedAt=time.time())
    out_path = work / file_name
    try:
        generator(out_path, ctx)
    except Exception as exc:
        log.exception('CHOPPER_PIPELINE_%s_ERROR pipeline=%s', step_id.upper(), pipeline_id)
        _set_step(pipeline_id, step_id, status='error', finishedAt=time.time(), detail=str(exc))
        _set(pipeline_id, status='error', finishedAt=time.time())
        audit(step_id, 'error', str(exc))
        return False
    _set_step(pipeline_id, step_id, status='complete', finishedAt=time.time(), detail=file_name)
    _add_output(pipeline_id, step_title, out_path, output_kind)
    ctx['outputs'].append({'stepTitle': step_title, 'fileName': file_name, 'status': 'Ready'})
    audit(step_id, 'ok')
    return True
