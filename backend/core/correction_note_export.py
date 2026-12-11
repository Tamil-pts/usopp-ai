"""Software Correction Note PDF & Word (.docx) export matching SOP_MEC_CL_015."""
from __future__ import annotations

from datetime import datetime
from html import escape
from io import BytesIO
from pathlib import Path
import re
from typing import Any

from backend.core.compare_exports import (
    _display,
    _hardware_blocks,
    _ladder_report_panels,
    _report_blocks,
    _summary_values,
    split_change_lines,
)
from backend.core.compare_screen_notes import (
    notes as screen_notes,
    views as screen_views,
)

# Colors for line-level logic diff highlighting
_AMBER_BG = '#fef3c7'
_AMBER_BORDER = '#d97706'
_GREEN_BG = '#dcfce7'
_GREEN_BORDER = '#16a34a'
_RED_BG = '#fee2e2'
_RED_BORDER = '#dc2626'
_CTX_BG = '#f8fafc'


def _short_name(path_str: str) -> str:
    name = str(path_str or '').replace('\\', '/').split('/')[-1]
    for ext in ('.vcc', '.vc4', '.bmk', '.ld', '.st', '.c', '.h', '.ab', '.xml', '.iom', '.pkg', '.lby'):
        if name.lower().endswith(ext):
            return name[: -len(ext)]
    return name or str(path_str or 'Item')


def _correction_diffs(result: dict) -> list[dict]:
    """Return all changed diffs for Software Correction Note, including added/removed screens & subroutines."""
    states = {'added', 'removed', 'modified'}
    return [
        d for d in (result.get('diffs') or [])
        if d.get('status') in states
        and d.get('category') in {'logic', 'screen', 'hardware', 'config'}
        and not str(d.get('path', '')).casefold().endswith('.pkg')
    ]


def _auto_correction_items(result: dict) -> list[str]:
    items: list[str] = []
    seen: set[str] = set()
    for diff in _correction_diffs(result):
        cat = diff.get('category', '')
        status = str(diff.get('status') or 'modified').lower()
        name = _short_name(diff.get('path', ''))
        verb = {'added': 'Added', 'removed': 'Removed', 'modified': 'Modified'}.get(status, 'Updated')
        if cat == 'screen':
            label = f"{verb} HMI / Screen: {name}"
        elif cat == 'logic':
            label = f"{verb} PLC subroutine / logic: {name}"
        elif cat == 'hardware':
            label = f"{verb} hardware / I/O mapping: {name}"
        else:
            label = f"{verb} configuration: {name}"
        if label not in seen:
            seen.add(label)
            items.append(label)
    if not items:
        items.append('No differences detected between Base and Developed projects.')
    return items[:20]


def _default_metadata(result: dict, meta: dict | None = None) -> dict[str, Any]:
    meta = dict(meta or {})
    base_name, developed_name, summary = _summary_values(result)
    projects = result.get('projects') or {}
    dev_info = projects.get('developed') or projects.get('base') or {}
    cover = result.get('reportCover') or {}

    auto_items = _auto_correction_items(result)
    default_desc = '\n'.join(f'{i}. {text}' for i, text in enumerate(auto_items[:12], start=1))

    return {
        'version': str(meta.get('version') or '001').strip(),
        'checklistNo': str(meta.get('checklistNo') or 'SOP_MEC_CL_015').strip(),
        'machineModel': str(
            meta.get('machineModel')
            or dev_info.get('machine_department')
            or cover.get('projectName')
            or result.get('projectName')
            or developed_name
            or 'Machine'
        ).strip(),
        'system': str(meta.get('system') or dev_info.get('plc_type') or 'B&R').strip(),
        'baseVersion': str(meta.get('baseVersion') or base_name or 'Base').strip(),
        'modifiedVersion': str(meta.get('modifiedVersion') or developed_name or 'Developed').strip(),
        'defectNumber': str(meta.get('defectNumber') or '-').strip(),
        'correctionDescription': str(meta.get('correctionDescription') or default_desc).strip(),
        'developedBy': str(meta.get('developedBy') or cover.get('validatedBy') or 'Engineer').strip(),
        'developedDate': str(meta.get('developedDate') or datetime.now().strftime('%d/%m/%Y')).strip(),
        'background': str(
            meta.get('background')
            or f"Software comparison between {base_name} and {developed_name} identified {summary.get('modified', 0)} modified, {summary.get('added', 0)} added, and {summary.get('removed', 0)} removed item(s)."
        ).strip(),
        'objective': str(
            meta.get('objective')
            or f"Document all HMI / Screen, configuration, I/O mapping, and PLC program updates from {base_name} to {developed_name}."
        ).strip(),
        'introduction': str(
            meta.get('introduction')
            or f"Updates prepared and verified in MatchView for {developed_name}."
        ).strip(),
    }


def _strip_hardware_noise(text: Any) -> str:
    """Remove internal tree Order and Mapped channels lines that are not real hardware changes."""
    if not text:
        return ''
    kept = [
        line for line in str(text).splitlines()
        if not re.match(r'^\s*(Order|Mapped channels)\s*:', line, re.I)
    ]
    return '\n'.join(kept).strip()


def _filtered_hardware_rows(hw_blocks: list[dict]) -> list[dict]:
    filtered: list[dict] = []
    for block in hw_blocks:
        for r in block.get('rows', []):
            if r.get('state') == 'unchanged':
                continue
            b_clean = _strip_hardware_noise(r.get('base'))
            d_clean = _strip_hardware_noise(r.get('developed'))
            if b_clean == d_clean:
                continue
            filtered.append({**r, 'base': b_clean or '-', 'developed': d_clean or '-'})
    return filtered


