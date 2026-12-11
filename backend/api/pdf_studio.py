"""API routes for uSOPp AI Assist — PDF Studio."""
from __future__ import annotations

from fastapi import APIRouter, Body, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse

from backend.core import pdf_studio as core

router = APIRouter(prefix='/api/assist/pdf-studio', tags=['PDF Studio'])


@router.post('/upload')
def upload_pdf(request: Request, file: UploadFile = File(...)):
    try:
        raw = file.file.read(100 * 1024 * 1024 + 1)
        if not raw or len(raw) > 100 * 1024 * 1024:
            raise HTTPException(400, 'Upload a PDF file up to 100 MB.')
        return core.save_uploaded_pdf(request.state.user, file.filename or 'document.pdf', raw)
    except ValueError as err:
        raise HTTPException(400, str(err))
    finally:
        file.file.close()


@router.get('/recent')
def recent_documents(request: Request, limit: int = 12):
    try:
        return {'items': core.list_recent_documents(request.state.user, limit=limit)}
    except Exception as err:
        raise HTTPException(500, str(err))


@router.get('/{doc_id}')
def get_pdf_info(doc_id: str, request: Request, password: str = ''):
    try:
        return core.get_document_info(request.state.user, doc_id, password=password or None)
    except FileNotFoundError:
        raise HTTPException(404, 'PDF document not found.')
    except ValueError as err:
        raise HTTPException(400, str(err))


@router.get('/{doc_id}/page/{page_num}.png')
def get_page_png(doc_id: str, page_num: int, request: Request, zoom: float = 1.6):
    try:
        data = core.render_page_png(request.state.user, doc_id, page_num, zoom=max(0.5, min(3.0, zoom)))
        return Response(data, media_type='image/png', headers={'Cache-Control': 'no-store'})
    except Exception as err:
        raise HTTPException(400, str(err))


@router.get('/{doc_id}/download')
def download_pdf(doc_id: str, request: Request):
    pdf_file = core._pdf_path(request.state.user, doc_id)
    if not pdf_file.is_file():
        raise HTTPException(404, 'PDF document not found.')
    return FileResponse(pdf_file, filename=f'edited_{doc_id}.pdf', media_type='application/pdf')


@router.get('/{doc_id}/export-linked')
def export_linked_pdf(doc_id: str, request: Request):
    try:
        out_path = core.export_linked_terminal_pdf(request.state.user, doc_id)
        return FileResponse(out_path, filename=out_path.name, media_type='application/pdf')
    except Exception as err:
        raise HTTPException(500, f'Linked PDF export failed: {err}')


@router.get('/{doc_id}/extract/{page_num}')
def extract_single_page(doc_id: str, page_num: int, request: Request):
    try:
        out_path = core.extract_single_page_pdf(request.state.user, doc_id, page_num)
        return FileResponse(out_path, filename=out_path.name, media_type='application/pdf')
    except Exception as err:
        raise HTTPException(400, str(err))


@router.get('/{doc_id}/search')
def search_in_pdf(doc_id: str, request: Request, q: str = ''):
    try:
        return {'matches': core.search_pdf(request.state.user, doc_id, q)}
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/make-searchable')
def ocr_searchable(doc_id: str, request: Request, payload: dict = Body(default_factory=dict)):
    try:
        return core.make_searchable_pdf(request.state.user, doc_id, language=payload.get('language') or None)
    except Exception as err:
        raise HTTPException(500, f'OCR conversion failed: {err}')


@router.post('/batch-ocr')
def batch_ocr_docs(request: Request, payload: dict = Body(...)):
    doc_ids = payload.get('docIds')
    if not isinstance(doc_ids, list) or not all(isinstance(d, str) for d in doc_ids):
        raise HTTPException(400, 'Provide docIds as a list of document IDs.')
    try:
        return {'items': core.batch_ocr(request.state.user, doc_ids, language=payload.get('language') or None)}
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/to-word')
def pdf_to_word(doc_id: str, request: Request):
    try:
        out_path = core.convert_pdf_to_word(request.state.user, doc_id)
        return FileResponse(
            out_path,
            filename=out_path.name,
            media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        )
    except Exception as err:
        raise HTTPException(500, f'PDF to Word conversion failed: {err}')


