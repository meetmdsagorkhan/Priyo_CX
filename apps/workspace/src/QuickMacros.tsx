import {useEffect,useState} from 'react'
import {Zap} from 'lucide-react'
import {api} from './types'

type MacroItem={id:string;group_id:number;title:string;state_id:number|null;priority_id:number|null;note_body:string}

export default function QuickMacros({ticketId,groupId,actorId,canWrite,onApplied}:{ticketId:number;groupId:number;actorId:number;canWrite:boolean;onApplied:(message:string)=>void}){
 const key=`priyo:macro:${actorId}:${ticketId}`
 const [items,setItems]=useState<MacroItem[]>([]),[selected,setSelected]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[pending,setPending]=useState('')
 useEffect(()=>{
  let current=true
  try{setPending(sessionStorage.getItem(key)||'')}catch{setError('Saved-result storage is unavailable. Macro application is disabled.')}
  setSelected('')
  void api<{items:MacroItem[]}>('/desk/macros?group_id='+groupId).then(d=>{if(current)setItems(d.items)}).catch(e=>{if(current)setError(e.message)})
  return()=>{current=false}
 },[groupId,ticketId,key])
 if(!canWrite)return null
 function clear(){sessionStorage.removeItem(key);setPending('');setSelected('')}
 async function recover(){
  if(!pending||busy)return
  setBusy(true);setError('')
  try{
   const result=await api<{status:string}>(`/desk/tickets/${ticketId}/messages/${pending}`)
   if(result.status==='posted'){clear();onApplied('Macro application confirmed from its saved result.')}
   else setError(`Saved result: ${result.status}. Check the ticket before taking another action. This macro will not be replayed.`)
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function apply(){
  if(!selected||busy||pending)return
  setBusy(true);setError('')
  const requestId=crypto.randomUUID()
  try{sessionStorage.setItem(key,requestId);setPending(requestId)}catch{setError('Could not save recovery information. Nothing was submitted.');setBusy(false);return}
  try{
   const res=await api<{applied:string}>(`/desk/tickets/${ticketId}/macros/${selected}`,'POST',{request_id:requestId})
   clear();onApplied(`Applied macro: ${res.applied}`)
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 return <section className="desk-ticket-properties" aria-label="Quick macros">
  <h3><Zap size={13}/> Quick macros</h3>
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {pending?<><p>Application needs confirmation. Check the saved result before applying another macro.</p><button type="button" className="desk-secondary" disabled={busy} onClick={()=>void recover()}>{busy?'Checking…':'Check saved result'}</button></>:items.length?<div className="case-links-form">
   <select aria-label="Choose macro" value={selected} disabled={busy} onChange={e=>setSelected(e.target.value)}><option value="">Choose a macro…</option>{items.map(m=><option key={m.id} value={m.id}>{m.title}</option>)}</select>
   <button type="button" className="desk-secondary" disabled={!selected||busy||!!error} onClick={()=>void apply()}>{busy?'Applying…':'Apply macro'}</button>
  </div>:<p>No macros available for this department.</p>}
 </section>
}
