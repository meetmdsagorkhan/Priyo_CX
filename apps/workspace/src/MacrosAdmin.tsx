import {useCallback,useEffect,useState} from 'react'
import {AlertTriangle,LoaderCircle,Plus,RefreshCw,Trash2,Zap} from 'lucide-react'
import {api,dateTime} from './types'
import type {Group,User} from './types'
import {buildMacroPayload,isUncertainWriteError,validateMacroInput} from './adminValidation'

type MacroItem={id:string;group_id:number;title:string;state_id:number|null;priority_id:number|null;note_body:string;created_at:string}
type Option={id:number;name:string}

export default function MacrosAdmin({user,groups}:{user:User;groups:Group[]}){
 const writableGroups=groups.filter(g=>g.can_write!==false)
 const writableIds=new Set(writableGroups.map(g=>g.id))
 const canManage=user.manager&&writableGroups.length>0

 const [macros,setMacros]=useState<MacroItem[]>([])
 const [states,setStates]=useState<Option[]>([])
 const [priorities,setPriorities]=useState<Option[]>([])
 const [filterGroup,setFilterGroup]=useState<number>(0)
 const [loading,setLoading]=useState(true)
 const [error,setError]=useState('')
 const [notice,setNotice]=useState('')

 const [showForm,setShowForm]=useState(false)
 const [title,setTitle]=useState('')
 const [groupId,setGroupId]=useState<number>(writableGroups[0]?.id||0)
 const [stateId,setStateId]=useState('')
 const [priorityId,setPriorityId]=useState('')
 const [noteBody,setNoteBody]=useState('')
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
    api<{items:MacroItem[]}>('/desk/macros'+query),
    api<{states:Option[];priorities:Option[]}>('/desk/options').catch(()=>({states:[],priorities:[]})),
   ])
   setMacros(res.items)
   if(opts.states.length)setStates(opts.states)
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
   title,
   state_id:stateId?Number(stateId):null,
   priority_id:priorityId?Number(priorityId):null,
   note_body:noteBody,
  }
  const validation=validateMacroInput(input)
  if(validation){setFormError(validation);return}
  setSaving(true);setFormError('');setNotice('')
  try{
   await api('/desk/macros','POST',buildMacroPayload(input))
   setTitle('');setStateId('');setPriorityId('');setNoteBody('')
   setShowForm(false)
   setNotice('Macro created.')
   await load()
  }catch(err){
   if(isUncertainWriteError(err)){
    setUncertain(true)
    setFormError((err as Error).message+' Reload saved macros before submitting again.')
   }else{
    setFormError((err as Error).message)
   }
  }finally{
   setSaving(false)
  }
 }

 async function remove(macro:MacroItem){
  if(!canManage||!writableIds.has(macro.group_id)||deletingId||uncertain)return
  setDeletingId(macro.id);setError('');setNotice('')
  try{
   await api(`/desk/macros/${macro.id}/delete`,'POST',{})
   setNotice(`Deleted macro "${macro.title}".`)
   await load()
  }catch(err){
   if(isUncertainWriteError(err)){
    setUncertain(true)
    setError((err as Error).message+' Reload saved macros to confirm whether it was removed.')
   }else{
    setError((err as Error).message)
   }
  }finally{
   setDeletingId('')
  }
 }

 const groupName=(id:number)=>groups.find(g=>g.id===id)?.name||`Department #${id}`
 const stateName=(id:number|null)=>id===null?'':states.find(s=>s.id===id)?.name||`Status #${id}`
 const priorityName=(id:number|null)=>id===null?'':priorities.find(p=>p.id===id)?.name||`Priority #${id}`

 return<section className="desk-customers" aria-label="Macros administration">
  <header>
   <div>
    <h1>Quick macros</h1>
    <p>Create department-scoped one-click status, priority, and internal private note macros.</p>
   </div>
   <div className="queue-display-actions">
    <select aria-label="Filter macros by department" value={filterGroup} onChange={e=>setFilterGroup(Number(e.target.value))}>
     <option value={0}>All departments</option>
     {groups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}
    </select>
    <button type="button" className="desk-secondary" disabled={loading} onClick={()=>void load()}><RefreshCw size={14} className={loading?'spin':''}/>Refresh</button>
    {canManage&&!showForm&&<button type="button" className="desk-primary" disabled={uncertain} onClick={()=>{setShowForm(true);setFormError('')}}><Plus size={15}/>New macro</button>}
   </div>
  </header>

  {!user.manager?<p className="composer-channel-note" role="status">Supervisor access is required to create or delete macros. Existing macros remain visible for reference.</p>:writableGroups.length===0&&<p className="composer-channel-note" role="status">Read-only department access: macro changes require a writable support department.</p>}

  {uncertain&&<div className="new-ticket-recovery" role="alert">
   <p>The last macro change did not receive a confirmed response. It will not be retried automatically.</p>
   <button type="button" className="desk-secondary" disabled={loading} onClick={async()=>{await load();setUncertain(false);setFormError('')}}>Reload saved macros</button>
   <button type="button" className="new-ticket-restart" onClick={()=>{setUncertain(false);setFormError('');setError('')}}>Dismiss lock</button>
  </div>}

  {showForm&&canManage&&<form className="new-customer-intake" onSubmit={e=>void submit(e)} aria-label="Create macro">
   <header><div><h2>New macro</h2><p>Macros never send outbound customer replies; any note added is strictly an internal private note.</p></div></header>
   <p className="library-visibility" data-restricted="true">Internal staff-only action — macro notes are posted as private notes (never sent to customers).</p>
   <fieldset disabled={saving||uncertain}>
    <div className="new-ticket-pair">
     <label>Macro title<input required minLength={2} maxLength={120} placeholder="e.g. Pending verification follow-up" value={title} onChange={e=>setTitle(e.target.value)}/></label>
     <label>Department<select required value={groupId} onChange={e=>setGroupId(Number(e.target.value))}>{writableGroups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}</select></label>
    </div>
    <div className="new-ticket-pair">
     <label>Set status<select value={stateId} onChange={e=>setStateId(e.target.value)}><option value="">No change</option>{states.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
     <label>Set priority<select value={priorityId} onChange={e=>setPriorityId(e.target.value)}><option value="">No change</option>{priorities.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
    </div>
    <label>Internal private note (optional)<span>Added as an internal private note (visible only to staff) when applied to a ticket.</span><textarea rows={3} maxLength={4000} placeholder="Internal follow-up note…" value={noteBody} onChange={e=>setNoteBody(e.target.value)}/></label>
   </fieldset>
   {formError&&<p className="desk-error" role="alert">{formError}</p>}
   <footer>
    <button type="button" className="desk-secondary" onClick={()=>{setShowForm(false);setFormError('')}}>Cancel</button>
    <button type="submit" className="desk-primary" disabled={saving||uncertain}>{saving?'Saving…':'Create macro'}</button>
   </footer>
  </form>}

  {notice&&<p className="library-visibility" role="status">{notice}</p>}
  {error&&<div className="desk-error" role="alert"><AlertTriangle size={15}/> {error} <button type="button" onClick={()=>void load()}>Retry</button></div>}

  {loading&&macros.length===0?<div className="desk-empty" role="status" aria-busy="true"><LoaderCircle size={26} className="spin"/><h2>Loading macros…</h2><p>Checking department quick macros.</p></div>:macros.length===0?<div className="desk-empty">
   <Zap size={28}/>
   <h2>{filterGroup>0?'No macros for this department':'No macros configured'}</h2>
   <p>{filterGroup>0?'Try viewing all departments or create a macro for this department.':'Create macros so agents can apply consistent status updates and internal notes in one step.'}</p>
   {filterGroup>0?<button type="button" className="desk-secondary" onClick={()=>setFilterGroup(0)}>Show all departments</button>:canManage&&!showForm&&<button type="button" className="desk-primary" onClick={()=>setShowForm(true)}><Plus size={15}/>Create macro</button>}
  </div>:<div className="table-scroll"><table className="customer-table">
   <thead><tr><th>Macro</th><th>Department</th><th>Changes</th><th>Private note</th><th>Created</th><th>Actions</th></tr></thead>
   <tbody>{macros.map(m=><tr key={m.id}>
    <td><strong>{m.title}</strong></td>
    <td>{groupName(m.group_id)}</td>
    <td>{[stateName(m.state_id),priorityName(m.priority_id)].filter(Boolean).join(' · ')||'Note only'}</td>
    <td>{m.note_body?m.note_body.slice(0,80)+(m.note_body.length>80?'…':''):'—'}</td>
    <td>{dateTime(m.created_at)}</td>
    <td>{canManage&&writableIds.has(m.group_id)?<button type="button" className="desk-secondary" aria-label={`Delete macro ${m.title}`} disabled={deletingId===m.id||uncertain} onClick={()=>void remove(m)}><Trash2 size={13}/>{deletingId===m.id?'Deleting…':'Delete'}</button>:<span className="muted">Read only</span>}</td>
   </tr>)}</tbody>
  </table></div>}
 </section>
}
