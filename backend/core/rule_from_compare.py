"""Turn a MatchView / project comparison result into reviewable draft rules.

Reuses the same diff data that renders the Software Correction Note, so a rule's
expected logic is exactly the developed project's text — nothing is invented.
Every draft is created disabled, matching every other rule creation path.
"""
from __future__ import annotations

import re
from typing import Any

from backend.core.compare_exports import _display, _report_blocks, _summary_values
from backend.core.correction_note_export import _correction_diffs, _extract_logic_lines, _short_name

MAX_RULES = 80
_FEATURE_RE = re.compile(r'[^a-z0-9_-]+')


def _feature_id(name: str) -> str:
    return _FEATURE_RE.sub('_', name.strip().lower()).strip('_') or 'unassigned'


def _after_logic_block(diff: dict) -> str:
    _, after_entries, _ = _extract_logic_lines(diff, limit=400)
    lines = [re.sub(r'^L\d+\s', '', str(e.get('text') or '')) for e in after_entries if str(e.get('text') or '').strip()]
    return '\n'.join(lines).strip()


def _config_property_lines(diff: dict) -> str:
    lines = []
    for block in _report_blocks(diff)[:3]:
        for row in (block.get('rows') or [])[:40]:
            if row.get('state') == 'unchanged':
                continue
            label = str(row.get('label') or '').strip()
            if not label:
                continue
            lines.append(f"{label}: {_display(row.get('base'), '-')} -> {_display(row.get('developed'), '-')}")
    return '\n'.join(lines).strip()


def rules_from_comparison(result: dict, *, feature_name: str = 'Spin Connect', machine_department: str = 'All') -> dict:
    """Build one disabled draft rule per modified/added/removed logic, hardware or config diff.

    Screens are not auto-converted; matching the right control and property per
    screen needs an engineer's judgment, so those diffs are counted in
    importSummary but skipped here.
    """
    from backend.core.identifiers import rule_id

    base_name, developed_name, totals = _summary_values(result)
    feature_name = (feature_name or 'Spin Connect').strip() or 'Spin Connect'
    machine_department = (machine_department or 'All').strip() or 'All'
    all_diffs = _correction_diffs(result)
    diffs = [d for d in all_diffs if d.get('category') != 'screen']
    skipped_screens = sum(1 for d in all_diffs if d.get('category') == 'screen')

    rules: list[dict[str, Any]] = []
    skipped_no_content = 0
    for diff in diffs[:MAX_RULES]:
        path = str(diff.get('path') or '')
        status = str(diff.get('status') or 'modified').lower()
        name = _short_name(path)
        category = str(diff.get('category') or 'logic')
        is_logic = category == 'logic'
        content = _after_logic_block(diff) or _config_property_lines(diff)
        rule: dict[str, Any] = {
            'id': rule_id(),
            'version': '1.0',
            'enabled': False,
            'reviewStatus': 'Needs engineer review',
            'machineDepartment': machine_department,
            'machineModels': ['All'],
            'machineScope': [machine_department],
            'featureName': feature_name,
            'featureId': _feature_id(feature_name),
            'ruleScope': feature_name,
            'sourceFiles': [path],
            'notes': f'Imported from MatchView comparison: {base_name} vs {developed_name} ({status}).',
        }
        if content:
            noun = 'logic' if is_logic else 'configuration'
            rule.update(
                category='Logic' if is_logic else 'PLC configuration',
                kind='exact_logic_declaration',
                subroutine=path,
                name=f'{name} matches developed {noun}',
                logicAlternatives=[content],
                exactLogic=content,
                expected=f'{name} matches the {noun} developed between {base_name} and {developed_name}.',
            )
        elif status in {'added', 'removed'}:
            rule.update(
                category='Logic' if is_logic else 'PLC configuration',
                kind='file_presence',
                names=[path],
                name=f'{name} file present',
                expected=(
                    f'{path} exists, as added in {developed_name}.' if status == 'added'
                    else f'{path} must remain present; it was removed going from {base_name} to {developed_name}. Confirm this is intended before enabling.'
                ),
            )
        else:
            skipped_no_content += 1
            continue
        rules.append(rule)

    import_summary = {
        'source': 'matchview-comparison',
        'baseVersion': base_name,
        'developedVersion': developed_name,
        'rulesGenerated': len(rules),
        'modified': totals.get('modified', 0),
        'added': totals.get('added', 0),
        'removed': totals.get('removed', 0),
        'screenChangesSkipped': skipped_screens,
        'noContentSkipped': skipped_no_content,
        'truncated': len(diffs) > MAX_RULES,
    }
    return {'version': '4.60.3', 'rules': rules, 'importSummary': import_summary}
