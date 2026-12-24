import {useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Plus,ArrowUp,ArrowDown,Play,Route} from 'lucide-react'
import {api,type Group} from './types'

export type GuidedStep={id:string;kind:'message'|'question'|'kb_search'|'create_ticket'|'end';title:string;text:string;options:{label:string;next:string|null}[];kb_query:string;ticket_subject:string;ticket_body:string;next:string|null}
export type GuidedFlow={id:string;group_id:number;title:string;description:string;steps:GuidedStep[];status:'draft'|'published'|'archived';updated_at:string}
type GuidedTemplate={key:string;category:string;title:string;description:string;steps:number}
type RunStep={id:string;kind:string;title:string;text:string;options?:string[];articles?:{id:number;title:string;category:string}[];ticket_prefill?:{subject:string;body:string}}
type RunState={id:string;flow_id:string;flow_title:string;status:'active'|'completed';current_step:RunStep|null;answers:{step_id:string;answer:string}[]}

const KIND_LABELS:Record<GuidedStep['kind'],string>={message:'Message',question:'Question',kb_search:'Knowledge search',create_ticket:'Raise a ticket',end:'End'}

// Guided Conversations (increment 21): a zero-code flow builder plus a
// runner. Flows are step graphs (message / question / knowledge search
// / raise a ticket / end) with templates for account, order and
// subscription tasks. A flow never creates a ticket by itself — the
// ticket step returns a prefilled ticket for the visitor to submit
// through the normal ticket form.
function blankStep(kind:GuidedStep['kind'],id:string):GuidedStep{
 return {id,kind,title:'',text:'',options:kind==='question'?[{label:'',next:null}]:[],kb_query:'',ticket_subject:'',ticket_body:'',next:null}
}
function newId(){return 's'+Date.now().toString(36)+Math.floor(Math.random()*1000).toString(36)}

