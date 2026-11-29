import {useEffect,useState} from 'react'
import {Zap} from 'lucide-react'
import {api} from './types'

type MacroItem={id:string;group_id:number;title:string;state_id:number|null;priority_id:number|null;note_body:string}

export default function QuickMacros({ticketId,groupId,canWrite,onApplied}:{ticketId:number;groupId:number;canWrite:boolean;onApplied:(message:string)=>void}){
 const [items,setItems]=useState<MacroItem[]>([]),[selected,setSelected]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('')
 useEffect(()=>{
  setSelected('');setError('')
  void api<{items:MacroItem[]}>('/desk/macros?group_id='+groupId).then(d=>setItems(d.items)).catch(()=>{})
 },[groupId,ticketId])
 if(!canWrite||!items.length)return null
 async function apply(){
  if(!selected||busy)return
  setBusy(true);setError('')
  try{
   const res=await api<{applied:string}>(`/desk/tickets/${ticketId}/macros/${selected}`,'POST',{})
   setSelected('');onApplied(`Applied macro: ${res.applied}`)
  }catch(e){setError((e as Error).message)}
  finally{setBusy(false)}
 }
 return <section className="desk-ticket-properties" aria-label="Quick macros">
  <h3><Zap size={13}/> Quick macros</h3>
  {error&&<p className="desk-error" role="alert">{error}</p>}
  <div className="case-links-form">
   <select aria-label="Choose macro" value={selected} disabled={busy} onChange={e=>setSelected(e.target.value)}><option value="">Choose a macro…</option>{items.map(m=><option key={m.id} value={m.id}>{m.title}</option>)}</select>
   <button type="button" className="desk-secondary" disabled={!selected||busy} onClick={()=>void apply()}>{busy?'Applying…':'Apply macro'}</button>
  </div>
 </section>
}
