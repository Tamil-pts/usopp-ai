from pathlib import Path
from docx import Document
from pypdf import PdfReader
from backend.core.correction_note_export import export_correction_note_docx, export_correction_note_pdf


def _sample_result():
    return {
        'baseName': 'PV16.345',
        'newName': 'PV16.346',
        'projects': {
            'base': {'machine_department': 'Ringframe', 'plc_type': 'B&R'},
            'developed': {'machine_department': 'Ringframe', 'plc_type': 'B&R'},
        },
        'knowledge': {
            'base': {
                'hardware': [
                    {'name': 'PLC1', 'module_type': '4PPC70', 'order': '42', 'mapped_channels': '30'},
                ],
                'io_mappings': [
                    {'module': 'PLC1', 'channel': 'SerialNumber', 'datapoint': 'BR_HW_SR_NO[0]', 'direction': 'Input', 'address': '%ID."PLC1".SerialNumber'},
                ],
            },
            'developed': {
                'hardware': [
                    {'name': 'PLC1', 'module_type': '4PPC70', 'order': '1', 'mapped_channels': '30'},
                ],
                'io_mappings': [
                    {'module': 'PLC1', 'channel': 'SerialNumber', 'datapoint': 'BR_HW_SNO[0]', 'direction': 'Input', 'address': '%ID."PLC1".SerialNumber'},
                ],
            },
        },
        'summary': {'modified': 2, 'added': 0, 'removed': 0, 'unchanged': 0},
        'diffs': [
            {
                'path': 'Logical/Visu/Pages/Default1_7.page',
                'category': 'screen',
                'status': 'modified',
                'parsed_screen': {
                    'layouts': {
                        'base': {
                            'width': 320,
                            'height': 240,
                            'layers': [{'id': 'L1', 'name': 'Default', 'controls': [{'id': 'C1', 'name': 'Numeric_2', 'class': 'Numeric', 'left': 10, 'top': 10, 'width': 80, 'height': 30, 'texts': {'en': '10'}}]}],
                        },
                        'new': {
                            'width': 320,
                            'height': 240,
                            'layers': [{'id': 'L1', 'name': 'Default', 'controls': [{'id': 'C1', 'name': 'Numeric_2', 'class': 'Numeric', 'status': 'modified', 'left': 10, 'top': 10, 'width': 80, 'height': 30, 'texts': {'en': '1'}}]}],
                        },
                    },
                    'controls': [
                        {
                            'id': 'C1',
                            'name': 'Numeric_2',
                            'class': 'Numeric',
                            'status': 'modified',
                            'base': {'properties': {'MinValue': '10'}},
                            'new': {'properties': {'MinValue': '1'}},
                        }
                    ],
                },
            },
            {
                'path': 'Logical/mms_nw_r/mms_nw_rCyclic.st',
                'category': 'logic',
                'status': 'modified',
                'source_rows': [
                    {'status': 'modified', 'base_line': 10, 'new_line': 10, 'base': 'Step := 50;', 'new': 'Step := 100; // MODIFIED'},
                    {'status': 'added', 'base_line': None, 'new_line': 11, 'base': None, 'new': 'AlarmFlag := TRUE;'},
                    {'status': 'removed', 'base_line': 12, 'new_line': None, 'base': 'OldTemp := 0;', 'new': None},
                ],
            },
        ],
    }


def test_export_correction_note_pdf_and_docx_format(tmp_path):
    result = _sample_result()
    meta = {
        'version': '002',
        'checklistNo': 'SOP_MEC_CL_015',
        'machineModel': 'Ringframe',
        'system': 'B&R',
        'developedBy': 'Rahul M',
        'developedDate': '15/07/2026',
    }

    pdf_out = tmp_path / 'Software_Correction_Note.pdf'
    export_correction_note_pdf(result, pdf_out, Path('src/usopp_logo.png'), meta=meta)
    assert pdf_out.is_file() and pdf_out.stat().st_size > 1000
    reader = PdfReader(str(pdf_out))
    assert len(reader.pages) >= 3
    page1_text = reader.pages[0].extract_text() or ''
    assert 'Software Correction Note' in page1_text
    assert 'SOP_MEC_CL_015' in page1_text
    assert 'PV16.345' in page1_text
    assert 'PV16.346' in page1_text
    assert 'Rahul M' in page1_text

    page2_text = reader.pages[1].extract_text() or ''
    assert 'HMI / SCREEN:' in page2_text
    assert 'Correction - 01' in page2_text
    assert 'MinValue' in page2_text
    assert 'Numeric_2' in page2_text
    assert len(reader.pages[1].images) >= 2

    page3_text = reader.pages[2].extract_text() or ''
    assert 'PLC Program' in page3_text
    assert 'Subroutine Summary:' in page3_text
    assert '1 modified, 1 added, 1 removed' in page3_text
    assert 'Fig.1 Screenshot for Before modification Network / Code' in page3_text
    assert 'Order: 42' not in page3_text
    assert 'Mapped channels: 30' not in page3_text

    docx_out = tmp_path / 'Software_Correction_Note.docx'
    export_correction_note_docx(result, docx_out, Path('src/usopp_logo.png'), meta=meta)
    assert docx_out.is_file() and docx_out.stat().st_size > 2000
    doc = Document(str(docx_out))
    full_text = '\n'.join(p.text for p in doc.paragraphs)
    assert 'HMI / SCREEN:' in full_text
    assert 'PLC Program' in full_text
    assert 'Subroutine Summary:' in full_text
