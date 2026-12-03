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
def ocr_searchable(doc_id: str, request: Request):
    try:
        return core.make_searchable_pdf(request.state.user, doc_id)
    except Exception as err:
        raise HTTPException(500, f'OCR conversion failed: {err}')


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
        out_path = core.encrypt_pdf(
            request.state.user,
            doc_id,
            user_password=str(payload.get('password') or ''),
            owner_password=str(payload.get('ownerPassword') or ''),
        )
        return FileResponse(out_path, filename=out_path.name, media_type='application/pdf')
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
