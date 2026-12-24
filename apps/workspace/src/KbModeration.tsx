import {useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {label} from './present'
import {MessageSquare,ShieldCheck} from 'lucide-react'
import {api,dateTime} from './types'

export type KbComment={id:string;article_id:number|null;body:string;author_id:number;author_name:string|null;status:'pending'|'approved'|'rejected';moderated_by:number|null;created_at:string}

// Moderation queue (increment 21): article comments wait here until a
// supervisor approves or rejects them. Nothing pending is shown to
// readers — the public comment list only ever returns approved rows.
export default function KbModeration(){
 const [waiting,setWaiting]=useState<KbComment[]>([])
 const [moderated,setModerated]=useState<KbComment[]>([])
 const [error,setError]=useState('');const [loading,setLoading]=useState(true);const [busyId,setBusyId]=useState('')
 function load(){
  setLoading(true);setError('')
  void api<{waiting:KbComment[];moderated:KbComment[]}>('/desk/knowledge/moderation').then(d=>{setWaiting(d.waiting);setModerated(d.moderated)}).catch(e=>setError((e as Error).message)).finally(()=>setLoading(false))
 }
 useEffect(load,[])
 async function decide(id:string,action:'approve'|'reject'){
  setBusyId(id);setError('')
  try{await api(`/desk/knowledge/moderation/${id}/${action}`,'POST',{});load()}
  catch(err){setError((err as Error).message)}finally{setBusyId('')}
 }
 if(loading)return <LoadingState>Loading moderation queue…</LoadingState>
 return <div className="kb21-section">
  <div className="kb21-section-head"><div><h2>Moderation</h2><p>Comments on help articles wait for approval here before readers can see them.</p></div></div>
  {error&&<p className="desk-error" role="alert">{error}</p>}
  <h3>Waiting approval ({waiting.length})</h3>
  {!waiting.length?<EmptyState><ShieldCheck size={28}/><h2>No comments waiting for review</h2><p>New article comments will appear here for review.</p></EmptyState>
  :<div className="knowledge-list kb21-cards">{waiting.map(c=><div key={c.id} className="new-customer-intake"><strong>Article comment</strong><p>{c.body}</p><p>{c.author_name||'Team member'} · {dateTime(c.created_at)}</p><div className="kb21-row">
   <button className="desk-primary" disabled={busyId===c.id} onClick={()=>void decide(c.id,'approve')}>Approve</button>
   <button className="desk-secondary" disabled={busyId===c.id} onClick={()=>void decide(c.id,'reject')}>Reject</button>
  </div></div>)}</div>}
  <h3>Moderated ({moderated.length})</h3>
  {!moderated.length?<p className="kb21-hint">Nothing moderated yet.</p>
  :<div className="knowledge-list kb21-cards">{moderated.map(c=><div key={c.id} className="new-customer-intake"><strong>Article comment · {label(c.status)}</strong><p>{c.body}</p><p>{c.author_name||'Team member'} · {dateTime(c.created_at)}</p></div>)}</div>}
  <p className="kb21-hint"><MessageSquare size={13}/> Rejected comments are kept in the moderated list so the decision stays visible; they are never shown on the article.</p>
 </div>
}
