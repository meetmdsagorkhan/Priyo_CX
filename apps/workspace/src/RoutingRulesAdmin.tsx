import {useCallback,useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {label} from './present'
import {AlertTriangle,GitBranch,Plus,RefreshCw,Trash2} from 'lucide-react'
import {api,dateTime} from './types'
import type {Group,User} from './types'
import PersonPicker from './PersonPicker'
import {buildRoutingRulePayload,isUncertainWriteError,validateRoutingRuleInput} from './adminValidation'
import {priorityLabel} from './ticketCore'

type RoutingRule={id:string;group_id:number;name:string;keyword:string;priority_id:number|null;target_owner_id:number|null;set_priority_id:number|null;active:boolean;mode?:string;required_skills?:string[];fallback_owner_id?:number|null;created_at:string}
type Option={id:number;name:string}

export default function RoutingRulesAdmin({user,groups}:{user:User;groups:Group[]}){
 const writableGroups=groups.filter(g=>g.can_write!==false)
 const writableIds=new Set(writableGroups.map(g=>g.id))
 const canManage=user.manager&&writableGroups.length>0

 const [rules,setRules]=useState<RoutingRule[]>([])
 const [priorities,setPriorities]=useState<Option[]>([])
 const [filterGroup,setFilterGroup]=useState<number>(0)
 const [loading,setLoading]=useState(true)
 const [error,setError]=useState('')
 const [notice,setNotice]=useState('')

 const [showForm,setShowForm]=useState(false)
 const [name,setName]=useState('')
 const [groupId,setGroupId]=useState<number>(writableGroups[0]?.id||0)
 const [keyword,setKeyword]=useState('')
 const [matchPriorityId,setMatchPriorityId]=useState('')
 const [ownerMode,setOwnerMode]=useState<'none'|'unassign'|'agent'>('none')
 const [targetOwnerId,setTargetOwnerId]=useState(0)
 const [setPriorityId,setSetPriorityId]=useState('')
 const [mode,setMode]=useState<'direct'|'skill'|'least_busy'|'round_robin'>('direct')
 const [requiredSkills,setRequiredSkills]=useState('')
 const [fallbackMode,setFallbackMode]=useState<'none'|'agent'>('none')
 const [fallbackOwnerId,setFallbackOwnerId]=useState(0)
 const [active,setActive]=useState(true)
 const [formError,setFormError]=useState('')
 const [saving,setSaving]=useState(false)
 const [deletingId,setDeletingId]=useState('')
 const [uncertain,setUncertain]=useState(false)

 useEffect(()=>{
  if(!groupId&&writableGroups[0])setGroupId(writableGroups[0].id)
 },[groupId,writableGroups])

 const load=useCallback(async()=>{
  setLoading(true);setError('')
  try{
   const query=filterGroup>0?`?group_id=${filterGroup}`:''
   const [res,opts]=await Promise.all([
    api<{items:RoutingRule[]}>('/desk/routing-rules'+query),
    api<{priorities:Option[]}>('/desk/options').catch(()=>({priorities:[]})),
   ])
   setRules(res.items)
   if(opts.priorities.length)setPriorities(opts.priorities)
  }catch(e){
   setError((e as Error).message)
  }finally{
   setLoading(false)
  }
 },[filterGroup])

 useEffect(()=>{void load()},[load])

 async function submit(e:React.FormEvent){
  e.preventDefault()
  if(!canManage||saving||uncertain)return
  if(ownerMode==='agent'&&targetOwnerId<=0){
   setFormError('Select a target agent or switch assignee action to No change.')
   return
  }
  if(fallbackMode==='agent'&&fallbackOwnerId<=0){
   setFormError('Select a fallback agent or switch fallback to the unassigned queue.')
   return
  }
  const input={
   group_id:groupId,
   name,
   keyword,
   priority_id:matchPriorityId?Number(matchPriorityId):null,
   target_owner_id:mode==='direct'?(ownerMode==='unassign'?1:ownerMode==='agent'?targetOwnerId:null):null,
   set_priority_id:setPriorityId?Number(setPriorityId):null,
   active,
   mode,
   required_skills:mode==='direct'?[]:requiredSkills.split(',').map(s=>s.trim()).filter(Boolean),
   fallback_owner_id:fallbackMode==='agent'?fallbackOwnerId:null,
  }
  const validation=validateRoutingRuleInput(input)
  if(validation){setFormError(validation);return}
  setSaving(true);setFormError('');setNotice('')
  try{
   await api('/desk/routing-rules','POST',buildRoutingRulePayload(input))
   setName('');setKeyword('');setMatchPriorityId('');setOwnerMode('none');setTargetOwnerId(0);setSetPriorityId('');setMode('direct');setRequiredSkills('');setFallbackMode('none');setFallbackOwnerId(0);setActive(true)
   setShowForm(false)
   setNotice('Routing rule created.')
   await load()
  }catch(err){
   if(isUncertainWriteError(err)){
    setUncertain(true)
    setFormError((err as Error).message+' Reload saved rules before submitting again.')
   }else{
    setFormError((err as Error).message)
   }
  }finally{
   setSaving(false)
  }
 }

 async function remove(rule:RoutingRule){
  if(!canManage||!writableIds.has(rule.group_id)||deletingId||uncertain)return
  setDeletingId(rule.id);setError('');setNotice('')
  try{
   await api(`/desk/routing-rules/${rule.id}/delete`,'POST',{})
   setNotice(`Deleted routing rule "${rule.name}".`)
   await load()
  }catch(err){
   if(isUncertainWriteError(err)){
    setUncertain(true)
    setError((err as Error).message+' Reload saved rules to confirm whether it was removed.')
   }else{
    setError((err as Error).message)
   }
  }finally{
   setDeletingId('')
  }
 }

 const groupName=(id:number)=>groups.find(g=>g.id===id)?.name||`Department #${id}`
 const priorityName=(id:number|null)=>id===null?'Any':priorities.find(p=>p.id===id)?.name||`Priority #${id}`

 return<section className="desk-customers" aria-label="Routing rules administration">
  <header>
   <div>
    <h1>Routing rules</h1>
    <p>Set the keyword and priority rules that Auto-route uses on tickets. Round robin takes turns among available department agents (capacity caps and leave are honoured); skill and capacity modes pick the least-busy available agent with the required skills; when nobody can take a ticket it falls back to the chosen agent or stays in the unassigned queue.</p>
   </div>
   <div className="queue-display-actions">
    <select aria-label="Filter routing rules by department" value={filterGroup} onChange={e=>setFilterGroup(Number(e.target.value))}>
     <option value={0}>All departments</option>
     {groups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}
    </select>
    <button type="button" className="desk-secondary" disabled={loading} onClick={()=>void load()}><RefreshCw size={14} className={loading?'spin':''}/>Refresh</button>
    {canManage&&!showForm&&<button type="button" className="desk-primary" disabled={uncertain} onClick={()=>{setShowForm(true);setFormError('')}}><Plus size={15}/>New routing rule</button>}
   </div>
  </header>

  {!user.manager?<p className="composer-channel-note" role="status">Supervisor access is required to create or delete routing rules. Existing rules remain visible for reference.</p>:writableGroups.length===0&&<p className="composer-channel-note" role="status">Read-only department access: routing rule changes require a writable support department.</p>}

  {uncertain&&<div className="new-ticket-recovery" role="alert">
   <p>The last routing rule change did not receive a confirmed response. It will not be retried automatically.</p>
   <button type="button" className="desk-secondary" disabled={loading} onClick={async()=>{await load();setUncertain(false);setFormError('')}}>Reload saved rules</button>
   <button type="button" className="new-ticket-restart" onClick={()=>{setUncertain(false);setFormError('');setError('')}}>Dismiss lock</button>
  </div>}

  {showForm&&canManage&&<form className="new-customer-intake" onSubmit={e=>void submit(e)} aria-label="Create routing rule">
   <header><div><h2>New routing rule</h2><p>Rules match ticket subject keywords and priority in creation order.</p></div></header>
   <fieldset disabled={saving||uncertain}>
    <div className="new-ticket-pair">
     <label>Rule name<input required minLength={2} maxLength={120} placeholder="e.g. Payment priority escalation" value={name} onChange={e=>setName(e.target.value)}/></label>
     <label>Department<select required value={groupId} onChange={e=>setGroupId(Number(e.target.value))}>{writableGroups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}</select></label>
    </div>
    <div className="new-ticket-pair">
     <label>Subject keyword (optional)<input maxLength={120} placeholder="e.g. Payment" value={keyword} onChange={e=>setKeyword(e.target.value)}/></label>
     <label>Match ticket priority<select value={matchPriorityId} onChange={e=>setMatchPriorityId(e.target.value)}><option value="">Any priority</option>{priorities.map(p=><option key={p.id} value={p.id}>{priorityLabel(p.name)}</option>)}</select></label>
    </div>
    <div className="new-ticket-pair">
     <label>Assignee action<select value={ownerMode} disabled={mode!=='direct'} onChange={e=>{const mode=e.target.value as typeof ownerMode;setOwnerMode(mode);if(mode!=='agent')setTargetOwnerId(0)}}><option value="none">No change</option><option value="unassign">Unassign</option><option value="agent">Assign specific agent</option></select></label>
     <label>Set ticket priority<select value={setPriorityId} onChange={e=>setSetPriorityId(e.target.value)}><option value="">No change</option>{priorities.map(p=><option key={p.id} value={p.id}>{priorityLabel(p.name)}</option>)}</select></label>
    </div>
    <div className="new-ticket-pair">
     <label>Routing mode<select value={mode} onChange={e=>setMode(e.target.value as typeof mode)}><option value="direct">Direct (fixed assignee)</option><option value="skill">Skill-based</option><option value="least_busy">Least busy</option><option value="round_robin">Round robin</option></select></label>
     <label>Fallback when nobody is available<select value={fallbackMode} onChange={e=>{const m=e.target.value as typeof fallbackMode;setFallbackMode(m);if(m!=='agent')setFallbackOwnerId(0)}}><option value="none">Stay in unassigned queue</option><option value="agent">Assign fallback agent</option></select></label>
    </div>
    {mode!=='direct'&&<label>Required skills (comma-separated)<input maxLength={400} placeholder="e.g. payments, billing" value={requiredSkills} onChange={e=>setRequiredSkills(e.target.value)}/></label>}
    {ownerMode==='agent'&&mode==='direct'&&<label>Target agent<PersonPicker value={targetOwnerId} required={false} onChange={setTargetOwnerId}/></label>}
    {fallbackMode==='agent'&&<label>Fallback agent<PersonPicker value={fallbackOwnerId} required={false} onChange={setFallbackOwnerId}/></label>}
    <label className="checkbox"><input type="checkbox" checked={active} onChange={e=>setActive(e.target.checked)}/> Rule is active for Auto-route</label>
   </fieldset>
   {formError&&<p className="desk-error" role="alert">{formError}</p>}
   <footer>
    <button type="button" className="desk-secondary" onClick={()=>{setShowForm(false);setFormError('')}}>Cancel</button>
    <button type="submit" className="desk-primary" disabled={saving||uncertain}>{saving?'Saving…':'Create routing rule'}</button>
   </footer>
  </form>}

  {notice&&<p className="library-visibility" role="status">{notice}</p>}
  {error&&<div className="desk-error" role="alert"><AlertTriangle size={15}/> {error} <button type="button" onClick={()=>void load()}>Retry</button></div>}

  {loading&&rules.length===0?<LoadingState><h2>Loading routing rules…</h2><p>Checking department auto-routing configuration.</p></LoadingState>:rules.length===0?<EmptyState><GitBranch size={28}/>
   <h2>{filterGroup>0?'No routing rules for this department':'No routing rules configured'}</h2>
   <p>{filterGroup>0?'Try viewing all departments or create a rule for this department.':'Create a routing rule so agents can classify and assign tickets with Auto-route.'}</p>
   {filterGroup>0?<button type="button" className="desk-secondary" onClick={()=>setFilterGroup(0)}>Show all departments</button>:canManage&&!showForm&&<button type="button" className="desk-primary" onClick={()=>setShowForm(true)}><Plus size={15}/>Create routing rule</button>}</EmptyState>:<div className="table-scroll"><table className="customer-table">
   <thead><tr><th>Rule</th><th>Department</th><th>Condition</th><th>Actions applied</th><th>Status</th><th>Created</th><th>Delete</th></tr></thead>
   <tbody>{rules.map(r=><tr key={r.id}>
    <td><strong>{r.name}</strong></td>
    <td>{groupName(r.group_id)}</td>
    <td>{r.keyword?`Keyword "${r.keyword}"`:'All subjects'} · {priorityName(r.priority_id)}</td>
    <td>{[r.mode&&r.mode!=='direct'?label(r.mode):'',r.target_owner_id===1?'Unassign':r.target_owner_id?'Assign to a named agent':'',r.set_priority_id?`Set ${priorityName(r.set_priority_id)}`:'',r.required_skills?.length?`Skills: ${r.required_skills.join(', ')}`:'',r.fallback_owner_id?'Fallback agent set':''].filter(Boolean).join(' · ')||'—'}</td>
    <td>{r.active?'Active':'Paused'}</td>
    <td>{dateTime(r.created_at)}</td>
    <td>{canManage&&writableIds.has(r.group_id)?<button type="button" className="desk-secondary" aria-label={`Delete routing rule ${r.name}`} disabled={deletingId===r.id||uncertain} onClick={()=>void remove(r)}><Trash2 size={13}/>{deletingId===r.id?'Deleting…':'Delete'}</button>:<span className="muted">Read only</span>}</td>
   </tr>)}</tbody>
  </table></div>}
 </section>
}
