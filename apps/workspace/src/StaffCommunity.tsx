import {useCallback,useEffect,useRef,useState} from 'react'
import {AlertTriangle,ArrowLeft,ArrowUpRight,Check,ChevronRight,LoaderCircle,MessageSquare,RefreshCw,Search,Send,ThumbsUp} from 'lucide-react'
import {ApiError,api,dateTime} from './types'
import type {Group,User} from './types'
import {escalateLockKey,filterCommunityTopics,isUncertainWriteError} from './adminValidation'

type CommunityReply={id:string;body:string;author_name:string;staff:boolean;created_at:string}
type CommunityTopic={id:string;title:string;body:string;category:string;author_id:number;author_name:string;votes:number;accepted_reply_id:string|null;escalated_ticket_id?:number|null;replies:CommunityReply[];created_at:string}

export default function StaffCommunity({user,groups,initialTopicId}:{user:User;groups:Group[];initialTopicId?:string|null}){
 const writableGroups=groups.filter(g=>g.can_write!==false)
 const [topics,setTopics]=useState<CommunityTopic[]>([])
 const [search,setSearch]=useState('')
 const [query,setQuery]=useState('')
 const [selectedId,setSelectedId]=useState<string|null>(initialTopicId||null)
 const [loading,setLoading]=useState(true)
 const [error,setError]=useState('')
 const [notice,setNotice]=useState('')

 const [replyDrafts,setReplyDrafts]=useState<Record<string,string>>({})
 const [replyBusy,setReplyBusy]=useState(false)
 const [replyError,setReplyError]=useState('')
 const [replyUncertain,setReplyUncertain]=useState(false)

 const [escalateGroupId,setEscalateGroupId]=useState<number>(writableGroups[0]?.id||0)
 const [escalateBusy,setEscalateBusy]=useState(false)
 const [escalateError,setEscalateError]=useState('')
 const [escalateUncertain,setEscalateUncertain]=useState(false)

 const searchInputRef=useRef<HTMLInputElement>(null)
 const activeTopicRef=useRef<string|null>(selectedId)
 activeTopicRef.current=selectedId

 useEffect(()=>{
  if(initialTopicId)setSelectedId(initialTopicId)
 },[initialTopicId])

 useEffect(()=>{
  if(!escalateGroupId&&writableGroups[0])setEscalateGroupId(writableGroups[0].id)
 },[escalateGroupId,writableGroups])

 useEffect(()=>{
  const timer=setTimeout(()=>setQuery(search),250)
  return()=>clearTimeout(timer)
 },[search])

 const loadTopics=useCallback(async(qOverride?:string)=>{
  setLoading(true);setError('')
  try{
   const needle=qOverride!==undefined?qOverride:query
   const res=await api<{items:CommunityTopic[]}>('/desk/community?q='+encodeURIComponent(needle))
   setTopics(res.items)
   setSelectedId(old=>{
    if(old&&res.items.some(t=>t.id===old))return old
    if(initialTopicId&&res.items.some(t=>t.id===initialTopicId))return initialTopicId
    return window.matchMedia('(min-width: 761px)').matches?(res.items[0]?.id??null):null
   })
   return res.items
  }catch(e){
   setError((e as Error).message)
   return null
  }finally{
   setLoading(false)
  }
 },[query,initialTopicId])

 useEffect(()=>{void loadTopics()},[loadTopics])

 const visibleTopics=filterCommunityTopics(topics,search)
 const selected=visibleTopics.find(t=>t.id===selectedId)||topics.find(t=>t.id===selectedId)||null

 useEffect(()=>{
  setReplyError('');setReplyUncertain(false);setEscalateError('')
  if(!selected){setEscalateUncertain(false);return}
  try{
   const raw=sessionStorage.getItem(escalateLockKey(user.id,selected.id))
   setEscalateUncertain(!!raw&&!selected.escalated_ticket_id)
   if(selected.escalated_ticket_id&&raw)sessionStorage.removeItem(escalateLockKey(user.id,selected.id))
  }catch{
   setEscalateUncertain(false)
  }
 },[selected?.id,selected?.escalated_ticket_id,user.id])

 async function postPublicReply(e:React.FormEvent){
  e.preventDefault()
  if(!selected||replyBusy||replyUncertain)return
  const text=(replyDrafts[selected.id]||'').trim()
  if(text.length<2){setReplyError('Reply must be at least 2 characters.');return}
  const targetId=selected.id
  setReplyBusy(true);setReplyError('');setNotice('')
  try{
   await api(`/desk/community/${targetId}/replies`,'POST',{body:text})
   setReplyDrafts(old=>({...old,[targetId]:''}))
   setNotice('Public community reply posted.')
   await loadTopics()
  }catch(err){
   if(activeTopicRef.current!==targetId)return
   if(isUncertainWriteError(err)){
    setReplyUncertain(true)
    setReplyError((err as Error).message+' Refresh this topic before posting again.')
   }else{
    setReplyError((err as Error).message)
   }
  }finally{
   setReplyBusy(false)
  }
 }

 async function escalateTopic(){
  if(!selected||selected.escalated_ticket_id||escalateBusy||escalateUncertain||!escalateGroupId)return
  const targetId=selected.id
  const storageKey=escalateLockKey(user.id,targetId)
  let requestId:string
  try{
   const existing=sessionStorage.getItem(storageKey)
   requestId=existing||crypto.randomUUID()
   sessionStorage.setItem(storageKey,requestId)
  }catch{
   setEscalateError('Recovery storage is unavailable in this browser. Escalation is disabled to prevent duplicates.')
   return
  }
  setEscalateBusy(true);setEscalateError('');setNotice('')
  try{
   const res=await api<{ticket_id:number;duplicate:boolean}>(`/desk/community/${targetId}/escalate`,'POST',{group_id:escalateGroupId,request_id:requestId})
   sessionStorage.removeItem(storageKey)
   setEscalateUncertain(false)
   setNotice(res.duplicate?`Topic is already linked to Ticket #${res.ticket_id}.`:`Escalated to Ticket #${res.ticket_id}.`)
   await loadTopics()
  }catch(err){
   const uncertainOutcome=(err instanceof ApiError&&err.status===409)||isUncertainWriteError(err)
   if(!uncertainOutcome){
    try{sessionStorage.removeItem(storageKey)}catch{}
    setEscalateUncertain(false)
   }else{
    setEscalateUncertain(true)
   }
   setEscalateError((err as Error).message)
  }finally{
   setEscalateBusy(false)
  }
 }

 async function checkTopicStatus(){
  if(!selected||loading)return
  const targetId=selected.id
  const items=await loadTopics()
  const refreshed=items?.find(t=>t.id===targetId)
  if(refreshed?.escalated_ticket_id){
   try{sessionStorage.removeItem(escalateLockKey(user.id,targetId))}catch{}
   setEscalateUncertain(false);setEscalateError('')
   setNotice(`Confirmed Ticket #${refreshed.escalated_ticket_id} is linked to this topic.`)
  }else{
   setEscalateError('No escalated ticket is recorded on this topic yet. Check the ticket queue before unlocking.')
  }
 }

 return<section className="desk-knowledge" aria-label="Staff Community Q&A">
  <header>
   <div>
    <h1>Community Q&amp;A</h1>
    <p>Answer customer questions publicly or escalate unresolved topics into a support ticket.</p>
   </div>
   <div className="queue-display-actions">
    <label className="desk-search"><Search size={16}/><input ref={searchInputRef} aria-label="Search community topics" placeholder="Search community topics…" value={search} onChange={e=>setSearch(e.target.value)}/></label>
    {search&&<button type="button" className="desk-secondary" onClick={()=>{setSearch('');setQuery('')}}>Clear</button>}
    <button type="button" className="desk-secondary" disabled={loading} onClick={()=>void loadTopics()}><RefreshCw size={14} className={loading?'spin':''}/>Refresh</button>
   </div>
  </header>

  {notice&&<p className="library-visibility" role="status">{notice}</p>}
  {error&&<div className="desk-error" role="alert"><AlertTriangle size={15}/> {error} <button type="button" onClick={()=>void loadTopics()}>Retry</button></div>}

  <div className={'knowledge-columns '+(selected?'article-open':'')}>
   <section className="knowledge-list" aria-label="Community topics" aria-busy={loading}>
    {loading&&visibleTopics.length===0?<div className="desk-empty" role="status"><LoaderCircle size={24} className="spin"/><h2>Loading topics…</h2><p>Checking customer community threads.</p></div>:visibleTopics.length===0?<div className="desk-empty">
     <MessageSquare size={28}/>
     <h2>{search?'No matching topics':'No community topics yet'}</h2>
     <p>{search?'Try another keyword or clear your search filter.':'Customer Q&A threads posted in the portal will appear here.'}</p>
     {search&&<button type="button" className="desk-secondary" onClick={()=>{setSearch('');setQuery('')}}>Clear search</button>}
    </div>:visibleTopics.map(t=><button type="button" key={t.id} className={selected?.id===t.id?'selected':''} onClick={()=>setSelectedId(t.id)}>
     <MessageSquare size={17}/>
     <span>
      <small>{t.category} · {t.author_name} · {t.replies.length} {t.replies.length===1?'reply':'replies'} · {t.votes} {t.votes===1?'vote':'votes'}</small>
      <strong>{t.title}</strong>
      {(t.accepted_reply_id||t.escalated_ticket_id)&&<small>{t.accepted_reply_id?'Accepted solution':''}{t.accepted_reply_id&&t.escalated_ticket_id?' · ':''}{t.escalated_ticket_id?`Ticket #${t.escalated_ticket_id}`:''}</small>}
     </span>
     <ChevronRight size={15}/>
    </button>)}
   </section>

   <article className="knowledge-reader" aria-label="Community topic detail">
    {!selected?<div className="desk-empty"><MessageSquare size={30}/><h2>Select a community topic</h2><p>Review customer replies, post a public support answer, or escalate to a ticket.</p></div>:<>
     <button type="button" className="knowledge-back" onClick={()=>{setSelectedId(null);requestAnimationFrame(()=>searchInputRef.current?.focus())}}><ArrowLeft size={14}/>Back to topics</button>
     <div className="knowledge-meta">{selected.category} · {selected.author_name} · <ThumbsUp size={12}/> {selected.votes} · {dateTime(selected.created_at)}</div>
     <h2>{selected.title}</h2>
     <p className="knowledge-body">{selected.body}</p>

     <section className="new-customer-intake" aria-label="Topic replies">
      <header><div><h3>Replies ({selected.replies.length})</h3><p>Accepted solutions are marked by the topic author.</p></div></header>
      {selected.replies.length===0?<p className="composer-channel-note">No replies yet. Post the first support answer below.</p>:selected.replies.map(r=><div key={r.id} className="new-ticket-customer">
       <strong>{r.author_name}{r.staff?' (Support)':''}</strong>{selected.accepted_reply_id===r.id&&<span> · <Check size={12}/> Accepted solution</span>} · <small>{dateTime(r.created_at)}</small>
       <p style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{r.body}</p>
      </div>)}
     </section>

     <form className="new-customer-intake" onSubmit={e=>void postPublicReply(e)} aria-label="Post public community reply">
      <header><div><h3>Post support reply</h3><p>Responds directly on this community thread.</p></div></header>
      <p className="library-visibility">Public community reply — visible to all customers in the support portal.</p>
      <fieldset disabled={replyBusy||replyUncertain}>
       <label>Public reply<textarea required minLength={2} maxLength={8000} rows={3} placeholder="Share a clear answer for the community…" value={replyDrafts[selected.id]||''} onChange={e=>setReplyDrafts(old=>({...old,[selected.id]:e.target.value}))}/></label>
      </fieldset>
      {replyError&&<p className="desk-error" role="alert">{replyError}</p>}
      {replyUncertain&&<div className="new-ticket-recovery" role="alert">
       <p>This reply did not receive a confirmed response. It will not be retried automatically.</p>
       <button type="button" className="desk-secondary" disabled={loading} onClick={async()=>{await loadTopics();setReplyUncertain(false);setReplyError('')}}>Refresh topic</button>
       <button type="button" className="new-ticket-restart" onClick={()=>{setReplyUncertain(false);setReplyError('')}}>Unlock reply</button>
      </div>}
      <footer>
       <span>Posted as {user.name} (Support)</span>
       <button type="submit" className="desk-primary" disabled={replyBusy||replyUncertain||!(replyDrafts[selected.id]||'').trim()}><Send size={13}/>{replyBusy?'Posting…':'Post public reply'}</button>
      </footer>
     </form>

     <section className="new-customer-intake" aria-label="Escalate community topic to ticket">
      <header><div><h3>Escalate to support ticket</h3><p>Creates a private internal-first ticket linked to {selected.author_name}.</p></div></header>
      {selected.escalated_ticket_id?<>
       <p className="library-visibility" role="status">Escalated to Ticket #{selected.escalated_ticket_id}.</p>
       <footer>
        <span>One ticket is allowed per community topic.</span>
        <a className="desk-primary" href={'#tickets?ticket='+selected.escalated_ticket_id}>Open Ticket #{selected.escalated_ticket_id} <ArrowUpRight size={14}/></a>
       </footer>
      </>:writableGroups.length===0?<p className="composer-channel-note" role="status">Read-only department access: escalating a topic requires a writable support department.</p>:<>
       <fieldset disabled={escalateBusy||escalateUncertain}>
        <label>Target support department<select aria-label="Target support department" value={escalateGroupId} onChange={e=>setEscalateGroupId(Number(e.target.value))}>{writableGroups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}</select></label>
       </fieldset>
       {escalateError&&<p className="desk-error" role="alert">{escalateError}</p>}
       {escalateUncertain&&<div className="new-ticket-recovery" role="alert">
        <p>Escalation has no confirmed result. It will not be retried automatically.</p>
        <button type="button" className="desk-secondary" disabled={loading} onClick={()=>void checkTopicStatus()}>Check topic status</button>
        <button type="button" className="new-ticket-restart" onClick={()=>{try{sessionStorage.removeItem(escalateLockKey(user.id,selected.id))}catch{};setEscalateUncertain(false);setEscalateError('')}}>I checked the ticket queue — unlock</button>
       </div>}
       <footer>
        <span>Uses an atomic topic lock to prevent duplicate tickets.</span>
        <button type="button" className="desk-primary" disabled={escalateBusy||escalateUncertain||!escalateGroupId} onClick={()=>void escalateTopic()}>{escalateBusy?'Escalating…':'Escalate to ticket'}</button>
       </footer>
      </>}
     </section>
    </>}
   </article>
  </div>
 </section>
}
