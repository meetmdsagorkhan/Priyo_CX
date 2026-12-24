// Round 2.6 — create or edit a macro: status (with snooze), priority, owner or team, labels, attributes,
// a private note and a public reply. The steps are previewed in the order they run.
import {useEffect,useState} from 'react'
import {LoadingState} from './States'
import {Globe2,LockKeyhole,Plus,X} from 'lucide-react'
import {api} from './types'
import type {Group} from './types'
import PersonPicker from './PersonPicker'
import AttributeInput from './AttributeInput'
import type {Attribute} from './AttributeInput'
import {PENDING,PLACEHOLDERS,emptyMacro,macroPayload,macroProblem,macroSteps,parseLabels} from './macroSteps'
import {priorityLabel,stateLabel} from './ticketCore'
import type {Macro,MacroDraft,Named} from './macroSteps'

type Option={id:number;name:string}

export default function MacroEditor({initial,groups,states,priorities,busy,locked,error,onSave,onCancel}:{initial:Macro|null;groups:Group[];states:Option[];priorities:Option[];
 busy:boolean;locked:boolean;error:string;onSave:(m:MacroDraft)=>void;onCancel:()=>void}){
 const [m,setM]=useState<MacroDraft>(()=>initial?{...emptyMacro(initial.group_id),...initial}:emptyMacro(groups[0]?.id||0))
 const [addText,setAddText]=useState((initial?.add_labels||[]).join(', '));const [removeText,setRemoveText]=useState((initial?.remove_labels||[]).join(', '))
 const [teams,setTeams]=useState<(Named&{group_id:number})[]>([]);const [fields,setFields]=useState<Attribute[]|null>(null);const [pickField,setPickField]=useState('')
 const set=<K extends keyof MacroDraft>(k:K,v:MacroDraft[K])=>setM(x=>({...x,[k]:v}))
 useEffect(()=>{let live=true;api<{items:(Named&{group_id:number})[]}>('/desk/teams').then(r=>{if(live)setTeams(r.items)}).catch(()=>{if(live)setTeams([])});return()=>{live=false}},[])
 useEffect(()=>{let live=true;setFields(null);api<{items:Attribute[]}>('/desk/attributes?group_id='+m.group_id).then(r=>{if(live)setFields(r.items)}).catch(()=>{if(live)setFields([])});return()=>{live=false}},[m.group_id])
 const draft={...m,add_labels:parseLabels(addText),remove_labels:parseLabels(removeText)}
 const pending=!!states.find(s=>s.id===m.state_id&&PENDING(s.name))
 const problem=macroProblem(draft,pending)
 const groupTeams=teams.filter(t=>t.group_id===m.group_id)
 const steps=macroSteps(draft,{states,priorities,teams:groupTeams,fields:fields||[]})
 const chosenFields=(fields||[]).filter(f=>f.id in m.attributes)
 const free=(fields||[]).filter(f=>f.editable&&!(f.id in m.attributes))
 return<form className="new-customer-intake macro-editor" aria-label={initial?'Edit macro':'Create macro'} onSubmit={e=>{e.preventDefault();if(!problem)onSave(macroPayload(draft,pending))}}>
  <header><div><h2>{initial?'Edit macro':'New macro'}</h2><p>Runs in this order: the reply first (if refused, nothing else changes), then the ticket changes and note, then team, labels and attributes.</p></div></header>
  <fieldset disabled={busy||locked}>
   <div className="new-ticket-pair">
    <label>Macro title<input required minLength={2} maxLength={120} placeholder="e.g. Refund sent" value={m.title} onChange={e=>set('title',e.target.value)}/></label>
    <label>Department<select required value={m.group_id} disabled={!!initial} onChange={e=>setM(x=>({...x,group_id:Number(e.target.value),team_id:null,attributes:{}}))}>{groups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}</select></label>
   </div>
   <div className="new-ticket-pair">
    <label>Set status<select value={m.state_id??''} onChange={e=>{const id=e.target.value?Number(e.target.value):null;setM(x=>({...x,state_id:id,snooze_hours:id&&states.find(s=>s.id===id&&PENDING(s.name))?x.snooze_hours??24:null}))}}><option value="">No change</option>{states.map(s=><option key={s.id} value={s.id}>{stateLabel(s.name)}</option>)}</select></label>
    {pending?<label>Snooze for (hours)<input type="number" min={1} max={720} required value={m.snooze_hours??''} onChange={e=>set('snooze_hours',e.target.value?Number(e.target.value):null)}/></label>:
     <label>Set priority<select value={m.priority_id??''} onChange={e=>set('priority_id',e.target.value?Number(e.target.value):null)}><option value="">No change</option>{priorities.map(p=><option key={p.id} value={p.id}>{priorityLabel(p.name)}</option>)}</select></label>}
   </div>
   {pending?<label>Set priority<select value={m.priority_id??''} onChange={e=>set('priority_id',e.target.value?Number(e.target.value):null)}><option value="">No change</option>{priorities.map(p=><option key={p.id} value={p.id}>{priorityLabel(p.name)}</option>)}</select></label>:null}
   <div className="new-ticket-pair">
    <label>Owner<select value={m.team_id?'team':m.owner} onChange={e=>{const v=e.target.value;setM(x=>v==='team'?{...x,owner:'keep',owner_id:null,team_id:groupTeams[0]?.id as string||null}:{...x,owner:v as MacroDraft['owner'],team_id:null,owner_id:v==='agent'?x.owner_id:null})}}>
     <option value="keep">No change</option><option value="me">Whoever applies the macro</option><option value="agent">A named agent</option><option value="unassign">Nobody (unassign)</option>
     <option value="team" disabled={!groupTeams.length}>A team{groupTeams.length?'':' (this department has none)'}</option></select></label>
    {m.owner==='agent'?<label>Agent<PersonPicker value={m.owner_id||0} required onChange={id=>set('owner_id',id||null)}/></label>:
     m.team_id?<label>Team<select value={m.team_id} onChange={e=>set('team_id',e.target.value)}>{groupTeams.map(t=><option key={t.id} value={t.id}>{t.name}</option>)}</select></label>:<span/>}
   </div>
   <div className="new-ticket-pair">
    <label>Add labels<input placeholder="refund, billing" value={addText} onChange={e=>setAddText(e.target.value)}/></label>
    <label>Remove labels<input placeholder="waiting" value={removeText} onChange={e=>setRemoveText(e.target.value)}/></label>
   </div>
   <fieldset className="macro-attributes"><legend>Custom attributes</legend>
    {fields===null?<LoadingState compact label="Loading attributes…"/>:!fields.length?<p className="composer-channel-note">This department has no custom ticket attributes (Setup › Customization).</p>:<>
     {chosenFields.map(f=><div className="macro-attribute" key={f.id}><AttributeInput attribute={f} value={m.attributes[f.id]} onChange={v=>set('attributes',{...m.attributes,[f.id]:v})}/>
      <button type="button" className="desk-icon" aria-label={'Stop setting '+f.label} title={'Stop setting '+f.label} onClick={()=>{const next={...m.attributes};delete next[f.id];set('attributes',next)}}><X size={14}/></button></div>)}
     {free.length?<div className="owner-actions"><select aria-label="Attribute to set" value={pickField} onChange={e=>setPickField(e.target.value)}><option value="">Choose an attribute…</option>{free.map(f=><option key={f.id} value={f.id}>{f.label}</option>)}</select>
      <button type="button" className="desk-secondary" disabled={!pickField} onClick={()=>{set('attributes',{...m.attributes,[pickField]:null});setPickField('')}}><Plus size={13}/>Set it</button></div>:null}
    </>}
   </fieldset>
   <label><span className="macro-label"><LockKeyhole size={13}/> Private note (optional)</span><span>Only staff see it.</span><textarea rows={3} maxLength={4000} placeholder="Internal follow-up note…" value={m.note_body} onChange={e=>set('note_body',e.target.value)}/></label>
   <label className="macro-reply"><span className="macro-label"><Globe2 size={13}/> Reply to the customer (optional)</span><span>Sent over the ticket's own channel (email, web or messenger). Placeholders: {PLACEHOLDERS.map(p=>'{'+p+'}').join(' ')}.</span>
    <textarea rows={4} maxLength={10000} placeholder="Hello {customer_name}, …" value={m.reply_body} onChange={e=>set('reply_body',e.target.value)}/></label>
  </fieldset>
  {steps.length?<div className="macro-preview"><strong>What it does</strong><ol className="macro-steps">{steps.map((st,i)=><li key={i} data-public={st.public?'true':undefined}>{st.public?<Globe2 size={12} aria-label="Public"/>:null}{st.text}</li>)}</ol></div>:null}
  {problem&&m.title.trim().length>=2?<p className="desk-error" role="alert">{problem}</p>:null}
  {error&&<p className="desk-error" role="alert">{error}</p>}
  <footer>
   <button type="button" className="desk-secondary" onClick={onCancel}>Cancel</button>
   <button type="submit" className="desk-primary" disabled={busy||locked||!!problem}>{busy?'Saving…':initial?'Save macro':'Create macro'}</button>
  </footer>
 </form>
}
