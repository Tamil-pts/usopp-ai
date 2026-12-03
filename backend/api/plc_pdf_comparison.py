"""PLC MatchView entry point using the existing immutable, account-owned file store."""
from fastapi import APIRouter, Body, Depends, File, Request, Response, UploadFile
from backend.api.document_comparison import private
from backend.core import document_comparison as core, document_pdf_comparison as pdf, plc_pdf_comparison as plc

router=APIRouter(prefix='/api/local/compare/plc-pdf',tags=['PLC PDF comparison'],dependencies=[Depends(private)])

def require_current(user,key):
    _,result,_=pdf.result_sources(user,key)
    if result.get('pdf',{}).get('mode')!='plc_networks' or result['pdf'].get('comparison_version',0)!=plc.engineering.VERSION:
        core.fail('Run Compare PLC PDFs again to apply source evidence checks.',409)

@router.post('/uploads')
def upload(request:Request,file:UploadFile=File(...)):
    try:
        if not (file.filename or '').lower().endswith('.pdf'):core.fail('Choose a PLC program PDF.',400)
        return core.upload(request.state.user,file.filename,file.file.read(plc.evidence.MAX_BYTES+1),plc_pdf=True)
    finally:file.file.close()

@router.post('/run')
def run(payload:dict,request:Request):
    return core.run(request.state.user,{**payload,'plc_networks':True})

@router.get('/results/{key}')
def result(key:str,request:Request,status:str='differences',offset:int=0,limit:int=100):
    return core.page(request.state.user,key,status,offset,limit)

@router.get('/results/{key}/networks/{row_id}/{side}.png')
def network(key:str,row_id:int,side:str,request:Request,overlay:bool=False,highlight:bool=False):
    return Response(plc.network_image(request.state.user,key,row_id,side,overlay,highlight),media_type='image/png')

@router.get('/results/{key}/export.csv')
def csv(key:str,request:Request,status:str='differences'):
    require_current(request.state.user,key)
    return Response(core.export_csv(request.state.user,key,core.plc_status_filter(status)),media_type='text/csv; charset=utf-8',
        headers={'Content-Disposition':f'attachment; filename="plc-networks-{key[:8]}.csv"'})

@router.get('/results/{key}/report.{format}')
def report(key:str,format:str,request:Request,status:str='differences',project_name:str='',project_id:str='',department:str='',base:str='',description:str='',approved_by:str='',objective_scope:str='',developed:str='',reviewed_by:str='',progress_id:str=''):
    if format not in {'html','pdf','docx'}:core.fail('Choose PDF, HTML or Word.',400)
    media={'html':'text/html; charset=utf-8','pdf':'application/pdf','docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}
    headers={'Content-Disposition':f'attachment; filename="plc-networks-{key[:8]}.{format}"'}
    if format=='html':headers['Content-Security-Policy']="default-src 'none'; style-src 'unsafe-inline'; img-src data:"
    metadata={'project_name':project_name,'project_id':project_id,'department':department,'base':base,'description':description,'approved_by':approved_by,'objective_scope':objective_scope,'developed':developed,'reviewed_by':reviewed_by}
    import json,re,time
    if progress_id and not re.fullmatch('[0-9a-f]{32}',progress_id):core.fail('Invalid export progress reference.',400)
    progress=None
    if progress_id:
        path,_=core.record(request.state.user,key,'results');target=path/f'export-progress-{progress_id}.json'
        last=[0.,'']
        def progress(done,total,phase):
            now=time.monotonic()
            if phase!=last[1] or done==total or now-last[0]>=1:
                pdf.save_cache(target,json.dumps({'done':done,'total':total,'phase':phase}).encode())
                last[:]=[now,phase]
        progress(0,0,'starting')
    try:data=plc.export_report(request.state.user,key,format,status,metadata,progress)
    except Exception:
        if progress:progress(0,0,'failed')
        raise
    return Response(data,media_type=media[format],headers={**headers,'Cache-Control':'private, no-store'})


@router.get('/results/{key}/export-progress/{token}')
def export_progress(key:str,token:str,request:Request):
    import json,re
    if not re.fullmatch('[0-9a-f]{32}',token):core.fail('Invalid export progress reference.',400)
    path,_=core.record(request.state.user,key,'results')
    target=path/f'export-progress-{token}.json'
    return json.loads(target.read_bytes()) if target.is_file() else {'done':0,'total':0,'phase':'starting'}

@router.get('/results/{key}/highlighted-{side}.pdf')
def highlighted(key:str,side:str,request:Request,status:str='differences'):
    require_current(request.state.user,key)
    return Response(pdf.annotated_pdf(request.state.user,key,side,status),media_type='application/pdf',
        headers={'Content-Disposition':f'attachment; filename="plc-{key[:8]}-{side}-highlighted.pdf"'})


@router.post('/results/{key}/correction-note')
def pdf_project_correction_note(key:str,request:Request,payload:dict=Body(default_factory=dict)):
    from uuid import uuid4
    from fastapi.responses import FileResponse
    from backend.core.correction_note_export import export_pdf_project_correction_note
    from backend.core.runtime import EXPORTS, RESOURCE_ROOT

    require_current(request.state.user,key)
    fmt='docx' if str(payload.get('format','pdf')).lower()=='docx' else 'pdf'
    out_dir=EXPORTS/'correction_notes'/uuid4().hex
    out_dir.mkdir(parents=True,exist_ok=True)
    out_path=out_dir/f'PLC_PDF_{key[:8]}_Software_Correction_Note.{fmt}'
    logo=RESOURCE_ROOT/'src'/'usopp_logo.png'
    export_pdf_project_correction_note(request.state.user,key,fmt,payload,out_path,logo)
    media='application/vnd.openxmlformats-officedocument.wordprocessingml.document' if fmt=='docx' else 'application/pdf'
    return FileResponse(out_path,filename=out_path.name,media_type=media)
