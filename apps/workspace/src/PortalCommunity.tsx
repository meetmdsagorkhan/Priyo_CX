import {useEffect,useState} from 'react'
import {Check,MessageSquare,Search,ThumbsUp} from 'lucide-react'
import {api,dateTime} from './types'

type Reply={id:string;body:string;author_name:string;staff:boolean;created_at:string}
type Topic={id:string;title:string;body:string;category:string;author_id:number;author_name:string;votes:number;accepted_reply_id:string|null;replies:Reply[];created_at:string}
type Consent={email_updates:boolean;whatsapp_updates:boolean;sms_updates:boolean;proactive_campaigns:boolean;suppression_reason:string}

export default function PortalCommunity({userId}:{userId:number}){
 const [topics,setTopics]=useState<Topic[]>([]),[q,setQ]=useState(''),[loading,setLoading]=useState(true),[error,setError]=useState('')
 const [title,setTitle]=useState(''),[body,setBody]=useState(''),[category,setCategory]=useState('General'),[posting,setPosting]=useState(false)
 const [replyText,setReplyText]=useState<Record<string,string>>({})
 const [consent,setConsent]=useState<Consent|null>(null),[savingConsent,setSavingConsent]=useState(false),[consentNotice,setConsentNotice]=useState('')

 function load(){
  setLoading(true);setError('')
  void api<{items:Topic[]}>('/portal/community?q='+encodeURIComponent(q)).then(d=>setTopics(d.items)).catch(e=>setError((e as Error).message)).finally(()=>setLoading(false))
 }
 useEffect(()=>{load()},[q])
 useEffect(()=>{void api<Consent>('/portal/consent').then(setConsent).catch(()=>{})},[])

 async function ask(e:React.FormEvent){
  e.preventDefault();if(!title.trim()||!body.trim()||posting)return
  setPosting(true);setError('')
  try{await api('/portal/community','POST',{title:title.trim(),body:body.trim(),category});setTitle('');setBody('');load()}
  catch(err){setError((err as Error).message)}finally{setPosting(false)}
 }
 async function reply(topicId:string){
  const text=(replyText[topicId]||'').trim();if(!text)return
  try{await api(`/portal/community/${topicId}/replies`,'POST',{body:text});setReplyText(old=>({...old,[topicId]:''}));load()}
  catch(err){setError((err as Error).message)}
 }
 async function vote(topicId:string){
  try{await api(`/portal/community/${topicId}/vote`,'POST',{});load()}
  catch(err){setError((err as Error).message)}
 }
 async function accept(topicId:string,replyId:string){
  try{await api(`/portal/community/${topicId}/accept/${replyId}`,'POST',{});load()}
  catch(err){setError((err as Error).message)}
 }
 async function saveConsent(next:Consent){
  if(savingConsent)return;setSavingConsent(true);setConsentNotice('')
  try{setConsent(await api<Consent>('/portal/consent','PUT',next));setConsentNotice('Communication preferences saved.')}
  catch(err){setError((err as Error).message)}finally{setSavingConsent(false)}
 }

 return <section className="portal-intake" aria-label="Community Q&A and preferences">
  <h2><MessageSquare size={18}/> Community Q&amp;A</h2>
  <p>Ask questions, share solutions, and manage your communication preferences.</p>
  {error&&<p className="desk-error" role="alert">{error}</p>}

  {consent&&<section className="new-customer-intake" aria-label="Communication preferences">
   <h3>Communication preferences</h3>
   <fieldset className="portal-intake-fields" disabled={savingConsent}>
    <label className="portal-question-check"><input type="checkbox" checked={consent.email_updates} onChange={e=>void saveConsent({...consent,email_updates:e.target.checked})}/>Email case updates</label>
    <label className="portal-question-check"><input type="checkbox" checked={consent.whatsapp_updates} onChange={e=>void saveConsent({...consent,whatsapp_updates:e.target.checked})}/>WhatsApp updates</label>
    <label className="portal-question-check"><input type="checkbox" checked={consent.sms_updates} onChange={e=>void saveConsent({...consent,sms_updates:e.target.checked})}/>SMS updates</label>
    <label className="portal-question-check"><input type="checkbox" checked={consent.proactive_campaigns} onChange={e=>void saveConsent({...consent,proactive_campaigns:e.target.checked})}/>Proactive service announcements</label>
   </fieldset>
   {consentNotice&&<p className="portal-notice" role="status">{consentNotice}</p>}
  </section>}

  <form className="new-customer-intake" onSubmit={e=>void ask(e)}>
   <h3>Ask the community</h3>
   <fieldset className="portal-intake-fields" disabled={posting}>
    <label>Question title<input required minLength={4} maxLength={200} value={title} onChange={e=>setTitle(e.target.value)}/></label>
    <label>Category<select value={category} onChange={e=>setCategory(e.target.value)}><option value="General">General</option><option value="Billing">Billing</option><option value="Account">Account</option><option value="Technical">Technical</option></select></label>
    <label>Details<textarea required minLength={10} rows={3} value={body} onChange={e=>setBody(e.target.value)}/></label>
    <button type="submit" className="desk-primary" disabled={posting}>{posting?'Posting…':'Post question'}</button>
   </fieldset>
  </form>

  <label className="desk-search"><Search size={16}/><input aria-label="Search community topics" placeholder="Search community Q&A…" value={q} onChange={e=>setQ(e.target.value)}/></label>
  {loading?<p role="status">Loading community topics…</p>:!topics.length?<p>No community questions yet.</p>:topics.map(t=><article key={t.id} className="new-customer-intake">
   <header><div><h3>{t.title}</h3><p>{t.category} · {t.author_name} · {dateTime(t.created_at)}</p></div><button type="button" className="desk-secondary" onClick={()=>void vote(t.id)}><ThumbsUp size={13}/> {t.votes}</button></header>
   <p>{t.body}</p>
   {t.replies.map(r=><div key={r.id} className="portal-file-note"><strong>{r.author_name}{r.staff?' (Support)':''}</strong>{t.accepted_reply_id===r.id&&<span> · <Check size={12}/> Accepted solution</span>}<p>{r.body}</p>{t.author_id===userId&&t.accepted_reply_id!==r.id&&<button type="button" className="desk-secondary" onClick={()=>void accept(t.id,r.id)}>Mark accepted</button>}</div>)}
   <div className="portal-search"><input type="text" placeholder="Write a reply…" value={replyText[t.id]||''} onChange={e=>setReplyText(old=>({...old,[t.id]:e.target.value}))}/><button type="button" className="desk-secondary" onClick={()=>void reply(t.id)}>Reply</button></div>
  </article>)}
 </section>
}