def _extract_logic_lines(diff: dict, limit: int = 80) -> tuple[list[dict], list[dict], dict[str, int]]:
    """Return (before_entries, after_entries, counts) where each entry is {'text': str, 'state': 'modified'|'added'|'removed'|'unchanged'}."""
    source_rows = diff.get('source_rows') or []
    counts = {'added': 0, 'removed': 0, 'modified': 0}
    if source_rows:
        from python_engine.source_compare import source_windows
        spans = [(0, len(source_rows))] if diff.get('status') == 'unchanged' else source_windows(source_rows, 4)
        before_entries: list[dict] = []
        after_entries: list[dict] = []
        for r in source_rows:
            st = r.get('status')
            if st in counts:
                counts[st] += 1
        for start, end in spans:
            for r in source_rows[start:end]:
                st = str(r.get('status') or 'unchanged')
                bl = f"L{r['base_line']} " if r.get('base_line') else ''
                nl = f"L{r['new_line']} " if r.get('new_line') else ''
                if r.get('base') is not None:
                    b_state = 'removed' if st == 'removed' else 'modified' if st == 'modified' else 'unchanged'
                    before_entries.append({'text': f"{bl}{r.get('base', '')}", 'state': b_state})
                if r.get('new') is not None:
                    a_state = 'added' if st == 'added' else 'modified' if st == 'modified' else 'unchanged'
                    after_entries.append({'text': f"{nl}{r.get('new', '')}", 'state': a_state})
        return before_entries[:limit], after_entries[:limit], counts

    # Fallback to hunks or removed_lines/added_lines
    before_entries = []
    after_entries = []
    for hunk in (diff.get('hunks') or []):
        for src in (hunk.get('lines') or []):
            kind = str(src.get('t') or 'ctx')
            txt = str(src.get('text') or '')
            if kind in {'ctx', 'del'}:
                st = 'removed' if kind == 'del' else 'unchanged'
                if st == 'removed':
                    counts['removed'] += 1
                bl = f"L{src.get('bl')} " if src.get('bl') is not None else ''
                before_entries.append({'text': f'{bl}{txt}', 'state': st})
            if kind in {'ctx', 'add'}:
                st = 'added' if kind == 'add' else 'unchanged'
                if st == 'added':
                    counts['added'] += 1
                nl = f"L{src.get('nl')} " if src.get('nl') is not None else ''
                after_entries.append({'text': f'{nl}{txt}', 'state': st})
    if before_entries or after_entries:
        return before_entries[:limit], after_entries[:limit], counts

    for val in (diff.get('removed_lines') or []):
        counts['removed'] += 1
        before_entries.append({'text': str(val), 'state': 'removed'})
    for val in (diff.get('added_lines') or []):
        counts['added'] += 1
        after_entries.append({'text': str(val), 'state': 'added'})
    if before_entries or after_entries:
        return before_entries[:limit], after_entries[:limit], counts

    b_raw, a_raw = split_change_lines(diff, limit=limit)
    return (
        [{'text': line, 'state': 'unchanged'} for line in b_raw],
        [{'text': line, 'state': 'unchanged'} for line in a_raw],
        counts,
    )


def _subroutine_summary_text(diff: dict, counts: dict[str, int]) -> str:
    status = str(diff.get('status') or 'modified').title()
    parts = [f"Status: {status}"]
    delta = []
    if counts['modified']:
        delta.append(f"{counts['modified']} modified")
    if counts['added']:
        delta.append(f"{counts['added']} added")
    if counts['removed']:
        delta.append(f"{counts['removed']} removed")
    if delta:
        parts.append('Line changes: ' + ', '.join(delta))
    elif diff.get('diff_note'):
        parts.append(str(diff['diff_note']))
    return ' | '.join(parts)


def _screen_description_html(screen_name: str, status: str, notes_list: list[dict]) -> str:
    if status == 'added':
        return escape(f'Added {screen_name} screen')
    if status == 'removed':
        return escape(f'Removed {screen_name} screen')
    prop_summaries = []
    for n in notes_list[:5]:
        changed_props = []
        for r in (n.get('rows') or [])[:4]:
            lbl = str(r.get('label') or '').strip()
            b_val = _display(r.get('base'), '-')
            d_val = _display(r.get('developed'), '-')
            changed_props.append(f'{lbl}: {b_val} -> {d_val}')
        if changed_props:
            prop_summaries.append(f"[{n['marker']}] <b>{escape(n['name'])}</b> — {escape('; '.join(changed_props))}")
        else:
            prop_summaries.append(f"[{n['marker']}] <b>{escape(n['name'])}</b> ({escape(n.get('summary') or 'Modified')})")
    if prop_summaries:
        return f"Modified {escape(screen_name)}<br/>" + '<br/>'.join(prop_summaries)
    return escape(f'Modified {screen_name}')


