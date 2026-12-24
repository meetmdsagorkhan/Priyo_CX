// Possible-duplicate suggestions (Wave 3 G1 backend, Wave 3/4 UI):
// GET /desk/tickets/{id}/duplicates returns same-requester look-alikes
// with a merge preview; one click merges through the Wave 1 merge
// endpoint (this ticket survives, the duplicate redirects here).
import {useCallback,useEffect,useState} from 'react'
import {CopyCheck} from 'lucide-react'
import {api} from './types'
import {EmptyState,LoadingState} from './States'

type Duplicate={ticket_id:number;number:number|string;title:string;state:string;score:number;
 merge_preview:{survivor_ticket_id:number;merged_ticket_id:number;messages_carried:number;tags_on_merged:number;effect:string}}

export default function DuplicateSuggestions({ticketId,canWrite,refresh,onMerged,onNotice}:{
 ticketId:number;canWrite:boolean;refresh?:number;onMerged:()=>void;onNotice:(message:string)=>void}){
 const [items,setItems]=useState<Duplicate[]|null>(null)
 const [error,setError]=useState('')
 const [confirmId,setConfirmId]=useState<number|null>(null)
 const [busyId,setBusyId]=useState<number|null>(null)
 const load=useCallback(async()=>{
  try{const r=await api<{items:Duplicate[]}>(`/desk/tickets/${ticketId}/duplicates`);setItems(r.items);setError('')}
  catch(e){setError((e as Error).message);setItems([])}
 },[ticketId])
 useEffect(()=>{setItems(null);setConfirmId(null);void load()},[load,refresh])
 async function merge(item:Duplicate){
  setBusyId(item.ticket_id);setError('')
  try{
   const res=await api<{duplicate?:boolean;messages_carried?:number}>(`/desk/tickets/${ticketId}/merge`,'POST',
    {request_id:crypto.randomUUID(),target_ticket_id:item.ticket_id})
   onNotice(res.duplicate?`Ticket #${item.number} was already merged into this ticket.`
    :`Ticket #${item.number} was merged into this ticket. Its ${res.messages_carried??item.merge_preview.messages_carried} conversation entries were carried over, and #${item.number} now redirects here.`)
   setConfirmId(null);await load();onMerged()
  }catch(e){setError((e as Error).message)}finally{setBusyId(null)}
 }
 return <section className="desk-duplicates" aria-label="Possible duplicates">
  <h3><CopyCheck size={15} aria-hidden="true"/> Possible duplicates</h3>
  {error?<div className="desk-error" role="alert">{error} <button type="button" onClick={()=>void load()}>Try again</button></div>:null}
  {items===null?<LoadingState label="Checking for duplicates…"/>
   :items.length===0?<EmptyState title="No possible duplicates">No other ticket from this customer looks like this one.</EmptyState>
   :<ul className="desk-duplicates-list">{items.map(item=><li key={item.ticket_id}>
     <strong>#{item.number} — {item.title}</strong>
     <span>{item.state} · {Math.round(item.score*100)}% similar</span>
     <p>{item.merge_preview.effect} {item.merge_preview.tags_on_merged} tag{item.merge_preview.tags_on_merged===1?'':'s'} on the duplicate.</p>
     {canWrite&&(confirmId===item.ticket_id
      ?<div className="cx-setup-row-actions"><span role="alert">Merge #{item.number} into this ticket? This cannot be undone.</span>
        <button type="button" className="desk-primary" disabled={busyId===item.ticket_id}
         onClick={()=>void merge(item)}>{busyId===item.ticket_id?'Merging…':'Yes, merge'}</button>
        <button type="button" className="desk-secondary" disabled={busyId===item.ticket_id}
         onClick={()=>setConfirmId(null)}>Cancel</button></div>
      :<button type="button" className="desk-secondary" onClick={()=>setConfirmId(item.ticket_id)}>
        Merge #{item.number} into this ticket…</button>)}
    </li>)}</ul>}
 </section>
}
