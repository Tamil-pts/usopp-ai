from fastapi import APIRouter,HTTPException,Request
from backend.core import accounts

router=APIRouter(tags=['Chopper MCP'])

def admin(request):
    if request.state.user.get('role')!='admin': raise HTTPException(403,'Only an administrator can view or change the MCP tool model connection.')

@router.get('/api/assist/mcp')
def settings(request:Request):
    base={'endpoint':str(request.base_url).rstrip('/')+'/api/mcp/','protocol':'MCP Streamable HTTP (2025-11-25)','authentication':'Bearer token or signed-in session',
            'tools':['project_context','understand_project','compare_explanation','read_source','find_variable','ladder_networks','validate_project','prepare_rule',
                     'build_engineering_model','get_project_structure','get_function_block','find_machine_function','trace_signal','get_execution_flow',
                     'validate_graph','get_engineering_blocks','get_engineering_relationships','get_engineering_tokens','compare_engineering_models','investigate_engineering_project','get_machine_context'],
            'machineContext':{'available':True,'automaticSourceContext':True,'runtime':'Virtual observations are distinguished from source facts and physical PLC values.'},
            'engineeringFoundation':{'automaticChatEnabled':False,'buildRequired':True,'validation':'Structural validity and unresolved semantics are reported separately.'},
            'sourceWrites':'Review and save in the uSOPp source editor.'}
    if request.state.user.get('role')=='admin':
        from backend.core import mcp_model
        base['modelConnection']=mcp_model.public_configuration()
    return base

@router.post('/api/assist/mcp/model')
def save_mcp_model(payload:dict,request:Request):
    admin(request)
    from backend.core import mcp_model
    return mcp_model.save_configuration(payload)

@router.post('/api/assist/mcp/model/check')
def check_mcp_model(request:Request):
    admin(request)
    from backend.core import mcp_model
    try:return mcp_model.check()
    except Exception as error:
        raise HTTPException(502,f'MCP model connection failed ({type(error).__name__}). Check its base URL, model and credential.') from None

@router.get('/api/assist/mcp/model/ollama-models')
def mcp_ollama_models(request:Request,baseUrl:str=''):
    admin(request)
    from backend.core import mcp_model
    from backend.core.ollama_client import list_models
    import requests
    cfg=mcp_model.configuration() or {}
    url=(baseUrl or cfg.get('baseUrl','') or 'http://127.0.0.1:11434').strip()
    try:return {'models':list_models(url)}
    except requests.RequestException as error:raise HTTPException(502,f'Cannot reach Ollama at {url} ({type(error).__name__}).') from None

@router.post('/api/assist/mcp/token')
def token(request:Request):
    from backend.core.accounts import SESSION_SECONDS
    return {'token':accounts.store.new_session(request.state.user['id']),'expiresInSeconds':SESSION_SECONDS,'message':'Copy this token now. It grants your account permissions and expires like an application session.'}

@router.post('/api/assist/mcp/revoke')
def revoke(payload:dict,request:Request):
    token=str(payload.get('token') or '')
    owner=accounts.store.user_for_token(token)
    if owner and owner['id']==request.state.user['id']:accounts.store.logout(token)
    return {'revoked':True}
