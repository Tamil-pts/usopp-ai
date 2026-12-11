import {useAccount} from '../account/AuthProvider';
import {visibleModules} from '../../shared/workspaceModules';
import {assistantTasks,type AssistantTask} from './taskActions';
import {useEffect,useRef,useState} from 'react';
import {createPortal} from 'react-dom';
import {Bot,Expand,FolderUp,Paperclip,Plus,Minus,Maximize2,Minimize2,Send,X} from 'lucide-react';
import {requestChopper} from './chopperRequest';
import {ChopperReply} from './ChopperReply';
import {SpeechInput} from './SpeechInput';
import {FEATURES} from '../../shared/features';
import {useProjectIntelligence,ContextUsage} from './ProjectIntelligence';
import {ChopperActionCard} from './ChopperActionCard';
import {stageBrowserProject} from '../validation/api';
import {readChatAttachment,type ChatAttachment} from './chatFiles';
import {navigateRoute} from '../../shared/navigation';
import {trackPipelineCompletion} from './pipelineNotifications';
import './chopper-quick-help.css';
import {openDashboardBuilder,isWorkHubDashboardRequest} from '../workhub/dashboards/bridge';

type WindowContext={page:string;label:string;projectName?:string;projectPath?:string;details?:Record<string,unknown>;findings?:any[];counts?:Record<string,number>};
type Choice={label:string;action:string};
type Message={role:'user'|'assistant';text:string;scope:string;source?:string;evidence?:any[];contextUsage?:any;retrieval?:any;actionCard?:any;choices?:Choice[]};

