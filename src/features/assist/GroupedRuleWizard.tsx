import {HmiReferenceChecks} from './HmiReferenceChecks';
import {LadderRequirementsForm} from './LadderRequirementsForm';
import {useEffect,useState} from 'react';
import {apiJson,CATEGORIES,DEPARTMENTS} from '../rules/library';
import catalogData from './hmiPropertyCatalog.json';
import {guideFor} from './ruleCategoryGuide';
import './grouped-rule-wizard.css';
import {isModuleSerialRule,ModuleSerialRuleEditor} from './ModuleSerialRule';
import {RuleReference} from '../rules/RuleReference';
import {StructuredRuleSummary} from '../rules/StructuredRuleSummary';

const catalog=catalogData as Record<string,{classId:string;properties:string[]}>;
const newVariant=()=>({entity:'Control',controlType:'String',name:'',nameMatch:'exact',classId:'',properties:{} as Record<string,string>,texts:[] as any[],snippets:[] as any[],textGroupFile:''});
const newCheck=(type='logic'):any=>({type,file:'',groupMode:'none',groupCodes:'',alternatives:[''],acceptedLogicAlternatives:[],declarationText:'',declarationFile:'',variants:[newVariant()],acceptedHmiAlternatives:[],crossChecks:[],networks:[],ladderAlternatives:[]});
function PropertyForm({variant,onChange}:{variant:any;onChange:(value:any)=>void}){
 const [pasted,setPasted]=useState(''),[error,setError]=useState(''),[custom,setCustom]=useState('');
 const keys=variant.entity==='DataPoint'?['PLCType','VCType','StringLength','UpdateTime','ConnectingVisus']:[...new Set(catalog[variant.controlType||'String']?.properties||[])].sort();
 // Older drafts contain blank fields from the global property list. These are
 // not requirements and must not become defaults for the selected control.
 const extraKeys=[...new Set<string>([
  ...(variant.additionalProperties||[]),
  ...Object.keys(variant.properties||{}).filter(key=>String(variant.properties[key]??'').trim()!=='')
 ])].filter(key=>!keys.includes(key)).sort();
 const setProperty=(key:string,value:string)=>onChange({...variant,properties:{...variant.properties,[key]:value}});
 const addProperty=()=>{const key=custom.trim();if(!key)return;onChange({...variant,additionalProperties:[...new Set([...(variant.additionalProperties||[]),key])]});setCustom('')};
 const removeProperty=(key:string)=>{const properties={...variant.properties};delete properties[key];onChange({...variant,properties,additionalProperties:(variant.additionalProperties||[]).filter((name:string)=>name!==key)})};
 const importProperties=()=>{try{const next={...variant,properties:{...variant.properties}};for(const line of pasted.split(/\r?\n/)){if(!line.trim())continue;const index=line.indexOf('=');if(index<1)throw Error('Use Property = Value on each line.');const key=line.slice(0,index).trim(),value=line.slice(index+1).trim();if(key==='Name')next.name=value;else if(key==='Name matching')next.nameMatch=value.toLowerCase();else next.properties[key]=value}onChange(next);setError('');setPasted('')}catch(e:any){setError(e.message)}};
 const updateRows=(key:string,index:number,patch:any)=>onChange({...variant,[key]:(variant[key]||[]).map((row:any,i:number)=>i===index?{...row,...patch}:row)});
 return <div className="hmiPropertyForm">
  {variant.entity!=='DataPoint'&&<HmiReferenceChecks variant={variant} onChange={onChange}/>}
  {variant.entity==='DataPoint'&&<label>Datasource folders (separated by /)<input value={(variant.ancestorFolders||[]).join('/')} onChange={event=>onChange({...variant,ancestorFolders:event.target.value.split('/').map(value=>value.trim()).filter(Boolean)})}/></label>}
  <div className="groupedFields"><label>Object type<select value={variant.entity==='DataPoint'?'DataPoint':variant.controlType||'String'} onChange={e=>onChange({...variant,controlType:e.target.value,entity:['Page','TextGroup','TextSnippet','DataPoint'].includes(e.target.value)?e.target.value:'Control',classId:catalog[e.target.value]?.classId||''})}>{variant.entity==='DataPoint'&&<option value="DataPoint">Datasource point</option>}{Object.keys(catalog).map(type=><option key={type}>{type}</option>)}</select></label><label>Object / control name<input value={variant.name||''} onChange={e=>onChange({...variant,name:e.target.value})} placeholder="String or Numeric_1"/></label><label>Name matching<select value={variant.nameMatch||'exact'} onChange={e=>onChange({...variant,nameMatch:e.target.value})}><option value="exact">Exact name</option><option value="prefix">Prefix (String matches String_1)</option></select></label><label>Class ID (optional)<input value={variant.classId||''} placeholder={catalog[variant.controlType||'String']?.classId||'Not checked'} onChange={e=>onChange({...variant,classId:e.target.value})}/></label></div>
  <p>Fill only the properties you need. Blank = do not check. &lt;None&gt; = explicitly unassigned. &lt;empty&gt; = an empty property value. Every filled property must match on the same object.</p>
  <details><summary>Paste property names and values</summary><textarea value={pasted} onChange={e=>setPasted(e.target.value)} placeholder={'Name = String\nName matching = Prefix\nInputTouchpad = AlphaPadQVGA\nValueDatapoint = Local.PMS_LotName'}/><button type="button" className="btn" onClick={importProperties}>Fill form from properties</button>{error&&<p role="alert">{error}</p>}</details>
  <h4>{variant.controlType||'String'} properties ({keys.length})</h4>
  <div className="hmiAllProperties">{keys.map(key=><label key={key}><span>{key}</span><input aria-label={key} value={variant.properties?.[key]||''} onChange={e=>setProperty(key,e.target.value)} placeholder="Not checked"/></label>)}</div>
  {extraKeys.length>0&&<section><h4>Additional configured properties</h4><p>These were added manually or loaded from your reference or saved rule. Remove any that are not needed for this control.</p><div className="hmiAllProperties">{extraKeys.map(key=><div key={key}><label><span>{key}</span><input aria-label={key} value={variant.properties?.[key]||''} onChange={e=>setProperty(key,e.target.value)} placeholder="Not checked"/></label><button className="btn" type="button" onClick={()=>removeProperty(key)}>Remove {key}</button></div>)}</div></section>}
  <div className="actions"><input aria-label="Additional property name" value={custom} onChange={e=>setCustom(e.target.value)} placeholder="Another property name"/><button className="btn" type="button" disabled={!custom.trim()} onClick={addProperty}>Add property</button></div>
  {(keys.includes('TextGroup')||extraKeys.includes('TextGroup')||variant.entity==='TextGroup'||variant.textGroupFile||variant.texts?.length>0||variant.snippets?.length>0)&&<><section><h4>Text group / dropdown values</h4>{variant.entity!=='TextGroup'&&<label>Text group file in this HMI target<input value={variant.textGroupFile||''} onChange={e=>onChange({...variant,textGroupFile:e.target.value})} placeholder="Process_Material.txtgrp"/></label>}<p>Use the dropdown index (0, 1, 2…), language and expected text. Keep snippet references such as {'{password_level_1}'} in the text.</p>
   {(variant.texts||[]).map((row:any,index:number)=><div className="groupedRow" key={index}><input aria-label="Text index" value={row.index} placeholder="Index" onChange={e=>updateRows('texts',index,{index:e.target.value})}/><input aria-label="Language" value={row.language} placeholder="en" onChange={e=>updateRows('texts',index,{language:e.target.value})}/><input aria-label="Expected text" value={row.value} placeholder="Enabled or SPIN{MACHINE_INSTALLED_YEAR}" onChange={e=>updateRows('texts',index,{value:e.target.value})}/><button type="button" className="btn" onClick={()=>onChange({...variant,texts:variant.texts.filter((_:any,i:number)=>i!==index)})}>Remove</button></div>)}
   <button type="button" className="btn" onClick={()=>onChange({...variant,texts:[...(variant.texts||[]),{index:'',language:'en',value:''}]})}>+ Add text / dropdown value</button>
  </section>
  <section><h4>Snippet datapoint mappings</h4><p>Each {'{snippet}'} in a checked text must have a declaration and a mapped datapoint in that text group.</p>{(variant.snippets||[]).map((row:any,index:number)=><div className="groupedRow" key={index}><input aria-label="Snippet name" value={row.name} placeholder="MACHINE_INSTALLED_YEAR" onChange={e=>updateRows('snippets',index,{name:e.target.value})}/><select aria-label="Snippet type" value={row.classId||''} onChange={e=>updateRows('snippets',index,{classId:e.target.value})}><option value="">Any type</option><option value="0x00002001">Numeric</option><option value="0x00002002">String</option></select><input aria-label="Snippet datapoint" value={row.datapoint} placeholder="Local.MACHINE_INSTALLED_YEAR" onChange={e=>updateRows('snippets',index,{datapoint:e.target.value})}/><button type="button" className="btn" onClick={()=>onChange({...variant,snippets:variant.snippets.filter((_:any,i:number)=>i!==index)})}>Remove</button></div>)}<button type="button" className="btn" onClick={()=>onChange({...variant,snippets:[...(variant.snippets||[]),{name:'',datapoint:'',classId:''}]})}>+ Add snippet mapping</button></section></>}
 </div>;
}