@router.post('/{doc_id}/to-excel')
def pdf_to_excel_doc(doc_id: str, request: Request):
    try:
        out_path = core.pdf_to_excel(request.state.user, doc_id)
        return FileResponse(
            out_path,
            filename=out_path.name,
            media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
    except Exception as err:
        raise HTTPException(500, f'PDF to Excel conversion failed: {err}')


@router.post('/{doc_id}/to-pptx')
def pdf_to_pptx_doc(doc_id: str, request: Request):
    try:
        out_path = core.pdf_to_pptx(request.state.user, doc_id)
        return FileResponse(
            out_path,
            filename=out_path.name,
            media_type='application/vnd.openxmlformats-officedocument.presentationml.presentation',
        )
    except Exception as err:
        raise HTTPException(500, f'PDF to PowerPoint conversion failed: {err}')


@router.post('/{doc_id}/edit')
def edit_pdf_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    try:
        op = str(payload.get('op') or '')
        return core.edit_pdf(request.state.user, doc_id, op, payload)
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/merge')
def merge_pdf_doc(doc_id: str, request: Request, file: UploadFile = File(...)):
    try:
        raw = file.file.read(100 * 1024 * 1024 + 1)
        if not raw or len(raw) > 100 * 1024 * 1024:
            raise HTTPException(400, 'Select a PDF file up to 100 MB.')
        return core.merge_pdfs(request.state.user, doc_id, raw, file.filename or 'merged.pdf')
    except Exception as err:
        raise HTTPException(400, str(err))
    finally:
        file.file.close()


@router.post('/office-to-pdf')
def office_to_pdf_doc(request: Request, file: UploadFile = File(...)):
    try:
        raw = file.file.read(100 * 1024 * 1024 + 1)
        return core.office_file_to_pdf(request.state.user, file.filename or 'document', raw)
    except Exception as err:
        raise HTTPException(400, str(err))
    finally:
        file.file.close()


@router.post('/merge-many')
def merge_many_pdf_docs(request: Request, files: list[UploadFile] = File(...)):
    if len(files) < 2:
        raise HTTPException(400, 'Select at least two PDF files to merge.')
    if len(files) > 50:
        raise HTTPException(400, 'Merge up to 50 files at a time.')
    try:
        parts: list[tuple[bytes, str]] = []
        for f in files:
            raw = f.file.read(100 * 1024 * 1024 + 1)
            if not raw or len(raw) > 100 * 1024 * 1024:
                raise HTTPException(400, f'"{f.filename}" must be a PDF up to 100 MB.')
            parts.append((raw, f.filename or 'document.pdf'))
        return core.merge_many_pdfs(request.state.user, parts)
    except HTTPException:
        raise
    except Exception as err:
        raise HTTPException(400, str(err))
    finally:
        for f in files:
            f.file.close()


@router.post('/{doc_id}/extract-pages')
def extract_pages_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    try:
        out_path = core.extract_pages_pdf(request.state.user, doc_id, str(payload.get('ranges') or ''))
        return FileResponse(out_path, filename=out_path.name, media_type='application/pdf')
    except ValueError as err:
        raise HTTPException(400, str(err))
    except Exception as err:
        raise HTTPException(500, f'Page extraction failed: {err}')


@router.post('/{doc_id}/remove-pages')
def remove_pages_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    try:
        return core.remove_pages(request.state.user, doc_id, str(payload.get('ranges') or ''))
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/reorder-pages')
def reorder_pages_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    order = payload.get('order')
    if not isinstance(order, list) or not order or not all(isinstance(p, int) for p in order):
        raise HTTPException(400, 'Provide the new page order as a list of page numbers.')
    try:
        return core.reorder_pages(request.state.user, doc_id, order)
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/rotate-pages')
def rotate_pages_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    pages = payload.get('pages')
    if pages is not None and (not isinstance(pages, list) or not all(isinstance(p, int) for p in pages)):
        raise HTTPException(400, 'Provide pages as a list of page numbers, or omit for every page.')
    try:
        return core.rotate_pages(request.state.user, doc_id, pages, int(payload.get('angle') or 90))
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/page-numbers')
def page_numbers_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    try:
        return core.add_page_numbers(
            request.state.user, doc_id,
            position=str(payload.get('position') or 'bottom-center'),
            start_at=int(payload.get('startAt') or 1),
            font_size=float(payload.get('fontSize') or 10),
        )
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/crop')
def crop_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    pages = payload.get('pages')
    if pages is not None and (not isinstance(pages, list) or not all(isinstance(p, int) for p in pages)):
        raise HTTPException(400, 'Provide pages as a list of page numbers, or omit for every page.')
    try:
        return core.crop_pdf(request.state.user, doc_id, payload.get('margins') or {}, pages)
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/split')
def split_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    try:
        out_path = core.split_pdf(
            request.state.user, doc_id,
            mode=str(payload.get('mode') or ''),
            pages_per_file=payload.get('pagesPerFile'),
            ranges=payload.get('ranges'),
        )
        return FileResponse(out_path, filename=out_path.name, media_type='application/zip')
    except ValueError as err:
        raise HTTPException(400, str(err))
    except Exception as err:
        raise HTTPException(500, f'Split failed: {err}')


@router.post('/{doc_id}/compress')
def compress_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    try:
        return core.compress_pdf(request.state.user, doc_id, level=str(payload.get('level') or 'medium'))
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/repair')
def repair_doc(doc_id: str, request: Request):
    try:
        return core.repair_pdf(request.state.user, doc_id)
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/flatten')
def flatten_doc(doc_id: str, request: Request):
    try:
        return core.flatten_pdf(request.state.user, doc_id)
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/pdfa')
def pdfa_doc(doc_id: str, request: Request):
    try:
        return core.convert_to_pdfa(request.state.user, doc_id)
    except Exception as err:
        raise HTTPException(400, str(err))


@router.get('/{doc_id}/metadata')
def get_metadata_doc(doc_id: str, request: Request):
    try:
        return core.get_pdf_metadata(request.state.user, doc_id)
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/metadata')
def update_metadata_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    try:
        return core.update_pdf_metadata(
            request.state.user, doc_id,
            fields=payload.get('fields') or {},
            remove_all=bool(payload.get('removeAll')),
        )
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/sign')
def sign_pdf_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    try:
        return core.sign_pdf(
            request.state.user,
            doc_id,
            signer=str(payload.get('signer') or ''),
            page_num=int(payload.get('page') or 1),
            x=float(payload.get('x') or 72),
            y=float(payload.get('y') or 680),
            signature_data_url=str(payload.get('signatureDataUrl') or ''),
        )
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/encrypt')
def encrypt_pdf_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    try:
        permissions = payload.get('permissions')
        if permissions is not None and not isinstance(permissions, dict):
            raise HTTPException(400, 'Provide permissions as an object of booleans.')
        out_path = core.encrypt_pdf(
            request.state.user,
            doc_id,
            user_password=str(payload.get('password') or ''),
            owner_password=str(payload.get('ownerPassword') or ''),
            permissions=permissions,
        )
        return FileResponse(out_path, filename=out_path.name, media_type='application/pdf')
    except HTTPException:
        raise
    except Exception as err:
        raise HTTPException(400, str(err))


@router.get('/{doc_id}/permissions')
def get_permissions_doc(doc_id: str, request: Request):
    try:
        return core.get_pdf_permissions(request.state.user, doc_id)
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/redact')
def redact_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    areas = payload.get('areas')
    if areas is not None and not isinstance(areas, list):
        raise HTTPException(400, 'Provide areas as a list of {page,x,y,w,h} objects.')
    try:
        return core.redact_pdf(request.state.user, doc_id, areas=areas, search_text=str(payload.get('searchText') or ''))
    except Exception as err:
        raise HTTPException(400, str(err))


@router.get('/{doc_id}/form-fields')
def list_form_fields_doc(doc_id: str, request: Request):
    try:
        return {'fields': core.list_pdf_form_fields(request.state.user, doc_id)}
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/fill-form')
def fill_form_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    values = payload.get('values')
    if not isinstance(values, dict):
        raise HTTPException(400, 'Provide values as an object of {fieldName: value}.')
    try:
        return core.fill_pdf_form(request.state.user, doc_id, values)
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/decrypt')
def decrypt_pdf_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    try:
        return core.decrypt_pdf(request.state.user, doc_id, str(payload.get('password') or ''))
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/ai-insights')
def get_ai_insights(doc_id: str, request: Request, payload: dict = Body(default_factory=dict)):
    try:
        return core.ai_insights(request.state.user, doc_id, str(payload.get('question') or ''))
    except Exception as err:
        raise HTTPException(500, str(err))


@router.get('/{doc_id}/chat')
def get_chat_doc(doc_id: str, request: Request):
    try:
        return {'history': core.get_chat_history(request.state.user, doc_id)}
    except Exception as err:
        raise HTTPException(400, str(err))


@router.post('/{doc_id}/chat')
def chat_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    try:
        return core.chat_with_pdf(request.state.user, doc_id, str(payload.get('message') or ''))
    except ValueError as err:
        raise HTTPException(400, str(err))
    except Exception as err:
        raise HTTPException(500, str(err))


@router.post('/{doc_id}/extract-key-info')
def extract_key_info_doc(doc_id: str, request: Request):
    try:
        return core.extract_key_information(request.state.user, doc_id)
    except Exception as err:
        raise HTTPException(500, str(err))


@router.post('/{doc_id}/structured-data')
def structured_data_doc(doc_id: str, request: Request, payload: dict = Body(default_factory=dict)):
    try:
        return core.extract_structured_data(request.state.user, doc_id, schema_hint=str(payload.get('schemaHint') or ''))
    except Exception as err:
        raise HTTPException(500, str(err))


@router.post('/{doc_id}/extract-tables-ai')
def extract_tables_ai_doc(doc_id: str, request: Request):
    try:
        return core.extract_tables_ai(request.state.user, doc_id)
    except Exception as err:
        raise HTTPException(500, str(err))


@router.post('/{doc_id}/translate')
def translate_doc(doc_id: str, request: Request, payload: dict = Body(...)):
    try:
        return core.translate_pdf_content(request.state.user, doc_id, str(payload.get('targetLanguage') or ''))
    except ValueError as err:
        raise HTTPException(400, str(err))
    except Exception as err:
        raise HTTPException(500, str(err))


@router.post('/{doc_id}/explain')
def explain_doc(doc_id: str, request: Request):
    try:
        return core.explain_technical_document(request.state.user, doc_id)
    except Exception as err:
        raise HTTPException(500, str(err))


@router.post('/{doc_id}/generate-report')
def generate_report_doc(doc_id: str, request: Request, payload: dict = Body(default_factory=dict)):
    try:
        return core.generate_report_from_pdf(request.state.user, doc_id, report_title=str(payload.get('title') or ''))
    except Exception as err:
        raise HTTPException(500, str(err))


@router.post('/ai-create')
def ai_create(request: Request, payload: dict = Body(...)):
    try:
        return core.ai_create_pdf(
            request.state.user,
            title=str(payload.get('title') or 'Generated Document'),
            prompt_text=str(payload.get('prompt') or ''),
        )
    except Exception as err:
        raise HTTPException(500, str(err))


@router.post('/image-tool')
def image_tool(
    file: UploadFile = File(...),
    action: str = Form('remove_bg'),
    width: int = Form(800),
    height: int = Form(600),
):
    try:
        raw = file.file.read(20 * 1024 * 1024 + 1)
        out = core.process_image_tool(raw, action=action, width=width, height=height)
        return Response(out, media_type='image/png', headers={'Cache-Control': 'no-store'})
    except Exception as err:
        raise HTTPException(400, str(err))
    finally:
        file.file.close()