def export_correction_note_pdf(result: dict, path: Path, logo: Path | None, meta: dict | None = None):
    """Render a Portrait A4 Software Correction Note PDF matching SOP_MEC_CL_015."""
    from PIL import Image as PillowImage
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.platypus import (
        Image as ReportImage,
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )
    from svglib.svglib import svg2rlg

    info = _default_metadata(result, meta)
    page_size = A4
    blue_hex = '#1d4ed8'
    dark_hex = '#111827'
    border_hex = '#374151'
    red_hex = '#dc2626'

    class CorrectionCanvas(Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._states = []

        def showPage(self):
            self._states.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._states)
            for state in self._states:
                self.__dict__.update(state)
                self._decorate(total)
                super().showPage()
            super().save()

        def _decorate(self, total: int):
            width, height = page_size
            self.saveState()
            title = 'Software Correction Note'
            self.setFillColor(colors.HexColor(dark_hex))
            self.setFont('Helvetica-Bold', 14)
            self.drawCentredString(width / 2, height - 16 * mm, title)
            tw = self.stringWidth(title, 'Helvetica-Bold', 14)
            self.setStrokeColor(colors.HexColor(dark_hex))
            self.setLineWidth(1.0)
            self.line((width - tw) / 2, height - 17.2 * mm, (width + tw) / 2, height - 17.2 * mm)

            self.setFont('Helvetica', 9)
            self.setFillColor(colors.HexColor(dark_hex))
            self.drawString(16 * mm, height - 22 * mm, f"Version : {info['version']}")
            self.setFillColor(colors.HexColor(blue_hex))
            self.setFont('Helvetica', 9.5)
            self.drawString(16 * mm, height - 28 * mm, f"Check List No : {info['checklistNo']}")

            if logo and logo.exists():
                self.drawImage(
                    str(logo),
                    width - 42 * mm,
                    height - 27 * mm,
                    width=26 * mm,
                    height=13 * mm,
                    preserveAspectRatio=True,
                    anchor='ne',
                    mask='auto',
                )

            self.setFillColor(colors.HexColor(dark_hex))
            self.setFont('Helvetica', 8.5)
            self.drawRightString(width - 16 * mm, 12 * mm, f'Page {self._pageNumber} of {total}')
            self.restoreState()

    styles = getSampleStyleSheet()
    body = ParagraphStyle('scn_body', parent=styles['BodyText'], fontName='Helvetica', fontSize=9, leading=12.5, textColor=colors.HexColor(dark_hex))
    body_bold = ParagraphStyle('scn_bold', parent=body, fontName='Helvetica-Bold')
    blue_heading = ParagraphStyle('scn_blue', parent=body_bold, fontSize=10, leading=14, textColor=colors.HexColor(blue_hex), spaceBefore=6, spaceAfter=2)
    section_head = ParagraphStyle('scn_sec', parent=styles['Heading2'], fontName='Helvetica-Bold', fontSize=11, leading=14, textColor=colors.HexColor(dark_hex), spaceBefore=2, spaceAfter=2)
    corr_subhead = ParagraphStyle('scn_sub', parent=body_bold, fontSize=9.5, leading=13, spaceBefore=0, spaceAfter=4)
    fig_caption = ParagraphStyle('scn_fig', parent=body, fontName='Helvetica-Oblique', fontSize=8.5, leading=11, alignment=1, spaceBefore=3, spaceAfter=6)
    code_style = ParagraphStyle('scn_code', parent=styles['BodyText'], fontName='Courier', fontSize=6.8, leading=8.8, textColor=colors.HexColor('#111827'), wordWrap='CJK')
    small_style = ParagraphStyle('scn_small', parent=body, fontSize=8, leading=10.5)

    def safe(value: Any) -> str:
        return escape(_display(value, '-')).replace('\n', '<br/>')

    doc = SimpleDocTemplate(
        str(path),
        pagesize=page_size,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=33 * mm,
        bottomMargin=18 * mm,
    )
    story: list[Any] = []

    # ── PAGE 1: Cover / Metadata Table ──
    meta_rows = [
        ('Machine/Model', info['machineModel']),
        ('System', info['system']),
        ('Base Version No.', info['baseVersion']),
        ('Modified Version No.', info['modifiedVersion']),
        ('Defect number (Only for defects)', info['defectNumber']),
        ('Correction Description', info['correctionDescription']),
        ('Developed by', info['developedBy']),
        ('Developed Date', info['developedDate']),
    ]
    cover_table = Table(
        [[Paragraph(escape(k), body), Paragraph(':', body), Paragraph(safe(v), body)] for k, v in meta_rows],
        colWidths=[42 * mm, 5 * mm, doc.width - 47 * mm],
        style=TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 2),
            ('RIGHTPADDING', (0, 0), (-1, -1), 2),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ]),
    )
    story.extend([cover_table, Spacer(1, 10)])
    story.append(Paragraph(f"<font color='{blue_hex}'><b>Background of software correction:</b></font> {safe(info['background'])}", body))
    story.append(Spacer(1, 6))
    story.append(Paragraph('<b>Objective of work done:</b>', blue_heading))
    story.append(Spacer(1, 4))
    story.append(Paragraph(f"<font color='{blue_hex}'><b>Introduction:</b></font> {safe(info['introduction'])}", body))
    story.append(Spacer(1, 4))
    story.append(Paragraph(safe(info['objective']), body))

    all_diffs = _correction_diffs(result)
    software_diffs = [d for d in all_diffs if d.get('category') == 'screen']
    plc_diffs = [d for d in all_diffs if d.get('category') != 'screen']

    # ── SECTION 1: HMI / SCREEN ──
    for idx, diff in enumerate(software_diffs, start=1):
        story.append(PageBreak())
        story.append(Paragraph('HMI / SCREEN:', section_head))
        story.append(Paragraph(f'<u>Correction - {idx:02d}</u>', corr_subhead))

        screen_name = _short_name(diff.get('path', ''))
        status = str(diff.get('status') or 'modified').lower()
        blocks = _report_blocks(diff)
        notes_list, markers = screen_notes(diff, blocks, idx)
        desc_html = _screen_description_html(screen_name, status, notes_list)

        views_list = screen_views(diff, {'show_names': True, 'views': ['visible']}, markers)
        previews = views_list[0]['previews'] if views_list else {}

        def _render_side(side: str) -> list[Any]:
            label_p = Paragraph(f"<b>{'Before' if side == 'base' else 'After'}</b>", body_bold)
            img_bytes = previews.get(side)
            if img_bytes:
                with PillowImage.open(BytesIO(img_bytes)) as im:
                    w, h = im.size
                max_w = doc.width - 10 * mm
                max_h = 74 * mm if notes_list else 85 * mm
                factor = min(max_w / max(w, 1), max_h / max(h, 1))
                return [label_p, Spacer(1, 3), ReportImage(BytesIO(img_bytes), width=w * factor, height=h * factor)]
            if (side == 'base' and status == 'added') or (side == 'developed' and status == 'removed'):
                return [label_p, Spacer(1, 14), Paragraph('&nbsp;&nbsp;&nbsp;&nbsp;-', body), Spacer(1, 14)]
            summary_lines = [f"[{n['marker']}] {escape(n['name'])}: {escape(n['summary'])}" for n in notes_list[:8]]
            if not summary_lines:
                summary_lines.append('Configuration / resource updated.')
            return [label_p, Spacer(1, 4), Paragraph('<br/>'.join(summary_lines), small_style)]

        sw_table = Table(
            [
                [
                    Paragraph(f'<b>Screen name and screen number</b><br/>{escape(screen_name)}', body),
                    Paragraph(f'<b>Correction description</b><br/>{desc_html}', body),
                ],
                [_render_side('base'), ''],
                [_render_side('developed'), ''],
            ],
            colWidths=[doc.width * 0.42, doc.width * 0.58],
            style=TableStyle([
                ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor(border_hex)),
                ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor(border_hex)),
                ('SPAN', (0, 1), (1, 1)),
                ('SPAN', (0, 2), (1, 2)),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('LEFTPADDING', (0, 0), (-1, -1), 6),
                ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                ('TOPPADDING', (0, 0), (-1, -1), 5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ]),
        )
        story.append(sw_table)

        prop_rows: list[list[Any]] = []
        for n in notes_list:
            ctrl_label = f"[{n['marker']}] {n['name']}"
            for r_idx, r in enumerate(n.get('rows') or []):
                prop_rows.append([
                    Paragraph(escape(ctrl_label if r_idx == 0 else ''), small_style),
                    Paragraph(escape(str(r.get('label') or '')), small_style),
                    Paragraph(safe(r.get('base')), small_style),
                    Paragraph(safe(r.get('developed')), small_style),
                ])
        if prop_rows:
            story.append(Spacer(1, 5))
            prop_table = Table(
                [
                    [
                        Paragraph('<b>Control / Widget</b>', small_style),
                        Paragraph('<b>Property Changed</b>', small_style),
                        Paragraph('<b>Before</b>', small_style),
                        Paragraph('<b>After</b>', small_style),
                    ],
                    *prop_rows[:35],
                ],
                colWidths=[doc.width * 0.24, doc.width * 0.24, doc.width * 0.26, doc.width * 0.26],
                repeatRows=1,
                splitByRow=1,
                style=TableStyle([
                    ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor(border_hex)),
                    ('INNERGRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#cbd5e1')),
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f1f5f9')),
                    ('BACKGROUND', (2, 1), (2, -1), colors.HexColor('#fef2f2')),
                    ('BACKGROUND', (3, 1), (3, -1), colors.HexColor('#f0fdf4')),
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ('PADDING', (0, 0), (-1, -1), 4),
                ]),
            )
            story.append(prop_table)

    # ── SECTION 2: PLC Program & Hardware / Config ──
    hw_rows = _filtered_hardware_rows(_hardware_blocks(result))
    if plc_diffs or hw_rows:
        story.append(PageBreak())
        story.append(Paragraph('PLC Program', ParagraphStyle('scn_plc_h', parent=section_head, fontSize=12)))
        story.append(Paragraph('<b>Note:</b> Comments should be clearly mentioned in software and it should be captured in snapshot along with Line number / Network number', small_style))
        story.append(Spacer(1, 3))
        story.append(Paragraph('<u>Comment format for modified Network / Code -</u>', body))
        story.append(Spacer(1, 3))
        story.append(Paragraph(
            f"<font size='7.5'>Highlight legend: "
            f"<font backColor='{_AMBER_BG}'>&nbsp;Modified (Amber)&nbsp;</font> &nbsp; "
            f"<font backColor='{_GREEN_BG}'>&nbsp;Added (Green)&nbsp;</font> &nbsp; "
            f"<font backColor='{_RED_BG}'>&nbsp;Removed (Red)&nbsp;</font></font>",
            small_style,
        ))
        story.append(Spacer(1, 6))

        def _highlighted_code_table(entries: list[dict], is_after: bool) -> Table:
            rows = []
            style_cmds = [
                ('BOX', (0, 0), (-1, -1), 1.0 if is_after else 0.75, colors.HexColor(red_hex if is_after else border_hex)),
                ('LEFTPADDING', (0, 0), (-1, -1), 5),
                ('RIGHTPADDING', (0, 0), (-1, -1), 5),
                ('TOPPADDING', (0, 0), (-1, -1), 1.5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 1.5),
            ]
            if not entries:
                entries = [{'text': '-', 'state': 'unchanged'}]
            for idx_row, item in enumerate(entries):
                txt = escape(item['text']).replace(' ', '&#160;')
                rows.append([Paragraph(txt, code_style)])
                st = item['state']
                if st == 'modified':
                    style_cmds.append(('BACKGROUND', (0, idx_row), (0, idx_row), colors.HexColor(_AMBER_BG)))
                    style_cmds.append(('LINEBEFORE', (0, idx_row), (0, idx_row), 2.5, colors.HexColor(_AMBER_BORDER)))
                elif st == 'added':
                    style_cmds.append(('BACKGROUND', (0, idx_row), (0, idx_row), colors.HexColor(_GREEN_BG)))
                    style_cmds.append(('LINEBEFORE', (0, idx_row), (0, idx_row), 2.5, colors.HexColor(_GREEN_BORDER)))
                elif st == 'removed':
                    style_cmds.append(('BACKGROUND', (0, idx_row), (0, idx_row), colors.HexColor(_RED_BG)))
                    style_cmds.append(('LINEBEFORE', (0, idx_row), (0, idx_row), 2.5, colors.HexColor(_RED_BORDER)))
                else:
                    style_cmds.append(('BACKGROUND', (0, idx_row), (0, idx_row), colors.HexColor(_CTX_BG)))
            return Table(rows, colWidths=[doc.width], splitByRow=1, style=TableStyle(style_cmds))

        for p_idx, diff in enumerate(plc_diffs, start=1):
            if p_idx > 1:
                story.append(Spacer(1, 8))
            file_path = str(diff.get('path') or '')
            sub_name = _short_name(file_path)
            before_entries, after_entries, counts = _extract_logic_lines(diff, limit=70)
            summary_txt = _subroutine_summary_text(diff, counts)

            story.append(Paragraph(f'<b>{p_idx}. {escape(sub_name)}</b> <font size="8" color="#475569">({escape(file_path)})</font>', body_bold))
            story.append(Table(
                [[Paragraph(f'<b>Subroutine Summary:</b> {escape(summary_txt)}', small_style)]],
                colWidths=[doc.width],
                style=TableStyle([
                    ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#eef2ff')),
                    ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#94a3b8')),
                    ('PADDING', (0, 0), (-1, -1), 4),
                ]),
            ))
            story.append(Spacer(1, 4))

            controls = (diff.get('parsed_ladder') or {}).get('controls', [])
            rendered_ladder = False
            for control in controls:
                if control.get('status') == 'unchanged':
                    continue
                rendered_ladder = True
                records, panels = _ladder_report_panels(control)
                for side_key, fig_label in [
                    ('base', 'Fig.1 Screenshot for Before modification Network / Code'),
                    ('new', 'Fig.2 Screenshot for After modification Network / Code'),
                ]:
                    side_panels = panels.get(side_key) or []
                    if side_panels:
                        drawing = svg2rlg(BytesIO(side_panels[0]['svg'].encode('utf-8')))
                        if drawing:
                            factor = min((doc.width - 8 * mm) / max(drawing.width, 1), 85 * mm / max(drawing.height, 1))
                            drawing.scale(factor, factor)
                            drawing.width *= factor
                            drawing.height *= factor
                            box = Table(
                                [[drawing]],
                                colWidths=[doc.width],
                                style=TableStyle([
                                    ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor(red_hex if side_key == 'new' else border_hex)),
                                    ('PADDING', (0, 0), (-1, -1), 4),
                                ]),
                            )
                            story.append(box)
                            story.append(Paragraph(fig_label, fig_caption))
                    else:
                        story.append(Paragraph(f'{fig_label}: - (Not present)', small_style))

            if not rendered_ladder:
                if before_entries or after_entries:
                    story.append(_highlighted_code_table(before_entries, is_after=False))
                    story.append(Paragraph('Fig.1 Screenshot for Before modification Network / Code', fig_caption))
                    story.append(_highlighted_code_table(after_entries, is_after=True))
                    story.append(Paragraph('Fig.2 Screenshot for After modification Network / Code', fig_caption))
                else:
                    for block in _report_blocks(diff)[:3]:
                        rows = [r for r in block.get('rows', []) if r.get('state') != 'unchanged'][:25]
                        if not rows:
                            continue
                        tdata = [[Paragraph('<b>Item / Property</b>', small_style), Paragraph('<b>Before</b>', small_style), Paragraph('<b>After</b>', small_style)]]
                        for r in rows:
                            tdata.append([
                                Paragraph(safe(r.get('label')), small_style),
                                Paragraph(safe(r.get('base')), small_style),
                                Paragraph(safe(r.get('developed')), small_style),
                            ])
                        story.extend([
                            Table(
                                tdata,
                                colWidths=[doc.width * 0.28, doc.width * 0.36, doc.width * 0.36],
                                repeatRows=1,
                                style=TableStyle([
                                    ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor(border_hex)),
                                    ('INNERGRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#cbd5e1')),
                                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f1f5f9')),
                                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                                    ('PADDING', (0, 0), (-1, -1), 4),
                                ]),
                            ),
                            Spacer(1, 6),
                        ])

        if hw_rows:
            story.append(Spacer(1, 6))
            story.append(Paragraph(f'<b>{len(plc_diffs) + 1}. Mapping / Hardware & Serial Numbers</b>', body_bold))
            story.append(Spacer(1, 4))
            tdata = [[Paragraph('<b>Channel / Module</b>', small_style), Paragraph('<b>Before</b>', small_style), Paragraph('<b>After</b>', small_style)]]
            for r in hw_rows[:35]:
                tdata.append([
                    Paragraph(safe(r.get('label')), small_style),
                    Paragraph(safe(r.get('base')), small_style),
                    Paragraph(safe(r.get('developed')), small_style),
                ])
            story.extend([
                Table(
                    tdata,
                    colWidths=[doc.width * 0.28, doc.width * 0.36, doc.width * 0.36],
                    repeatRows=1,
                    splitByRow=1,
                    style=TableStyle([
                        ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor(border_hex)),
                        ('INNERGRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#cbd5e1')),
                        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f1f5f9')),
                        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                        ('PADDING', (0, 0), (-1, -1), 4),
                    ]),
                ),
                Spacer(1, 6),
            ])

    doc.build(story, canvasmaker=CorrectionCanvas)


