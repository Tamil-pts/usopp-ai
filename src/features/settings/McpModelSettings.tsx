import {useEffect,useState} from 'react';
import {Cloud,Plug,RefreshCw} from 'lucide-react';
import {apiJson} from '../rules/library';

const PROVIDERS=[
 {id:'ollama',name:'Ollama',description:'Pick an installed model on an Ollama host',Icon:Plug},
 {id:'api',name:'API model',description:'A separate OpenAI-compatible endpoint and key',Icon:Cloud},
];

export function McpModelSettings({connection,onSaved}:{connection:any,onSaved:(value:any)=>void}){
 const [cfg,setCfg]=useState({useSeparateConnection:false,provider:'ollama',baseUrl:'http://127.0.0.1:11434',model:'',localOnly:true,hasApiKey:false});
 const [key,setKey]=useState(''),[clearKey,setClearKey]=useState(false);
 const [ollamaModels,setOllamaModels]=useState<string[]>([]);
 const [message,setMessage]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 useEffect(()=>{if(connection)setCfg(current=>({...current,...connection}))},[connection]);
 const patch=(value:Partial<typeof cfg>)=>{setCfg(current=>({...current,...value}));setMessage('')};
 const loadOllamaModels=()=>apiJson(`/api/assist/mcp/model/ollama-models?baseUrl=${encodeURIComponent(cfg.baseUrl||'')}`).then(result=>setOllamaModels(result.models||[])).catch(reason=>setError(reason.message));
 useEffect(()=>{if(cfg.useSeparateConnection&&cfg.provider==='ollama')void loadOllamaModels()},[cfg.useSeparateConnection,cfg.provider]);
 const save=async(check=false)=>{
  setBusy(true);setError('');setMessage('');try{
   const saved=await apiJson('/api/assist/mcp/model',{...cfg,apiKey:key,clearApiKey:clearKey});
   setCfg(saved);setKey('');setClearKey(false);onSaved(saved);
   if(check){const result=await apiJson('/api/assist/mcp/model/check',{});if(result.models?.length)setOllamaModels(result.models);setMessage(result.message)}
   else setMessage('MCP model connection saved.');
  }catch(reason:any){setError(reason.message)}finally{setBusy(false)}
 };
 return <div className="mcpModelSettings">
  <h4>Model used by MCP tools</h4>
  <label className="modelStartup"><input type="checkbox" checked={cfg.useSeparateConnection} disabled={busy} onChange={event=>patch({useSeparateConnection:event.target.checked})}/><span><b>Use a separate model for MCP tools</b><small>Off: the investigate_engineering_project tool uses only the embedded local model above. On: point it at a different Ollama host or API model, with its own key.</small></span></label>
  {cfg.useSeparateConnection&&<>
   <div className="modelModeGrid mcpProviderGrid" role="group" aria-label="MCP model connection">{PROVIDERS.map(({id,name,description,Icon})=><button type="button" key={id} disabled={busy} className={'modelMode '+(cfg.provider===id?'selected':'')} aria-pressed={cfg.provider===id} onClick={()=>patch({provider:id,baseUrl:id==='ollama'?'http://127.0.0.1:11434':''})}><Icon size={19}/><strong>{name}</strong><small>{description}</small></button>)}</div>
   <label>Service base URL<input className="textInput" disabled={busy} value={cfg.baseUrl} onChange={event=>patch({baseUrl:event.target.value})} placeholder={cfg.provider==='ollama'?'http://127.0.0.1:11434':'https://your-provider/v1'}/></label>
   {cfg.provider==='ollama'?<>
    <label>Installed model<select className="textInput" disabled={busy} value={cfg.model} onChange={event=>patch({model:event.target.value})}><option value="">{ollamaModels.length?'Choose an installed model…':'No installed models found'}</option>{ollamaModels.map(model=><option key={model} value={model}>{model}</option>)}</select></label>
    <div className="actions"><button type="button" className="btn" disabled={busy} onClick={()=>void loadOllamaModels()}><RefreshCw size={14}/>Refresh installed models</button></div>
   </>:<label>Model name<input className="textInput" disabled={busy} value={cfg.model} onChange={event=>patch({model:event.target.value})} placeholder="gpt-4o-mini"/></label>}
   <label>API key<input className="textInput" type="password" autoComplete="new-password" disabled={busy} value={key} onChange={event=>setKey(event.target.value)} placeholder={cfg.hasApiKey?'Saved; leave blank to keep it':'Optional for a local Ollama host'}/>{cfg.hasApiKey&&<span><input type="checkbox" checked={clearKey} onChange={event=>setClearKey(event.target.checked)}/> Remove saved key</span>}</label>
   <label className="modelStartup"><input type="checkbox" checked={cfg.localOnly} disabled={busy} onChange={event=>patch({localOnly:event.target.checked})}/><span><b>Local-only connection</b><small>Uncheck to allow a non-loopback HTTPS endpoint for this MCP connection.</small></span></label>
   <p><small>When this points at an external service, project source evidence retrieved by investigate_engineering_project is sent to it. Leave this off, or point it only at a host you trust with engineering source.</small></p>
   <div className="actions"><button className="btn primary" disabled={busy} onClick={()=>void save()}>Save MCP model</button><button className="btn" disabled={busy} onClick={()=>void save(true)}>Save & check</button></div>
  </>}
  {message&&<p className="modelFeedback" role="status">{message}</p>}{error&&<p className="failText" role="alert">{error}</p>}
 </div>;
}
