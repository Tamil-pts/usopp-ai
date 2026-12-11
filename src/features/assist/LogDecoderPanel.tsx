import {useRef,useState} from 'react';
import {ArrowLeft,Paperclip,X} from 'lucide-react';
import type {MetadataItem} from '../../../nami/src/types';
import {parseCSVMetadata,parseExcelMetadata,requireSheet2References,MetadataValidationError} from '../../../nami/src/utils/metadataParser';
import {ChatLogReply,type ChatLogData} from './ChatLogReply';
import type {ChatAttachment} from './chatFiles';
import './log-decoder-dialog.css';

function latestOf(attachments:ChatAttachment[],kind:ChatAttachment['kind']) {
 return [...attachments].reverse().find(a=>a.kind===kind);
}

export function LogDecoder({attachments=[],onClose,onExplain}:{attachments?:ChatAttachment[];onClose:()=>void;onExplain?:(capture:Record<string,unknown>)=>void}) {
 const logFile=useRef<HTMLInputElement>(null),metadataFile=useRef<HTMLInputElement>(null);
 const [initial]=useState(()=>({log:latestOf(attachments,'log'),workbook:latestOf(attachments,'metadata')}));
 const [logText,setLogText]=useState(initial.log?.text||''),[logName,setLogName]=useState(initial.log?.name||'Pasted log');
 const [metadata,setMetadata]=useState<MetadataItem[]>(initial.workbook?.metadata||[]),[metadataName,setMetadataName]=useState(initial.workbook?.name||'');
 const [data,setData]=useState<ChatLogData|null>(initial.log?{text:initial.log.text,logName:initial.log.name,metadata:initial.workbook?.metadata||[],metadataName:initial.workbook?.name||''}:null);
 const [error,setError]=useState('');
 const decode=()=>{
  setError('');
  if(!logText.trim()){setError('Attach the collected PLC log, or paste its complete lines here. Include the logged Group Code and decimal response buffer.');return;}
  setData({text:logText,logName,metadata,metadataName});
 };
 async function loadLog(file:File) {
  setError('');setData(null);
  if(file.size>20*1024*1024){setError(`${file.name}: choose a file smaller than 20 MB.`);return;}
  try{setLogText(await file.text());setLogName(file.name);}catch{setError('The log could not be read.');}
 }
 async function loadMetadata(file:File) {
  setError('');setData(null);
  try {
   const items=/\.csv$/i.test(file.name)?requireSheet2References(parseCSVMetadata(await file.text())):parseExcelMetadata(await file.arrayBuffer());
   if(!items.length)throw new Error('No metadata parameters found in this workbook.');
   setMetadata(items);setMetadataName(file.name);
  }catch(e){setMetadata([]);setMetadataName('');setError(e instanceof MetadataValidationError?e.message:e instanceof Error?e.message:'Could not read this metadata workbook.');}
 }
 return <section className="logDecoderPage" aria-labelledby="logDecoderTitle">
  <header><button type="button" className="btn" aria-label="Back to Engineering tools" onClick={onClose}><ArrowLeft size={16}/>Back</button><div><h2 id="logDecoderTitle">Log decoder · B&R socket / YBS socket</h2><p>Decodes recorded PLC captures from a B&R socket (SpinConnect) or a YBS socket (Embedded C) connection. Protocol is detected per frame; attach the matching metadata to map bytes to parameter names and values.</p></div></header>
  <div className="logDecoderBody">
   <p className="muted">Processing stays in this browser; this tool does not open a live PLC connection.</p>
   <label>Collected PLC log<textarea className="textInput" rows={6} value={logText} placeholder="writeBuffer: [...] for groupCode 20 ..." onChange={e=>{setLogText(e.target.value);setData(null);}} spellCheck={false}/></label>
   <div className="logDecoderActions">
    <button className="btn" onClick={()=>logFile.current?.click()}><Paperclip size={14}/>Upload log file</button>
    <button className="btn" onClick={()=>metadataFile.current?.click()}><Paperclip size={14}/>Upload metadata XLSX / CSV</button>
    <span className="logDecoderAttachment">{metadataName?<>Metadata: {metadataName}<button type="button" aria-label="Remove metadata" onClick={()=>{setMetadata([]);setMetadataName('');setData(null);}}><X size={13}/></button></>:'No metadata attached: request / frame checks only.'}</span>
   </div>
   <input hidden ref={logFile} type="file" accept=".txt,.log,.csv" onChange={async e=>{const f=e.target.files?.[0];e.target.value='';if(f)await loadLog(f);}}/>
   <input hidden ref={metadataFile} type="file" accept=".xlsx,.xls,.csv" onChange={async e=>{const f=e.target.files?.[0];e.target.value='';if(f)await loadMetadata(f);}}/>
   <div className="logDecoderActions"><button className="btn primary" disabled={!logText.trim()} onClick={decode}>Decode log</button><button className="btn" onClick={()=>{setLogText('');setLogName('Pasted log');setMetadata([]);setMetadataName('');setData(null);setError('');}}>Clear</button></div>
   {error&&<p role="alert">{error}</p>}
   {data&&<ChatLogReply data={data} onExplain={onExplain}/>}
  </div>
 </section>;
}
