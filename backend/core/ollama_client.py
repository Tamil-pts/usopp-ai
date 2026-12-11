"""Minimal Ollama REST client: list installed models and pull new ones.
Used by the Chopper model settings (chat connection) and the separate MCP
tool model connection, both of which may point at different Ollama hosts."""
import json
import threading
import requests
from backend.core.model_policy import request_options

LOCK=threading.Lock()
STATE={'phase':'idle','status':'','completed':0,'total':0,'error':'','model':''}
THREAD=None


def list_models(base_url):
    response=requests.get(base_url.rstrip('/')+'/api/tags',timeout=5,allow_redirects=False,**request_options({'baseUrl':base_url}))
    response.raise_for_status()
    return [item.get('name') for item in response.json().get('models',[]) if item.get('name')]


def pull_status():
    with LOCK:return dict(STATE)


def _update(**values):
    with LOCK:STATE.update(values)


def _run_pull(base_url,model):
    try:
        with requests.post(base_url.rstrip('/')+'/api/pull',json={'name':model,'stream':True},stream=True,timeout=(10,3600),**request_options({'baseUrl':base_url})) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line:continue
                event=json.loads(line)
                if event.get('error'):raise ValueError(event['error'])
                _update(status=event.get('status') or '',completed=event.get('completed') or 0,total=event.get('total') or 0)
        _update(phase='installed',status='Model installed.')
    except Exception as error:
        _update(phase='failed',error=str(error)[:300] or 'Ollama pull failed. Check that Ollama is running and reachable.')


def begin_pull(base_url,model):
    global THREAD
    model=str(model or '').strip()
    if not model:raise ValueError('Enter a model to pull, for example qwen2.5-coder:7b.')
    with LOCK:
        if THREAD and THREAD.is_alive():raise ValueError('A model pull is already running.')
        THREAD=threading.Thread(target=_run_pull,args=(base_url,model),name='ollama-model-pull',daemon=True)
        STATE.update(phase='pulling',status='Starting…',completed=0,total=0,error='',model=model)
        THREAD.start()
    return pull_status()
