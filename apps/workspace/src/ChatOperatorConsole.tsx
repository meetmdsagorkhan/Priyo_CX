import {useEffect,useState} from 'react'
import {MessageCircle,RefreshCw,Star} from 'lucide-react'
import {api} from './types'
import {presenceLabel} from './chatOps'
import ChatConvertButton from './ChatConvertButton'
import ChatCannedPicker from './ChatCannedPicker'
import './zoho-inc29.css'

// SalesIQ-style operator console (increment 29), built on Priyo's
// own chat sessions and the unified presence record. Department
// queues (Active / Missed / Reopened / Closed / Monitored / Active >
// 5 mins), Feedback tab, Operators panel and the Available / Busy /
// Break status all read the same presence rows the router uses —
// so the panel can never say "No Operators Available" while an
// operator is available and handling chats (Zoho's bug).
//
// This console is a standalone component: push-time wiring adds it
// to the live-chat channel view in TicketDesk (see README). The
// canned-reply picker and the one-click Convert to ticket button
// live here and are reusable from the closed-chat view too.
type QueueCounts={active:number;missed:number;reopened:number;closed:number;monitored:number;active_over_5_mins:number;waiting:number}
type Operator={agent_id:number;status:string;note:string;active_chats:number}
type FeedbackRow={session_id:string;rating:string;comment:string;recorded_at:string}
type ConsoleData={queues:QueueCounts;queue_note:string;departments:{id:string;name:string}[];feedback:FeedbackRow[];operators:Operator[];available_count:number}
type SessionItem={session_id:string;state:string;visitor_id:string;created_at:string;messages_count:number;preview:string}

export default function ChatOperatorConsole({groupId, userId}: {groupId:number; userId:number}){
 const [data,setData]=useState<ConsoleData|null>(null)
 const [sessions,setSessions]=useState<SessionItem[]>([])
 const [tab,setTab]=useState<'queues'|'feedback'|'operators'>('queues')
 const [myStatus,setMyStatus]=useState('offline')
 const [draft,setDraft]=useState('')
 const [error,setError]=useState('');const [loading,setLoading]=useState(true)
 const [notice,setNotice]=useState('')
 async function load(){
  setLoading(true);setError('')
  try{
   const [consoleData,queue,me]=await Promise.all([
    api<ConsoleData>('/cx/chat/console'),
    api<{items:SessionItem[]}>('/cx/chat/queue'),
    api<{status:string}>('/cx/chat/presence/me')])
   setData(consoleData);setSessions(queue.items);setMyStatus(me.status)
  }catch(e){setError((e as Error).message)}finally{setLoading(false)}
 }
 useEffect(()=>{void load()},[]) // eslint-disable-line react-hooks/exhaustive-deps
 async function setStatus(status:string){
  try{await api('/cx/chat/presence','POST',{status,note:''});setMyStatus(status);setNotice(`Your chat status is now ${presenceLabel(status)}. This is the one status the console, the Desk profile area and the widget all read.`);void load()}catch(e){setError((e as Error).message)}
 }
 if(loading)return <p className="desk-empty" role="status">Loading operator console…</p>
 return <div className="kb29-section">
  <div className="kb29-section-head"><div><h2>Chat operator console</h2><p>Department queues, feedback and operators — one presence record behind all of them.</p></div>
   <button className="desk-secondary" onClick={()=>void load()}><RefreshCw size={14}/> Refresh</button></div>
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {notice&&<p className="kb29-notice" role="status">{notice}</p>}
  <div className="kb29-presence" role="group" aria-label="My chat status">
   <strong>My status: {presenceLabel(myStatus)}</strong>
   {(['available','busy','break','offline'] as const).map(status=><button key={status} aria-pressed={myStatus===status} className={myStatus===status?'selected':''} onClick={()=>void setStatus(status)}>{presenceLabel(status)}</button>)}
  </div>
  <div className="kb29-tabs" role="tablist" aria-label="Console views">
   {([['queues','Queues'],['feedback','Feedback'],['operators','Operators']] as const).map(([id,label])=><button key={id} role="tab" aria-selected={tab===id} className={tab===id?'selected':''} onClick={()=>setTab(id)}>{label}</button>)}
  </div>
  {tab==='queues'&&data&&<>
   <div className="kb29-stats">
    {([['Active',data.queues.active],['Missed',data.queues.missed],['Reopened',data.queues.reopened],['Closed',data.queues.closed],['Monitored',data.queues.monitored],['Active over 5 mins',data.queues.active_over_5_mins],['Waiting',data.queues.waiting]] as const).map(([label,value])=><div key={label} className="kb29-stat"><strong>{value}</strong><span>{label}</span></div>)}
   </div>
   <p className="kb29-hint">{data.queue_note}</p>
   <h3>Waiting chats</h3>
   {!sessions.length?<p className="kb29-hint">No chats waiting right now.</p>
   :<ul className="kb29-list">{sessions.map(s=><li key={s.session_id}><strong>{s.visitor_id}</strong> — {s.messages_count} messages · {s.preview||'no messages yet'} <ChatConvertButton sessionId={s.session_id} groupId={groupId} visitorName={s.visitor_id}/></li>)}</ul>}
   <h3>Reply</h3>
   <p className="kb29-hint">Type “/” in the reply box to open canned replies. The Convert to ticket button is on every chat — active or closed.</p>
   <div className="kb29-composer">
    <textarea aria-label="Reply to visitor" rows={3} value={draft} onChange={e=>setDraft(e.target.value)} placeholder="Write a reply… (type / for canned replies)"/>
    <ChatCannedPicker draft={draft} onInsert={setDraft}/>
   </div>
  </>}
  {tab==='feedback'&&<>
   <h3>Ratings and feedback</h3>
   {!data?.feedback.length?<p className="kb29-hint">No chat ratings yet. Visitors rate a chat after it closes — Bad, Okay or Good, with an optional comment.</p>
   :<ul className="kb29-list">{data.feedback.map((f,i)=><li key={f.session_id+i}><strong>{f.rating}</strong> — {f.comment||'no comment'} <small>{new Date(f.recorded_at).toLocaleString()}</small></li>)}</ul>}
  </>}
  {tab==='operators'&&<>
   <h3>Operators</h3>
   <p>{data?`${data.available_count} operator${data.available_count===1?'':'s'} available right now.`:'Operators are unavailable.'}</p>
   {!data?.operators.length?<p className="kb29-hint">No operator has set a chat status yet. Operators appear here as soon as they set one — the panel never invents a count.</p>
   :<ul className="kb29-list">{data.operators.map(o=><li key={o.agent_id}><strong>Agent {o.agent_id}</strong> — {presenceLabel(o.status)} · {o.active_chats} active chat{o.active_chats===1?'':'s'}{o.note?` · ${o.note}`:''}</li>)}</ul>}
   <p className="kb29-hint">Your own status above (user {userId}) is the same record the top-bar availability toggle in inc-17 reads — one source of truth, three surfaces.</p>
  </>}
  <p className="kb29-hint"><MessageCircle size={13}/> Departments: {data?.departments.map(d=>d.name).join(', ')||'none configured yet — add one in Chat settings (see ChatOpsAdmin).'}</p>
  <p className="kb29-hint"><Star size={13}/> Ratings use Bad / Okay / Good, as visitors see them after a chat closes.</p>
 </div>
}
