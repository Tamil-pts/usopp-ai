"""PDF / Excel export for the client-side PLC log decoder (all Group Codes, all captures).

Decoding happens entirely in the browser (see src/features/assist/logDecoder.ts); this
module only renders an already-decoded payload the frontend posts to it.
"""
from __future__ import annotations

import io
from xml.sax.saxutils import escape

_OK_FINDING = 'Decoded'
_MAX_CAPTURES = 500
_MAX_ROWS_PER_CAPTURE = 300


def _text(value, limit: int) -> str:
    return str(value if value is not None else '')[:limit]


def _rows(raw) -> list[dict]:
    rows = raw if isinstance(raw, list) else []
    out = []
    for row in rows[:_MAX_ROWS_PER_CAPTURE]:
        if not isinstance(row, dict):
            continue
        out.append({
            'tag': _text(row.get('tag'), 40),
            'parameter': _text(row.get('parameter'), 200),
            'offset': _text(row.get('offset'), 40),
            'type': _text(row.get('type'), 40),
            'rawDecimal': _text(row.get('rawDecimal'), 400),
            'decoded': _text(row.get('decoded'), 400),
            'finding': _text(row.get('finding'), 500),
        })
    return out


def _captures(payload: dict) -> list[dict]:
    captures = payload.get('captures')
    captures = captures if isinstance(captures, list) else []
    out = []
    for capture in captures[:_MAX_CAPTURES]:
        if not isinstance(capture, dict):
            continue
        issues = capture.get('issues')
        issues = [_text(i, 500) for i in issues][:20] if isinstance(issues, list) else []
        out.append({
            'groupCode': _text(capture.get('groupCode'), 20),
            'asset': _text(capture.get('asset'), 120),
            'timestamp': _text(capture.get('timestamp'), 120),
            'status': _text(capture.get('status'), 120),
            'issues': issues,
            'rows': _rows(capture.get('rows')),
        })
    return out


def _xlsx(log_name: str, summary: str, captures: list[dict]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = 'Log Decoder Report'
    ws.append([log_name])
    ws.append([summary])
    ws.append([])
    headers = ['Group Code', 'Asset', 'Timestamp', 'Status', 'Tag', 'Parameter', 'Offset', 'Type',
               'Raw decimal bytes', 'Decoded value', 'Finding']
    header_row = ws.max_row + 1
    ws.append(headers)
    for cell in ws[header_row]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='0B6B67')
    issue_fill = PatternFill('solid', fgColor='FBE2E2')
    for capture in captures:
        rows = capture['rows'] or [{
            'tag': '', 'parameter': f"GC {capture['groupCode']} frame", 'offset': '', 'type': '',
            'rawDecimal': '', 'decoded': '',
            'finding': '; '.join(capture['issues']) or 'No parameter values decoded.',
        }]
        for row in rows:
            ws.append([capture['groupCode'], capture['asset'], capture['timestamp'], capture['status'],
                       row['tag'], row['parameter'], row['offset'], row['type'],
                       row['rawDecimal'], row['decoded'], row['finding']])
            if row['finding'] and row['finding'] != _OK_FINDING:
                for cell in ws[ws.max_row]:
                    cell.fill = issue_fill
    for col in ws.columns:
        width = max((len(str(c.value or '')) for c in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(60, max(10, width + 2))
    ws.freeze_panes = f'A{header_row + 1}'
    ws.auto_filter.ref = f'A{header_row}:{ws.dimensions.split(":")[1]}'
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _pdf(log_name: str, summary: str, captures: list[dict]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    heading_style = ParagraphStyle('capHead', parent=styles['Heading3'], spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle('body', parent=styles['BodyText'], fontSize=8.5, leading=11)
    issue_style = ParagraphStyle('issue', parent=body, textColor=colors.HexColor('#c72c40'))

    page_width = landscape(A4)[0] - 48
    fixed = [35, 150, 45, 55, 110, 85]
    col_widths = fixed + [max(80, page_width - sum(fixed))]
    col_headers = ['Tag', 'Parameter', 'Offset', 'Type', 'Raw decimal bytes', 'Decoded value', 'Finding']

    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=28, bottomMargin=24)
    story = [
        Paragraph(escape('uSOPp.ai | Log Decoder Report'), styles['Heading1']),
        Paragraph(escape(log_name), body),
        Paragraph(escape(summary), body),
        Spacer(1, 10),
    ]
    for capture in captures:
        story.append(Paragraph(escape(
            f"GC {capture['groupCode']} · {capture['timestamp']} · "
            f"{capture['asset'] or 'Asset not recorded'} · {capture['status']}"), heading_style))
        if capture['issues']:
            story.append(Paragraph(escape('; '.join(capture['issues'])), issue_style))
        rows = capture['rows']
        if rows:
            data = [col_headers] + [
                [r['tag'], Paragraph(escape(r['parameter']), body), r['offset'], r['type'], r['rawDecimal'],
                 r['decoded'], Paragraph(escape(r['finding']), body)]
                for r in rows
            ]
            table = Table(data, repeatRows=1, colWidths=col_widths)
            style_cmds = [
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#DDF3ED')),
                ('GRID', (0, 0), (-1, -1), 0.3, colors.lightgrey),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('FONTSIZE', (0, 0), (-1, -1), 8),
            ]
            for i, r in enumerate(rows, start=1):
                if r['finding'] and r['finding'] != _OK_FINDING:
                    style_cmds.append(('BACKGROUND', (0, i), (-1, i), colors.HexColor('#FBE2E2')))
            table.setStyle(TableStyle(style_cmds))
            story.append(table)
        else:
            story.append(Paragraph('No parameter values decoded for this capture.', body))
        story.append(Spacer(1, 6))
    doc.build(story)
    return out.getvalue()


def export_log_decoder(payload: dict, fmt: str) -> tuple[bytes, str]:
    payload = payload if isinstance(payload, dict) else {}
    log_name = _text(payload.get('logName') or 'log', 150)
    summary = _text(payload.get('summary'), 2000)
    captures = _captures(payload)
    if fmt == 'xlsx':
        return (_xlsx(log_name, summary, captures),
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    return _pdf(log_name, summary, captures), 'application/pdf'