function CheckForm({check,onChange,onRemove,label}:{check:any;onChange:(value:any)=>void;onRemove:()=>void;label:string}){
 const [showCross,setShowCross]=useState(false),[referenceLimit,setReferenceLimit]=useState(30);
 const hmi=check.type==='hmi',ladder=check.type==='ladder';
 const patch=(value:any)=>onChange({...check,...value});
 if(check.type==='reference')return <article className="groupedCheck"><header><h3>{label}</h3><button className="btn danger" type="button" onClick={onRemove}>Remove check</button></header><RuleReference check={check} renderDefinition={definition=><StructuredRuleSummary checks={[definition]}/>} onMakeEditable={definition=>onChange({...definition,name:check.name})}/></article>;
 return <article className="groupedCheck"><header><h3>{label}</h3><button className="btn danger" type="button" onClick={onRemove}>Remove check</button></header>
  <div className="groupedFields"><label>Check type<select value={check.type} onChange={e=>patch({type:e.target.value})}><option value="logic">PLC logic / declaration / file</option><option value="hmi">HMI properties / text group</option><option value="ladder">Ladder networks (.ld)</option></select></label><label>{label.startsWith('Cross reference')?'Cross reference file / subroutine / HMI screen':hmi?'HMI file / screen':'File / subroutine'}<input value={check.file||''} onChange={e=>patch({file:e.target.value})} placeholder={hmi?'Logical/T30_5/Pages/Process*.page':'mms_nw_rCyclic.st'}/></label></div>
  {hmi?<p>Screen name: Process finds Process.page or Process.pages. Process* checks every screen starting with Process. Ping# finds Ping anywhere in the filename; pages# finds filenames containing pages. Both .page and .pages are accepted for screen patterns, ignoring case. Each matching file in the active HMI folder is checked separately. The folder is resolved from the same active configuration shown in Validation; inactive folders are excluded. For layers or text groups, include .layer or .txtgrp.</p>:<p>Enter a filename, a subroutine path such as mms_nw_r\Cyclic.st, or a full project path such as Logical/SpinConnect/mms_nw_r/mms_nw_rCyclic.st. Both / and \ are accepted. Every matching file is checked; use a full project path to choose one target. * is allowed. Task-relative names also support equivalent B&R task layouts, including Cyclic.st, taskCyclic.st and legacy task.src. Use a full Logical/... path to select one exact file.</p>}
  {ladder?<LadderRequirementsForm networks={check.networks||[]} alternatives={check.ladderAlternatives||[]} onChange={networks=>patch({networks})} onAlternativesChange={ladderAlternatives=>patch({ladderAlternatives})}/>:hmi?<><section className="groupedVariant"><h4>Primary HMI configuration — {check.file||'file not configured'}</h4><PropertyForm variant={check.variants?.[0]||newVariant()} onChange={value=>patch({variants:[value]})}/></section>{(check.acceptedHmiAlternatives||[]).map((alternative:any,index:number)=><section className="groupedVariant" key={index}><h4>Accepted HMI configuration {index+1}</h4><label>HMI file / screen<input value={alternative.file||''} onChange={event=>patch({acceptedHmiAlternatives:check.acceptedHmiAlternatives.map((item:any,i:number)=>i===index?{...item,file:event.target.value}:item)})} placeholder="Logical/T30_5/Pages/Process*.page"/></label><PropertyForm variant={alternative.variant||newVariant()} onChange={variant=>patch({acceptedHmiAlternatives:check.acceptedHmiAlternatives.map((item:any,i:number)=>i===index?{...item,variant}:item)})}/><button className="btn danger" type="button" onClick={()=>patch({acceptedHmiAlternatives:check.acceptedHmiAlternatives.filter((_:any,i:number)=>i!==index)})}>Remove accepted HMI configuration</button></section>)}</>:<>
   <div className="groupedFields"><label>Group Code scope<select value={check.groupMode||'none'} onChange={e=>patch({groupMode:e.target.value})}><option value="none">Whole file (no Group Code scope)</option><option value="selected">Selected Group Codes</option><option value="all">All Group Codes</option><option value="exclude">All except these Group Codes</option></select></label>{['selected','exclude'].includes(check.groupMode)&&<label>{check.groupMode==='exclude'?'Excluded Group Codes':'Required Group Codes'}<input value={Array.isArray(check.groupCodes)?check.groupCodes.join(', '):check.groupCodes||''} onChange={e=>patch({groupCodes:e.target.value})} placeholder="140, 40, 50"/></label>}</div>
   <label>Expected logic<textarea spellCheck={false} value={check.alternatives?.[0]||''} onChange={e=>patch({alternatives:[e.target.value]})} placeholder="Paste one complete source block"/></label>
   <label>Variable declarations (optional)<textarea spellCheck={false} value={check.declarationText||''} onChange={e=>patch({declarationText:e.target.value})} placeholder={'Alarm_EN_Delay : UDINT / RETAIN / global\nTemp_nw_snd_buffer : ARRAY[0..49] OF USINT / local\nLot_Name : STRING[50] / local'}/></label><label>Declaration file (optional)<input value={check.declarationFile||''} onChange={e=>patch({declarationFile:e.target.value})} placeholder="Global.var or the subroutine declaration file"/></label>
   {(check.acceptedLogicAlternatives||[]).map((alternative:any,index:number)=><section className="groupedVariant" key={index}><h4>Accepted PLC configuration {index+1}</h4><div className="groupedFields"><label>File / subroutine<input value={alternative.file||''} onChange={e=>patch({acceptedLogicAlternatives:check.acceptedLogicAlternatives.map((item:any,i:number)=>i===index?{...item,file:e.target.value}:item)})} placeholder="mms_nw_r/Cyclic.st"/></label><label>Declaration file (optional)<input value={alternative.declarationFile||''} onChange={e=>patch({acceptedLogicAlternatives:check.acceptedLogicAlternatives.map((item:any,i:number)=>i===index?{...item,declarationFile:e.target.value}:item)})} placeholder="Global.var or local .var file"/></label></div><label>Accepted logic<textarea spellCheck={false} value={alternative.logic||''} onChange={e=>patch({acceptedLogicAlternatives:check.acceptedLogicAlternatives.map((item:any,i:number)=>i===index?{...item,logic:e.target.value}:item)})} placeholder="Paste the accepted source block for this file"/></label><label>PLC tags and datatypes<textarea spellCheck={false} value={alternative.declarationText||''} onChange={e=>patch({acceptedLogicAlternatives:check.acceptedLogicAlternatives.map((item:any,i:number)=>i===index?{...item,declarationText:e.target.value}:item)})} placeholder={'MMS_MACHINE_STATUS : DINT / global\nTemp_buffer : ARRAY[0..49] OF USINT / local'}/></label><button type="button" className="btn danger" onClick={()=>patch({acceptedLogicAlternatives:check.acceptedLogicAlternatives.filter((_:any,i:number)=>i!==index)})}>Remove accepted configuration</button></section>)}
  </>}
  <div className="logicExtensionChoices">{!ladder&&<button type="button" className="btn" onClick={()=>hmi?patch({acceptedHmiAlternatives:[...(check.acceptedHmiAlternatives||[]),{file:check.file||'',variant:structuredClone(check.variants?.[0]||newVariant())}]}):patch({acceptedLogicAlternatives:[...(check.acceptedLogicAlternatives||[]),{file:check.file||'',logic:check.alternatives?.[0]||'',declarationText:check.declarationText||'',declarationFile:check.declarationFile||''}]})}>{hmi?'+ Accepted HMI configuration':'+ Accepted PLC configuration'}</button>}<button type="button" className="btn" onClick={()=>patch({crossChecks:[...(check.crossChecks||[]),newCheck(check.type)]})}>+ Cross reference</button><span>Any one complete configuration can match. Choose AND or OR for cross references below.</span></div>
  {check.crossChecks?.length>0&&<label>Cross reference relationship<select aria-label="Cross reference relationship" value={check.crossCheckMode||'all'} onChange={event=>patch({crossCheckMode:event.target.value})}><option value="all">AND — every cross reference must pass</option><option value="any">OR — any one complete cross reference may pass</option></select><small>Each cross reference can use a different HMI, .ld, .st or .ab file. All properties or networks inside the selected alternative must match.</small></label>}
  {!!check.crossChecks?.length&&<button type="button" className="btn" aria-expanded={showCross} onClick={()=>setShowCross(!showCross)}>{showCross?'Hide':'Show'} {check.crossChecks.length} cross references</button>}
  {showCross&&<>{(check.crossChecks||[]).slice(0,referenceLimit).map((cross:any,index:number)=><CheckForm key={index} check={cross} label={`Cross reference ${index+1}`} onChange={value=>patch({crossChecks:check.crossChecks.map((v:any,i:number)=>i===index?value:v)})} onRemove={()=>patch({crossChecks:check.crossChecks.filter((_:any,i:number)=>i!==index)})}/>)}{referenceLimit<(check.crossChecks?.length||0)&&<button type="button" className="btn" onClick={()=>setReferenceLimit(referenceLimit+30)}>Show 30 more references</button>}</>}
 </article>;
}

export function RequirementsEditor({checks,onChange}:{checks:any[];onChange:(value:any[])=>void}){
 const [importError,setImportError]=useState('');
 const attach=async(file?:File)=>{if(!file)return;try{
  const text=await file.text();
  if(/\.(page|pages|layer)$/i.test(file.name)){
   const document=new DOMParser().parseFromString(text,'application/xml');
   if(document.querySelector('parsererror'))throw Error('This HMI file is not valid XML.');
   const controls=Array.from(document.getElementsByTagName('*')).filter(n=>['Control','Page'].includes(n.localName));
   if(!controls.length)throw Error('No HMI controls or page properties found.');
   const imported=controls.map(node=>{const classId=node.getAttribute('ClassId')||'';const type=node.localName==='Page'?'Page':Object.keys(catalog).find(key=>catalog[key].classId===classId)||'String';return {...newCheck('hmi'),file:file.name,variants:[{...newVariant(),entity:node.localName,controlType:type,classId,name:node.getAttribute('Name')||'',properties:Object.fromEntries(Array.from(node.children).filter(c=>c.localName==='Property').map(c=>[c.getAttribute('Name')||'',c.getAttribute('Value')||'<empty>']))}]}});
   onChange([...checks,...imported]);
  }else onChange([...checks,{...newCheck('logic'),file:file.name,alternatives:[text]}]);
  setImportError('');
 }catch(e:any){setImportError(e.message)}};
 return <div>{checks.map((check,index)=><CheckForm key={index} check={check} label={`Requirement ${index+1}`} onChange={value=>onChange(checks.map((c,i)=>i===index?value:c))} onRemove={()=>onChange(checks.filter((_,i)=>i!==index))}/>)}<div className="actions"><button type="button" className="btn" onClick={()=>onChange([...checks,newCheck()])}>+ Add PLC / Group Code check</button><button type="button" className="btn" onClick={()=>onChange([...checks,newCheck('hmi')])}>+ Add HMI control / text group check</button><button type="button" className="btn" onClick={()=>onChange([...checks,newCheck('ladder')])}>+ Add ladder file check</button></div><label>Attach HMI or source reference<input type="file" accept=".page,.pages,.layer,.st,.ab,.txt" onChange={e=>{void attach(e.target.files?.[0]);e.target.value=''}}/></label><p>Attachments fill editable expectations. Remove unwanted checks or clear properties you do not need. Use a project-relative path to select one target. For .ld files, add a ladder check and use its attachment field.</p>{importError&&<p role="alert">{importError}</p>}</div>;
}

function seedChecks(rule:any):any[]{
 if(rule?.checks)return structuredClone(rule.checks).map((check:any)=>{
  if(check.type==='hmi'&&!check.acceptedHmiAlternatives?.length&&check.variants?.length>1)return {...check,variants:[check.variants[0]],acceptedHmiAlternatives:check.variants.slice(1).map((variant:any)=>({file:check.file||'',variant}))};
  if(check.type!=='logic'||check.acceptedLogicAlternatives?.length||!(check.alternatives?.length>1))return check;
  return {...check,alternatives:[check.alternatives[0]],acceptedLogicAlternatives:check.alternatives.slice(1).map((logic:string)=>({file:check.file||'',logic,declarationText:check.declarationText||'',declarationFile:check.declarationFile||''}))};
 });
 if(!rule)return [];
 const check=newCheck();check.file=rule.subroutine||rule.sourceFile||'';check.alternatives=rule.logicAlternatives||[rule.exactLogic||''];check.groupMode=rule.groupCodeMode||(rule.groupCode!==undefined?'selected':'none');check.groupCodes=rule.groupCodes||rule.excludeGroupCodes||(rule.groupCode!==undefined?[rule.groupCode]:[]);
 if(rule.variable&&rule.allowedDatatypes?.length===1)check.declarationText=`${rule.variable} : ${rule.allowedDatatypes[0]}`;
 check.crossChecks=(rule.crossFunctionChecks||[]).map((c:any)=>({...newCheck(),file:c.sourceFiles?.[0]||c.subroutine||c.sourceFile||'',alternatives:c.logicAlternatives||[c.exactLogic||'']}));
 check.crossCheckMode=rule.crossFunctionMode||'all';
 if(String(rule.category).startsWith('HMI')){const h=newCheck('hmi');h.file=check.file;return [h]}
 const result=[check];if(rule.kind==='lot_name_packet_hmi'){const h=newCheck('hmi');h.file=(rule.pagePrefix||'Process')+'*.page*';h.variants[0]={...newVariant(),name:rule.controlNamePrefix||'String',nameMatch:'prefix',properties:{...(rule.requiredProperties||{}),...(rule.inputTouchpad?{InputTouchpad:rule.inputTouchpad}:{})}};result.push(h)}return result;
}

function MatchViewImport({featureName,machineDepartment,onReady}:{featureName:string;machineDepartment:string;onReady:(config:any)=>void}){
 const [open,setOpen]=useState(false),[runs,setRuns]=useState<any[]>([]),[loading,setLoading]=useState(false);
 const [busyRun,setBusyRun]=useState(''),[error,setError]=useState('');
 const load=async()=>{
  setOpen(true);setError('');
  if(runs.length||loading)return;
  setLoading(true);
  try{const data=await apiJson('/api/history');setRuns((data.runs||[]).filter((row:any)=>row.kind==='compare').slice(0,20))}
  catch(e:any){setError(e.message||'Could not load recent comparisons.')}
  finally{setLoading(false)}
 };
 const importFrom=async(run:any)=>{
  setBusyRun(run.id);setError('');
  try{
   const history=await apiJson(`/api/history/${encodeURIComponent(run.id)}`);
   const sessionId=history?.result?.sessionId;
   if(!sessionId)throw new Error('This comparison no longer has a usable session. Open it from Recent work, then try again.');
   const config=await apiJson(`/api/local/compare/rules-import/${encodeURIComponent(sessionId)}`,{featureName:featureName||'Spin Connect',machineDepartment:machineDepartment||'All'});
   onReady(config);
  }catch(e:any){setError(e.message||'Could not generate draft rules from this comparison.')}
  finally{setBusyRun('')}
 };
 return <section className="ruleImportSection"><header><b>Or import from an existing MatchView comparison</b><span>Turn a saved comparison's modified, added and removed items into disabled draft rules for review — no manual typing.</span></header>
  {!open?<button type="button" className="btn" onClick={()=>void load()}>Browse recent comparisons</button>:<>
   {loading&&<p role="status">Loading recent comparisons…</p>}
   {!loading&&!runs.length&&<p>No saved comparisons yet. Run a MatchView project comparison first, then come back here.</p>}
   <div className="categoryChoices conversationOptions">{runs.map(run=><button type="button" className="chip" key={run.id} disabled={!!busyRun} onClick={()=>void importFrom(run)}><b>{run.projectName||'Comparison'}</b><small>{run.createdAt?new Date(run.createdAt).toLocaleString():''}{busyRun===run.id?' · Generating draft rules…':''}</small></button>)}</div>
  </>}
  {error&&<p className="ruleMessage" role="alert">{error}</p>}
 </section>;
}

function GenericGroupedRuleWizard({seed,onReady,departments=DEPARTMENTS}:{seed?:any;onReady:(config:any)=>void;departments?:string[]}){
 const [stage,setStage]=useState(seed?1:0),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const [details,setDetails]=useState({ruleId:seed?.id||'',category:seed?.category||'',name:seed?.name||'',description:seed?.description||seed?.expected||'',featureName:seed?.featureName||'',machineDepartment:seed?.machineScope?.[0]||'All',machineModel:seed?.machineModels?.[0]||'All'});
 useEffect(()=>{if(seed?.id)return;let cancelled=false;apiJson('/api/rules/next-id',{}).then(value=>{if(!cancelled)setDetails(current=>({...current,ruleId:value.id}))}).catch(()=>{});return()=>{cancelled=true}},[seed?.id]);
 const [checks,setChecks]=useState<any[]>(seedChecks(seed));
 const field=(key:keyof typeof details,value:string)=>setDetails({...details,[key]:value});
 const generate=async()=>{setBusy(true);setError('');try{const result=await apiJson('/api/assist/rule-config',{guided:true,answers:{...details,editingRuleId:seed?.id,configurationFormat:'grouped-v1',checks}});if(result.config?.rules?.[0]?.kind!=='structured_requirements')throw Error('The server is still running the previous rule configuration code. Restart the application, then review this form again.');if(seed?.referenceProfile)Object.assign(result.config.rules[0],{referenceProfile:seed.referenceProfile,referenceFindings:seed.referenceFindings,functionCalls:seed.functionCalls,sourceEvidence:seed.sourceEvidence});if(seed?.featureId&&seed.featureName===details.featureName)result.config.rules[0].featureId=seed.featureId;onReady({...result.config,editingRuleId:seed?.id})}catch(e:any){setError(e.message)}finally{setBusy(false)}};
 return <div className="groupedRuleWizard"><nav aria-label="Rule configuration steps">{['Category','Rule details','Requirements'].map((name,index)=><button className="btn" key={name} disabled={busy||index>stage} aria-current={stage===index?'step':undefined} onClick={()=>setStage(index)}>{index+1}. {name}</button>)}</nav>
  {seed&&!seed.checks&&<p className="ruleMessage">Editing an older rule in the new form. Review its imported requirements and add any HMI or declaration checks before saving. The saved rule is unchanged until you save this draft.</p>}
  {stage===0&&<><div className="chopperBubble">What would you like to check?</div><div className="categoryChoices conversationOptions">{CATEGORIES.map(category=><button type="button" className="chip" key={category} onClick={()=>{field('category',category);if(!checks.length){const check=newCheck(category.startsWith('HMI')?'hmi':'logic');if(category==='HMI text groups')check.variants[0]={...newVariant(),entity:'TextGroup',controlType:'TextGroup'};setChecks(category==='PLC logic + HMI'?[check,newCheck('hmi')]:[check])};setStage(1)}}><b>{category}</b><small>{guideFor(category).summary}</small></button>)}</div><button className="btn" onClick={()=>setStage(1)}>Skip</button><MatchViewImport featureName={details.featureName} machineDepartment={details.machineDepartment} onReady={onReady}/></>}
  {stage===1&&<><div className="chopperBubble">Tell me about this rule.</div><div className="groupedFields"><label>Rule ID (automatic)<input readOnly value={details.ruleId}/></label><label>Category<select value={details.category} onChange={e=>field('category',e.target.value)}><option value="">Select category</option>{CATEGORIES.map(c=><option key={c}>{c}</option>)}</select></label><label>Rule name<input value={details.name} onChange={e=>field('name',e.target.value)} placeholder="Lot name on the Process screen"/></label><label>Feature<input value={details.featureName} onChange={e=>field('featureName',e.target.value)} placeholder="Spin Connect"/></label><label>Machine / department<select value={details.machineDepartment} onChange={e=>field('machineDepartment',e.target.value)}>{departments.map(d=><option key={d}>{d}</option>)}</select></label><label>Machine model<input value={details.machineModel} onChange={e=>field('machineModel',e.target.value)}/></label><label className="wide">Description<textarea value={details.description} onChange={e=>field('description',e.target.value)} placeholder="Describe what must be present and why."/></label></div><div className="actions"><button className="btn primary" onClick={()=>setStage(2)}>Continue to requirements</button><button className="btn" onClick={()=>setStage(2)}>Skip</button></div></>}
  {stage===2&&<><div className="chopperBubble">Which files and requirements should we check? Enter the file, logic, declarations or HMI properties together below. Add a separate check when another group or control needs different requirements.</div><RequirementsEditor checks={checks} onChange={setChecks}/><div className="actions"><button className="btn primary" disabled={busy} onClick={()=>void generate()}>{busy?'Preparing draft…':'Review configuration'}</button><button className="btn" disabled={busy} onClick={()=>void generate()}>Skip to draft review</button></div></>}
  {error&&<p className="ruleMessage" role="alert">{error}</p>}
 </div>;
}

export function GroupedRuleWizard(props:{seed?:any;onReady:(config:any)=>void;departments?:string[]}) {
 return isModuleSerialRule(props.seed)?<ModuleSerialRuleEditor {...props} seed={props.seed}/>:<GenericGroupedRuleWizard {...props}/>;
}
