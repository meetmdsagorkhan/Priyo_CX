import {useEffect,useState} from 'react'
import {LoadingState} from './States'
import {ArrowRightLeft,GitMerge,History,LockKeyhole,Mail,MessageSquare,Plus,Send} from 'lucide-react'
import {api,dateTime} from './types'

// History tab of a ticket: who changed what and when, newest first. Read only; it shows what kind of message was
// added, never the message text (the conversation tab has that, with its own private/public styling).
type Entry={id:number;at:string;actor:string;category:string;text:string}
const ICONS:Record<string,typeof History>={created:Plus,merged:GitMerge,message:MessageSquare,delivery:Send,imported:Mail}

export default function TicketHistory({ticketId,refresh}:{ticketId:number;refresh:number}){
 const [entries,setEntries]=useState<Entry[]|null>(null)
 const [error,setError]=useState('')
 const [attempt,setAttempt]=useState(0)
 useEffect(()=>{
  let current=true;setError('')
  api<{entries:Entry[]}>('/desk/tickets/'+ticketId+'/history').then(d=>{if(current)setEntries(d.entries)}).catch(e=>{if(current)setError((e as Error).message)})
  return()=>{current=false}
 },[ticketId,refresh,attempt])
 useEffect(()=>{setEntries(null)},[ticketId])
 if(error)return <div className="desk-error" role="alert">The ticket history could not be loaded: {error} <button type="button" className="desk-secondary" onClick={()=>setAttempt(n=>n+1)}>Try again</button></div>
 if(entries===null)return <LoadingState compact label="Loading history…"/>
 if(entries.length===0)return <p className="ticket-history-state">No changes recorded for this ticket yet.</p>
 return <ol className="ticket-history" aria-label="Ticket history, newest first">{entries.map(e=>{
  const Icon=e.category==='message'&&e.text.startsWith('Private')?LockKeyhole:ICONS[e.category]||ArrowRightLeft
  return <li key={e.id} className={'ticket-history-entry history-'+e.category}>
   <span className="ticket-history-icon" aria-hidden="true"><Icon size={13}/></span>
   <div><p>{e.text}</p><small><span>{e.actor}</span> · <time dateTime={e.at}>{dateTime(e.at)}</time></small></div>
  </li>})}</ol>
}
