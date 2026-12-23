import {useCallback,useEffect,useState} from 'react'
import {AlertTriangle,Globe2,LoaderCircle,Pencil,Plus,RefreshCw,Trash2,Zap} from 'lucide-react'
import {api,dateTime} from './types'
import type {Group,User} from './types'
import {isUncertainWriteError} from './adminValidation'
import MacroEditor from './MacroEditor'
import {macroSteps} from './macroSteps'
import type {Macro,MacroDraft,Named} from './macroSteps'

type MacroItem=Macro&{created_at:string}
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

 const [editing,setEditing]=useState<MacroItem|'new'|null>(null)
 const [saving,setSaving]=useState(false)
 const [formError,setFormError]=useState('')
 const [deletingId,setDeletingId]=useState('')
 const [uncertain,setUncertain]=useState(false)
 const [lookups,setLookups]=useState<{teams:(Named&{group_id:number})[];fields:{id:string;label:string;group_id:number}[]}>({teams:[],fields:[]})
 const showForm=editing!==null

 const load=useCallback(async()=>{
  setLoading(true);setError('')
  try{
   const query=filterGroup>0?`?group_id=${filterGroup}`:''
   const [res,opts]=await Promise.all([
    api<{items:MacroItem[]}>('/desk/macros'+query),
    api<{states:Option[];priorities:Option[]}>('/desk/options').catch(()=>({states:[],priorities:[]})),
   ])
   setMacros(res.items)
   const groupIds=[...new Set(res.items.map(m=>m.group_id))]
   const [teams,...fieldLists]=await Promise.all([api<{items:(Named&{group_id:number})[]}>('/desk/teams').catch(()=>({items:[]})),...groupIds.map(g=>api<{items:{id:string;label:string}[]}>('/desk/attributes?group_id='+g).then(r=>r.items.map(f=>({...f,group_id:g}))).catch(()=>[]))])
   setLookups({teams:(teams as {items:(Named&{group_id:number})[]}).items,fields:(fieldLists as {id:string;label:string;group_id:number}[][]).flat()})
   if(opts.states.length)setStates(opts.states)
   if(opts.priorities.length)setPriorities(opts.priorities)
  }catch(e){
   setError((e as Error).message)
  }finally{
   setLoading(false)
  }
 },[filterGroup])

 useEffect(()=>{void load()},[load])

 async function submit(draft:MacroDraft){
  if(!canManage||saving||uncertain||editing===null)return
  setSaving(true);setFormError('');setNotice('')
  try{
   if(editing==='new')await api('/desk/macros','POST',draft)
   else await api(`/desk/macros/${editing.id}`,'PUT',draft)
   setNotice(editing==='new'?'Macro created.':`Macro "${draft.title}" saved.`)
   setEditing(null)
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

 return<section className="desk-customers" aria-label="Macros administration">
  <header>
   <div>
    <h1>Quick macros</h1>
    <p>One click for a set of changes: status, priority, owner or team, labels, custom attributes, a private note and a reply to the customer.</p>
   </div>
   <div className="queue-display-actions">
    <select aria-label="Filter macros by department" value={filterGroup} onChange={e=>setFilterGroup(Number(e.target.value))}>
     <option value={0}>All departments</option>
     {groups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}
    </select>
    <button type="button" className="desk-secondary" disabled={loading} onClick={()=>void load()}><RefreshCw size={14} className={loading?'spin':''}/>Refresh</button>
    {canManage&&!showForm&&<button type="button" className="desk-primary" disabled={uncertain} onClick={()=>{setEditing('new');setFormError('')}}><Plus size={15}/>New macro</button>}
   </div>
  </header>

  {!user.manager?<p className="composer-channel-note" role="status">Supervisor access is required to create or delete macros. Existing macros remain visible for reference.</p>:writableGroups.length===0&&<p className="composer-channel-note" role="status">Read-only department access: macro changes require a writable support department.</p>}

  {uncertain&&<div className="new-ticket-recovery" role="alert">
   <p>The last macro change did not receive a confirmed response. It will not be retried automatically.</p>
   <button type="button" className="desk-secondary" disabled={loading} onClick={async()=>{await load();setUncertain(false);setFormError('')}}>Reload saved macros</button>
   <button type="button" className="new-ticket-restart" onClick={()=>{setUncertain(false);setFormError('');setError('')}}>Dismiss lock</button>
  </div>}

  {showForm&&canManage&&<MacroEditor key={editing==='new'?'new':editing!.id+':'+editing!.version} initial={editing==='new'?null:editing} groups={writableGroups} states={states} priorities={priorities}
   busy={saving} locked={uncertain} error={formError} onSave={d=>void submit(d)} onCancel={()=>{setEditing(null);setFormError('')}}/>}

  {notice&&<p className="library-visibility" role="status">{notice}</p>}
  {error&&<div className="desk-error" role="alert"><AlertTriangle size={15}/> {error} <button type="button" onClick={()=>void load()}>Retry</button></div>}

  {loading&&macros.length===0?<div className="desk-empty" role="status" aria-busy="true"><LoaderCircle size={26} className="spin"/><h2>Loading macros…</h2><p>Checking department quick macros.</p></div>:macros.length===0?<div className="desk-empty">
   <Zap size={28}/>
   <h2>{filterGroup>0?'No macros for this department':'No macros configured'}</h2>
   <p>{filterGroup>0?'Try viewing all departments or create a macro for this department.':'Create macros so agents can apply a set of changes, a private note or a standard reply in one step.'}</p>
   {filterGroup>0?<button type="button" className="desk-secondary" onClick={()=>setFilterGroup(0)}>Show all departments</button>:canManage&&!showForm&&<button type="button" className="desk-primary" onClick={()=>setEditing('new')}><Plus size={15}/>Create macro</button>}
  </div>:<div className="table-scroll"><table className="customer-table">
   <thead><tr><th>Macro</th><th>Department</th><th>What it does</th><th>Created</th><th>Actions</th></tr></thead>
   <tbody>{macros.map(m=><tr key={m.id}>
    <td><strong>{m.title}</strong></td>
    <td>{groupName(m.group_id)}</td>
    <td><ul className="macro-steps">{macroSteps(m,{states,priorities,teams:lookups.teams,fields:lookups.fields}).map((st,i)=><li key={i} data-public={st.public?'true':undefined}>{st.public?<Globe2 size={12} aria-label="Public"/>:null}{st.text}</li>)}</ul></td>
    <td>{dateTime(m.created_at)}</td>
    <td>{canManage&&writableIds.has(m.group_id)?<span className="owner-actions"><button type="button" className="desk-secondary" aria-label={`Edit macro ${m.title}`} disabled={showForm||uncertain} onClick={()=>{setEditing(m);setFormError('')}}><Pencil size={13}/>Edit</button><button type="button" className="desk-secondary" aria-label={`Delete macro ${m.title}`} disabled={deletingId===m.id||uncertain} onClick={()=>void remove(m)}><Trash2 size={13}/>{deletingId===m.id?'Deleting…':'Delete'}</button></span>:<span className="muted">Read only</span>}</td>
   </tr>)}</tbody>
  </table></div>}
 </section>
}