def _shade_docx_cell(cell, hex_color: str):
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color.lstrip("#")}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def export_correction_note_docx(result: dict, path: Path, logo: Path | None, meta: dict | None = None):
    """Render a Word (.docx) Software Correction Note matching SOP_MEC_CL_015."""
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor

    info = _default_metadata(result, meta)
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = Inches(0.65)
    sec.bottom_margin = Inches(0.6)
    sec.left_margin = Inches(0.65)
    sec.right_margin = Inches(0.65)

    # Header
    hdr = sec.header
    htable = hdr.add_table(rows=1, cols=2, width=Inches(7.0))
    hp0 = htable.cell(0, 0).paragraphs[0]
    r_title = hp0.add_run('Software Correction Note\n')
    r_title.bold = True
    r_title.underline = True
    r_title.font.size = Pt(13)
    r_ver = hp0.add_run(f"Version : {info['version']}\n")
    r_ver.font.size = Pt(9)
    r_chk = hp0.add_run(f"Check List No : {info['checklistNo']}")
    r_chk.font.size = Pt(9)
    r_chk.font.color.rgb = RGBColor(0x1D, 0x4E, 0xD8)
    if logo and logo.exists():
        hp1 = htable.cell(0, 1).paragraphs[0]
        hp1.alignment = 2
        hp1.add_run().add_picture(str(logo), width=Inches(0.8))

    # Page 1 Metadata Table
    meta_rows = [
        ('Machine/Model', info['machineModel']),
        ('System', info['system']),
        ('Base Version No.', info['baseVersion']),
        ('Modified Version No.', info['modifiedVersion']),
        ('Defect number (Only for defects)', info['defectNumber']),
        ('Correction Description', info['correctionDescription']),
        ('Developed by', info['developedBy']),
        ('Developed Date', info['developedDate']),
    ]
    mtable = doc.add_table(rows=len(meta_rows), cols=3)
    for idx, (k, v) in enumerate(meta_rows):
        mtable.cell(idx, 0).text = k
        mtable.cell(idx, 1).text = ':'
        mtable.cell(idx, 2).text = str(v)

    for heading_txt, body_txt in [
        ('Background of software correction:', info['background']),
        ('Objective of work done:', info['objective']),
        ('Introduction:', info['introduction']),
    ]:
        p = doc.add_paragraph()
        rh = p.add_run(heading_txt + ' ')
        rh.bold = True
        rh.font.color.rgb = RGBColor(0x1D, 0x4E, 0xD8)
        p.add_run(body_txt)

    all_diffs = _correction_diffs(result)
    software_diffs = [d for d in all_diffs if d.get('category') == 'screen']
    plc_diffs = [d for d in all_diffs if d.get('category') != 'screen']

    # HMI / SCREEN Section
    for idx, diff in enumerate(software_diffs, start=1):
        doc.add_page_break()
        h = doc.add_paragraph()
        rh = h.add_run('HMI / SCREEN:')
        rh.bold = True
        rh.font.size = Pt(11)
        sub = doc.add_paragraph()
        rsub = sub.add_run(f'Correction - {idx:02d}')
        rsub.bold = True
        rsub.underline = True

        screen_name = _short_name(diff.get('path', ''))
        status = str(diff.get('status') or 'modified').lower()
        blocks = _report_blocks(diff)
        notes_list, markers = screen_notes(diff, blocks, idx)
        views_list = screen_views(diff, {'show_names': True, 'views': ['visible']}, markers)
        previews = views_list[0]['previews'] if views_list else {}

        t = doc.add_table(rows=3, cols=2)
        t.style = 'Table Grid'
        t.cell(0, 0).text = f'Screen name and screen number\n{screen_name}'
        desc_plain = f'Modified {screen_name}' if status == 'modified' else f'{status.title()} {screen_name}'
        if notes_list:
            desc_plain += '\n' + '\n'.join(
                f"[{n['marker']}] {n['name']}: " + '; '.join(f"{r.get('label')}: {_display(r.get('base'), '-')} -> {_display(r.get('developed'), '-')}" for r in (n.get('rows') or [])[:3])
                for n in notes_list[:4]
            )
        t.cell(0, 1).text = f'Correction description\n{desc_plain}'

        for row_idx, side in [(1, 'base'), (2, 'developed')]:
            t.cell(row_idx, 0).merge(t.cell(row_idx, 1))
            cp = t.cell(row_idx, 0).paragraphs[0]
            rl = cp.add_run(('Before\n' if side == 'base' else 'After\n'))
            rl.bold = True
            img_bytes = previews.get(side)
            if img_bytes:
                cp.add_run().add_picture(BytesIO(img_bytes), width=Inches(5.5))
            else:
                cp.add_run('-')

        if notes_list:
            pt = doc.add_table(rows=1, cols=4)
            pt.style = 'Table Grid'
            for c_i, htxt in enumerate(['Control / Widget', 'Property Changed', 'Before', 'After']):
                pt.cell(0, c_i).text = htxt
                _shade_docx_cell(pt.cell(0, c_i), 'F1F5F9')
            for n in notes_list:
                for r in (n.get('rows') or []):
                    row_cells = pt.add_row().cells
                    row_cells[0].text = f"[{n['marker']}] {n['name']}"
                    row_cells[1].text = str(r.get('label') or '')
                    row_cells[2].text = _display(r.get('base'), '-')
                    row_cells[3].text = _display(r.get('developed'), '-')
                    _shade_docx_cell(row_cells[2], 'FEF2F2')
                    _shade_docx_cell(row_cells[3], 'F0FDF4')

    # PLC Program Section
    hw_rows = _filtered_hardware_rows(_hardware_blocks(result))
    if plc_diffs or hw_rows:
        doc.add_page_break()
        hp = doc.add_paragraph()
        rhp = hp.add_run('PLC Program')
        rhp.bold = True
        rhp.font.size = Pt(12)
        doc.add_paragraph('Note: Comments should be clearly mentioned in software and it should be captured in snapshot along with Line number / Network number')
        doc.add_paragraph('Highlight Legend: Modified = Amber | Added = Green | Removed = Red')

        for p_idx, diff in enumerate(plc_diffs, start=1):
            sub_name = _short_name(diff.get('path', ''))
            before_entries, after_entries, counts = _extract_logic_lines(diff, limit=70)
            summary_txt = _subroutine_summary_text(diff, counts)
            sp = doc.add_paragraph()
            rsp = sp.add_run(f'{p_idx}. {sub_name} ({diff.get("path", "")})')
            rsp.bold = True
            sum_p = doc.add_paragraph(f'Subroutine Summary: {summary_txt}')
            sum_p.runs[0].italic = True

            for entries, caption in [
                (before_entries, 'Fig.1 Screenshot for Before modification Network / Code'),
                (after_entries, 'Fig.2 Screenshot for After modification Network / Code'),
            ]:
                if not entries:
                    continue
                ct = doc.add_table(rows=len(entries), cols=1)
                ct.style = 'Table Grid'
                for r_i, item in enumerate(entries):
                    cell = ct.cell(r_i, 0)
                    run = cell.paragraphs[0].add_run(item['text'])
                    run.font.name = 'Courier New'
                    run.font.size = Pt(8)
                    color_map = {'modified': 'FEF3C7', 'added': 'DCFCE7', 'removed': 'FEE2E2'}
                    if item['state'] in color_map:
                        _shade_docx_cell(cell, color_map[item['state']])
                cp = doc.add_paragraph(caption)
                cp.runs[0].italic = True

        if hw_rows:
            doc.add_paragraph(f'{len(plc_diffs) + 1}. Mapping / Hardware & Serial Numbers').runs[0].bold = True
            ht = doc.add_table(rows=1, cols=3)
            ht.style = 'Table Grid'
            for c_i, htxt in enumerate(['Channel / Module', 'Before', 'After']):
                ht.cell(0, c_i).text = htxt
                _shade_docx_cell(ht.cell(0, c_i), 'F1F5F9')
            for r in hw_rows[:35]:
                rc = ht.add_row().cells
                rc[0].text = str(r.get('label') or '')
                rc[1].text = str(r.get('base') or '-')
                rc[2].text = str(r.get('developed') or '-')

    doc.save(str(path))


