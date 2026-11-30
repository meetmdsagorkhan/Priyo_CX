import {useEffect,useState} from 'react'
import {Clock} from 'lucide-react'
import {api} from './types'

type TimeItem={id:string;agent_id:number;minutes:number;category:string;billable:boolean;note:string;created_at:string}

export default function TimeEntries({ticketId,canWrite}:{ticketId:number;canWrite:boolean}){
 const [items,setItems]=useState<TimeItem[]>([]),[total,setTotal]=useState(0),[minutes,setMinutes]=useState('15'),[category,setCategory]=useState<'investigation'|'customer_call'|'escalation'|'resolution'>('investigation'),[note,setNote]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('')
 function load(){void api<{items:TimeItem[];total_minutes:number}>(`/desk/tickets/${ticketId}/time-entries`).then(d=>{setItems(d.items);setTotal(d.total_minutes)}).catch(()=>{})}
 useEffect(()=>{load()},[ticketId])
 async function add(e:React.FormEvent){
  e.preventDefault();const mins=Number(minutes);if(!mins||busy)return
  setBusy(true);setError('')
  try{await api(`/desk/tickets/${ticketId}/time-entries`,'POST',{minutes:mins,category,billable:false,note:note.trim()});setNote('');load()}
  catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 return <section className="desk-ticket-properties" aria-label="Time tracking">
  <h3><Clock size={13}/> Time logged ({total}m)</h3>
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {items.length>0&&<div className="case-links-list">{items.slice(0,5).map(i=><div key={i.id} className="case-link-row"><span>{i.minutes}m · {i.category.replace('_',' ')}{i.note?` — ${i.note}`:''}</span></div>)}</div>}
  {canWrite&&<form className="case-links-form" onSubmit={e=>void add(e)}><label>Minutes<input type="number" min={1} max={1440} value={minutes} disabled={busy} onChange={e=>setMinutes(e.target.value)}/></label><label>Activity<select value={category} disabled={busy} onChange={e=>setCategory(e.target.value as typeof category)}><option value="investigation">Investigation</option><option value="customer_call">Customer call</option><option value="escalation">Escalation</option><option value="resolution">Resolution</option></select></label><input type="text" maxLength={500} placeholder="Optional note…" value={note} disabled={busy} onChange={e=>setNote(e.target.value)}/><button type="submit" className="desk-secondary" disabled={busy}>{busy?'Logging…':'Log time'}</button></form>}
 </section>
}
