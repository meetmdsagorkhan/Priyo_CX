import {getDisplayTimezone,wallInputToIso} from './datetime'
import {useEffect,useState} from 'react'
import {BellRing,Check} from 'lucide-react'
import {api,dateTime} from './types'

type ReminderItem={id:string;agent_id:number;remind_at:string;note:string;completed_at:string|null}

export default function TicketReminders({ticketId,canWrite}:{ticketId:number;canWrite:boolean}){
 const [items,setItems]=useState<ReminderItem[]>([]),[note,setNote]=useState(''),[when,setWhen]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('')
 function load(){void api<{items:ReminderItem[]}>(`/desk/tickets/${ticketId}/reminders`).then(d=>setItems(d.items)).catch(()=>{})}
 useEffect(()=>{load()},[ticketId])
 async function add(e:React.FormEvent){
  e.preventDefault();if(!note.trim()||!when||busy)return
  setBusy(true);setError('')
  try{
   const iso=wallInputToIso(when);if(!iso){setError('Choose a valid date and time.');return}
   await api(`/desk/tickets/${ticketId}/reminders`,'POST',{remind_at:iso,note:note.trim()})
   setNote('');setWhen('');load()
  }catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 async function complete(id:string){
  if(busy)return;setBusy(true);setError('')
  try{await api(`/desk/tickets/${ticketId}/reminders/${id}/complete`,'POST',{});load()}
  catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 const open=items.filter(i=>!i.completed_at)
 return <section className="desk-ticket-properties" aria-label="Follow-up reminders">
  <h3><BellRing size={13}/> Reminders ({open.length})</h3>
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {open.length>0&&<div className="case-links-list">{open.map(r=><div key={r.id} className="case-link-row"><span>{r.note} · {dateTime(r.remind_at)}</span>{canWrite&&<button type="button" className="desk-icon" aria-label={`Complete reminder ${r.note}`} title={`Complete reminder ${r.note}`} disabled={busy} onClick={()=>void complete(r.id)}><Check size={13}/></button>}</div>)}</div>}
  {canWrite&&<form className="case-links-form" onSubmit={e=>void add(e)}><label>Remind at ({getDisplayTimezone()})<input type="datetime-local" lang="en-GB" aria-label="Follow-up date and time" value={when} disabled={busy} onChange={e=>setWhen(e.target.value)}/></label><input type="text" maxLength={500} placeholder="Follow-up note…" aria-label="Follow-up note" value={note} disabled={busy} onChange={e=>setNote(e.target.value)}/><button type="submit" className="desk-secondary" disabled={!when||!note.trim()||busy}>{busy?'Saving…':'Add reminder'}</button></form>}
 </section>
}
