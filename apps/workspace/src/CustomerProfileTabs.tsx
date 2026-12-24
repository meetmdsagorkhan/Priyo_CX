import {useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {ArrowUpRight,Clock,CalendarDays} from 'lucide-react'
import {api,dateTime} from './types'
import {channelLabel,formatMinutes} from './customerDirectory'
import {stateLabel} from './ticketCore'

type Tab='history'|'activities'|'interactions'|'tickets'
const TABS:{key:Tab;label:string}[]=[
 {key:'history',label:'History'},
 {key:'activities',label:'Activities'},
 {key:'interactions',label:'Conversations'},
 {key:'tickets',label:'Tickets'},
]

type HistoryItem={at:string;kind:string;action?:string;actor_name?:string;ticket_id?:number;ticket_number?:string;text:string}
type TimeEntry={id:string;ticket_id:number;ticket_title?:string|null;minutes:number;category:string;note:string;agent_id:number;at:string}
type ActivityRecord={id:string;kind:string;title:string;status?:string|null;at:string;ticket_id?:number|null}
type Interaction={ticket_id:number;number?:string;title:string;state?:string;state_type?:string;channel:string;message_count:number;customer_messages:number;agent_messages:number;last_customer_at:string|null;last_customer_excerpt:string|null;last_agent_at:string|null;last_agent_excerpt:string|null}
type TicketRow={id:number;number?:string;title?:string;state?:string;state_type?:string;created_at?:string;updated_at?:string}

export default function CustomerProfileTabs({customerId, initialTab = 'history'}: {customerId: number; initialTab?: Tab}) {
 const [tab, setTab] = useState<Tab>(initialTab)
 const [history,setHistory]=useState<{items:HistoryItem[];note:string}|null>(null)
 const [activities,setActivities]=useState<{time_entries:TimeEntry[];total_time_minutes:number;records:ActivityRecord[]}|null>(null)
 // Zoho rebuild consolidation — increment 20: planned activities created
 // in the Activities module (GET /desk/activities?customer_id=…), shown
 // alongside the native-derived history above.
 type PlannedActivity={id:number;kind?:string;subject?:string;title?:string;due_at?:string|null;status?:string}
 const [planned,setPlanned]=useState<PlannedActivity[]|null>(null)
 const [interactions,setInteractions]=useState<{items:Interaction[];tickets_shown:number}|null>(null)
 const [tickets,setTickets]=useState<{items:TicketRow[]}|null>(null)
 const [loading,setLoading]=useState(false)
 const [error,setError]=useState('')

 useEffect(()=>{
  let current=true
  setError('');setLoading(true)
  const path=tab==='history'?`/desk/customers/${customerId}/history`
   :tab==='activities'?`/desk/customers/${customerId}/activities`
   :tab==='interactions'?`/desk/customers/${customerId}/interactions`
   :`/desk/tickets?customer_id=${customerId}&view=all`
  api<unknown>(path).then(data=>{
   if(!current)return
   if(tab==='history')setHistory(data as {items:HistoryItem[];note:string})
   else if(tab==='activities')setActivities(data as {time_entries:TimeEntry[];total_time_minutes:number;records:ActivityRecord[]})
   else if(tab==='interactions')setInteractions(data as {items:Interaction[];tickets_shown:number})
   else setTickets(data as {items:TicketRow[]})
  }).catch(e=>{if(current)setError((e as Error).message)})
   .finally(()=>{if(current)setLoading(false)})
  setPlanned(null)
  if(tab==='activities')void api<{items:PlannedActivity[]}>(`/desk/activities?customer_id=${customerId}`).then(d=>{if(current)setPlanned(d.items)}).catch(()=>{if(current)setPlanned([])})
  return ()=>{current=false}
 },[tab,customerId])

 return <section className="cx-profile-tabs" aria-label="Customer detail tabs">
  <div className="cx-tabs" role="tablist" aria-label="Customer detail">
   {TABS.map(t=><button key={t.key} role="tab" aria-selected={tab===t.key} className={tab===t.key?'selected':''} onClick={()=>setTab(t.key)}>{t.label}</button>)}
  </div>
  {loading&&<LoadingState label="Loading…"/>}
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {!loading&&!error&&tab==='history'&&history&&<>
   {history.items.length===0?<EmptyState compact>No recorded history for this customer yet. Consent changes, follows, flags and ticket events will appear here.</EmptyState>
   :<ol className="cx-timeline">{history.items.map((item,i)=><li key={i}><span className="cx-timeline-time">{dateTime(item.at)}</span><span>{item.text}</span>{item.actor_name&&<small> — {item.actor_name}</small>}{item.ticket_id&&<a href={`#tickets?ticket=${item.ticket_id}`}>Open ticket<ArrowUpRight size={13}/></a>}</li>)}</ol>}
   <p className="cx-stat-note">{history.note}</p>
  </>}
  {!loading&&!error&&tab==='activities'&&activities&&<>
   <p><Clock size={14}/> {formatMinutes(activities.total_time_minutes)} logged across this customer’s tickets.</p>
   {activities.records.length===0&&activities.time_entries.length===0?<EmptyState compact>No calls, tasks, events or logged time for this customer yet.</EmptyState>:<>
    {activities.records.length>0&&<ul className="cx-activity-list">{activities.records.map(record=><li key={record.id}><CalendarDays size={14}/><span><strong>{record.title}</strong> · {record.kind}{record.status?` · ${record.status}`:''}</span><span>{dateTime(record.at)}</span></li>)}</ul>}
    {activities.time_entries.length>0&&<ul className="cx-activity-list">{activities.time_entries.map(entry=><li key={entry.id}><Clock size={14}/><span><strong>{formatMinutes(entry.minutes)}</strong> · {entry.category}{entry.ticket_title?` — ${entry.ticket_title}`:''}{entry.note?` · ${entry.note}`:''}</span><span>{dateTime(entry.at)}</span></li>)}</ul>}
   </>}
   {planned&&planned.length>0&&<><h3>Planned activities</h3><ul className="cx-activity-list">{planned.map(a=><li key={a.id}><CalendarDays size={14}/><span><strong>{a.subject||a.title||'Untitled'}</strong> · {a.kind||'Activity'}{a.status?` · ${a.status}`:''}</span><span>{a.due_at?`Due ${dateTime(a.due_at)}`:''}</span></li>)}</ul><p><a href="#activities">Open Activities</a></p></>}
  </>}
  {!loading&&!error&&tab==='interactions'&&interactions&&<>
   {interactions.items.length===0?<EmptyState compact>No ticket conversations to show for this customer yet.</EmptyState>
   :<ul className="cx-interaction-list">{interactions.items.map(item=><li key={item.ticket_id}>
    <header><a href={`#tickets?ticket=${item.ticket_id}`}>#{item.number} — {item.title}<ArrowUpRight size={13}/></a><span>{channelLabel(item.channel)} · {item.state||item.state_type||''}</span></header>
    <p>{item.message_count} messages · {item.customer_messages} from the customer · {item.agent_messages} from support</p>
    {item.last_customer_excerpt&&<blockquote><strong>Customer{ item.last_customer_at?` · ${dateTime(item.last_customer_at)}`:''}</strong><span>{item.last_customer_excerpt}</span></blockquote>}
    {item.last_agent_excerpt&&<blockquote><strong>Support{ item.last_agent_at?` · ${dateTime(item.last_agent_at)}`:''}</strong><span>{item.last_agent_excerpt}</span></blockquote>}
    {!item.last_customer_excerpt&&!item.last_agent_excerpt&&<EmptyState compact>No readable messages on this ticket yet.</EmptyState>}
   </li>)}</ul>}
   <p className="cx-stat-note">Showing the last exchange on the {interactions.tickets_shown} most recent tickets.</p>
  </>}
  {!loading&&!error&&tab==='tickets'&&tickets&&<>
   {tickets.items.length===0?<EmptyState compact>This customer has no tickets yet.</EmptyState>
   :<table className="customer-table"><thead><tr><th>Ticket</th><th>Status</th><th>Opened</th><th>Last update</th></tr></thead><tbody>{tickets.items.map(ticket=><tr key={ticket.id}><td><a href={`#tickets?ticket=${ticket.id}`}>#{ticket.number} — {ticket.title}<ArrowUpRight size={13}/></a></td><td>{ticket.state?stateLabel(ticket.state):ticket.state_type?stateLabel(ticket.state_type):'—'}</td><td>{ticket.created_at?dateTime(ticket.created_at):'—'}</td><td>{ticket.updated_at?dateTime(ticket.updated_at):'—'}</td></tr>)}</tbody></table>}
   <p><a className="desk-secondary" href={`#tickets?customer=${customerId}&view=all`}>Open full support history<ArrowUpRight size={14}/></a></p>
  </>}
 </section>
}