export function ChopperQuickHelp({context,onOpenChat,placement='floating'}:{context:WindowContext;onOpenChat:()=>void;placement?:'floating'|'top'}){
 const {user}=useAccount();const modules=visibleModules(user);
 const [open,setOpen]=useState(false),[question,setQuestion]=useState(''),[messages,setMessages]=useState<Message[]>([]);
 const [busy,setBusy]=useState(false),[progress,setProgress]=useState(''),[error,setError]=useState('');
 const [actionState,setActionState]=useState<any>(null);
 const [attachments,setAttachments]=useState<ChatAttachment[]>([]);
 const [attachmentMenu,setAttachmentMenu]=useState(false);
 const [maximized,setMaximized]=useState(false);
 const [minimized,setMinimized]=useState(false);
 const [hexPos,setHexPos]=useState<{x:number;y:number}|null>(()=>{
  try{const raw=localStorage.getItem('usopp-chopper-hex-pos');return raw?JSON.parse(raw):null;}catch{return null;}
 });
 const hexDrag=useRef<{pointerId:number;startX:number;startY:number;baseX:number;baseY:number;moved:boolean;lastPos:{x:number;y:number}|null}|null>(null);

 const projectPicker=useRef<HTMLInputElement>(null);
 const filePicker=useRef<HTMLInputElement>(null);
 const intelligence=useProjectIntelligence(open?context.projectPath||'':'');
 const launcher=useRef<HTMLButtonElement>(null),input=useRef<HTMLTextAreaElement>(null),scroll=useRef<HTMLDivElement>(null),controller=useRef<AbortController|null>(null),lock=useRef(false);
 const close=()=>{setOpen(false);setMinimized(false);launcher.current?.focus()};
 const newChat=()=>{setMessages([]);setError('');setAttachments([]);setActionState(null);setQuestion('');setProgress('');};
 const suggestedTasks=assistantTasks.filter(task=>modules.includes(task.module)&&(!user.isDemo||task.module!=='workhub')).slice(0,9);

 function clampHexPos(x:number,y:number){
  const width=64,height=72,margin=8;
  const maxX=Math.max(margin,window.innerWidth-width-margin);
  const maxY=Math.max(margin,window.innerHeight-height-margin);
  return {x:Math.min(Math.max(margin,x),maxX),y:Math.min(Math.max(margin,y),maxY)};
 }

 function onHexPointerDown(event:React.PointerEvent<HTMLButtonElement>){
  const rect=event.currentTarget.getBoundingClientRect();
  event.currentTarget.setPointerCapture(event.pointerId);
  hexDrag.current={pointerId:event.pointerId,startX:event.clientX,startY:event.clientY,baseX:rect.left,baseY:rect.top,moved:false,lastPos:null};
 }

 function onHexPointerMove(event:React.PointerEvent<HTMLButtonElement>){
  const drag=hexDrag.current;
  if(!drag||drag.pointerId!==event.pointerId)return;
  const dx=event.clientX-drag.startX,dy=event.clientY-drag.startY;
  if(!drag.moved&&(Math.abs(dx)>4||Math.abs(dy)>4))drag.moved=true;
  if(!drag.moved)return;
  const next=clampHexPos(drag.baseX+dx,drag.baseY+dy);
  drag.lastPos=next;
  const el=event.currentTarget;
  el.style.left=`${next.x}px`;el.style.top=`${next.y}px`;el.style.right='auto';el.style.bottom='auto';
 }

 function onHexPointerUp(event:React.PointerEvent<HTMLButtonElement>){
  const drag=hexDrag.current;
  if(!drag||drag.pointerId!==event.pointerId)return;
  hexDrag.current=null;
  if(drag.moved&&drag.lastPos){
   setHexPos(drag.lastPos);
   try{localStorage.setItem('usopp-chopper-hex-pos',JSON.stringify(drag.lastPos));}catch{/* per-viewer convenience only */}
  }else{
   setMinimized(false);
  }
 }

 useEffect(()=>{
  if(!hexPos)return;
  const onResize=()=>setHexPos(current=>current?clampHexPos(current.x,current.y):current);
  window.addEventListener('resize',onResize);
  return()=>window.removeEventListener('resize',onResize);
 },[hexPos]);

 useEffect(()=>()=>controller.current?.abort(),[]);
 useEffect(()=>{const openExternal=()=>{setOpen(true);setMinimized(false)};window.addEventListener('usopp-open-chopper',openExternal);return()=>window.removeEventListener('usopp-open-chopper',openExternal)},[]);
 useEffect(()=>{if(!open)return;input.current?.focus();const key=(event:KeyboardEvent)=>{if(event.key==='Escape'&&!(event.target instanceof Element&&event.target.closest('dialog[open]'))){event.preventDefault();close()}};window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key)},[open]);
 useEffect(()=>{if(scroll.current)scroll.current.scrollTop=scroll.current.scrollHeight},[messages,progress,open]);

 async function attachProject(files:File[]){
  if(!files.length||lock.current)return;
  lock.current=true;setBusy(true);setProgress('Uploading project folder…');setError('');
  try{
   const name=files[0].webkitRelativePath?.split('/')[0]||'Uploaded project';
   const staged=await stageBrowserProject({projectFiles:files,projectName:name});
   const item:ChatAttachment={id:crypto.getRandomValues(new Uint32Array(2)).join('-'),name,kind:'project',text:'',projectPath:staged.projectPath,projectName:staged.projectName,notice:`${staged.uploadedFiles} files`};
   setAttachments(curr=>[...curr,item]);
   setMessages(curr=>[...curr,{role:'assistant',scope:context.label,text:`Project folder uploaded: **${name}** (${staged.uploadedFiles} files). This project is now selected for your questions.`,choices:[
    {label:'Explain machine functions',action:'suggest:Explain the machine functions and operating sequence of this project, with source evidence.'},
    {label:'Run ByteMap validation',action:'suggest:Run ByteMap validation on this project and summarize the results.'},
    {label:'Run full task pipeline',action:'suggest:Run the full task pipeline on this project: check byte packet, generate metadata, correction notes, validation report and project closure.'},
   ]}]);
  }catch(e){setError((e as Error).message);}
  finally{lock.current=false;setBusy(false);setProgress('');}
 }

 async function attachFiles(files:File[]){
  if(!files.length||lock.current)return;
  lock.current=true;setBusy(true);setProgress('Reading files…');setError('');
  try{
   const added:ChatAttachment[]=[];
   for(const file of files){
    const item=await readChatAttachment(file);
    added.push(item);
   }
   setAttachments(curr=>[...curr,...added]);
   setMessages(curr=>[...curr,{role:'assistant',scope:context.label,text:`Attached ${added.length} file(s): ${added.map(a=>a.name).join(', ')}.`,choices:[
    {label:'Review and summarize this',action:'suggest:Review the attached file(s) and summarize what you find, including anything that looks wrong.'},
   ]}]);
  }catch(e){setError((e as Error).message);}
  finally{lock.current=false;setBusy(false);setProgress('');}
 }

 function choose(action:string){
  if(lock.current)return;
  if(action.startsWith('suggest:')){void ask(action.slice(8));return;}
 }

 function start(task:AssistantTask){
  const taskMap:Record<string,string>={
   frd: 'Create an FRD',
   mom: 'Create meeting minutes and MOM',
   test: 'Create a test report',
   fat: 'Create a FAT document',
   closure: 'Create a closure report',
   flowchart: 'Create flowchart and infographic',
   mindmap: 'Create mind map and subsystem breakdown',
   project: 'Create new project pack',
   compare: 'Compare two projects in MatchView',
   validation: 'Validate project in ByteMap',
   pipeline: 'Run the full task pipeline on this project: check byte packet, generate metadata, correction notes, validation report and project closure.',
  };
  void ask(taskMap[task.id]||`Create ${task.name}`);
 }

 async function ask(text=question,guideOnly=false){
  text=text.trim();if(!text||lock.current)return;lock.current=true;setBusy(true);setError('');setQuestion('');setProgress('Preparing help…');
  const scope=context.label,abort=new AbortController();controller.current=abort;
  const history=messages.slice(-6).map(message=>({role:message.role,content:`[${message.scope}] ${message.text.slice(0,1600)}`}));
  setMessages(current=>[...current.slice(-29),{role:'user',text,scope}]);
  try{
   if(!guideOnly&&!actionState&&isWorkHubDashboardRequest(text)){
    openDashboardBuilder(text);setMessages(current=>[...current,{role:'assistant',scope,text:'I opened My Dashboard in WorkHub. Review the proposed widget and layout settings there, apply them to the editor, then save when ready.',source:'dashboard-builder'}]);close();return;
   }
   const documents=attachments.map(a=>({name:a.name,kind:a.kind,projectPath:a.projectPath,projectName:a.projectName,text:a.text?.slice(0,10000)||''}));
   const status=await requestChopper({
    task:guideOnly?'Window assistant':'Chopper conversation',
    guideOnly,
    _actionState:actionState,
    attachments:documents,
    question:text.slice(0,4000),
    history,
    context:{
     offlineOnly:true,
     availableTasks:assistantTasks.filter(t=>modules.includes(t.module)).map(t=>({id:t.id,name:t.name,description:t.description})),
     taskExecutionPolicy:'Execute requested actions using Chopper Command Layer cards.',
     intelligenceProjectId:intelligence.state?.projectId,
     applicationFeatures:FEATURES,
     attachments:documents,
     projectPath:attachments.find(a=>a.kind==='project')?.projectPath||context.projectPath,
     projectName:attachments.find(a=>a.kind==='project')?.projectName||context.projectName,
     currentWindow:{page:context.page,details:context.details,findings:context.findings},
     counts:context.counts
    }
   },abort.signal,value=>setProgress(value.stage||'Preparing answer…'));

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

   setMessages(current=>[...current,{
    role:'assistant',
    scope,
    text:data.answer||'Open full Chat for a detailed project analysis.',
    source:data.source,
    actionCard,
    evidence:[...(data.evidence||[]),...(data.helpEvidence||[])],
    contextUsage:data.contextUsage,
    retrieval:data.retrieval
   }]);
  }catch(reason){if(!abort.signal.aborted)setError(reason instanceof Error?reason.message:'Chopper is unavailable.')}
  finally{if(!abort.signal.aborted){setBusy(false);setProgress('');lock.current=false}}
 }

 return <><button type="button" ref={launcher} className={'btn chopperQuickLauncher '+(open?'selected':'')} title="Ask Chopper or start a task" aria-label="Open Chopper chat" aria-haspopup="dialog" aria-expanded={open} aria-controls="chopper-quick-help" onClick={()=>open?close():setOpen(true)}><Bot size={20}/><span>{placement==='top'?'Chopper / Start a task':'Chopper'}</span>{busy&&<i className="chopperBusyDot"/>}</button>{open&&createPortal(minimized ? (
   <button
    type="button"
    className="chopperHexagonWidget"
    style={hexPos?{left:hexPos.x,top:hexPos.y,right:'auto',bottom:'auto'}:undefined}
    onPointerDown={onHexPointerDown}
    onPointerMove={onHexPointerMove}
    onPointerUp={onHexPointerUp}
    onPointerCancel={onHexPointerUp}
    title="Chopper is minimized — click to restore, drag to move"
    aria-label="Restore Chopper (drag to move)"
   >
    <div className="chopperHexagonInner">
     <Bot size={24}/>
     {busy&&<span className="chopperHexBusyDot"/>}
    </div>
    <span className="chopperHexBadge">Chopper</span>
   </button>
  ) : (<section id="chopper-quick-help" role="dialog" aria-modal="false" aria-labelledby="chopper-quick-title" className={'chopperQuickPanel'+(placement==='top'?' topCentered':'')+(maximized?' isMaximized':'')}>
   <header>
    <span className="chopperQuickAvatar"><Bot size={22}/></span>
    <div><h2 id="chopper-quick-title">Chopper</h2><p>{context.label}</p></div>
    <div className="chopperHeaderActions">
     <button type="button" className="btn chopperNewChatBtn" title="Start a fresh conversation" aria-label="New chat" onClick={newChat}><Plus size={14}/><span>New</span></button>
     <button type="button" className="btn" title="Minimize panel" aria-label="Minimize" onClick={()=>setMinimized(true)}><Minus size={15}/></button>
     <button type="button" className="btn" title={maximized?'Restore size':'Maximize window'} aria-label={maximized?'Restore':'Maximize'} onClick={()=>setMaximized(m=>!m)}>{maximized?<Minimize2 size={15}/>:<Maximize2 size={15}/>}</button>
     <button type="button" className="btn" title="Open full Chat" aria-label="Open full Chopper Chat" onClick={()=>{close();onOpenChat()}}><Expand size={15}/></button>
     <button type="button" className="btn" aria-label="Close Chopper chat" onClick={close}><X size={17}/></button>
    </div>
   </header>
   <div className="chopperQuickMessages" ref={scroll} role="log" aria-label="Chopper conversation" aria-live="polite">
    {!messages.length&&<div className="chopperQuickWelcome">
     <Bot size={28}/><h3>How can I help?</h3>
     <p>Ask a question, attach a file, or upload a project folder for context.</p>
     {!!suggestedTasks.length&&<div className="chopperQuickChoices">{suggestedTasks.map(task=><button type="button" className="btn" key={task.id} onClick={()=>start(task)}>{task.name}</button>)}</div>}
    </div>}
    {messages.map((message,index)=><article key={index} className={'chopperQuickMessage '+message.role}>
     <small>{message.role==='assistant'?'Chopper':'You'} · {message.scope}</small>
     {message.actionCard?<ChopperActionCard card={message.actionCard} onAnswer={ans=>void ask(ans)} onOpenFeature={feature=>{close();const target=feature==='workhub'?'home':feature;if(target&&target!=='chatbot'){navigateRoute({page:target});}else{onOpenChat();}}} onUploadFolder={()=>projectPicker.current?.click()} onUploadFile={()=>filePicker.current?.click()} disabled={busy} attachedProjects={attachments.filter(a=>a.kind==='project'&&a.projectPath).map(a=>({name:a.projectName||a.name,projectPath:a.projectPath as string}))}/>:<ChopperReply text={message.text}/>}
     {message.role==='assistant'&&<ContextUsage usage={message.contextUsage} retrieval={message.retrieval}/>}
     {!!message.evidence?.length&&<details><summary>Evidence ({message.evidence.length})</summary>{message.evidence.map((item,i)=><div key={i}><b>{item.sourceId?`[${item.sourceId}] `:''}{item.file}{item.line?`:${item.line}`:''}</b><pre>{item.excerpt}</pre></div>)}</details>}
     {!!message.choices?.length&&<div className="chopperQuickChoices">{message.choices.map(choice=><button type="button" className="btn" key={choice.action} disabled={busy} onClick={()=>choose(choice.action)}>{choice.label}</button>)}</div>}
     {message.source==='local-window-guide'&&<small>Workflow guide · deterministic results remain in the workspace.</small>}
    </article>)}
    {busy&&<p className="chopperQuickBusy" role="status">{progress||'Chopper is thinking…'}</p>}
   </div>
   {error&&<p className="chopperQuickError" role="alert">{error}</p>}
   {attachments.length>0&&<div className="chopperQuickAttachments">{attachments.map(att=><span key={att.id} className="quickAttachChip"><Paperclip size={12}/>{att.name}<button type="button" onClick={()=>setAttachments(curr=>curr.filter(a=>a.id!==att.id))}><X size={12}/></button></span>)}</div>}
   <div className="chopperQuickSuggestions"><button type="button" className="btn" disabled={busy} onClick={()=>void ask('Explain how to use this window, step by step.',true)}>Window guide</button><button type="button" className="btn" disabled={busy} onClick={()=>void ask('Explain the current reported findings and the next action. Do not infer a pass or failure without evidence.')}>Explain findings</button></div>
   <form onSubmit={event=>{event.preventDefault();void ask()}}><label className="chopperQuickInputLabel" htmlFor="chopper-quick-question">Ask Chopper</label>
    <input type="file" multiple hidden ref={projectPicker} {...({webkitdirectory:'',directory:''} as any)} onChange={e=>{const f=Array.from(e.target.files||[]);e.target.value='';void attachProject(f);}}/>
    <input type="file" multiple hidden ref={filePicker} onChange={e=>{const f=Array.from(e.target.files||[]);e.target.value='';void attachFiles(f);}}/>
    <div>
     <div className="chopperQuickAttachMenuWrap">
      <button type="button" className="btn chatAttachButton" title="Attach files or a project folder" aria-label="Attach files or a project folder" aria-expanded={attachmentMenu} disabled={busy} onClick={()=>setAttachmentMenu(v=>!v)}><Paperclip size={16}/></button>
      {attachmentMenu&&<div className="chopperQuickAttachMenu" role="menu"><button type="button" role="menuitem" onClick={()=>{setAttachmentMenu(false);filePicker.current?.click();}}><Paperclip size={14}/>Files</button><button type="button" role="menuitem" onClick={()=>{setAttachmentMenu(false);projectPicker.current?.click();}}><FolderUp size={14}/>Project folder</button></div>}
     </div>
     <textarea ref={input} id="chopper-quick-question" rows={2} maxLength={4000} value={question} placeholder="Ask Chopper a question..." onChange={event=>setQuestion(event.target.value)} onKeyDown={event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.nativeEvent.isComposing){event.preventDefault();void ask()}}}/>
     <SpeechInput disabled={busy} maxLength={4000-question.length-(question.trim()?1:0)} onText={text=>{setQuestion(current=>current.trim()?current+'\n'+text:text);setError('');requestAnimationFrame(()=>input.current?.focus());}}/>
     <button type="submit" className="btn primary" disabled={busy||!question.trim()} aria-label="Send"><Send size={18}/></button>
    </div>
   </form>
  </section>),document.body)}</>;
}
