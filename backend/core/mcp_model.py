"""Optional separate model connection for MCP tool calls.

MCP tools follow the shared chat connection (embedded model only) by default.
An admin can instead point MCP specifically at Ollama or an API model with its
own base URL, model and API key — independent of what chat is configured to
use. This is only consulted by the investigate_engineering_project tool."""
import json
import os
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit

import requests
from fastapi import HTTPException
from backend.core.runtime import BASE
from backend.core.assist_model import _protect
from backend.core.model_policy import enforce as enforce_model_policy,request_options

CONFIG=BASE/'.usopp_assist_mcp_model.json'
LOCK=threading.RLock()


def configuration():
    with LOCK:
        if CONFIG.exists():
            try:
                saved=json.loads(CONFIG.read_text(encoding='utf-8'))
                if isinstance(saved,dict) and saved.get('useSeparateConnection'):return saved
            except (OSError,ValueError):pass
    return None


def effective_configuration():
    """The cfg investigate() should use, or None to keep the embedded-only default."""
    return configuration()


def public_configuration():
    cfg=configuration()
    if not cfg:return {'useSeparateConnection':False,'provider':'','baseUrl':'','model':'','localOnly':True,'hasApiKey':False}
    return {'useSeparateConnection':True,'provider':cfg.get('provider',''),'baseUrl':cfg.get('baseUrl',''),
            'model':cfg.get('model',''),'localOnly':bool(cfg.get('localOnly',True)),
            'hasApiKey':bool(cfg.get('apiKeyProtected') or cfg.get('apiKey'))}


def _key(cfg):
    return (_protect(cfg['apiKeyProtected'],True) if cfg.get('apiKeyProtected') else cfg.get('apiKey')) or ''


def save_configuration(payload):
    if not payload.get('useSeparateConnection'):
        with LOCK:CONFIG.unlink(missing_ok=True)
        return public_configuration()
    provider=payload.get('provider','ollama')
    if provider not in {'ollama','api'}:raise HTTPException(400,'MCP tools can use Ollama or an API model.')
    url=str(payload.get('baseUrl','')).strip().rstrip('/')
    parsed=urlsplit(url)
    if parsed.scheme not in {'http','https'} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise HTTPException(400,'Enter an HTTP/HTTPS base URL without credentials, query or fragment.')
    model=str(payload.get('model','')).strip()
    if not model or len(model)>200:raise HTTPException(400,'Enter an installed model or provider model ID for MCP tools.')
    local_only=payload.get('localOnly',provider=='ollama')
    if not isinstance(local_only,bool):raise HTTPException(400,'Local-only must be true or false.')
    try:enforce_model_policy({'provider':provider,'baseUrl':url,'localOnly':local_only})
    except ValueError as error:raise HTTPException(400,str(error)) from None
    with LOCK:
        existing=configuration() or {}
        cfg={'useSeparateConnection':True,'provider':provider,'baseUrl':url,'model':model,'localOnly':local_only,
             'contextSize':4096,'maxTokens':160,'responseTimeoutSeconds':120}
        if not payload.get('clearApiKey'):
            for key in ('apiKeyProtected','apiKey'):
                if existing.get(key):cfg[key]=existing[key]
        key=str(payload.get('apiKey','')).strip()
        if len(key)>4096:raise HTTPException(400,'API key is too long.')
        if key:
            cfg.pop('apiKey',None);cfg.pop('apiKeyProtected',None)
            cfg['apiKeyProtected' if os.name=='nt' else 'apiKey']=_protect(key)
        fd,name=tempfile.mkstemp(prefix='.usopp-mcp-model-',dir=BASE)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as stream:json.dump(cfg,stream)
            os.chmod(name,0o600);os.replace(name,CONFIG)
        finally:
            if Path(name).exists():Path(name).unlink()
    return public_configuration()


def check():
    cfg=configuration()
    if not cfg:return {'connected':False,'message':'MCP tools follow the shared chat connection (embedded model only).','models':[]}
    enforce_model_policy(cfg)
    if cfg['provider']=='ollama':
        from backend.core.ollama_client import list_models
        models=list_models(cfg['baseUrl'])
        installed=cfg['model'] in models
        return {'connected':installed,'message':'Ollama is running; selected model is installed.' if installed else 'Ollama is running. Select one of the installed models.','models':models}
    headers={'Authorization':'Bearer '+_key(cfg)} if _key(cfg) else {}
    response=requests.post(cfg['baseUrl']+'/chat/completions',json={'model':cfg['model'],'messages':[{'role':'user','content':'Reply with OK only.'}],'max_tokens':8},headers=headers,timeout=30,allow_redirects=False,**request_options(cfg))
    if response.status_code!=200:raise ValueError(f'MCP model endpoint returned HTTP {response.status_code}.')
    return {'connected':True,'message':'MCP API model responded.','models':[]}