def _line_diff_entries(base_text: str, new_text: str) -> tuple[list[dict], list[dict], dict[str, int]]:
    from difflib import SequenceMatcher
    b_lines = base_text.splitlines()
    a_lines = new_text.splitlines()
    sm = SequenceMatcher(None, b_lines, a_lines)
    before_entries: list[dict] = []
    after_entries: list[dict] = []
    counts = {'added': 0, 'removed': 0, 'modified': 0}
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            for k in range(i1, i2):
                before_entries.append({'text': f'L{k+1} {b_lines[k]}', 'state': 'unchanged'})
            for k in range(j1, j2):
                after_entries.append({'text': f'L{k+1} {a_lines[k]}', 'state': 'unchanged'})
        elif tag == 'replace':
            for k in range(i1, i2):
                counts['modified'] += 1
                before_entries.append({'text': f'L{k+1} {b_lines[k]}', 'state': 'modified'})
            for k in range(j1, j2):
                after_entries.append({'text': f'L{k+1} {a_lines[k]}', 'state': 'modified'})
        elif tag == 'delete':
            for k in range(i1, i2):
                counts['removed'] += 1
                before_entries.append({'text': f'L{k+1} {b_lines[k]}', 'state': 'removed'})
        elif tag == 'insert':
            for k in range(j1, j2):
                counts['added'] += 1
                after_entries.append({'text': f'L{k+1} {a_lines[k]}', 'state': 'added'})
    return before_entries[:60], after_entries[:60], counts


