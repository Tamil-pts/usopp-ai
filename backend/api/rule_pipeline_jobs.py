"""Background LogicScan pipeline runs with live per-stage progress.

The engine subprocess writes progress.json to its own work folder as each
feature/decision/parallel step finishes; this module just starts the run in a
background thread and lets the frontend poll for that file's contents plus
the job's own queued/running/complete/error status.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import datetime, timezone
import json
import re
import threading
import time
from uuid import uuid4

from fastapi import APIRouter, HTTPException

from backend.core.run_history import begin_run, current_user, record_run, write_json
from backend.core.runtime import (
    RULE_ENGINE,
    WORK,
    _local_path,
    _local_session,
    locate_root,
    log,
)

router = APIRouter(tags=['Engineering Rules'])
LOCK = threading.RLock()
POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix='rule-pipeline')
ACTIVE: dict[str, dict] = {}
MAX_JOB_AGE_SECONDS = 2 * 60 * 60


def owner():
    user = current_user.get() or {}
    identity = user.get('id') or user.get('username')
    if not identity:
        raise HTTPException(401, 'Sign in to run a pipeline.')
    return str(identity)


def _prune_old_jobs():
    cutoff = time.time() - MAX_JOB_AGE_SECONDS
    with LOCK:
        stale = [jid for jid, job in ACTIVE.items() if job.get('status') in {'complete', 'error'} and job.get('startedAt', 0) < cutoff]
        for jid in stale:
            ACTIVE.pop(jid, None)


def public_job(job: dict) -> dict:
    with LOCK:
        public = {k: v for k, v in job.items() if k != 'owner'}
    if public.get('status') in {'queued', 'running'}:
        progress_path = WORK / public['sessionId'] / 'progress.json'
        if progress_path.is_file():
            try:
                public['progress'] = json.loads(progress_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                pass
    return public


def _run_job(job_id: str, args: list[str], identity: dict, project):
    from backend.api.rules import _run_rule_engine
    with LOCK:
        job = ACTIVE.get(job_id)
        if job is None:
            return
        job['status'] = 'running'
    try:
        data = _run_rule_engine(args, identity, True)
        with LOCK:
            job = ACTIVE.get(job_id)
            if job is not None:
                job.update(status='complete', result=data)
    except Exception as error:
        log.exception('RULE_PIPELINE_JOB_ERROR job=%s', job_id)
        try:
            record_run('rules', {**identity, 'runStatus': 'failed', 'error': str(error)}, project)
        except Exception:
            log.exception('RULE_PIPELINE_JOB_RECORD_ERROR job=%s', job_id)
        with LOCK:
            job = ACTIVE.get(job_id)
            if job is not None:
                job.update(status='error', error=str(error))


@router.post('/api/local/rules/pipeline/start')
def start_pipeline(payload: dict):
    identity_owner = owner()
    root = _local_path(payload.get('project_path', ''), True, True)
    project_name = str(payload.get('project_name') or root.name)
    rules_cfg = payload.get('rules') or {}
    sid, work = _local_session()
    project = locate_root(root)
    identity = {
        'sessionId': sid,
        'projectName': project_name,
        'machineDepartment': rules_cfg.get('machineDepartment', 'All'),
        'pipelineRunId': rules_cfg.get('pipelineRunId'),
        'pipelineName': rules_cfg.get('pipelineName'),
    }
    begin_run('rules', identity, project)
    write_json(work / 'inputs.json', {'project': str(project)})
    rules_path = work / 'rules.json'
    out = work / 'rule_results.json'
    rules_path.write_text(json.dumps(rules_cfg, ensure_ascii=False, indent=2), encoding='utf-8')
    args = [str(RULE_ENGINE), '--project', str(project), '--rules', str(rules_path), '--output-json', str(out), '--output-dir', str(work)]
    job_id = uuid4().hex
    job = {'id': job_id, 'owner': identity_owner, 'sessionId': sid, 'status': 'queued',
           'createdAt': datetime.now(timezone.utc).isoformat(), 'startedAt': time.time()}
    with LOCK:
        _prune_old_jobs()
        ACTIVE[job_id] = job
    try:
        POOL.submit(copy_context().run, _run_job, job_id, args, identity, project)
    except Exception:
        with LOCK:
            ACTIVE.pop(job_id, None)
        log.exception('RULE_PIPELINE_START_ERROR session=%s', sid)
        raise HTTPException(500, 'Could not start this pipeline run.')
    return public_job(job)


@router.get('/api/local/rules/pipeline/status/{job_id}')
def pipeline_status(job_id: str):
    if not re.fullmatch(r'[a-f0-9]{32}', job_id):
        raise HTTPException(404, 'Pipeline run was not found.')
    identity_owner = owner()
    with LOCK:
        job = ACTIVE.get(job_id)
        if job is None:
            raise HTTPException(404, 'This pipeline run is no longer tracked. It may have finished a while ago — check KnowHub run history.')
        if job.get('owner') != identity_owner and (current_user.get() or {}).get('role') != 'admin':
            raise HTTPException(404, 'Pipeline run was not found.')
    return public_job(job)
