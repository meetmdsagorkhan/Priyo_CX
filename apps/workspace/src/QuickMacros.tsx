import {useCallback,useEffect,useState} from 'react'
import {Zap} from 'lucide-react'
import {ApiError,api} from './types'
import {isUncertainWriteError} from './adminValidation'

type MacroItem={id:string;group_id:number;title:string;state_id:number|null;priority_id:number|null;note_body:string}
type Option={id:number;name:string}

export default function QuickMacros({ticketId,groupId,actorId,canWrite,onApplied,states=[],priorities=[]}:{ticketId:number;groupId:number;actorId:number;canWrite:boolean;onApplied:(message:string)=>void;states?:Option[];priorities?:Option[]}){
 const key=`priyo:macro:${actorId}:${ticketId}`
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
  return()=>{current=false}
 },[groupId,ticketId,key])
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
  }catch(e){
   const uncertain=(e instanceof ApiError&&e.status===409)||isUncertainWriteError(e)
   if(!uncertain)clear()
   setError((e as Error).message)
  }finally{setBusy(false)}
 }
 const chosen=items.find(m=>m.id===selected)||null
 const previewParts:string[]=[]
 if(chosen){
  if(chosen.state_id!==null){previewParts.push('Status -> '+(states.find(s=>s.id===chosen.state_id)?.name||`#${chosen.state_id}`))}
  if(chosen.priority_id!==null){previewParts.push('Priority -> '+(priorities.find(p=>p.id===chosen.priority_id)?.name||`#${chosen.priority_id}`))}
  if(chosen.note_body.trim()){previewParts.push(`Private note: "${chosen.note_body.trim().slice(0,60)}${chosen.note_body.trim().length>60?'…':''}"`)}
 }
 return <section className="desk-ticket-properties" aria-label="Quick macros" aria-busy={loading||busy}>
  <h3><Zap size={13}/> Quick macros</h3>
  {loadError&&<div className="desk-error" role="alert">{loadError} <button type="button" onClick={()=>void load()}>Retry</button></div>}
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {pending?<div className="new-ticket-recovery" role="alert">
   <p>Application needs confirmation. Check the saved result before applying another macro.</p>
   <button type="button" className="desk-secondary" disabled={busy} onClick={()=>void recover()}>{busy?'Checking…':'Check saved result'}</button>
   <button type="button" className="new-ticket-restart" disabled={busy} onClick={()=>{clear();setError('')}}>I checked the conversation — unlock</button>
  </div>:loading&&!items.length?<p className="composer-channel-note" role="status">Loading macros…</p>:items.length?<div className="case-links-form">
   <select aria-label="Choose macro" value={selected} disabled={busy} onChange={e=>setSelected(e.target.value)}><option value="">Choose a macro…</option>{items.map(m=><option key={m.id} value={m.id}>{m.title}</option>)}</select>
   {chosen&&previewParts.length>0&&<p className="composer-channel-note">{previewParts.join(' · ')}</p>}
   <button type="button" className="desk-secondary" disabled={!selected||busy||!!loadError} onClick={()=>void apply()}>{busy?'Applying…':'Apply macro'}</button>
  </div>:!loadError&&<p className="composer-channel-note">No macros configured for this department.</p>}
 </section>
}
