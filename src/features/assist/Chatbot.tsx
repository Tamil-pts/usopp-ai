import {useEffect,useRef,useState} from 'react';
import {Bot,FolderUp,Paperclip,Plus,Send,X} from 'lucide-react';
import {requestChopper} from './chopperRequest';
import {ChopperReply} from './ChopperReply';
import {ChopperActionCard} from './ChopperActionCard';
import {SpeechInput} from './SpeechInput';
import {useProjectIntelligence,ContextUsage} from './ProjectIntelligence';
import {readChatAttachment,copyChatText,type ChatAttachment} from './chatFiles';
import {FEATURES} from '../../shared/features';
import {stageBrowserProject} from '../validation/api';
import {trackPipelineCompletion} from './pipelineNotifications';
import './chopper-chat-panel.css';

type Choice={label:string;action:string};
type Message={role:'user'|'assistant';text:string;source?:string;evidence?:any[];contextUsage?:any;retrieval?:any;actionCard?:any;choices?:Choice[]};

export function Chatbot({projectPath,projectName,onOpenFeature}:{comparisonResult?:any;result?:any;projectPath:string;projectName:string;ruleResults?:any;onSourceSaved?:(path:string,name:string)=>void;onOpenFeature?:(feature:string)=>void}) {
 const [messages,setMessages]=useState<Message[]>([]);
 const [question,setQuestion]=useState('');
 const [attachments,setAttachments]=useState<ChatAttachment[]>([]);
 const [attachmentMenu,setAttachmentMenu]=useState(false);
 const [busy,setBusy]=useState(false),[progress,setProgress]=useState(''),[error,setError]=useState('');
 const [actionState,setActionState]=useState<any>(null);
 const picker=useRef<HTMLInputElement>(null),projectPicker=useRef<HTMLInputElement>(null),composer=useRef<HTMLTextAreaElement>(null),scroll=useRef<HTMLDivElement>(null);
 const controller=useRef<AbortController|null>(null),lock=useRef(false);
 const activeProjectPath=attachments.find(a=>a.kind==='project')?.projectPath||projectPath;
 const activeProjectName=attachments.find(a=>a.kind==='project')?.projectName||projectName;
 const intelligence=useProjectIntelligence(activeProjectPath);

 useEffect(()=>()=>controller.current?.abort(),[]);
 useEffect(()=>{if(scroll.current)scroll.current.scrollTop=scroll.current.scrollHeight;},[messages,progress]);

 const reply=(text:string,choices?:Choice[])=>setMessages(current=>[...current,{role:'assistant',text,choices}]);
 const newChat=()=>{controller.current?.abort();lock.current=false;setBusy(false);setProgress('');setMessages([]);setAttachments([]);setActionState(null);setQuestion('');setError('');};

 async function attach(files:File[]) {
  if(!files.length||lock.current)return;
  lock.current=true;setBusy(true);setProgress('Reading attachments…');setError('');
  try {
   const added:ChatAttachment[]=[];
   for(const file of files){try{added.push(await readChatAttachment(file));}catch(e){setError(e instanceof Error?e.message:`${file.name} could not be read.`);}}
   setAttachments(current=>[...current,...added]);
   if(added.length)reply(added.map(a=>`${a.name}: ${a.notice||'attached'}`).join('\n'),[{label:'Review and summarize this',action:'suggest:Review the attached file(s) and summarize what you find, including anything that looks wrong.'}]);
  } finally{lock.current=false;setBusy(false);setProgress('');}
 }

 async function attachProject(files:File[]) {
  if(!files.length||lock.current)return;
  lock.current=true;setBusy(true);setProgress('Uploading project folder…');setError('');
  try {
   const name=files[0].webkitRelativePath?.split('/')[0]||'Uploaded project';
   const staged=await stageBrowserProject({projectFiles:files,projectName:name},(uploaded,total)=>setProgress(`Uploading project folder… ${uploaded}/${total}`));
   const item:ChatAttachment={id:crypto.getRandomValues(new Uint32Array(2)).join('-'),name,kind:'project',text:'',projectPath:staged.projectPath,projectName:staged.projectName,notice:`${staged.uploadedFiles} files uploaded`};
   setAttachments(current=>[...current,item]);
   reply(`${name}: ${item.notice}. This project is now selected for your questions.`,[
    {label:'Explain machine functions',action:'suggest:Explain the machine functions and operating sequence of this project, with source evidence.'},
    {label:'Run ByteMap validation',action:'suggest:Run ByteMap validation on this project and summarize the results.'},
    {label:'Run full task pipeline',action:'suggest:Run the full task pipeline on this project: check byte packet, generate metadata, correction notes, validation report and project closure.'},
   ]);
  }catch(e){setError(e instanceof Error?e.message:'Project upload failed.');}
  finally{lock.current=false;setBusy(false);setProgress('');}
 }

 function choose(action:string) {
  if(lock.current)return;
  if(action.startsWith('suggest:')){void ask(action.slice(8));return;}
 }

 async function ask(textOverride?:string) {
  const text=(textOverride??question).trim();
  if(!text||lock.current)return;
  lock.current=true;setBusy(true);setError('');setQuestion('');setProgress('Preparing answer…');
  const history=messages.slice(-12).map(m=>({role:m.role,content:m.text.slice(0,8000)}));
  setMessages(current=>[...current,{role:'user',text}]);
  const abort=new AbortController();controller.current=abort;
  try {
   const documents=attachments.map(a=>({name:a.name,kind:a.kind,notice:a.notice,text:a.text?.slice(0,20000)||'',metadataParameters:a.metadata?.length}));
   const status=await requestChopper({
    task:'uSOPp.ai engineering assistant',
    _actionState:actionState,
    question:text.slice(0,20000),
    history,
    context:{offlineOnly:true,intelligenceProjectId:intelligence.state?.projectId,applicationFeatures:FEATURES,attachments:documents,projectPath:activeProjectPath,projectName:activeProjectName},
   },abort.signal,value=>{if(!abort.signal.aborted)setProgress(value.stage||'Preparing answer…');});
   if(abort.signal.aborted)return;
   const data=status.result;
   const actionCard=data?.type?.startsWith('action-')?data:undefined;
   if(data?._actionState)setActionState(data._actionState);
   else if(data?.type==='action-summary'||data?.type==='action-cancelled'||data?.type==='action-error'||data?.type==='action-pipeline-progress'){
    setActionState(null);
    if(data?.type==='action-summary'){
     if(data.actionId==='bytecheck')window.dispatchEvent(new CustomEvent('usopp-adopt-validation',{detail:data}));
     else if(data.actionId==='matchview')window.dispatchEvent(new CustomEvent('usopp-adopt-compare',{detail:data}));
    }
   }
   if(data?.type==='action-pipeline-progress'&&data.pipelineId)trackPipelineCompletion(data.pipelineId,data.projectName);
   setMessages(current=>[...current,{role:'assistant',text:data.answer||'No answer returned.',source:data.source,actionCard,evidence:[...(data.evidence||[]),...(data.helpEvidence||[])],contextUsage:data.contextUsage,retrieval:data.retrieval}]);
  } catch(reason) {
   if(!abort.signal.aborted)setError(reason instanceof Error?reason.message:'Chopper is unavailable.');
  } finally{if(!abort.signal.aborted){setBusy(false);setProgress('');lock.current=false;}}
 }

 return <section className="chopperPanel">
  <header className="chopperPanelHeader">
   <span className="chopperPanelAvatar"><Bot size={22}/></span>
   <div><h2>Chopper</h2><p>{activeProjectName||'Ask about your PLC engineering work'}</p></div>
   <button type="button" className="btn" onClick={newChat}><Plus size={14}/> New chat</button>
  </header>
  <div className="chopperPanelMessages" ref={scroll} role="log" aria-live="polite">
   {!messages.length&&<div className="chopperPanelWelcome"><Bot size={30}/><h3>How can I help?</h3><p>Ask a question, attach a document, or upload a project folder for context.</p></div>}
   {messages.map((message,index)=><article key={index} className={'chopperPanelMessage '+message.role}>
    <small>{message.role==='assistant'?'Chopper':'You'}</small>
    {message.actionCard?<ChopperActionCard card={message.actionCard} onAnswer={ans=>void ask(ans)} onOpenFeature={onOpenFeature} onUploadFile={()=>picker.current?.click()} onUploadFolder={()=>projectPicker.current?.click()} disabled={busy} attachedProjects={attachments.filter(a=>a.kind==='project'&&a.projectPath).map(a=>({name:a.projectName||a.name,projectPath:a.projectPath as string}))}/>:<ChopperReply text={message.text}/>}
    {message.role==='assistant'&&<ContextUsage usage={message.contextUsage} retrieval={message.retrieval}/>}
    {!!message.evidence?.length&&<details><summary>Evidence ({message.evidence.length})</summary>{message.evidence.map((item,i)=><div key={i}><b>{item.sourceId?`[${item.sourceId}] `:''}{item.file}{item.line?`:${item.line}`:''}</b><pre>{item.excerpt}</pre></div>)}</details>}
    {!!message.choices?.length&&<div className="chopperPanelChoices">{message.choices.map(choice=><button type="button" className="btn" key={choice.action} disabled={busy} onClick={()=>choose(choice.action)}>{choice.label}</button>)}</div>}
    {message.role==='assistant'&&!message.actionCard&&<button type="button" className="chatCopy" onClick={()=>void copyChatText(message.text)}>Copy reply</button>}
   </article>)}
   {busy&&<p className="chopperPanelBusy" role="status">{progress||'Chopper is thinking…'}</p>}
  </div>
  {error&&<p className="chopperPanelError" role="alert">{error}</p>}
  {attachments.length>0&&<div className="chopperPanelAttachments">{attachments.map(a=><span key={a.id}><Paperclip size={12}/>{a.name}<button type="button" aria-label={`Remove ${a.name}`} onClick={()=>setAttachments(current=>current.filter(x=>x.id!==a.id))}><X size={12}/></button></span>)}</div>}
  <form className="chopperPanelComposer" onSubmit={event=>{event.preventDefault();void ask();}}>
   <input hidden multiple type="file" ref={picker} onChange={e=>{const files=Array.from(e.target.files||[]);e.target.value='';void attach(files);}}/>
   <input hidden multiple type="file" ref={projectPicker} {...({webkitdirectory:'',directory:''} as any)} onChange={e=>{const files=Array.from(e.target.files||[]);e.target.value='';void attachProject(files);}}/>
   <div className="chopperPanelAttachMenu">
    <button type="button" className="btn" title="Attach files or a project folder" aria-label="Attach files or a project folder" aria-expanded={attachmentMenu} disabled={busy} onClick={()=>setAttachmentMenu(value=>!value)}><Paperclip size={16}/></button>
    {attachmentMenu&&<div className="chopperPanelAttachMenuList" role="menu"><button type="button" role="menuitem" onClick={()=>{setAttachmentMenu(false);picker.current?.click();}}><Paperclip size={14}/>Files</button><button type="button" role="menuitem" onClick={()=>{setAttachmentMenu(false);projectPicker.current?.click();}}><FolderUp size={14}/>Project folder</button></div>}
   </div>
   <textarea ref={composer} aria-label="Message Chopper" rows={2} value={question} disabled={busy} placeholder="Ask Chopper a question..." onChange={e=>setQuestion(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void ask();}}}/>
   <SpeechInput disabled={busy} onText={text=>setQuestion(current=>current.trim()?current+'\n'+text:text)}/>
   <button type="submit" className="btn primary" disabled={busy||!question.trim()} aria-label="Send"><Send size={14}/></button>
  </form>
 </section>;
}
