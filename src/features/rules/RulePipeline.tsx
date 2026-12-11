import {FlowEditor,flowStageIds,legacyFlow,type FlowNode} from './FlowEditor';
import {useEffect,useRef,useState} from 'react';
import {GripVertical,Play,Plus,Save,Trash2} from 'lucide-react';
import {apiJson} from './library';
import {LocalFolderTree,LocalFileTree} from '../../shared/LocalFileBrowser';
import {FeatureRuleOverview} from './FeatureRuleOverview';
import './feature-pipeline.css';
import './flow-editor.css';

type Stage={id:string;featureId:string;label:string;ruleIds:string[];branch?:number};
const id=()=>crypto.randomUUID();
export function RulePipeline({projectName,projectPath,projectReady,machineDepartment='All',onProjectSelected,onMachineDepartmentChange,departments,rules,runRules,busy,ruleResults,pipelineProgress,onShowResults,onConfigureRule}:{projectName:string;projectPath:string;projectReady:boolean;machineDepartment?:string;onProjectSelected:(path:string,name:string,files?:File[])=>void;onMachineDepartmentChange:(value:string)=>void;departments:string[];rules:any[];runRules:(rules:any)=>Promise<any>;busy:string;ruleResults:any;pipelineProgress?:any;onShowResults:()=>void;onConfigureRule:(rule:any)=>void}){
 const runningRef=useRef(false);
 const [projectFileBrowser,setProjectFileBrowser]=useState(false);
 const [projectDepartment,setProjectDepartment]=useState(machineDepartment);
 const applyProject=(path:string,name:string,files:File[]=[])=>{onProjectSelected(path,name,files);onMachineDepartmentChange(projectDepartment);setProjectBrowser(false);setProjectFileBrowser(false);setRunId('');setRunError('')};
 const [runningSavedId,setRunningSavedId]=useState('');
 const [flow,setFlow]=useState<FlowNode[]>([]);
 const [features,setFeatures]=useState<any[]>([]),[saved,setSaved]=useState<any[]>([]),[stages,setStages]=useState<Stage[]>([]);
 const department=machineDepartment;const [name,setName]=useState('My pipeline'),[selected,setSelected]=useState(''),[pipelineId,setPipelineId]=useState(''),[projectBrowser,setProjectBrowser]=useState(false),[selectedPaletteFeature,setSelectedPaletteFeature]=useState('');
 const [message,setMessage]=useState(''),[saving,setSaving]=useState(false),[loaded,setLoaded]=useState(false),[newFeature,setNewFeature]=useState(''),[runId,setRunId]=useState('');
 useEffect(()=>{if(projectBrowser)setProjectDepartment(machineDepartment)},[projectBrowser]);
 const [runError,setRunError]=useState(''),[startedAt,setStartedAt]=useState(0),[elapsed,setElapsed]=useState(0);
 useEffect(()=>{if(busy!=='rules'||!startedAt)return;const timer=setInterval(()=>setElapsed(Math.floor((Date.now()-startedAt)/1000)),1000);return()=>clearInterval(timer)},[busy,startedAt]);
 const scopeFor=(dept:string)=>(rule:any)=>dept==='All'||(rule.machineScope||['All']).some((x:string)=>x.toLowerCase()==='all'||x.toLowerCase()===dept.toLowerCase());
 const inScopeFor=(dept:string)=>rules.filter(scopeFor(dept));
 const inScope=inScopeFor(department), enabled=inScope.filter(r=>r.enabled!==false);
 const loadPipeline=(p:any)=>{setPipelineId(p.id||'');setName(p.name||'My pipeline');setStages((p.stages||[]).filter((s:any)=>s.featureId));setFlow(p.flow||legacyFlow((p.stages||[]).filter((s:any)=>s.featureId),p.executionMode));setSelected('');setRunId('');setRunError('');setMessage('')};
 useEffect(()=>{setRunId('');setRunError('')},[department,projectName,projectPath,projectReady]);
 const refresh=async(initial=false)=>{try{const data=await apiJson('/api/rules/features');setFeatures(data.features||[]);setSaved(data.pipelines||[]);if(initial&&data.pipeline?.stages?.some((s:any)=>s.featureId))loadPipeline(data.pipeline);setLoaded(true)}catch(e:any){setMessage(e.message)}};
 useEffect(()=>{void refresh(true)},[]);
 useEffect(()=>{if(loaded)void refresh()},[rules]);
 // Feature linking must expose the complete rule library. Machine scope only
 // limits what can run for the current project; it must not hide the rule from
 // configuration and prevent an engineer linking it to a feature.
 const featureRules=(feature:any)=>rules.filter(r=>(feature.ruleIds||[]).includes(r.id));
 const createStage=(feature:any)=>{const stage={id:id(),featureId:feature.id,label:feature.name,ruleIds:featureRules(feature).filter(r=>r.enabled!==false).map(r=>r.id)};setStages(previous=>[...previous,stage]);setSelected(stage.id);setRunId('');return stage.id};
 const add=(feature:any)=>{const sid=createStage(feature);setFlow(current=>{const next=[...current];next.splice(next.at(-1)?.kind==='end'?next.length-1:next.length,0,{id:sid,kind:'feature'});return next})};
 const usedStages=stages.filter(s=>flowStageIds(flow).includes(s.id));

 const stageRulesFor=(enabledForDept:any[])=>(stage:Stage)=>enabledForDept.filter(r=>stage.ruleIds.includes(r.id)&&(features.find(f=>f.id===stage.featureId)?.ruleIds||[]).includes(r.id));
 const selectedStage=stages.find(s=>s.id===selected);
 const toggleStageRule=(ruleId:string,checked:boolean)=>{
  if(!selected)return;
  setStages(previous=>previous.map(s=>s.id===selected?{...s,ruleIds:checked?[...new Set([...s.ruleIds,ruleId])]:s.ruleIds.filter(id=>id!==ruleId)}:s));
  setRunId('');
 };
 const run=async(savedPipeline?:any)=>{
  if(runningRef.current||busy==='rules'||saving||!loaded)return;
  // Use the clicked card's snapshot directly; React state updates are asynchronous.
  const runFlow:FlowNode[]=savedPipeline?(savedPipeline.flow||legacyFlow(savedPipeline.stages||[],savedPipeline.executionMode)):flow;
  const runStages:Stage[]=(savedPipeline?savedPipeline.stages||[]:stages).filter((stage:Stage)=>flowStageIds(runFlow).includes(stage.id));
  const runName=savedPipeline?.name||name;
  // A saved pipeline validates against the department it was saved with, not
  // whatever department happens to be selected on screen right now.
  const runDepartment=savedPipeline?.machineDepartment||department;
  const runInScope=savedPipeline?inScopeFor(runDepartment):inScope;
  const runEnabled=savedPipeline?runInScope.filter(r=>r.enabled!==false):enabled;
  const runStageRules=stageRulesFor(runEnabled);
  if(savedPipeline)loadPipeline(savedPipeline);
  if(!projectReady){setMessage('Select the project folder, then run this pipeline.');setProjectBrowser(true);return}
  const draftSelections=runStages.flatMap(stage=>runInScope.filter(rule=>stage.ruleIds.includes(rule.id)&&rule.enabled===false));
  if(draftSelections.length){setMessage(`Configure and enable these selected drafts before running: ${[...new Set(draftSelections.map(rule=>rule.id))].join(', ')}. Use Configure / test in KnowHub ? Rule Library.`);return}
  const selectedRules=[...new Map(runStages.flatMap(s=>runStageRules(s)).map(r=>[r.id,r])).values()];
  if(!selectedRules.length){setMessage(`${runName}: no ready checks are selected for ${runDepartment}. Configure and enable its draft rules in KnowHub ? Rule Library, then select them for this saved pipeline.`);return}
  if(runStages.some(s=>!runStageRules(s).length)){setMessage(`${runName}: each feature needs at least one ready rule for ${runDepartment}. Configure its rules or remove the empty feature.`);return}
  // Not synced into the on-screen department selector: that triggers the
  // dependant effect below, which clears runId and would hide this run's own results.
  const key=id(),start=Date.now();runningRef.current=true;setRunningSavedId(savedPipeline?.id||'');setRunId(key);setRunError('');setStartedAt(start);setElapsed(0);setMessage('');
  try{const data=await runRules({version:'4.59',rules:selectedRules,pipelineMode:'graph',pipelineFlow:runFlow,pipelineStages:runStages.map(s=>({...s,branch:s.branch||1,ruleIds:runStageRules(s).map(r=>r.id)})),pipelineRunId:key,pipelineName:runName,machineDepartment:runDepartment});if(data?.error)setRunError(data.error)}
  catch(e:any){setRunError(e.message)}finally{runningRef.current=false;setRunningSavedId('');setElapsed(Math.floor((Date.now()-start)/1000))}
 };

 const save=async()=>{setSaving(true);setMessage('');try{const result=await apiJson('/api/rules/feature-pipeline',{id:pipelineId||undefined,name,machineDepartment:department,executionMode:'graph',flow,stages:usedStages});setPipelineId(result.id||'');await refresh();setMessage('Pipeline saved.')}catch(e:any){setMessage(e.message)}finally{setSaving(false)}};
 const deletePipeline=async(pid=pipelineId)=>{if(pid&&!window.confirm('Delete this saved pipeline?'))return;setSaving(true);try{if(pid)await apiJson(`/api/rules/pipelines/${encodeURIComponent(pid)}`,undefined,'DELETE');if(pid===pipelineId||!pid){setPipelineId('');setStages([]);setFlow([]);setName('New pipeline');setSelected('');setRunId('')}await refresh();setMessage(pid?'Pipeline deleted.':'Pipeline cleared.')}catch(e:any){setMessage(e.message)}finally{setSaving(false)}};
 const addFeature=async()=>{const label=newFeature.trim();if(!label)return;if(features.some(f=>f.name.toLowerCase()===label.toLowerCase()||f.id===label.toLowerCase().replace(/[^a-z0-9_-]+/g,'_'))){setMessage('That feature already exists. Select it above to use or add rules.');return}setSaving(true);try{await apiJson('/api/rules/features/'+encodeURIComponent(label),{name:label,ruleIds:[]});setNewFeature('');await refresh()}catch(e:any){setMessage(e.message)}finally{setSaving(false)}};
 const deleteFeature=async(feature:any)=>{if(!window.confirm(`Delete the empty feature “${feature.name}”?`))return;setSaving(true);try{await apiJson(`/api/rules/features/${encodeURIComponent(feature.id)}`,undefined,'DELETE');setStages(current=>current.filter(s=>s.featureId!==feature.id));const remove=(nodes:FlowNode[]):FlowNode[]=>nodes.flatMap(node=>node.kind==='feature'&&stages.find(s=>s.id===node.id)?.featureId===feature.id?[]:[{...node,yes:node.yes?remove(node.yes):undefined,no:node.no?remove(node.no):undefined,paths:node.paths?.map(remove)}]);setFlow(current=>remove(current));await refresh()}catch(e:any){setMessage(e.message)}finally{setSaving(false)}};
 const completed=!!runId&&ruleResults?.pipelineRunId===runId;
 const results=ruleResults?.pipelineRunId===runId&&runId?ruleResults.results||[]:[];
 const stageStatus=(stage:Stage)=>{
  const record=ruleResults?.pipelineRunId===runId?ruleResults?.stageRuns?.find((r:any)=>r.id===stage.id):null;
  if(record)return record.status;
  if(busy==='rules'&&runId){const live=pipelineProgress?.stageRuns?.find((r:any)=>r.id===stage.id);return live?live.status:'Running / queued'}
  const entries=results.filter((r:any)=>r.pipelineStageId?r.pipelineStageId===stage.id:stage.ruleIds.includes(r.id));
  if(!entries.length)return 'Not started';
  if(entries.some((r:any)=>String(r.status).toLowerCase()==='fail'))return 'Fail';
  if(entries.every((r:any)=>String(r.status).toLowerCase()==='pass'))return 'Pass';
  return 'Warning / not found';
 };
 return <section className="featureFlow card">
  <header className="featureFlowHead"><div><h2>Feature validation pipeline</h2><p>Add features with + or drag them into the flow. Select a project and its machine / department here.</p></div><div className={'pipelineValidationStatus '+(runError?'failed':busy==='rules'?'running':completed?'complete':'')} role="status" aria-live="polite"><b>{runError?'Validation could not complete':busy==='rules'?'Validation running':completed?'Validation complete':'Validation status: ready'}</b><span>{runError|| (busy==='rules'?(pipelineProgress?`${pipelineProgress.ruleCount||0} checks so far | ${pipelineProgress.counts?.pass||0} pass | ${pipelineProgress.counts?.fail||0} fail | Elapsed ${elapsed}s`:`Checks are running | Elapsed ${elapsed}s`):completed?`${results.length} checks | ${results.filter((r:any)=>r.status==='PASS').length} pass | ${results.filter((r:any)=>r.status==='FAIL').length} fail | ${ruleResults?.stageRuns?.filter((r:any)=>r.status==='Skipped').length||0} skipped steps | ${elapsed}s`:'Build or load a pipeline to begin.')}</span></div></header>
  {message&&<p className="ruleMessage" role="status">{message}</p>}
  <LocalFolderTree open={projectBrowser&&!projectFileBrowser} selectedPath={projectPath} onClose={()=>setProjectBrowser(false)} onSelect={(path,name)=>applyProject(path,name)} projectControls={<div className="actions"><label>Machine / department<select className="textInput" value={projectDepartment} onChange={e=>setProjectDepartment(e.target.value)}>{departments.map(value=><option key={value}>{value}</option>)}</select></label><button className="btn" onClick={()=>setProjectFileBrowser(true)}>Choose file (.apj)</button><label className="validationUpload">Upload project folder<input type="file" aria-label="Choose project folder files" multiple {...({webkitdirectory:'',directory:''} as any)} onChange={e=>{const files=Array.from(e.target.files||[]);if(files.length)applyProject('',files[0].webkitRelativePath.split('/')[0]||'Project',files);e.target.value=''}}/></label><small>Choose the .apj file to read its complete local project, or upload the project folder with its source files.</small></div>}/>
  <LocalFileTree open={projectBrowser&&projectFileBrowser} allowedExts={['.apj']} selectedPath={projectPath} onClose={()=>setProjectFileBrowser(false)} onSelect={(path)=>{const folder=path.replace(/[\\/][^\\/]+$/,'');applyProject(folder,folder.split(/[\\/]/).pop()||'Project')}} projectControls={<label>Machine / department<select className="textInput" value={projectDepartment} onChange={e=>setProjectDepartment(e.target.value)}>{departments.map(value=><option key={value}>{value}</option>)}</select></label>}/>
  <fieldset disabled={busy==='rules'||saving} className="featureFlowFieldset">
  <div className="featureFlowToolbar"><label>Pipeline<input className="textInput" aria-label="Pipeline name" value={name} onChange={e=>setName(e.target.value)}/></label><button className="btn iconButton" title="New pipeline" aria-label="New pipeline" onClick={()=>{setPipelineId('');setStages([]);setFlow([]);setName('New pipeline');setRunId('');setRunError('');setSelected('')}}><Plus size={16}/></button><button className="btn iconButton" title="Save pipeline" aria-label="Save pipeline" disabled={!usedStages.length||!name.trim()} onClick={()=>void save()}><Save size={16}/></button><button className="btn iconButton" title={pipelineId?'Delete saved pipeline':'Clear pipeline'} aria-label={pipelineId?'Delete saved pipeline':'Clear pipeline'} disabled={!flow.length&&!pipelineId||saving} onClick={()=>void deletePipeline()}><Trash2 size={15}/></button><span className="muted">Use + for a feature, Yes/No, parallel or End / ResultView.</span></div>
  <div className="pipelineLibraryLayout"><div className="pipelineLibraryLeft"><section><h3>Features · {department}</h3><p className="muted">Drag a feature card onto the flow, or click + to add it to the end of the pipeline.</p><div className="featurePalette">{features.map(f=>{const checks=featureRules(f);return <div className={'featurePaletteItem '+(selectedPaletteFeature===f.id?'selected':'')} key={f.id}><button className="featurePaletteCard" draggable onDragStart={e=>{e.dataTransfer.effectAllowed='copy';e.dataTransfer.setData('usopp-feature',f.id)}} onClick={()=>{setSelectedPaletteFeature(f.id);setSelected(stages.find(stage=>stage.featureId===f.id)?.id||'')}} aria-pressed={selectedPaletteFeature===f.id}><GripVertical size={16}/><span><b>{f.name}</b><small>{checks.filter(r=>r.enabled!==false).length} ready / {checks.filter(r=>r.enabled===false).length} draft</small></span><span aria-hidden="true"/></button><button className="featureAdd" title={`Add ${f.name} to pipeline`} aria-label={`Add ${f.name} to pipeline`} onClick={()=>add(f)}><Plus size={14}/></button>{f.canDelete&&selectedPaletteFeature===f.id&&<button className="featureDelete" title={`Delete ${f.name}`} aria-label={`Delete ${f.name}`} disabled={saving} onClick={e=>{e.stopPropagation();void deleteFeature(f)}}><Trash2 size={13}/></button>}</div>})}</div>
    <FeatureRuleOverview features={features} rules={rules} onInspect={onConfigureRule} onConfigure={onConfigureRule} onSelectFeature={feature=>{setSelectedPaletteFeature(feature.id);setSelected(stages.find(stage=>stage.featureId===feature.id)?.id||'')}} activeFeatureId={selectedPaletteFeature} selectedRuleIds={selectedStage?.ruleIds||[]} canSelect={!!selected} onToggle={toggleStageRule} availability={rule=>rule.enabled===false?'Draft · not running':'Ready to run'}>
     <p className="ruleOverviewHint">{selectedStage?<>Choosing rules for <b>{selectedStage.label}</b>. Tick or untick a rule to change exactly what this step runs.</>:'Select a feature step already on the canvas to choose exactly which of its rules run. Search or filter below to find a rule first.'}</p>
     <div className="actions"><input className="textInput" aria-label="New feature name" value={newFeature} onChange={e=>setNewFeature(e.target.value)} placeholder="New feature name"/><button className="btn" disabled={!newFeature.trim()} onClick={()=>void addFeature()}>Add feature</button></div>
    </FeatureRuleOverview>
   </section></div>
   <section className="pipelineSaved"><h3>Saved pipelines</h3><div className="savedFeaturePipelines">{saved.map(p=><div className="savedPipelineItem" key={p.id}><button onClick={()=>loadPipeline(p)}><b>{p.name}</b><small>{p.machineDepartment||'All'} | {p.stages.length} features | {p.executionMode==='graph'?'Flow':p.executionMode}</small></button><div className="savedPipelineActions"><button type="button" className="btn primary pipelineRunButton" aria-label={`Run validation for ${p.name}`} title={`Run the saved ${p.name} pipeline on the selected project`} disabled={!loaded||!p.stages?.length||busy==='rules'||saving} onClick={()=>void run(p)}><Play size={13}/>{busy==='rules'&&runningSavedId===p.id?'Running...':'Run validation'}</button><button className="featureDelete" title={`Delete ${p.name}`} aria-label={`Delete ${p.name}`} disabled={saving} onClick={()=>void deletePipeline(p.id)}><Trash2 size={13}/></button></div></div>)}{!saved.length&&<p>Save a pipeline to reuse it here.</p>}</div></section></div>
  <div className="flowLegend" aria-label="Pipeline colour reference"><span className="project">Project / department</span><span className="feature">Feature</span><span className="decision">Yes / No decision</span><span className="parallel">Parallel paths</span><span className="end">End / ResultView</span></div><div className="pipelineCanvasScroll"><div className="pipelineGraph"><div className="pipelineProjectNode"><button className={'pipelineProjectSelect '+(!projectReady?'needsProject':'')} onClick={()=>setProjectBrowser(true)} title="Select or change the project"><b>{projectReady?(projectName||'Selected project'):'Select project'}</b><small>{projectReady?(projectPath||'Uploaded project ready'):projectName?`Reselect ${projectName}`:'Click to select a project folder'}</small></button><div className="featureMachineNode"><label>Machine / department<select className="textInput" value={department} onChange={e=>onMachineDepartmentChange(e.target.value)}>{departments.map(value=><option key={value}>{value}</option>)}</select></label><button type="button" className="btn primary pipelineRunButton" aria-label="Run validation for the current pipeline" title="Run the current pipeline, including unsaved changes" disabled={!loaded||!usedStages.length||busy==='rules'||saving} onClick={()=>void run()}><Play size={13}/>{busy==='rules'?'Running...':'Run validation'}</button></div></div><FlowEditor flow={flow} onChange={value=>{setFlow(value);setRunId('');setRunError('');setSelected(current=>flowStageIds(value).includes(current)?current:'')}} stages={stages} features={features} createStage={createStage} selected={selected} onSelect={sid=>{setSelected(sid);setSelectedPaletteFeature(stages.find(stage=>stage.id===sid)?.featureId||'')}} department={department} disabled={busy==='rules'||saving} resultsReady={completed&&busy!=='rules'} onShowResults={onShowResults} status={sid=>{const stage=stages.find(s=>s.id===sid);if(stage)return stageStatus(stage);return ruleResults?.pipelineRunId===runId?ruleResults?.stageRuns?.find((r:any)=>r.id===sid)?.status||'Not started':'Not started'}}/></div></div>
  <p>Manage rules and feature links in Assist / KnowHub / Rule Library. New feature steps include their enabled rules. To change a saved pipeline's rule selection, open it in the Rule Library.</p>
  </fieldset>
  {completed&&<div className="actions"><b>{results.length} check results</b><button className="btn" onClick={onShowResults}>View detailed results</button></div>}
  <p className="pipelineNote">Each feature contains existing rule definitions. Draft checks stay disabled. Series checks run in feature order. In branch mode each path runs in order, alongside other paths; failures are recorded and the remaining checks continue.</p>
 </section>;
}
