import {useCallback,useEffect,useState} from 'react'
import {LoadingState} from './States'
import {Globe2,Zap} from 'lucide-react'
import {ApiError,api} from './types'
import {isUncertainWriteError} from './adminValidation'
import {macroSteps} from './macroSteps'
import type {Macro,Named} from './macroSteps'

type MacroItem=Macro
type Applied={applied:string;replied?:{mode:string;delivery:string};team?:string;labels?:string[];attributes?:number}

/** What the agent is told after a macro ran (a queued reply is not called delivered). */
export function appliedMessage(r:Applied):string{
 const parts=[`Applied macro: ${r.applied}`]
 if(r.replied)parts.push(r.replied.delivery==='queued'?'the reply is queued to send':'the reply is saved')
 if(r.team)parts.push('given to '+r.team)
 return parts.join(' — ')+'.'
}
type Option={id:number;name:string}

export default function QuickMacros({ticketId,groupId,actorId,canWrite,onApplied,states=[],priorities=[]}:{ticketId:number;groupId:number;actorId:number;canWrite:boolean;onApplied:(message:string)=>void;states?:Option[];priorities?:Option[]}){
 const key=`priyo:macro:${actorId}:${ticketId}`
 const [lookups,setLookups]=useState<{teams:Named[];fields:{id:string;label:string}[];agents:Named[]}>({teams:[],fields:[],agents:[]})
 const [items,setItems]=useState<MacroItem[]>([]),[selected,setSelected]=useState(''),[loading,setLoading]=useState(false),[loadError,setLoadError]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[pending,setPending]=useState('')
 const load=useCallback(async()=>{
  setLoading(true);setLoadError('')
  try{
   const d=await api<{items:MacroItem[]}>('/desk/macros?group_id='+groupId)
   setItems(d.items)
  }catch(e){
   setLoadError((e as Error).message)
  }finally{
   setLoading(false)
  }
 },[groupId])
 useEffect(()=>{
  let current=true
  setError('');setLoadError('');setSelected('');setItems([]);setLoading(true)
  try{setPending(sessionStorage.getItem(key)||'')}catch{setError('Saved-result storage is unavailable. Macro application is disabled.')}
  void api<{items:MacroItem[]}>('/desk/macros?group_id='+groupId)
   .then(d=>{if(current)setItems(d.items)})
   .catch(e=>{if(current)setLoadError((e as Error).message)})
   .finally(()=>{if(current)setLoading(false)})
  void Promise.all([api<{items:{id:string;name:string}[]}>('/desk/teams').catch(()=>({items:[]})),api<{items:{id:string;label:string}[]}>('/desk/attributes?group_id='+groupId).catch(()=>({items:[]}))])
   .then(([t,f])=>{if(current)setLookups(l=>({...l,teams:t.items,fields:f.items}))})
  return()=>{current=false}
 },[groupId,ticketId,key])
 useEffect(()=>{const pick=items.find(m=>m.id===selected);const id=pick?.owner==='agent'?pick.owner_id:null;if(!id||lookups.agents.some(a=>a.id===id))return
  api<{name:string}>('/people/'+id).then(p=>setLookups(l=>({...l,agents:[...l.agents,{id,name:p.name}]}))).catch(()=>{})},[items,selected,lookups.agents])
 if(!canWrite)return null
 function clear(){try{sessionStorage.removeItem(key)}catch{}setPending('');setSelected('')}
 async function recover(){
  if(!pending||busy)return
  setBusy(true);setError('')
  try{
   const result=await api<{status:string}>(`/desk/tickets/${ticketId}/messages/${pending}`)
   if(result.status==='posted'){clear();onApplied('Macro application confirmed from its saved result.')}
   else if(result.status==='rejected'){clear();setError('The service rejected this macro application. You can choose a macro and try again.')}
   else setError(`Saved result: ${result.status}. Check the ticket before taking another action. This macro will not be replayed.`)
  }catch(e){
   // No receipt: the macro was refused before it started, so nothing was applied.
   if(e instanceof ApiError&&e.status===404){clear();setError('This macro was not applied. You can choose a macro and try again.')}
   else setError((e as Error).message)
  }finally{setBusy(false)}
 }
 async function apply(){
  if(!selected||busy||pending)return
  setBusy(true);setError('')
  const requestId=crypto.randomUUID()
  try{sessionStorage.setItem(key,requestId);setPending(requestId)}catch{setError('Could not save recovery information. Nothing was submitted.');setBusy(false);return}
  try{
   const res=await api<Applied>(`/desk/tickets/${ticketId}/macros/${selected}`,'POST',{request_id:requestId})
   clear();onApplied(appliedMessage(res))
  }catch(e){
   const uncertain=(e instanceof ApiError&&e.status===409)||isUncertainWriteError(e)
   if(!uncertain)clear()
   setError((e as Error).message)
  }finally{setBusy(false)}
 }
 const chosen=items.find(m=>m.id===selected)||null
 const steps=chosen?macroSteps(chosen,{states,priorities,...lookups}):[]
 return <section className="desk-ticket-properties" aria-label="Quick macros" aria-busy={loading||busy}>
  <h3><Zap size={13}/> Quick macros</h3>
  {loadError&&<div className="desk-error" role="alert">{loadError} <button type="button" onClick={()=>void load()}>Retry</button></div>}
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {pending?<div className="new-ticket-recovery" role="alert">
   <p>Application needs confirmation. Check the saved result before applying another macro.</p>
   <button type="button" className="desk-secondary" disabled={busy} onClick={()=>void recover()}>{busy?'Checking…':'Check saved result'}</button>
   <button type="button" className="new-ticket-restart" disabled={busy} onClick={()=>{clear();setError('')}}>I checked the conversation — unlock</button>
  </div>:loading&&!items.length?<LoadingState compact label="Loading macros…"/>:items.length?<div className="case-links-form">
   <select aria-label="Choose macro" value={selected} disabled={busy} onChange={e=>setSelected(e.target.value)}><option value="">Choose a macro…</option>{items.map(m=><option key={m.id} value={m.id}>{m.title}</option>)}</select>
   {chosen&&steps.length>0&&<ol className="macro-steps" aria-label="What this macro does">{steps.map((st,i)=><li key={i} data-public={st.public?'true':undefined}>{st.public?<Globe2 size={12} aria-label="Public"/>:null}{st.text}</li>)}</ol>}
   {steps.some(st=>st.public)&&<p className="composer-channel-note" role="note">This macro sends a message to the customer.</p>}
   <button type="button" className="desk-secondary" disabled={!selected||busy||!!loadError} onClick={()=>void apply()}>{busy?'Applying…':'Apply macro'}</button>
  </div>:!loadError&&<p className="composer-channel-note">No macros configured for this department.</p>}
 </section>
}
