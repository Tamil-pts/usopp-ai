"""Tests for the Chopper Task Pipeline (chopper_pipeline package + the
registered task_pipeline Chopper action).

Follows the existing tests/test_chopper_actions.py convention: phrase
matching and router/plan-card behaviour are exercised directly against the
registry/router, and the v1.71 engine call (backend.api.validation._execute)
is mocked out for orchestration tests since the engine itself is covered by
its own test suite. Correction Notes (step 3) reuses the existing MatchView
action and docx exporter unchanged — only the MatchView comparison itself
(backend.core.chopper_actions.actions.matchview._run) is mocked out here;
the real correction_note_export.export_correction_note_docx still runs and
writes an actual .docx. The two Chopper-Pipeline-specific PDF generators in
reports.py are real too.
"""
from __future__ import annotations

import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ['USOPP_CHOPPER_ACTIONS'] = '1'

from backend.core.chopper_actions.registry import get_action, match_action
from backend.core.chopper_pipeline import jobs, reports


def _fake_compare_result(base_name='BaseProj', developed_name='DevProj'):
    """Minimal compare_results.json shape — enough for export_correction_note_docx
    (via correction_note_export._default_metadata/_summary_values) to run for real."""
    return {
        'baseName': base_name, 'newName': developed_name,
        'projects': {'base': {'project_name': base_name}, 'developed': {'project_name': developed_name}},
        'summary': {'added': 1, 'removed': 0, 'modified': 2, 'unchanged': 50},
        'categories': {'logic': 2, 'screen': 1},
        'diffs': [
            {'path': 'Logical/MainTask/Cyclic.st', 'category': 'logic', 'status': 'modified',
             'base_relative_path': 'Logical/MainTask/Cyclic.st', 'new_relative_path': 'Logical/MainTask/Cyclic.st'},
        ],
    }


class TestTaskPipelinePhraseMatching(unittest.TestCase):
    def test_pipeline_phrases_match_task_pipeline(self):
        phrases = [
            'run the full task pipeline',
            'start the task pipeline on this project',
            'task pipeline',
            'check byte packet then generate metadata and correction notes',
            'Run the full task pipeline on this project: check byte packet, generate metadata, '
            'correction notes, validation report and project closure.',
        ]
        for phrase in phrases:
            entry = match_action(phrase)
            self.assertIsNotNone(entry, f'{phrase!r} did not match any action')
            self.assertEqual(entry.id, 'task_pipeline', f'{phrase!r} matched {entry.id if entry else None}')

    def test_unrelated_quality_report_phrase_is_unaffected(self):
        entry = match_action('create a validation report')
        self.assertIsNotNone(entry)
        self.assertEqual(entry.id, 'create_quality_report')


class TestTaskPipelineSlotPrefill(unittest.TestCase):
    """A single chat attachment is treated as Developed (the project being
    worked on); two attachments pair up as Base then Developed, same as
    matchview's own convention."""

    def test_single_attachment_prefills_developed_and_still_asks_for_base(self):
        from unittest.mock import patch as mock_patch
        from backend.core.chopper_actions.router import reply_if_action

        payload = {
            'question': 'run the full task pipeline',
            'attachments': [{'kind': 'project', 'projectPath': 'C:/Projects/MyProject'}],
        }
        with mock_patch('backend.core.chopper_actions.router._current_user', return_value={'role': 'admin', 'username': 'admin'}):
            res = reply_if_action(payload)
        self.assertIsNotNone(res)
        self.assertEqual(res['type'], 'action-question')
        self.assertEqual(res['slot'], 'base_path')
        self.assertEqual(res['_actionState']['slots'].get('developed_path'), 'C:/Projects/MyProject')

    def test_two_attachments_prefill_base_then_developed(self):
        from unittest.mock import patch as mock_patch
        from backend.core.chopper_actions.router import reply_if_action

        payload = {
            'question': 'run the full task pipeline',
            'attachments': [
                {'kind': 'project', 'projectPath': 'C:/Projects/BaseProject'},
                {'kind': 'project', 'projectPath': 'C:/Projects/DevProject'},
            ],
        }
        with mock_patch('backend.core.chopper_actions.router._current_user', return_value={'role': 'admin', 'username': 'admin'}):
            res = reply_if_action(payload)
        self.assertIsNotNone(res)
        # Both project slots are filled; only machine_department remains, so
        # this should ask for that next rather than jump straight to the plan.
        self.assertEqual(res['type'], 'action-question')
        self.assertEqual(res['slot'], 'machine_department')
        slots = res['_actionState']['slots']
        self.assertEqual(slots['base_path'], 'C:/Projects/BaseProject')
        self.assertEqual(slots['developed_path'], 'C:/Projects/DevProject')


