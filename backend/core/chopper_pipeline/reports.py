"""Single-project report generators for the Chopper Task Pipeline.

Correction Notes / Validation Report / Project Closure Report are rendered
directly from one project's byte-packet check + metadata generation result
(no second "developed" project is needed, unlike MatchView's two-project
correction note in correction_note_export.py). Visual conventions — page
margins, heading colors, the cover-page story builder — follow the existing
engineering report style in correction_note_export.py and report_cover.py.

Each function writes to *path* and raises on failure; callers (jobs.py)
decide how to record that as step status.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

_BRAND_BLUE = (0x1D, 0x4E, 0xD8)
_FAIL_RED = (0xDC, 0x26, 0x26)
_WARN_AMBER = (0xD9, 0x77, 0x06)


def _issues_by_severity(ctx: dict, severity: str, limit: int = 100) -> list[dict]:
    return [i for i in (ctx.get('issues') or []) if str(i.get('severity') or '').upper() == severity][:limit]


def _overall_result(ctx: dict) -> str:
    counts = ctx.get('counts') or {}
    return 'PASS' if int(counts.get('fail', 0)) == 0 and int(counts.get('error', 0)) == 0 else 'FAIL'


# ---------------------------------------------------------------------------
# Step 3 — Correction Notes (.docx)
# ---------------------------------------------------------------------------

def write_correction_notes_docx(path: Path, ctx: dict) -> None:
    """List every FAIL/WARNING byte-packet issue that needs correction."""
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor

    fails = _issues_by_severity(ctx, 'FAIL')
    warnings = _issues_by_severity(ctx, 'WARNING')

    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = Inches(0.65)
    sec.bottom_margin = Inches(0.6)
    sec.left_margin = Inches(0.65)
    sec.right_margin = Inches(0.65)

    title = doc.add_paragraph()
    run = title.add_run('Correction Notes')
    run.bold = True
    run.font.size = Pt(18)
    run.font.color.rgb = RGBColor(*_BRAND_BLUE)

    meta_rows = [
        ('Project', ctx.get('projectName', '')),
        ('Machine / Department', ctx.get('department', '')),
        ('Session ID', ctx.get('sessionId', '')),
        ('Date', ctx.get('date', '')),
        ('Engine', f"uSOPp.ai Packet Validator v{ctx.get('engineVersion', '1.71')}"),
    ]
    table = doc.add_table(rows=len(meta_rows), cols=2)
    table.style = 'Table Grid'
    for idx, (key, value) in enumerate(meta_rows):
        table.cell(idx, 0).text = key
        table.cell(idx, 1).text = str(value)

    doc.add_paragraph()
    summary = doc.add_paragraph()
    summary_run = summary.add_run(
        f'{len(fails)} item(s) must be corrected before this project can be released; '
        f'{len(warnings)} warning(s) are recorded for engineer review.'
    )
    summary_run.italic = True

    def _section(label: str, items: list[dict], color: tuple[int, int, int]) -> None:
        if not items:
            return
        heading = doc.add_paragraph()
        heading_run = heading.add_run(label)
        heading_run.bold = True
        heading_run.font.size = Pt(13)
        heading_run.font.color.rgb = RGBColor(*color)

        tbl = doc.add_table(rows=1, cols=4)
        tbl.style = 'Table Grid'
        for cell, text in zip(tbl.rows[0].cells, ['Group', 'Parameter', 'Issue', 'Location']):
            cell.text = text
            for para in cell.paragraphs:
                for cell_run in para.runs:
                    cell_run.bold = True
        for item in items:
            row = tbl.add_row().cells
            row[0].text = str(item.get('groupCode', ''))
            row[1].text = str(item.get('parameter', ''))
            row[2].text = str(item.get('message', ''))
            row[3].text = str(item.get('location', ''))
        doc.add_paragraph()

    _section('Required Corrections (FAIL)', fails, _FAIL_RED)
    _section('Warnings (Review Recommended)', warnings, _WARN_AMBER)

    if not fails and not warnings:
        doc.add_paragraph('No corrections required — all byte-packet checks passed.')

    doc.add_paragraph('\nCorrected by: _______________________      Date: ______________')

    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))


# ---------------------------------------------------------------------------
# Step 4 — Validation Report (.pdf)
# ---------------------------------------------------------------------------

def write_validation_report_pdf(path: Path, ctx: dict) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from backend.core.report_cover import cover_pdf_story

    heading = ParagraphStyle('VRHeading', fontName='Helvetica-Bold', fontSize=16,
                              textColor=colors.HexColor('#143759'), spaceAfter=10)
    sub = ParagraphStyle('VRSub', fontName='Helvetica-Bold', fontSize=12,
                          textColor=colors.HexColor('#1d4ed8'), spaceBefore=12, spaceAfter=6)
    body = ParagraphStyle('VRBody', fontName='Helvetica', fontSize=10, leading=14)

    overall = _overall_result(ctx)
    cover = {
        'projectName': ctx.get('projectName', ''),
        'projectId': ctx.get('sessionId', ''),
        'department': ctx.get('department', ''),
        'description': f"Byte-packet validation report generated by the Chopper Task Pipeline "
                       f"(engine v{ctx.get('engineVersion', '1.71')}). Overall result: {overall}.",
        'validatedBy': '',
        'validationDetails': '',
        'approvedBy': '',
        'date': ctx.get('date', ''),
    }
    story = cover_pdf_story(cover, 'Validation Report', compact=True)

    counts = ctx.get('counts') or {}
    story.append(Paragraph('Result Summary', heading))
    metric_rows = [
        ['Pass', 'Fail', 'Warning', 'Error', 'Groups'],
        [str(counts.get('pass', 0)), str(counts.get('fail', 0)), str(counts.get('warning', 0)),
         str(counts.get('error', 0)), str(counts.get('groups', 0))],
    ]
    metric_table = Table(metric_rows, colWidths=[90] * 5, hAlign='LEFT')
    metric_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#edf3f8')),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cbd5e1')),
    ]))
    story += [metric_table, Spacer(1, 14)]
    story.append(Paragraph(f'Overall result: <b>{overall}</b>', body))
    if ctx.get('score') is not None:
        story.append(Paragraph(f"Score: {ctx['score']}", body))
    story.append(Spacer(1, 10))

    def _issue_table(label: str, items: list[dict]) -> None:
        if not items:
            return
        story.append(Paragraph(label, sub))
        rows = [['Group', 'Parameter', 'Issue', 'Location']]
        for item in items:
            rows.append([
                str(item.get('groupCode', '')), str(item.get('parameter', '')),
                Paragraph(str(item.get('message', '')), body), str(item.get('location', '')),
            ])
        tbl = Table(rows, colWidths=[55, 90, 230, 90], hAlign='LEFT')
        tbl.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#edf3f8')),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cbd5e1')),
            ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ]))
        story.extend([tbl, Spacer(1, 10)])

    _issue_table('Failures', _issues_by_severity(ctx, 'FAIL', 40))
    _issue_table('Warnings', _issues_by_severity(ctx, 'WARNING', 20))

    if ctx.get('metadataGenerated'):
        story.append(Paragraph('Generated Metadata Workbook', sub))
        story.append(Paragraph(str(ctx.get('metadataWorkbookName', '')), body))

    path.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
                       topMargin=18 * mm, bottomMargin=18 * mm).build(story)


# ---------------------------------------------------------------------------
# Step 5 — Project Closure Report (.pdf)
# ---------------------------------------------------------------------------

def write_project_closure_pdf(path: Path, ctx: dict) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from backend.core.report_cover import cover_pdf_story

    heading = ParagraphStyle('PCHeading', fontName='Helvetica-Bold', fontSize=16,
                              textColor=colors.HexColor('#143759'), spaceAfter=10)
    body = ParagraphStyle('PCBody', fontName='Helvetica', fontSize=10, leading=16)

    overall = _overall_result(ctx)
    counts = ctx.get('counts') or {}
    cover = {
        'projectName': ctx.get('projectName', ''),
        'projectId': ctx.get('sessionId', ''),
        'department': ctx.get('department', ''),
        'description': 'Project closure summary generated by the Chopper Task Pipeline.',
        'validatedBy': '',
        'validationDetails': (
            f"Byte-packet validation: {overall} "
            f"({counts.get('pass', 0)} pass / {counts.get('fail', 0)} fail / {counts.get('warning', 0)} warning)."
        ),
        'approvedBy': '',
        'date': ctx.get('date', ''),
    }
    story = cover_pdf_story(cover, 'Project Closure Report', compact=True)

    story.append(Paragraph('Pipeline Deliverables', heading))
    rows = [['Step', 'Output file', 'Status']]
    for output in ctx.get('outputs') or []:
        rows.append([output.get('stepTitle', ''), output.get('fileName', ''), output.get('status', 'Ready')])
    if len(rows) > 1:
        tbl = Table(rows, colWidths=[160, 220, 80], hAlign='LEFT')
        tbl.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#edf3f8')),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cbd5e1')),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
        ]))
        story.extend([tbl, Spacer(1, 14)])

    story.append(Paragraph('Sign-off', heading))
    story.append(Paragraph('Validated by: _______________________      Date: ______________', body))
    story.append(Spacer(1, 8))
    story.append(Paragraph('Approved by: _______________________      Date: ______________', body))

    path.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
                       topMargin=18 * mm, bottomMargin=18 * mm).build(story)
