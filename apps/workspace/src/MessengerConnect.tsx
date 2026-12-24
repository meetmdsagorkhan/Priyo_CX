import {formatDateTime} from './datetime'
// Setup › Channels › Facebook Messenger + Instagram (Wave 2, E4).
// Primary path is "Connect Facebook" (Meta Login for Business -> Page picker): no token is
// ever typed. The manual Page-token form lives only under Advanced, masked, with field errors.
// A connection is honestly "Not live yet" until an inbound DM and an outbound test both pass.
// E1 integration: render <MessengerConnect departments={departments}/> inside the
// SetupChannels shell in place of the messenger/instagram manual "Add" buttons.
import {useCallback,useEffect,useRef,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {CheckCircle2,MessageCircle,Plug,PlugZap,RefreshCw,Send,Trash2} from 'lucide-react'
import {api,ApiError} from './types'
import {Field,Section,SetupNote,Toggle} from './SetupShared'

type Department={id:number;name:string}
export type MessengerConnection={id:number;kind:string;status:string;identity:{page_id:string;page_name:string;instagram_account_id:string;instagram_username:string};connected_via:string;connected_at:string|null;connected_by:string;last_event_at:string|null;last_error:string;health:string;token_expires_at:string|null;scopes:string[];comments_enabled:boolean;test:{inbound_at:string|null;outbound_at:string|null};live:boolean;active:boolean;group_id:number;name:string}
type PageChoice={page_id:string;page_name:string;tasks:string[];instagram:{id:string;username:string;name:string}|null}
type Status={configured:boolean;login_for_business:boolean;secret_key_configured:boolean;connections:MessengerConnection[];blocker:string}

// ------------------------------------------------------------------ pure helpers (tested)

export function statusLabel(c:MessengerConnection):string{
 if(c.status==='live')return 'Live'
 if(c.status==='connected_not_live')return 'Connected — not live yet'
 if(c.status==='disconnected')return 'Disconnected'
 return c.status.replaceAll('_',' ')
}
export function statusHint(c:MessengerConnection):string{
 if(c.status==='live')return 'Inbound and outbound tests passed.'
 if(c.status==='connected_not_live'){
  const missing=[!c.test.inbound_at?'send the Page a DM from your own account':null,
   !c.test.outbound_at?'send a test reply below':null].filter(Boolean)
  return 'Not live until both tests pass: '+missing.join(', then ')+'.'
 }
 if(c.status==='disconnected')return 'No messages arrive here. Reconnect to start again.'
 return ''
}
/** 24-hour Messenger/Instagram reply window, in plain words for the agent/admin. */
export function windowLabel(lastInboundAt:string|null,now:number=Date.now()):string{
 if(!lastInboundAt)return 'No customer message yet — you cannot start a Messenger conversation.'
 const ageHours=(now-new Date(lastInboundAt).getTime())/3600000
 if(Number.isNaN(ageHours))return ''
 if(ageHours<24)return `Reply window open for about ${Math.max(1,Math.round(24-ageHours))} more hours.`
 if(ageHours<24*7)return 'Outside the 24-hour window. Replies need the Human Agent tag (Messenger, up to 7 days) or a private reply to a recent comment.'
 return 'Outside the reply window. Wait for the customer to write again, or contact them another way.'
}
export function pagePickerProblem(pages:PageChoice[],selected:string):string{
 if(pages.length===0)return 'No Facebook Page was found. Sign in with an account that is an admin of the Priyo Page.'
 if(!selected)return 'Pick the Page customers message.'
 if(!pages.some(p=>p.page_id===selected))return 'Pick one of the Pages from the list.'
 return ''
}
export function manualProblem(form:{page_id:string;page_access_token:string}):Record<string,string>{
 const errors:Record<string,string>={}
 if(!/^[0-9]{3,40}$/.test(form.page_id.trim()))errors.page_id='Enter the numeric Facebook Page ID.'
 if(!form.page_access_token||/\s/.test(form.page_access_token))errors.page_access_token='Paste the Page access token (one value, no spaces).'
 return errors
}
export function plainDetail(e:unknown):{message:string;fix:string;fieldErrors:Record<string,string>}{
 if(e instanceof ApiError){
  const d=e.detail as {message?:string;fix?:string;field_errors?:Record<string,string>}|undefined
  return {message:d?.message||e.message,fix:d?.fix||'',fieldErrors:d?.field_errors||e.fieldErrors||{}}
 }
 return {message:(e as Error).message||'Something went wrong. Check the saved result before trying again.',fix:'',fieldErrors:{}}
}

function when(value:string|null){if(!value)return '—';return formatDateTime(value,{labelled:true})}

// ------------------------------------------------------------------ component

export default function MessengerConnect({departments,onChanged}:{departments:Department[];onChanged?:()=>void}){
 const [status,setStatus]=useState<Status|null>(null)
 const [groupId,setGroupId]=useState(0)
 const [comments,setComments]=useState(true)
 const [pages,setPages]=useState<PageChoice[]|null>(null)
 const [selectionId,setSelectionId]=useState('')
 const [selectedPage,setSelectedPage]=useState('')
 const [includeIg,setIncludeIg]=useState(true)
 const [error,setError]=useState('');const [fix,setFix]=useState('');const [notice,setNotice]=useState('')
 const [busy,setBusy]=useState(false)
 const [testRecipient,setTestRecipient]=useState<Record<number,string>>({})
 const [manual,setManual]=useState({page_id:'',page_access_token:'',app_secret:''})
 const [manualErrors,setManualErrors]=useState<Record<string,string>>({})
 const reconnectRef=useRef<number|null>(null)

 const load=useCallback(async()=>{
  const r=await api<Status>('/core/messenger/status');setStatus(r);return r
 },[])
 useEffect(()=>{void load().catch(e=>setError(plainDetail(e).message))},[load])
 useEffect(()=>{if(!groupId&&departments[0])setGroupId(departments[0].id)},[departments,groupId])

 const run=useCallback(async(action:()=>Promise<void>)=>{
  setBusy(true);setError('');setFix('');setNotice('')
  try{await action()}catch(e){const p=plainDetail(e);setError(p.message);setFix(p.fix);setManualErrors(p.fieldErrors)}
  finally{setBusy(false)}
 },[])

 // The Meta popup posts the one-time selection id back; Page tokens never reach the browser.
 useEffect(()=>{
  function onMessage(event:MessageEvent){
   if(event.origin!==location.origin)return
   const data=event.data as {type?:string;selection_id?:string;message?:string;fix?:string}
   if(data.type==='priyo-messenger-selection'&&data.selection_id){
    const id=data.selection_id;setSelectionId(id)
    void run(async()=>{
     const r=await api<{pages:PageChoice[]}>('/core/messenger/pending/'+encodeURIComponent(id))
     setPages(r.pages);setSelectedPage(r.pages[0]?.page_id||'')
     setNotice(r.pages.length===1?'One Page found. Check it, then connect.':'Pick the Page customers message.')
    })
   }else if(data.type==='priyo-messenger-error'){
    setError(data.message||'Facebook sign-in did not work.');setFix(data.fix||'')
   }
  }
  window.addEventListener('message',onMessage)
  return ()=>window.removeEventListener('message',onMessage)
 },[run])

 function connectFacebook(reconnectId:number|null){
  reconnectRef.current=reconnectId
  void run(async()=>{
   const r=await api<{authorize_url:string}>('/core/messenger/start','POST',
    {group_id:groupId,comments_enabled:comments,reconnect_account_id:reconnectId})
   const popup=window.open(r.authorize_url,'priyo-facebook-connect','width=640,height=760')
   if(!popup)setError('The Facebook sign-in window was blocked. Allow popups for this site, then try again.')
   else setNotice('Finish signing in with Facebook in the popup. Use an account that is an admin of the Priyo Page.')
  })
 }

 function connectSelected(){
  const problem=pagePickerProblem(pages||[],selectedPage)
  if(problem){setError(problem);return}
  void run(async()=>{
   const r=await api<{notice:string}>('/core/messenger/connect','POST',
    {selection_id:selectionId,page_id:selectedPage,include_instagram:includeIg})
   setPages(null);setSelectionId('');setNotice(r.notice);await load();onChanged?.()
  })
 }

 const connections=status?.connections||[]
 const chosen=(pages||[]).find(p=>p.page_id===selectedPage)

 return<Section title="Facebook Messenger and Instagram"
  blurb="Connect the Priyo Facebook Page once. Instagram DMs and Page comments come in through the same connection. No token to paste.">
  {error?<p className="cx-setup-error" role="alert">{error}{fix?' '+fix:''}</p>:null}
  {notice?<p className="cx-setup-notice" role="status">{notice}</p>:null}
  {status===null?<LoadingState label="Loading Facebook connections…"/>
  :!status.configured?<SetupNote>{status.blocker}</SetupNote>
  :!status.secret_key_configured?<SetupNote>Secret storage is not switched on for this workspace yet, so Facebook access cannot be saved. Ask an administrator to switch it on.</SetupNote>
  :<>
   <Field label="Department" required hint="New Messenger and Instagram conversations go here">
    <select value={groupId} onChange={e=>setGroupId(Number(e.target.value))}>
     {departments.map(d=><option key={d.id} value={d.id}>{d.name}</option>)}
    </select></Field>
   <Toggle checked={comments} onChange={setComments}
    label="Also bring in Page post comments (reply privately by DM)"/>
   <div className="cx-setup-row-actions">
    <button type="button" className="cx-setup-primary" disabled={busy||!groupId} onClick={()=>connectFacebook(null)}>
     <Plug size={14}/>Connect Facebook</button>
   </div>
   <SetupNote>You sign in with Facebook and pick the Page. Priyo subscribes the Page to messages{comments?' and comments':''} automatically. Nothing is live until an inbound DM and an outbound test both pass.</SetupNote>

   {pages?<div className="cx-setup-form" role="group" aria-label="Pick a Facebook Page">
    <h4>Pick the Page</h4>
    {pages.map(p=><label key={p.page_id} className="cx-setup-toggle">
     <input type="radio" name="priyo-page" checked={selectedPage===p.page_id}
      onChange={()=>setSelectedPage(p.page_id)}/>
     <span>{p.page_name}{p.instagram?` · Instagram @${p.instagram.username||p.instagram.name}`:' · no Instagram account linked'}</span>
    </label>)}
    {chosen?.instagram?<Toggle checked={includeIg} onChange={setIncludeIg}
     label={`Also connect Instagram @${chosen.instagram.username||chosen.instagram.name} for DMs and comments`}/>:null}
    <div className="cx-setup-row-actions">
     <button type="button" className="cx-setup-primary" disabled={busy} onClick={connectSelected}>
      <CheckCircle2 size={14}/>Connect this Page</button>
     <button type="button" disabled={busy} onClick={()=>{setPages(null);setSelectionId('')}}>Cancel</button>
    </div>
   </div>:null}

   {connections.length===0?<EmptyState compact title="No Facebook Page is connected yet."/>
   :<ul className="cx-setup-list">{connections.map(c=><li key={c.id}>
    <strong><MessageCircle size={14} aria-hidden="true"/> {c.kind==='instagram'?'Instagram':'Messenger'} · {c.identity.page_name||c.name}
     {c.identity.instagram_username?` · @${c.identity.instagram_username}`:''} <small>{statusLabel(c)}</small></strong>
    <span>{statusHint(c)}</span>
    <span>{departments.find(d=>d.id===c.group_id)?.name||'Department not set'} · connected {when(c.connected_at)}
     {c.connected_by?` by ${c.connected_by}`:''} · last message {when(c.last_event_at)}
     {c.token_expires_at?` · Facebook access expires ${when(c.token_expires_at)}`:' · Facebook access does not expire'}</span>
    <span>{windowLabel(c.last_event_at)}</span>
    {c.last_error?<span role="alert">{c.last_error}</span>:null}
    {c.status!=='disconnected'?<span className="cx-setup-row-actions">
     <Field label="Test recipient ID" hint="Page-scoped ID of someone who messaged the Page in the last 24 hours (your own test account)">
      <input inputMode="numeric" value={testRecipient[c.id]||''}
       onChange={e=>setTestRecipient(t=>({...t,[c.id]:e.target.value}))}/></Field>
    </span>:null}
    <span className="cx-setup-row-actions">
     <button type="button" disabled={busy||c.status==='disconnected'} onClick={()=>void run(async()=>{
      const r=await api<{ok:boolean;detail:string}>(`/core/messenger/${c.id}/test`,'POST',{})
      setNotice(r.detail);await load()})}><RefreshCw size={14}/>Test</button>
     <button type="button" disabled={busy||c.status==='disconnected'||!/^[0-9]{3,40}$/.test(testRecipient[c.id]||'')}
      onClick={()=>void run(async()=>{
       await api(`/core/messenger/${c.id}/test-message`,'POST',{recipient_id:testRecipient[c.id]})
       setNotice('Test message sent.');await load();onChanged?.()})}><Send size={14}/>Send test message</button>
     <button type="button" disabled={busy||!groupId} onClick={()=>connectFacebook(c.id)}>
      <PlugZap size={14}/>Reconnect</button>
     {c.status!=='disconnected'?<button type="button" className="cx-danger-action" disabled={busy}
      onClick={()=>{if(!window.confirm(`Disconnect ${c.identity.page_name||c.name}? New Messenger and Instagram messages will stop arriving here. Conversations already here stay.`))return
       void run(async()=>{const r=await api<{notice:string}>(`/core/messenger/${c.id}/disconnect`,'POST',{})
        setNotice(r.notice);await load();onChanged?.()})}}><Trash2 size={14}/>Disconnect</button>:null}
    </span>
   </li>)}</ul>}

   <details>
    <summary>Advanced: connect with a Page token instead</summary>
    <SetupNote>Only for recovery when Facebook sign-in cannot be used. The token is stored securely and never shown again. Connect Facebook above is the normal way.</SetupNote>
    <form className="cx-setup-form" onSubmit={e=>{e.preventDefault()
     const errors=manualProblem(manual);setManualErrors(errors)
     if(Object.keys(errors).length)return
     void run(async()=>{await api('/core/messenger/manual','POST',
      {group_id:groupId,comments_enabled:comments,...manual})
      setManual({page_id:'',page_access_token:'',app_secret:''})
      setNotice('Connected with the Page token. It is not live until the inbound and outbound tests pass.')
      await load();onChanged?.()})}}>
     <Field label="Facebook Page ID" required error={manualErrors.page_id}>
      <input inputMode="numeric" value={manual.page_id}
       onChange={e=>setManual({...manual,page_id:e.target.value})}/></Field>
     <Field label="Page access token" required error={manualErrors.page_access_token}
      hint="Stored securely; never shown again.">
      <input type="password" autoComplete="new-password" value={manual.page_access_token}
       onChange={e=>setManual({...manual,page_access_token:e.target.value})}/></Field>
     <Field label="Meta app secret" error={manualErrors.app_secret}
      hint="Only if it is not already set on the server. Proves webhooks come from Meta.">
      <input type="password" autoComplete="new-password" value={manual.app_secret}
       onChange={e=>setManual({...manual,app_secret:e.target.value})}/></Field>
     <div className="cx-setup-row-actions">
      <button type="button" disabled={busy} onClick={()=>{
       const errors=manualProblem(manual);setManualErrors(errors)
       if(Object.keys(errors).length)return
       void run(async()=>{const r=await api<{detail:string}>('/core/messenger/manual/test','POST',
        {group_id:groupId,comments_enabled:comments,...manual});setNotice(r.detail)})}}>Test connection</button>
      <button type="submit" disabled={busy||!groupId}>Connect with token</button>
     </div>
    </form>
   </details>
  </>}
 </Section>
}

/** Thread action: answer a Page/Instagram comment privately (one private
 * reply, within 7 days of the comment). Renders only when available. */
export function MessengerPrivateReply({ticketId,onSent}:{ticketId:number;onSent?:()=>void}){
 const [state,setState]=useState<{available:boolean;reason?:string;channel?:string;expires_at?:string|null;already_replied?:boolean}|null>(null)
 const [text,setText]=useState('');const [busy,setBusy]=useState(false)
 const [notice,setNotice]=useState('');const [error,setError]=useState('')
 useEffect(()=>{let cancelled=false
  api<typeof state>(`/core/messenger/conversations/${ticketId}/private-reply`)
   .then(r=>{if(!cancelled)setState(r)}).catch(()=>undefined)
  return()=>{cancelled=true}},[ticketId])
 if(!state)return null
 if(!state.available)return state.already_replied
  ?<p className="cx-setup-note" role="status">{state.reason||'A private reply was already sent to this comment. Meta allows only one private reply per comment.'}</p>
  :null
 const label=state.channel==='instagram'?'Instagram':'Messenger'
 return<div className="cx-setup-note" role="group" aria-label={'Private reply on '+label}>
  <span>This conversation started from a comment. You can send one private {label} reply
   {state.expires_at?' until '+formatDateTime(state.expires_at,{labelled:true}):''}.
</span>
  <label>Private reply <textarea value={text} maxLength={2000} disabled={busy}
   onChange={e=>setText(e.target.value)} rows={3}/></label>
  <button type="button" className="desk-secondary" disabled={busy||!text.trim()}
   onClick={()=>{setBusy(true);setError('');setNotice('')
    void api<{detail:string}>(`/core/messenger/conversations/${ticketId}/private-reply`,'POST',{text:text.trim()})
     .then(r=>{setNotice(r.detail);setText('');onSent?.()})
     .catch(e=>setError((e as Error).message||'The private reply was not sent.'))
     .finally(()=>setBusy(false))}}>
   <Send size={14}/> {busy?'Sending…':'Send private reply'}</button>
  {notice?<span role="status">{notice}</span>:null}
  {error?<span role="alert">{error}</span>:null}
 </div>
}