def export_pdf_project_correction_note(user: dict, key: str, fmt: str, meta: dict | None, path: Path, logo: Path | None):
    """Export Software Correction Note (PDF or DOCX) from a PLC PDF Block/Network comparison."""
    from backend.core import document_comparison as core
    from backend.core import document_pdf_comparison as pdf
    from backend.core import plc_pdf_comparison as plc

    sources = pdf.result_sources(user, key)
    _, result, _ = sources
    rows = core.filtered(result, 'differences')
    renderer = plc.ExportNetworkImages(sources)
    try:
        base_name = (result.get('base') or {}).get('name') or 'Base PDF'
        comp_name = (result.get('compared') or {}).get('name') or 'Developed PDF'
        summary = result.get('summary') or {}

        # Group changed networks by block/subroutine
        blocks_map: dict[str, list[dict]] = {}
        for r in rows:
            blk = str(r.get('block') or 'PLC Program')
            blocks_map.setdefault(blk, []).append(r)

        auto_desc = '\n'.join(
            f"{i}. {blk} ({len(blk_rows)} network/block change(s))"
            for i, (blk, blk_rows) in enumerate(list(blocks_map.items())[:12], start=1)
        ) or 'No differences detected.'

        merged_meta = {
            'version': '001',
            'checklistNo': 'SOP_MEC_CL_015',
            'machineModel': (meta or {}).get('machineModel') or comp_name,
            'system': (meta or {}).get('system') or 'PLC PDF',
            'baseVersion': (meta or {}).get('baseVersion') or base_name,
            'modifiedVersion': (meta or {}).get('modifiedVersion') or comp_name,
            'defectNumber': (meta or {}).get('defectNumber') or '-',
            'correctionDescription': (meta or {}).get('correctionDescription') or auto_desc,
            'developedBy': (meta or {}).get('developedBy') or user.get('username') or 'Engineer',
            'developedDate': (meta or {}).get('developedDate') or datetime.now().strftime('%d/%m/%Y'),
            'background': (meta or {}).get('background') or f"PLC PDF comparison between {base_name} and {comp_name}: {summary.get('modified', 0)} modified, {summary.get('added', 0)} added, {summary.get('removed', 0)} removed.",
            'objective': (meta or {}).get('objective') or f'Document all PLC block and network updates from {base_name} to {comp_name}.',
            'introduction': (meta or {}).get('introduction') or f'Prepared from MatchView PDF Block/Network comparison for {comp_name}.',
        }

        if fmt == 'docx':
            from docx import Document
            from docx.shared import Inches, Pt, RGBColor
            doc = Document()
            sec = doc.sections[0]
            sec.top_margin = Inches(0.65)
            sec.bottom_margin = Inches(0.6)
            sec.left_margin = Inches(0.65)
            sec.right_margin = Inches(0.65)
            hdr = sec.header.add_table(rows=1, cols=2, width=Inches(7.0))
            hp0 = hdr.cell(0, 0).paragraphs[0]
            r_t = hp0.add_run('Software Correction Note\n')
            r_t.bold = True; r_t.underline = True; r_t.font.size = Pt(13)
            hp0.add_run(f"Version : {merged_meta['version']}\n").font.size = Pt(9)
            rc = hp0.add_run(f"Check List No : {merged_meta['checklistNo']}")
            rc.font.size = Pt(9); rc.font.color.rgb = RGBColor(0x1D, 0x4E, 0xD8)
            if logo and logo.exists():
                hp1 = hdr.cell(0, 1).paragraphs[0]; hp1.alignment = 2
                hp1.add_run().add_picture(str(logo), width=Inches(0.8))

            mt = doc.add_table(rows=8, cols=3)
            for idx, (k, v) in enumerate([
                ('Machine/Model', merged_meta['machineModel']), ('System', merged_meta['system']),
                ('Base Version No.', merged_meta['baseVersion']), ('Modified Version No.', merged_meta['modifiedVersion']),
                ('Defect number (Only for defects)', merged_meta['defectNumber']), ('Correction Description', merged_meta['correctionDescription']),
                ('Developed by', merged_meta['developedBy']), ('Developed Date', merged_meta['developedDate']),
            ]):
                mt.cell(idx, 0).text = k; mt.cell(idx, 1).text = ':'; mt.cell(idx, 2).text = str(v)

            for htxt, btxt in [('Background of software correction:', merged_meta['background']), ('Objective of work done:', merged_meta['objective']), ('Introduction:', merged_meta['introduction'])]:
                p = doc.add_paragraph()
                rh = p.add_run(htxt + ' '); rh.bold = True; rh.font.color.rgb = RGBColor(0x1D, 0x4E, 0xD8)
                p.add_run(btxt)

            doc.add_page_break()
            doc.add_paragraph('PLC Program').runs[0].bold = True
            doc.add_paragraph('Highlight Legend: Modified = Amber | Added = Green | Removed = Red')
            for b_idx, (blk, blk_rows) in enumerate(blocks_map.items(), start=1):
                doc.add_paragraph(f'{b_idx}. Subroutine / Block: {blk} ({len(blk_rows)} changed network(s))').runs[0].bold = True
                for r in blk_rows[:25]:
                    net_lbl = f"Network {r.get('compared_network') or r.get('base_network') or ''}".strip()
                    doc.add_paragraph(f"• {net_lbl} — {str(r.get('status') or '').title()}").runs[0].italic = True
                    for side, cap in [('base', 'Fig.1 Screenshot for Before modification Network / Code'), ('compared', 'Fig.2 Screenshot for After modification Network / Code')]:
                        png_bytes = renderer.png(r, side, highlight=True)
                        if png_bytes:
                            p_img = doc.add_paragraph()
                            p_img.add_run().add_picture(BytesIO(png_bytes), width=Inches(5.8))
                            doc.add_paragraph(cap).runs[0].italic = True
                    b_entries, a_entries, _ = _line_diff_entries(str(r.get('base') or ''), str(r.get('compared') or ''))
                    for entries in (b_entries, a_entries):
                        if not entries:
                            continue
                        ct = doc.add_table(rows=len(entries), cols=1); ct.style = 'Table Grid'
                        for i_r, item in enumerate(entries):
                            cell = ct.cell(i_r, 0)
                            run = cell.paragraphs[0].add_run(item['text'])
                            run.font.name = 'Courier New'; run.font.size = Pt(8)
                            cmap = {'modified': 'FEF3C7', 'added': 'DCFCE7', 'removed': 'FEE2E2'}
                            if item['state'] in cmap:
                                _shade_docx_cell(cell, cmap[item['state']])
            doc.save(str(path))
            return

        # PDF export for PDF project comparison
        from PIL import Image as PillowImage
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.pdfgen.canvas import Canvas
        from reportlab.platypus import Image as ReportImage, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        page_size = A4
        blue_hex, dark_hex, border_hex, red_hex = '#1d4ed8', '#111827', '#374151', '#dc2626'

        class PdfCorrCanvas(Canvas):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs); self._states = []
            def showPage(self):
                self._states.append(dict(self.__dict__)); self._startPage()
            def save(self):
                total = len(self._states)
                for st in self._states:
                    self.__dict__.update(st); self._decorate(total); super().showPage()
                super().save()
            def _decorate(self, total: int):
                w, h = page_size; self.saveState()
                self.setFillColor(colors.HexColor(dark_hex)); self.setFont('Helvetica-Bold', 14)
                self.drawCentredString(w / 2, h - 16 * mm, 'Software Correction Note')
                tw = self.stringWidth('Software Correction Note', 'Helvetica-Bold', 14)
                self.setStrokeColor(colors.HexColor(dark_hex)); self.setLineWidth(1.0)
                self.line((w - tw) / 2, h - 17.2 * mm, (w + tw) / 2, h - 17.2 * mm)
                self.setFont('Helvetica', 9); self.drawString(16 * mm, h - 22 * mm, f"Version : {merged_meta['version']}")
                self.setFillColor(colors.HexColor(blue_hex)); self.setFont('Helvetica', 9.5)
                self.drawString(16 * mm, h - 28 * mm, f"Check List No : {merged_meta['checklistNo']}")
                if logo and logo.exists():
                    self.drawImage(str(logo), w - 42 * mm, h - 27 * mm, width=26 * mm, height=13 * mm, preserveAspectRatio=True, anchor='ne', mask='auto')
                self.setFillColor(colors.HexColor(dark_hex)); self.setFont('Helvetica', 8.5)
                self.drawRightString(w - 16 * mm, 12 * mm, f'Page {self._pageNumber} of {total}')
                self.restoreState()

        styles = getSampleStyleSheet()
        body = ParagraphStyle('p_body', parent=styles['BodyText'], fontName='Helvetica', fontSize=9, leading=12.5)
        body_bold = ParagraphStyle('p_bold', parent=body, fontName='Helvetica-Bold')
        small_style = ParagraphStyle('p_small', parent=body, fontSize=8, leading=10.5)
        fig_cap = ParagraphStyle('p_fig', parent=body, fontName='Helvetica-Oblique', fontSize=8.5, leading=11, alignment=1, spaceBefore=3, spaceAfter=6)
        code_style = ParagraphStyle('p_code', parent=styles['BodyText'], fontName='Courier', fontSize=6.8, leading=8.8, wordWrap='CJK')
        safe = lambda v: escape(_display(v, '-')).replace('\n', '<br/>')

        doc = SimpleDocTemplate(str(path), pagesize=page_size, leftMargin=16*mm, rightMargin=16*mm, topMargin=33*mm, bottomMargin=18*mm)
        story: list[Any] = [
            Table(
                [[Paragraph(escape(k), body), Paragraph(':', body), Paragraph(safe(v), body)] for k, v in [
                    ('Machine/Model', merged_meta['machineModel']), ('System', merged_meta['system']),
                    ('Base Version No.', merged_meta['baseVersion']), ('Modified Version No.', merged_meta['modifiedVersion']),
                    ('Defect number (Only for defects)', merged_meta['defectNumber']), ('Correction Description', merged_meta['correctionDescription']),
                    ('Developed by', merged_meta['developedBy']), ('Developed Date', merged_meta['developedDate']),
                ]],
                colWidths=[42*mm, 5*mm, doc.width - 47*mm],
                style=TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('PADDING', (0, 0), (-1, -1), 2.5)]),
            ),
            Spacer(1, 10),
            Paragraph(f"<font color='{blue_hex}'><b>Background of software correction:</b></font> {safe(merged_meta['background'])}", body),
            Spacer(1, 6),
            Paragraph(f"<font color='{blue_hex}'><b>Objective of work done:</b></font> {safe(merged_meta['objective'])}", body),
            Spacer(1, 6),
            Paragraph(f"<font color='{blue_hex}'><b>Introduction:</b></font> {safe(merged_meta['introduction'])}", body),
            PageBreak(),
            Paragraph('PLC Program', ParagraphStyle('p_plc', parent=body_bold, fontSize=12)),
            Paragraph('<b>Note:</b> Comments should be clearly mentioned in software and it should be captured in snapshot along with Line number / Network number', small_style),
            Paragraph(f"<font size='7.5'>Highlight legend: <font backColor='{_AMBER_BG}'>&nbsp;Modified (Amber)&nbsp;</font> &nbsp; <font backColor='{_GREEN_BG}'>&nbsp;Added (Green)&nbsp;</font> &nbsp; <font backColor='{_RED_BG}'>&nbsp;Removed (Red)&nbsp;</font></font>", small_style),
            Spacer(1, 6),
        ]

        for b_idx, (blk, blk_rows) in enumerate(blocks_map.items(), start=1):
            counts_blk = {s: sum(1 for r in blk_rows if r.get('status') == s) for s in ('modified', 'added', 'removed')}
            story.append(Paragraph(f'<b>{b_idx}. Subroutine / Block: {escape(blk)}</b>', body_bold))
            story.append(Table(
                [[Paragraph(f"<b>Subroutine Summary:</b> {len(blk_rows)} changed item(s) — {counts_blk['modified']} modified, {counts_blk['added']} added, {counts_blk['removed']} removed", small_style)]],
                colWidths=[doc.width],
                style=TableStyle([('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#eef2ff')), ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#94a3b8')), ('PADDING', (0, 0), (-1, -1), 4)]),
            ))
            story.append(Spacer(1, 4))
            for r in blk_rows[:25]:
                net_lbl = f"Network {r.get('compared_network') or r.get('base_network') or ''}".strip()
                story.append(Paragraph(f"<b>{escape(net_lbl)} ({escape(str(r.get('status') or '').title())})</b>", small_style))
                for side, is_after, cap in [('base', False, 'Fig.1 Screenshot for Before modification Network / Code'), ('compared', True, 'Fig.2 Screenshot for After modification Network / Code')]:
                    png_bytes = renderer.png(r, side, highlight=True)
                    if png_bytes:
                        with PillowImage.open(BytesIO(png_bytes)) as im:
                            w, h = im.size
                        factor = min((doc.width - 8*mm) / max(w, 1), 75*mm / max(h, 1))
                        story.append(Table([[ReportImage(BytesIO(png_bytes), width=w*factor, height=h*factor)]], colWidths=[doc.width], style=TableStyle([('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor(red_hex if is_after else border_hex)), ('PADDING', (0, 0), (-1, -1), 3)])))
                        story.append(Paragraph(cap, fig_cap))
                b_entries, a_entries, _ = _line_diff_entries(str(r.get('base') or ''), str(r.get('compared') or ''))
                for entries, is_after in [(b_entries, False), (a_entries, True)]:
                    if not entries:
                        continue
                    trows = []; scmds = [('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor(red_hex if is_after else border_hex)), ('PADDING', (0, 0), (-1, -1), 2)]
                    for ri, item in enumerate(entries):
                        trows.append([Paragraph(escape(item['text']).replace(' ', '&#160;'), code_style)])
                        bg = {'modified': _AMBER_BG, 'added': _GREEN_BG, 'removed': _RED_BG}.get(item['state'], _CTX_BG)
                        scmds.append(('BACKGROUND', (0, ri), (0, ri), colors.HexColor(bg)))
                    story.extend([Table(trows, colWidths=[doc.width], splitByRow=1, style=TableStyle(scmds)), Spacer(1, 4)])
        doc.build(story, canvasmaker=PdfCorrCanvas)
    finally:
        renderer.close()
