"""Chopper Command Layer — Task Pipeline action.

Chains byte-packet validation, metadata generation, a MatchView-based
Correction Note, and two new report generators into one approved,
background-run chain:

  Check Byte Packet (Developed) -> (all pass?) -> Generate Metadata
    -> Correction Notes (Base vs Developed) -> Validation Report -> Project Closure
                                       (fail) -> stop and report errors, wait for correction

Correction Notes is the real SOP_MEC_CL_015 diff note (backend/core/
correction_note_export.py), so the pipeline needs both a Base (reference)
and a Developed (the project being checked and released) project — the
check, metadata and validation report all run against Developed; Base is
only used for the Correction Notes diff.

Unlike every other action here, confirming the plan does not run inline —
_run starts a background job (backend.core.chopper_pipeline.jobs) and
returns immediately with a pipelineId; the chat UI polls for live progress
through the new action-pipeline-progress card instead of waiting on one
long request.
"""
from __future__ import annotations

import re

from backend.core.chopper_actions.registry import (
    ActionEntry, SlotDef, SlotKind, register,
)

_PATTERNS = [
    # "pipeline" alone is specific to this action — no other registered action
    # mentions it, so it is safe to match without a command-verb prefix.
    re.compile(r'\b(?:task|full|complete)?\s*pipeline\b', re.I),
    re.compile(
        r'\bcheck\s+byte\s*packet\b.{0,200}\b(?:metadata|correction|closure)\b',
        re.I,
    ),
]

_SLOTS = [
    SlotDef(
        key='base_path',
        kind=SlotKind.PROJECT,
        label='Base (reference) project',
        prompt='Which project is the BASE (reference / original) for the Correction Notes comparison? '
               'Paste the full folder path or click Attach Project.',
    ),
    SlotDef(
        key='developed_path',
        kind=SlotKind.PROJECT,
        label='Developed project (checked & released)',
        prompt='Which project is the DEVELOPED version — the one to check, generate metadata for, and release? '
               'Paste the full folder path or click Attach Project.',
    ),
    SlotDef(
        key='machine_department',
        kind=SlotKind.CHOICE,
        label='Machine / department',
        prompt='Which machine department should I use for the validation rule set?',
        choices=[],   # filled dynamically from admin config at plan-build time
    ),
    SlotDef(
        key='metadata_path',
        kind=SlotKind.METADATA,
        label='Metadata workbook (optional)',
        prompt='Do you want to include a metadata workbook for the byte-packet check? '
               'Paste the full path or skip.',
        optional=True,
    ),
]

_PLAN_STEPS = [
    {'id': 'check_byte_packet', 'title': 'Check Byte Packet'},
    {'id': 'generate_metadata', 'title': 'Generate Metadata Workbook'},
    {'id': 'correction_notes', 'title': 'Create Correction Notes'},
    {'id': 'validation_report', 'title': 'Generate Validation Report'},
    {'id': 'project_closure', 'title': 'Create Project Closure Report'},
]


def _run(slots: dict, user: dict) -> dict:
    """Start the pipeline as a background job and return immediately."""
    from backend.core.chopper_pipeline.jobs import start_pipeline
    return start_pipeline(slots, user)


def _summarize(result: dict) -> dict:
    """Build the live-progress card. Computed from the job record only."""
    return {
        'type': 'action-pipeline-progress',
        'actionId': 'task_pipeline',
        'pipelineId': result.get('pipelineId', ''),
        'projectName': result.get('projectName', ''),
        'steps': result.get('steps', []),
        'outputs': [],
        'status': 'running',
    }


register(ActionEntry(
    id='task_pipeline',
    title='Task Pipeline — Full Validation & Reports',
    window='bytemap',
    patterns=_PATTERNS,
    slots=_SLOTS,
    permissions=['bytemap'],
    run=_run,
    summarize=_summarize,
    description=(
        'Run the full engineering chain: Check Byte Packet and Generate Metadata on the '
        'Developed project, a Base-vs-Developed Correction Note, a Validation Report and '
        'a Project Closure Report. Steps 2-5 only run if the byte-packet check passes.'
    ),
    plan_steps=_PLAN_STEPS,
))
