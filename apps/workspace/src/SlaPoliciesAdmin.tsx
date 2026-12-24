import {useCallback,useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {AlertTriangle,Plus,RefreshCw,ShieldCheck,Trash2} from 'lucide-react'
import {api,dateTime} from './types'
import type {Group,User} from './types'
import {buildSlaPolicyPayload,isUncertainWriteError,validateSlaPolicyInput} from './adminValidation'
import {priorityLabel} from './ticketCore'

type SlaPolicy={id:string;group_id:number;name:string;priority_id:number|null;first_response_minutes:number;resolution_minutes:number;warn_percent:number;update_minutes:number|null;update_mode?:string;business_start_hour?:number;business_end_hour?:number;created_at:string}
type Option={id:number;name:string}

export default function SlaPoliciesAdmin({user,groups}:{user:User;groups:Group[]}){
 const writableGroups=groups.filter(g=>g.can_write!==false)
 const writableIds=new Set(writableGroups.map(g=>g.id))
 const canManage=user.manager&&writableGroups.length>0

 const [policies,setPolicies]=useState<SlaPolicy[]>([])
 const [priorities,setPriorities]=useState<Option[]>([])
 const [filterGroup,setFilterGroup]=useState<number>(0)
 const [loading,setLoading]=useState(true)
 const [error,setError]=useState('')
 const [notice,setNotice]=useState('')

 const [showForm,setShowForm]=useState(false)
 const [name,setName]=useState('')
 const [groupId,setGroupId]=useState<number>(writableGroups[0]?.id||0)
 const [priorityId,setPriorityId]=useState<string>('')
 const [firstResponse,setFirstResponse]=useState('30')
 const [resolution,setResolution]=useState('240')
 const [warnPercent,setWarnPercent]=useState('80')
 const [updateMinutes,setUpdateMinutes]=useState('60')
 const [updateMode,setUpdateMode]=useState<'between_agent_updates'|'for_agent_to_respond'>('between_agent_updates')
 const [startHour,setStartHour]=useState('9')
 const [endHour,setEndHour]=useState('18')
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
    api<{items:SlaPolicy[]}>('/desk/sla-policies'+query),
    api<{priorities:Option[]}>('/desk/options').catch(()=>({priorities:[]})),
   ])
   setPolicies(res.items)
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
  const input={
   group_id:groupId,
   name,
   priority_id:priorityId?Number(priorityId):null,
   first_response_minutes:Number(firstResponse),
   resolution_minutes:Number(resolution),
   warn_percent:Number(warnPercent),
   update_minutes:updateMinutes.trim()?Number(updateMinutes):null,
   update_mode:updateMode,
   business_start_hour:Number(startHour),
   business_end_hour:Number(endHour),
  }
  const validation=validateSlaPolicyInput(input)
  if(validation){setFormError(validation);return}
  setSaving(true);setFormError('');setNotice('')
  try{
   await api('/desk/sla-policies','POST',buildSlaPolicyPayload(input))
   setName('');setPriorityId('');setFirstResponse('30');setResolution('240');setWarnPercent('80');setUpdateMinutes('60');setUpdateMode('between_agent_updates');setStartHour('9');setEndHour('18')
   setShowForm(false)
   setNotice('SLA policy created.')
   await load()
  }catch(err){
   if(isUncertainWriteError(err)){
    setUncertain(true)
    setFormError((err as Error).message+' Reload saved policies before submitting again.')
   }else{
    setFormError((err as Error).message)
   }
  }finally{
   setSaving(false)
  }
 }

 async function remove(policy:SlaPolicy){
  if(!canManage||!writableIds.has(policy.group_id)||deletingId||uncertain)return
  setDeletingId(policy.id);setError('');setNotice('')
  try{
   await api(`/desk/sla-policies/${policy.id}/delete`,'POST',{})
   setNotice(`Deleted SLA policy "${policy.name}".`)
   await load()
  }catch(err){
   if(isUncertainWriteError(err)){
    setUncertain(true)
    setError((err as Error).message+' Reload saved policies to confirm whether it was removed.')
   }else{
    setError((err as Error).message)
   }
  }finally{
   setDeletingId('')
  }
 }

 const groupName=(id:number)=>groups.find(g=>g.id===id)?.name||`Department #${id}`
 const priorityName=(id:number|null)=>id===null?'All priorities':priorities.find(p=>p.id===id)?.name||`Priority #${id}`

 return<section className="desk-customers" aria-label="SLA policies administration">
  <header>
   <div>
    <h1>SLA policies</h1>
    <p>Define first-response, update and resolution targets per support department and priority. Clocks run in business hours (Asia/Dhaka, Sunday–Thursday by default) and freeze while a ticket waits in a pausing state.</p>
   </div>
   <div className="queue-display-actions">
    <select aria-label="Filter SLA policies by department" value={filterGroup} onChange={e=>setFilterGroup(Number(e.target.value))}>
     <option value={0}>All departments</option>
     {groups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}
    </select>
    <button type="button" className="desk-secondary" disabled={loading} onClick={()=>void load()}><RefreshCw size={14} className={loading?'spin':''}/>Refresh</button>
    {canManage&&!showForm&&<button type="button" className="desk-primary" disabled={uncertain} onClick={()=>{setShowForm(true);setFormError('')}}><Plus size={15}/>New SLA policy</button>}
   </div>
  </header>

  {!user.manager?<p className="composer-channel-note" role="status">Supervisor access is required to create or delete SLA policies. Existing policies remain visible for reference.</p>:writableGroups.length===0&&<p className="composer-channel-note" role="status">Read-only department access: SLA policy changes require a writable support department.</p>}

  {uncertain&&<div className="new-ticket-recovery" role="alert">
   <p>The last SLA policy change did not receive a confirmed response. It will not be retried automatically.</p>
   <button type="button" className="desk-secondary" disabled={loading} onClick={async()=>{await load();setUncertain(false);setFormError('')}}>Reload saved policies</button>
   <button type="button" className="new-ticket-restart" onClick={()=>{setUncertain(false);setFormError('');setError('')}}>Dismiss lock</button>
  </div>}

  {showForm&&canManage&&<form className="new-customer-intake" onSubmit={e=>void submit(e)} aria-label="Create SLA policy">
   <header><div><h2>New SLA policy</h2><p>Applies to matching department tickets; priority-specific policies override department defaults.</p></div></header>
   <fieldset disabled={saving||uncertain}>
    <div className="new-ticket-pair">
     <label>Policy name<input required minLength={2} maxLength={120} placeholder="e.g. Standard" value={name} onChange={e=>setName(e.target.value)}/></label>
     <label>Department<select required value={groupId} onChange={e=>setGroupId(Number(e.target.value))}>{writableGroups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}</select></label>
    </div>
    <div className="new-ticket-pair">
     <label>Priority scope<select value={priorityId} onChange={e=>setPriorityId(e.target.value)}><option value="">All priorities (default)</option>{priorities.map(p=><option key={p.id} value={p.id}>{priorityLabel(p.name)}</option>)}</select></label>
     <label>Warning threshold (%)<input required type="number" min={50} max={99} value={warnPercent} onChange={e=>setWarnPercent(e.target.value)}/></label>
    </div>
    <div className="new-ticket-pair">
     <label>First response target (minutes)<input required type="number" min={5} max={10080} value={firstResponse} onChange={e=>setFirstResponse(e.target.value)}/></label>
     <label>Resolution target (minutes)<input required type="number" min={15} max={43200} value={resolution} onChange={e=>setResolution(e.target.value)}/></label>
    </div>
    <div className="new-ticket-pair">
     <label>Update target (minutes, optional)<input type="number" min={5} max={43200} placeholder="e.g. 60 — empty means no update clock" value={updateMinutes} onChange={e=>setUpdateMinutes(e.target.value)}/></label>
     <label>Update clock mode<select value={updateMode} onChange={e=>setUpdateMode(e.target.value as typeof updateMode)}><option value="between_agent_updates">Between agent updates</option><option value="for_agent_to_respond">For an agent to respond</option></select></label>
    </div>
    <div className="new-ticket-pair">
     <label>Business hours start (Dhaka, 0–23)<input required type="number" min={0} max={23} value={startHour} onChange={e=>setStartHour(e.target.value)}/></label>
     <label>Business hours end (Dhaka, 1–24)<input required type="number" min={1} max={24} value={endHour} onChange={e=>setEndHour(e.target.value)}/></label>
    </div>
   </fieldset>
   {formError&&<p className="desk-error" role="alert">{formError}</p>}
   <footer>
    <button type="button" className="desk-secondary" onClick={()=>{setShowForm(false);setFormError('')}}>Cancel</button>
    <button type="submit" className="desk-primary" disabled={saving||uncertain}>{saving?'Saving…':'Create SLA policy'}</button>
   </footer>
  </form>}

  {notice&&<p className="library-visibility" role="status">{notice}</p>}
  {error&&<div className="desk-error" role="alert"><AlertTriangle size={15}/> {error} <button type="button" onClick={()=>void load()}>Retry</button></div>}

  {loading&&policies.length===0?<LoadingState><h2>Loading SLA policies…</h2><p>Checking department service targets.</p></LoadingState>:policies.length===0?<EmptyState><ShieldCheck size={28}/>
   <h2>{filterGroup>0?'No SLA policies for this department':'No SLA policies configured'}</h2>
   <p>{filterGroup>0?'Try viewing all departments or create a policy for this department.':'Create an SLA policy so agents see live first-response and resolution targets on tickets.'}</p>
   {filterGroup>0?<button type="button" className="desk-secondary" onClick={()=>setFilterGroup(0)}>Show all departments</button>:canManage&&!showForm&&<button type="button" className="desk-primary" onClick={()=>setShowForm(true)}><Plus size={15}/>Create SLA policy</button>}</EmptyState>:<div className="table-scroll sla-table-scroll"><table className="customer-table sla-table">
   <thead><tr><th>Policy</th><th>Department</th><th>Priority</th><th>First response</th><th>Update</th><th>Resolution</th><th>Hours</th><th>Warn</th><th>Created</th><th>Actions</th></tr></thead>
   <tbody>{policies.map(p=><tr key={p.id}>
    <td data-label="Policy"><strong>{p.name}</strong></td>
    <td data-label="Department">{groupName(p.group_id)}</td>
    <td data-label="Priority">{priorityName(p.priority_id)}</td>
    <td data-label="First response">{p.first_response_minutes}m</td>
    <td data-label="Update">{p.update_minutes?`${p.update_minutes}m · ${p.update_mode==='for_agent_to_respond'?'on reply':'between updates'}`:'—'}</td>
    <td data-label="Resolution">{p.resolution_minutes}m</td>
    <td data-label="Hours">{p.business_start_hour??9}:00–{p.business_end_hour??18}:00</td>
    <td data-label="Warn">{p.warn_percent}%</td>
    <td data-label="Created">{dateTime(p.created_at)}</td>
    <td data-label="Actions">{canManage&&writableIds.has(p.group_id)?<button type="button" className="desk-secondary" aria-label={`Delete SLA policy ${p.name}`} disabled={deletingId===p.id||uncertain} onClick={()=>void remove(p)}><Trash2 size={13}/>{deletingId===p.id?'Deleting…':'Delete'}</button>:<span className="muted">Read only</span>}</td>
   </tr>)}</tbody>
  </table></div>}
 </section>
}