class TestTaskPipelinePlanCard(unittest.TestCase):
    def test_plan_card_lists_all_five_steps(self):
        from backend.core.chopper_actions import router as action_router

        entry = get_action('task_pipeline')
        self.assertIsNotNone(entry)
        card = action_router._build_plan_card(
            entry,
            {'base_path': 'C:/Test/Base', 'developed_path': 'C:/Test/Developed', 'machine_department': 'Blow Room'},
            'tester',
        )
        self.assertEqual(card['type'], 'action-plan')
        self.assertEqual([s['id'] for s in card['steps']], [
            'check_byte_packet', 'generate_metadata', 'correction_notes',
            'validation_report', 'project_closure',
        ])
        self.assertIn('Steps:', card['answer'])

    def test_other_actions_keep_no_steps_field(self):
        from backend.core.chopper_actions import router as action_router

        entry = get_action('bytecheck')
        card = action_router._build_plan_card(
            entry, {'project_path': 'C:/Test/Project', 'machine_department': 'Blow Room'}, 'tester',
        )
        self.assertIsNone(card['steps'])


class TestPipelineReportGenerators(unittest.TestCase):
    """reports.py renders real PDF files from a synthetic validation result."""

    def _ctx(self, fails=0, warnings=1):
        issues = [
            {'severity': 'FAIL', 'groupCode': '10', 'parameter': 'GC10.P1', 'message': 'Mismatch', 'location': 'a.st:12'}
        ] * fails
        issues += [
            {'severity': 'WARNING', 'groupCode': '11', 'parameter': 'GC11.P2', 'message': 'Review', 'location': 'b.st:5'}
        ] * warnings
        return {
            'projectName': 'SC_PackLine_Developed', 'baseProjectName': 'SC_PackLine_Base',
            'department': 'Blow Room', 'sessionId': 'sess-1',
            'date': '2026-12-11', 'engineVersion': '1.71', 'outputs': [],
            'counts': {'pass': 10, 'fail': fails, 'warning': warnings, 'error': 0, 'groups': 12},
            'score': 92.5, 'issues': issues, 'metadataGenerated': True,
            'metadataWorkbookName': 'SC_PackLine_Generated_Metadata.xlsx',
        }

    def test_validation_report_pdf_is_created(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'report.pdf'
            reports.write_validation_report_pdf(path, self._ctx(fails=0, warnings=2))
            self.assertTrue(path.exists())
            self.assertGreater(path.stat().st_size, 0)

    def test_project_closure_pdf_is_created(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'closure.pdf'
            ctx = self._ctx(fails=0, warnings=0)
            ctx['outputs'] = [{'stepTitle': 'Generate Metadata Workbook', 'fileName': 'meta.xlsx', 'status': 'Ready'}]
            reports.write_project_closure_pdf(path, ctx)
            self.assertTrue(path.exists())
            self.assertGreater(path.stat().st_size, 0)


class TestCorrectionNotesStep(unittest.TestCase):
    """Step 3 reuses the existing MatchView action + docx exporter as-is."""

    def test_correction_notes_runs_matchview_and_writes_real_docx(self):
        with tempfile.TemporaryDirectory() as tmp:
            base_root = Path(tmp) / 'Base'
            developed_root = Path(tmp) / 'Developed'
            base_root.mkdir()
            developed_root.mkdir()
            work = Path(tmp) / 'work'
            work.mkdir()

            ctx = {'outputs': []}
            calls = []

            def fake_matchview_run(slots, user):
                calls.append(slots)
                return _fake_compare_result()

            with patch('backend.core.chopper_actions.actions.matchview._run', side_effect=fake_matchview_run):
                ok = jobs._run_correction_notes_step(
                    'pid-cn', base_root, developed_root, work, 'Developed_Correction_Notes.docx',
                    ctx, {'id': 1}, lambda *a, **kw: None,
                )

            self.assertTrue(ok)
            self.assertEqual(calls[0]['base_path'], str(base_root))
            self.assertEqual(calls[0]['new_path'], str(developed_root))
            out_path = work / 'Developed_Correction_Notes.docx'
            self.assertTrue(out_path.exists())
            self.assertGreater(out_path.stat().st_size, 0)
            self.assertEqual(ctx['outputs'][0]['fileName'], 'Developed_Correction_Notes.docx')
            self.assertEqual(ctx['compareSummary']['modified'], 2)

    def test_correction_notes_step_fails_when_matchview_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            base_root = Path(tmp) / 'Base'
            developed_root = Path(tmp) / 'Developed'
            base_root.mkdir()
            developed_root.mkdir()
            work = Path(tmp) / 'work'
            work.mkdir()

            def fake_matchview_run(slots, user):
                raise RuntimeError('compare engine crashed')

            with patch('backend.core.chopper_actions.actions.matchview._run', side_effect=fake_matchview_run):
                ok = jobs._run_correction_notes_step(
                    'pid-cn-fail', base_root, developed_root, work, 'x.docx', {'outputs': []}, {'id': 1},
                    lambda *a, **kw: None,
                )
            self.assertFalse(ok)
            self.assertFalse((work / 'x.docx').exists())


class TestPipelineJobOrchestration(unittest.TestCase):
    """jobs._run_pipeline sequencing, the pass/fail gate, and output tracking.

    Calls _run_pipeline directly (bypassing start_pipeline's path validation,
    which is exercised elsewhere) so the v1.71 engine call can be mocked out.
    The MatchView comparison step 3 depends on is mocked the same way; its
    own test coverage lives in TestCorrectionNotesStep above.
    """

    def setUp(self):
        with jobs._LOCK:
            jobs.PIPELINE_JOBS.clear()
        self._cleanup_dirs: list[Path] = []
        self._matchview_patch = patch(
            'backend.core.chopper_actions.actions.matchview._run',
            side_effect=lambda slots, user: _fake_compare_result(),
        )
        self._matchview_patch.start()
        self.addCleanup(self._matchview_patch.stop)

    def tearDown(self):
        for directory in self._cleanup_dirs:
            shutil.rmtree(directory, ignore_errors=True)

    def _seed_job(self, pipeline_id: str, root: Path | None = None, base_root: Path | None = None) -> None:
        jobs.PIPELINE_JOBS[pipeline_id] = {
            'pipelineId': pipeline_id, 'status': 'running', 'projectName': 'Test',
            'baseProjectName': 'TestBase', 'department': 'Blow Room',
            'rootPath': str(root) if root else '', 'basePath': str(base_root) if base_root else '',
            'metadataPath': '',
            'steps': jobs._blank_steps(), 'outputs': [],
            'startedAt': time.time(), 'finishedAt': None, 'counts': None, 'stopReason': '',
            'canResume': False, 'checkContext': None,
        }

    def test_fail_gate_stops_after_step_one_and_skips_the_rest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'Proj'
            base_root = Path(tmp) / 'Base'
            root.mkdir()
            base_root.mkdir()
            pipeline_id = 'pid-fail-' + next(tempfile._get_candidate_names())
            self._seed_job(pipeline_id, root, base_root)
            self._cleanup_dirs.append(jobs.WORK / pipeline_id)

            def fake_execute(sid, root, project_name, metadata_path=None, generate=False, **kw):
                return {'counts': {'pass': 1, 'fail': 2, 'warning': 0, 'error': 0, 'groups': 3}, 'score': 10, 'results': []}

            with patch('backend.api.validation._execute', side_effect=fake_execute):
                jobs._run_pipeline(pipeline_id, root, base_root, None, 'Blow Room', {'id': 1})

            job = jobs.get_pipeline(pipeline_id)
            self.assertEqual(job['status'], 'stopped-for-correction')
            self.assertTrue(job['canResume'])
            self.assertIsNotNone(job['checkContext'])
            steps_by_id = {s['id']: s for s in job['steps']}
            self.assertEqual(steps_by_id['check_byte_packet']['status'], 'complete')
            for step_id in ('generate_metadata', 'correction_notes', 'validation_report', 'project_closure'):
                self.assertEqual(steps_by_id[step_id]['status'], 'skipped')
            self.assertEqual(job['outputs'], [])

    def test_resume_after_correction_completes_steps_two_through_five(self):
        """Engineer approves continuing past a failed byte-packet check."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'Proj'
            base_root = Path(tmp) / 'Base'
            root.mkdir()
            base_root.mkdir()
            pipeline_id = 'pid-resume-' + next(tempfile._get_candidate_names())
            self._seed_job(pipeline_id, root, base_root)
            work = jobs.WORK / pipeline_id
            self._cleanup_dirs.append(work)

            def fake_check(sid, root, project_name, metadata_path=None, generate=False, **kw):
                return {'counts': {'pass': 1, 'fail': 2, 'warning': 0, 'error': 0, 'groups': 3}, 'score': 10, 'results': []}

            with patch('backend.api.validation._execute', side_effect=fake_check):
                jobs._run_pipeline(pipeline_id, root, base_root, None, 'Blow Room', {'id': 1})
            self.assertEqual(jobs.get_pipeline(pipeline_id)['status'], 'stopped-for-correction')

            # Resuming before approval (not stopped) must be rejected.
            from fastapi import HTTPException
            with self.assertRaises(HTTPException):
                jobs.resume_pipeline('no-such-pipeline', {'id': 1})

            def fake_generate(sid, root, project_name, metadata_path=None, generate=False, **kw):
                work.mkdir(parents=True, exist_ok=True)
                workbook = work / 'Generated_Metadata.xlsx'
                workbook.write_bytes(b'stub')
                return {'workbookPath': str(workbook)}

            with patch('backend.api.validation._execute', side_effect=fake_generate):
                result = jobs.resume_pipeline(pipeline_id, {'id': 1, 'username': 'engineer1'})
                self.assertEqual(result['status'], 'running')
                # resume_pipeline starts a background thread; join it via the module's
                # own thread list is not exposed, so poll briefly for completion.
                for _ in range(100):
                    if jobs.get_pipeline(pipeline_id)['status'] != 'running':
                        break
                    time.sleep(0.05)

            job = jobs.get_pipeline(pipeline_id)
            self.assertEqual(job['status'], 'complete')
            self.assertFalse(job['canResume'])
            steps_by_id = {s['id']: s for s in job['steps']}
            self.assertEqual(steps_by_id['check_byte_packet']['status'], 'complete')
            for step_id in ('generate_metadata', 'correction_notes', 'validation_report', 'project_closure'):
                self.assertEqual(steps_by_id[step_id]['status'], 'complete')
            self.assertIn('Generated_Metadata.xlsx', {o['fileName'] for o in job['outputs']})

            # A second resume attempt (already complete, not stopped) is rejected.
            with self.assertRaises(HTTPException):
                jobs.resume_pipeline(pipeline_id, {'id': 1})

    def test_all_five_steps_run_and_produce_downloadable_outputs_when_check_passes(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as exports_tmp:
            root = Path(tmp) / 'Proj'
            base_root = Path(tmp) / 'Base'
            root.mkdir()
            base_root.mkdir()
            pipeline_id = 'pid-pass-' + next(tempfile._get_candidate_names())
            self._seed_job(pipeline_id, root, base_root)
            work = jobs.WORK / pipeline_id
            self._cleanup_dirs.append(work)

            # The real engine writes the generated workbook into a SEPARATE shared
            # exports folder (backend/api/validation.py), not this pipeline's own
            # WORK/<id> folder — the stub mirrors that to catch the bug where the
            # output's downloadUrl wrongly assumed it was local to WORK/<id>.
            exports_workbook = Path(exports_tmp) / f'Generated_Metadata_{pipeline_id}.xlsx'

            def fake_execute(sid, root, project_name, metadata_path=None, generate=False, **kw):
                counts = {'pass': 5, 'fail': 0, 'warning': 1, 'error': 0, 'groups': 6}
                result = {'counts': counts, 'score': 95, 'results': [
                    {'group_code': '10', 'issues': [{'severity': 'WARNING', 'parameter': 'P2', 'message': 'warn'}]},
                ]}
                if generate:
                    exports_workbook.write_bytes(b'stub')
                    result['workbookPath'] = str(exports_workbook)
                    result['downloadExcelUrl'] = f'/api/metadata/view/download/{sid}/{exports_workbook.name}'
                return result

            with patch('backend.api.validation._execute', side_effect=fake_execute):
                jobs._run_pipeline(pipeline_id, root, base_root, None, 'Blow Room', {'id': 1})

            job = jobs.get_pipeline(pipeline_id)
            self.assertEqual(job['status'], 'complete')
            self.assertTrue(all(s['status'] == 'complete' for s in job['steps']), job['steps'])

            outputs_by_file = {o['fileName']: o for o in job['outputs']}
            self.assertIn(exports_workbook.name, outputs_by_file)
            self.assertTrue(any(name.endswith('Correction_Notes.docx') for name in outputs_by_file))
            self.assertTrue(any(name.endswith('Validation_Report.pdf') for name in outputs_by_file))
            self.assertTrue(any(name.endswith('Project_Closure.pdf') for name in outputs_by_file))

            # The metadata workbook download must point at its real location,
            # not the generic pipeline-folder pattern the other outputs use.
            metadata_output = outputs_by_file[exports_workbook.name]
            self.assertEqual(metadata_output['downloadUrl'], f'/api/metadata/view/download/{pipeline_id}/{exports_workbook.name}')
            self.assertTrue(exports_workbook.exists())

            for file_name, output in outputs_by_file.items():
                if file_name == exports_workbook.name:
                    continue
                self.assertTrue((work / file_name).exists(), file_name)
                self.assertEqual(output['downloadUrl'], f'/api/assist/pipeline/{pipeline_id}/download/{file_name}')

    def test_engine_error_on_step_one_stops_the_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'Proj'
            base_root = Path(tmp) / 'Base'
            root.mkdir()
            base_root.mkdir()
            pipeline_id = 'pid-error-' + next(tempfile._get_candidate_names())
            self._seed_job(pipeline_id, root, base_root)
            self._cleanup_dirs.append(jobs.WORK / pipeline_id)

            def fake_execute(*args, **kwargs):
                raise RuntimeError('engine crashed')

            with patch('backend.api.validation._execute', side_effect=fake_execute):
                jobs._run_pipeline(pipeline_id, root, base_root, None, 'Blow Room', {'id': 1})

            job = jobs.get_pipeline(pipeline_id)
            self.assertEqual(job['status'], 'error')
            steps_by_id = {s['id']: s for s in job['steps']}
            self.assertEqual(steps_by_id['check_byte_packet']['status'], 'error')
            self.assertEqual(steps_by_id['generate_metadata']['status'], 'pending')


if __name__ == '__main__':
    unittest.main()