export default function GuidedFlows({groups,user}:{groups:Group[];user:{manager:boolean}}){
 const writableGroups=groups.filter(g=>g.can_write!==false)
 const [flows,setFlows]=useState<GuidedFlow[]>([])
 const [templates,setTemplates]=useState<GuidedTemplate[]>([])
 const [error,setError]=useState('');const [loading,setLoading]=useState(true);const [busy,setBusy]=useState(false)
 const [editing,setEditing]=useState<GuidedFlow|null>(null)
 const [title,setTitle]=useState(''),[description,setDescription]=useState(''),[groupId,setGroupId]=useState(writableGroups[0]?.id||0)
 const [steps,setSteps]=useState<GuidedStep[]>([])
 const [run,setRun]=useState<RunState|null>(null)
 const [runBusy,setRunBusy]=useState(false)
 function load(){
  setLoading(true);setError('')
  void api<{items:GuidedFlow[]}>('/desk/knowledge/guided/flows').then(d=>setFlows(d.items)).catch(e=>setError((e as Error).message)).finally(()=>setLoading(false))
  void api<{items:GuidedTemplate[]}>('/desk/knowledge/guided/templates').then(d=>setTemplates(d.items)).catch(()=>setTemplates([]))
 }
 useEffect(load,[])
 function openNew(){
  setEditing(null);setTitle('');setDescription('')
  setSteps([
   {id:'start',kind:'question',title:'How can we help?',text:'Pick the closest topic.',options:[{label:'Something else',next:'done'}],kb_query:'',ticket_subject:'',ticket_body:'',next:null},
   {id:'done',kind:'end',title:'Done',text:'Thanks — you can close this conversation now.',options:[],kb_query:'',ticket_subject:'',ticket_body:'',next:null},
  ])
  setRun(null)
 }
 function openEdit(flow:GuidedFlow){
  setEditing(flow);setTitle(flow.title);setDescription(flow.description);setGroupId(flow.group_id)
  setSteps(flow.steps.map(s=>({...s,options:(s.options||[]).map(o=>({...o}))})));setRun(null)
 }
 function updateStep(index:number,patch:Partial<GuidedStep>){
  setSteps(old=>old.map((step,i)=>i===index?{...step,...patch}:step))
 }
 function updateOption(stepIndex:number,optionIndex:number,patch:{label?:string;next?:string|null}){
  setSteps(old=>old.map((step,i)=>i===stepIndex?{...step,options:step.options.map((option,j)=>j===optionIndex?{...option,...patch}:option)}:step))
 }
 function moveStep(index:number,direction:-1|1){
  setSteps(old=>{
   const next=[...old];const swap=index+direction
   if(swap<0||swap>=next.length)return old
   ;[next[index],next[swap]]=[next[swap],next[index]];return next
  })
 }
 async function save(){
  if(!title.trim()||!steps.length||!groupId||busy)return
  setBusy(true);setError('')
  try{
   const payload={title:title.trim(),description,steps}
   if(editing)await api(`/desk/knowledge/guided/flows/${editing.id}`,'PATCH',payload)
   else await api('/desk/knowledge/guided/flows','POST',{group_id:groupId,...payload})
   setEditing(null);setSteps([]);load()
  }catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 async function setStatus(flow:GuidedFlow,status:'publish'|'archive'){
  setBusy(true);setError('')
  try{await api(`/desk/knowledge/guided/flows/${flow.id}/${status}`,'POST',{});load()}
  catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 async function useTemplate(key:string){
  if(!groupId){setError('Choose a department first.');return}
  setBusy(true);setError('')
  try{
   const created=await api<GuidedFlow>(`/desk/knowledge/guided/templates/${key}/use`,'POST',{group_id:groupId})
   load();openEdit(created)
  }catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 async function startRun(flow:GuidedFlow){
  setRunBusy(true);setError('')
  try{setRun(await api<RunState>(`/desk/knowledge/guided/flows/${flow.id}/start`,'POST',{}))}
  catch(err){setError((err as Error).message)}finally{setRunBusy(false)}
 }
 async function answer(choice?:number){
  if(!run)return
  setRunBusy(true);setError('')
  try{setRun(await api<RunState>(`/desk/knowledge/guided/runs/${run.id}/answer`,'POST',choice===undefined?{}:{choice}))}
  catch(err){setError((err as Error).message)}finally{setRunBusy(false)}
 }
 const stepIds=steps.map(s=>s.id)
 if(loading)return <LoadingState>Loading guided conversations…</LoadingState>
 return <div className="kb21-section">
  <div className="kb21-section-head"><div><h2>Guided conversations</h2><p>Zero-code flows that walk a customer through a task — then to an article or a ticket.</p></div>
  <button className="desk-primary" onClick={openNew}><Plus size={15}/>New flow</button></div>
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {steps.length>0&&<section className="new-customer-intake"><h3>{editing?`Edit flow: ${editing.title}`:'New flow'}</h3>
   <label>Department<select aria-label="Flow department" value={groupId} onChange={e=>setGroupId(Number(e.target.value))}>{writableGroups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}</select></label>
   <label>Flow title<input required minLength={3} maxLength={240} value={title} onChange={e=>setTitle(e.target.value)} placeholder="Reset your password"/></label>
   <label>Description<textarea rows={2} maxLength={2000} value={description} onChange={e=>setDescription(e.target.value)}/></label>
   {steps.map((step,index)=><fieldset key={step.id} className="kb21-step">
    <legend>Step {index+1} · {step.id}</legend>
    <label>Kind<select value={step.kind} onChange={e=>{const kind=e.target.value as GuidedStep['kind'];updateStep(index,{...blankStep(kind,step.id),title:step.title,text:step.text})}}>{(Object.keys(KIND_LABELS) as GuidedStep['kind'][]).map(kind=><option key={kind} value={kind}>{KIND_LABELS[kind]}</option>)}</select></label>
    <label>Step title<input value={step.title} onChange={e=>updateStep(index,{title:e.target.value})}/></label>
    <label>Message<textarea rows={3} value={step.text} onChange={e=>updateStep(index,{text:e.target.value})}/></label>
    {step.kind==='question'&&<div>{step.options.map((option,optionIndex)=><div key={optionIndex} className="kb21-row">
     <input aria-label="Choice label" placeholder="Choice" value={option.label} onChange={e=>updateOption(index,optionIndex,{label:e.target.value})}/>
     <select aria-label="Next step" value={option.next||''} onChange={e=>updateOption(index,optionIndex,{next:e.target.value||null})}>
      <option value="">Next step…</option>{stepIds.filter(id=>id!==step.id).map(id=><option key={id} value={id}>{id}</option>)}
     </select>
     <button type="button" className="desk-secondary" disabled={step.options.length<=1} onClick={()=>updateStep(index,{options:step.options.filter((_,j)=>j!==optionIndex)})}>Remove</button>
    </div>)}
    <button type="button" className="desk-secondary" disabled={step.options.length>=8} onClick={()=>updateStep(index,{options:[...step.options,{label:'',next:null}]})}>Add choice</button></div>}
    {step.kind==='kb_search'&&<label>Search phrase<input value={step.kb_query} onChange={e=>updateStep(index,{kb_query:e.target.value})} placeholder="reset password sign in"/></label>}
    {step.kind==='create_ticket'&&<><label>Ticket subject<input value={step.ticket_subject} onChange={e=>updateStep(index,{ticket_subject:e.target.value})} placeholder="Cannot sign in"/></label>
    <label>Ticket body<textarea rows={2} value={step.ticket_body} onChange={e=>updateStep(index,{ticket_body:e.target.value})}/></label>
    <p className="kb21-hint">Use {'{step-id}'} in the subject or body to fill in an earlier answer.</p></>}
    {step.kind!=='end'&&step.kind!=='question'&&<label>Next step<select value={step.next||''} onChange={e=>updateStep(index,{next:e.target.value||null})}><option value="">Next step…</option>{stepIds.filter(id=>id!==step.id).map(id=><option key={id} value={id}>{id}</option>)}</select></label>}
    <div className="kb21-row">
     <button type="button" className="desk-secondary" disabled={index===0} aria-label="Move step up" title="Move step up" onClick={()=>moveStep(index,-1)}><ArrowUp size={14}/></button>
     <button type="button" className="desk-secondary" disabled={index===steps.length-1} aria-label="Move step down" title="Move step down" onClick={()=>moveStep(index,1)}><ArrowDown size={14}/></button>
     <button type="button" className="desk-secondary" disabled={steps.length<=1} onClick={()=>setSteps(old=>old.filter((_,i)=>i!==index))}>Remove step</button>
    </div>
   </fieldset>)}
   <div className="kb21-row">
    <button type="button" className="desk-secondary" onClick={()=>setSteps(old=>[...old,blankStep('message',newId())])}><Plus size={14}/>Add step</button>
    <button type="button" className="desk-primary" disabled={busy} onClick={()=>void save()}>{busy?'Saving…':'Save flow'}</button>
    <button type="button" className="desk-secondary" onClick={()=>{setSteps([]);setEditing(null)}}>Cancel</button>
   </div>
   <p className="kb21-hint">The server checks the flow before saving: every step must be reachable from the first, every choice must point somewhere, and steps cannot loop.</p>
  </section>}
  <h3>Start with a template</h3>
  {!templates.length?<p className="kb21-hint">No templates available.</p>
  :<div className="knowledge-list kb21-cards">{templates.map(template=><div key={template.key} className="new-customer-intake"><strong>{template.title}</strong><p>{template.category} · {template.steps} steps</p><p>{template.description}</p><button className="desk-secondary" disabled={busy||!user.manager} onClick={()=>void useTemplate(template.key)}>Use template</button></div>)}</div>}
  <h3>Your flows ({flows.length})</h3>
  {!flows.length?<EmptyState><Route size={28}/><h2>No guided flows yet</h2><p>Start with a template or build a flow from scratch.</p></EmptyState>
  :<div className="knowledge-list kb21-cards">{flows.map(flow=><div key={flow.id} className="new-customer-intake"><strong>{flow.title}</strong><p>{flow.status} · {flow.steps.length} steps</p><p>{flow.description}</p><div className="kb21-row">
   <button className="desk-secondary" onClick={()=>openEdit(flow)}>Edit</button>
   {user.manager&&flow.status==='draft'&&<button className="desk-secondary" disabled={busy} onClick={()=>void setStatus(flow,'publish')}>Publish</button>}
   {user.manager&&flow.status==='published'&&<button className="desk-secondary" disabled={busy} onClick={()=>void setStatus(flow,'archive')}>Archive</button>}
   {flow.status==='published'&&<button className="desk-primary" disabled={runBusy} onClick={()=>void startRun(flow)}><Play size={14}/>Try it</button>}
  </div></div>)}</div>}
  {run&&<section className="new-customer-intake"><h3>Try: {run.flow_title}</h3>
   {run.status==='completed'&&!run.current_step?<p role="status">This conversation is complete.</p>
   :run.current_step&&<><strong>{run.current_step.title}</strong><p>{run.current_step.text}</p>
    {run.current_step.kind==='question'&&run.current_step.options?.map((label,index)=><button key={label} className="desk-secondary" disabled={runBusy} onClick={()=>void answer(index)}>{label}</button>)}
    {run.current_step.kind==='kb_search'&&<div>{run.current_step.articles?.length?<ul>{run.current_step.articles.map(article=><li key={article.id}>{article.title} · {article.category}</li>)}</ul>:<p>No matching articles found.</p>}</div>}
    {run.current_step.kind==='create_ticket'&&run.current_step.ticket_prefill&&<div><p><strong>Ticket:</strong> {run.current_step.ticket_prefill.subject}</p><p>{run.current_step.ticket_prefill.body}</p><p className="kb21-hint">Submit this from the ticket form — the flow never creates a ticket by itself.</p></div>}
    {run.current_step.kind!=='question'&&<button className="desk-primary" disabled={runBusy} onClick={()=>void answer()}>{run.current_step.kind==='end'?'Finish':'Continue'}</button>}
    {run.status==='completed'&&<p role="status">This conversation is complete.</p>}
   </>}
   <button className="desk-secondary" onClick={()=>setRun(null)}>Close preview</button>
  </section>}
 </div>
}
