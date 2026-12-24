import {useEffect,useState} from 'react'
import {LifeBuoy,Send} from 'lucide-react'
import AttachmentDownload from './AttachmentDownload'
import AttachmentPicker,{encodeFile} from './AttachmentPicker'
import {dhakaDateTime,type PortalLang} from './portalI18n'
import './zoho-inc28.css'

/* Guest support request (A2-D-10): "New support request" must not be a
 * sign-in wall. Same guest flow as the help widget — name + email, a
 * per-ticket token kept in this tab, public thread only (private
 * notes never reach a guest). Sign-in remains for following requests
 * across visits; a guest follows this one here. */

type GuestMessage={id:number;from:'you'|'support';body:string;created_at:string|null;attachments:{id:number;filename:string;size:number}[]}
type GuestThread={ticket:{id:number;number:string;subject:string;state:string};messages:GuestMessage[]}

const STORE='priyo-portal-guest'

async function guestApi<T>(path:string,token:string,method='GET',body?:unknown):Promise<T>{
 const response=await fetch('/priyo/cx'+path,{method,credentials:'same-origin',
  headers:{'X-Priyo-Guest-Token':token,...(method==='GET'?{}:{'Content-Type':'application/json','X-Priyo-Request':'1'})},
  body:method==='GET'?undefined:JSON.stringify(body??{})})
 const data=await response.json().catch(()=>null)
 if(!response.ok)throw new Error(typeof data?.detail==='string'?data.detail:'Something went wrong. Try again.')
 return data as T
}

export default function PortalGuest({scanner,lang='en'}:{scanner:{configured:boolean;detail:string}|null;lang?:PortalLang}){
 const [name,setName]=useState(''),[email,setEmail]=useState(''),[subject,setSubject]=useState(''),[message,setMessage]=useState('')
 const [files,setFiles]=useState<File[]>([]),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('')
 const [thread,setThread]=useState<GuestThread|null>(null),[token,setToken]=useState('')
 const [reply,setReply]=useState('')

 async function loadThread(ticketId:number,guestToken:string){
  const data=await guestApi<GuestThread>(`/portal/guest/tickets/${ticketId}`,guestToken)
  setThread(data)
 }
 useEffect(()=>{
  try{
   const saved=JSON.parse(sessionStorage.getItem(STORE)||'null') as {ticketId:number;token:string}|null
   if(saved?.ticketId&&saved.token){setToken(saved.token);void loadThread(saved.ticketId,saved.token).catch(()=>sessionStorage.removeItem(STORE))}
  }catch{/* a fresh guest form is fine */}
 },[])

 async function submit(e:React.FormEvent){
  e.preventDefault();if(busy)return
  setBusy(true);setError('');setNotice('')
  try{
   const attachments=await Promise.all(files.map(encodeFile))
   const data=await guestApi<{ticket:{id:number;number:string};token:string}>('/portal/guest/tickets','', 'POST',{
    request_id:crypto.randomUUID(),name:name.trim(),email:email.trim(),subject:subject.trim(),message:message.trim(),website:'',attachments})
   sessionStorage.setItem(STORE,JSON.stringify({ticketId:data.ticket.id,token:data.token}))
   setToken(data.token);setFiles([])
   await loadThread(data.ticket.id,data.token)
   setNotice(`Request #${data.ticket.number} received. Priyo Support will reply here and to ${email.trim()}. Keep this tab open to follow it, or sign in later with an account using the same email.`)
  }catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }

 async function sendReply(e:React.FormEvent){
  e.preventDefault();if(!thread||!reply.trim()||busy)return
  setBusy(true);setError('')
  try{
   await guestApi(`/portal/guest/tickets/${thread.ticket.id}/messages`,token,'POST',{message:reply.trim(),website:''})
   setReply('');await loadThread(thread.ticket.id,token)
  }catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }

 if(thread){
  return <section className="inc28-portal portal-guest" aria-label="Your guest support request">
   <h2><LifeBuoy size={18}/> Request #{thread.ticket.number}</h2>
   <p><strong>{thread.ticket.subject}</strong> · {thread.ticket.state}</p>
   {notice&&<p className="inc28-portal-ok" role="status">{notice}</p>}
   {error&&<p className="desk-error" role="alert">{error}</p>}
   <div className="portal-guest-thread">
    {thread.messages.map(m=><article key={m.id} className={'desk-message '+(m.from==='you'?'customer-message':'agent-message')}>
     <div className="message-main">
      <header><strong>{m.from==='you'?'You':'Priyo Support'}</strong>{m.created_at&&<time>{dhakaDateTime(m.created_at,lang)}</time>}</header>
      <p>{m.body}</p>
      {m.attachments.map(file=><AttachmentDownload key={file.id}
        url={`/priyo/cx/portal/guest/tickets/${thread.ticket.id}/attachments/${file.id}`}
        filename={file.filename} size={file.size} lang={lang}
        headers={{'X-Priyo-Guest-Token':token}}
        onRemove={async()=>{await guestApi(`/portal/guest/tickets/${thread.ticket.id}/attachments/${file.id}/delete`,token,'POST',{})}}
        onRemoved={()=>void loadThread(thread.ticket.id,token)}/>)}
     </div>
    </article>)}
   </div>
   <form onSubmit={e=>void sendReply(e)}>
    <label>Reply<textarea required rows={3} maxLength={20000} value={reply} disabled={busy} onChange={e=>setReply(e.target.value)} placeholder="Add more detail for Priyo Support…"/></label>
    <button type="submit" className="desk-primary" disabled={busy||!reply.trim()}><Send size={15}/>{busy?'Sending…':'Send reply'}</button>
   </form>
   <p><button type="button" className="desk-secondary" onClick={()=>{sessionStorage.removeItem(STORE);setThread(null);setToken('');setNotice('')}}>Start another request</button></p>
  </section>
 }

 return <section className="inc28-portal portal-guest" aria-label="New support request, no account needed">
  <h2><LifeBuoy size={18}/> New support request — no account needed</h2>
  <p>Tell Priyo Support what you need. You do not need an account for this: we reply to your email address, and you can follow the conversation here. Sign in only to see requests from earlier visits.</p>
  <form onSubmit={e=>void submit(e)}>
   {error&&<p className="desk-error" role="alert">{error}</p>}
   <label>Your name<input required maxLength={120} autoComplete="name" value={name} disabled={busy} onChange={e=>setName(e.target.value)}/></label>
   <label>Email address<input required type="email" maxLength={254} autoComplete="email" value={email} disabled={busy} onChange={e=>setEmail(e.target.value)}/><small>We reply to this address. Check it carefully.</small></label>
   <label>Subject<input required maxLength={200} value={subject} disabled={busy} onChange={e=>setSubject(e.target.value)} placeholder="What is this about?"/></label>
   <label>How can we help?<textarea required rows={5} maxLength={20000} value={message} disabled={busy} onChange={e=>setMessage(e.target.value)} placeholder="Describe the problem, with dates and amounts where they matter…"/></label>
   {scanner&&!scanner.configured
    ?<p className="portal-file-note">Attachments cannot be added right now. {scanner.detail} You can still send the request and add files later from the conversation.</p>
    :<AttachmentPicker files={files} lang={lang} disabled={busy} onChange={setFiles} onError={setError} visibilityHint="Files go to Priyo Support with this request."/>}
   <button type="submit" className="desk-primary" disabled={busy||!name.trim()||!email.trim()||!subject.trim()||!message.trim()}>{busy?'Sending…':'Send support request'}</button>
  </form>
 </section>
}
