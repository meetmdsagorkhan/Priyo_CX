// Round 2.5 — the website chat as an inbox (Setup › Channels › Website chat): greeting, business hours and away
// message, filing ended chats as tickets with transcript and missed-reply emails, and signed visitors (HMAC).
import {useEffect,useState} from 'react'
import {LoadingState} from './States'
import {BadgeCheck,Clock,Copy,KeyRound,MessageCircle,Ticket} from 'lucide-react'
import {api} from './types'
import {Field,SetupNote,Toggle} from './SetupShared'
import {DAY_LABEL,inboxProblem} from './SetupInboxes'
import type {InboxSettings} from './SetupInboxes'

type Slot={open:string;close:string}|null
export type WebsiteChatSettings={greeting_enabled:boolean;greeting:string;hours_enabled:boolean;timezone:string;hours:Record<string,Slot>;
 away_enabled:boolean;away_message:string;ticket_group_id:number|null;transcript_email:boolean;followup_email:boolean;identity_enabled:boolean;identity_secret_set?:boolean}
const WEEK_ORDER=['sun','mon','tue','wed','thu','fri','sat']

/** The reason a save would be refused (same rules as the server), or ''. */
export function websiteChatProblem(s:WebsiteChatSettings):string{
 const shared=inboxProblem({...s,agents:[],auto_assign:false,max_open:0} as InboxSettings)
 if(shared)return shared
 if((s.transcript_email||s.followup_email)&&s.ticket_group_id===null)return 'Emails about a chat are sent from its ticket: choose a department for chats first.'
 if(s.identity_enabled&&!s.identity_secret_set)return 'Make the identity secret first, then switch signed visitors on.'
 return ''
}

/** Example server code for the website: how to compute the hash (the secret never goes into the page). */
export function signingExample(identifier='user-42'){
 return `// On your website's server (Node.js):\nconst hash = require('crypto').createHmac('sha256', PRIYO_CHAT_SECRET).update('${identifier}').digest('hex')\n// In the page, before the install script:\n<script>window.priyoSupport = {user: {identifier: '${identifier}', hash: '<hash>', name: 'Nadia Islam', email: 'nadia@example.com'}}</script>`
}

export default function WebsiteChatInbox(){
 const [s,setS]=useState<WebsiteChatSettings|null>(null);const [groups,setGroups]=useState<{id:number;name:string}[]>([])
 const [timezones,setTimezones]=useState<string[]>([]);const [mailbox,setMailbox]=useState<string|null>(null)
 const [loadError,setLoadError]=useState('');const [error,setError]=useState('');const [notice,setNotice]=useState('');const [busy,setBusy]=useState(false)
 const [secret,setSecret]=useState('');const [confirmSecret,setConfirmSecret]=useState(false)
 async function load(){const r=await api<{settings:WebsiteChatSettings;groups:{id:number;name:string}[];timezones:string[];mailbox:string|null}>('/core/website-chat');setS(r.settings);setGroups(r.groups);setTimezones(r.timezones);setMailbox(r.mailbox)}
 useEffect(()=>{load().catch(e=>setLoadError((e as Error).message||'Could not load the website chat settings.'))},[])
 if(loadError)return<p className="cx-setup-error" role="alert">{loadError} <button type="button" onClick={()=>{setLoadError('');load().catch(e=>setLoadError((e as Error).message))}}>Try again</button></p>
 if(!s)return<LoadingState label="Loading website chat settings…"/>
 const set=<K extends keyof WebsiteChatSettings>(k:K,v:WebsiteChatSettings[K])=>setS(x=>x&&({...x,[k]:v}))
 const setDay=(day:string,slot:Slot)=>set('hours',{...s.hours,[day]:slot})
 const problem=websiteChatProblem(s)
 async function save(){
  if(!s||problem)return
  setBusy(true);setError('');setNotice('')
  const {identity_secret_set:_ignored,...settings}=s
  try{const r=await api<{settings:WebsiteChatSettings}>('/core/website-chat','PUT',{settings});setS(r.settings);setNotice('Website chat settings saved.');await load()}
  catch(e){setError(((e as Error).message||'Not saved.')+' Reload the page to see what is saved.')}
  finally{setBusy(false)}
 }
 async function makeSecret(){
  setBusy(true);setError('');setConfirmSecret(false)
  try{const r=await api<{secret:string}>('/core/website-chat/identity-secret','POST',{});setSecret(r.secret);set('identity_secret_set',true)}
  catch(e){setError(((e as Error).message||'No secret was made.')+' If a secret was made, make another before using it.')}
  finally{setBusy(false)}
 }
 return<form className="cx-setup-form cx-inbox-editor cx-website-chat" onSubmit={e=>{e.preventDefault();void save()}}>
  <h4>Website chat as an inbox</h4>
  <fieldset><legend><MessageCircle size={14} aria-hidden="true"/> Greeting</legend>
   <Toggle checked={s.greeting_enabled} onChange={v=>set('greeting_enabled',v)} label="Show a greeting when a visitor opens the chat"/>
   <Field label="Greeting" hint="Shown in the widget before the visitor starts the chat."><textarea rows={2} maxLength={500} value={s.greeting} onChange={e=>set('greeting',e.target.value)}/></Field>
  </fieldset>
  <fieldset><legend><Clock size={14} aria-hidden="true"/> Business hours</legend>
   <Toggle checked={s.hours_enabled} onChange={v=>set('hours_enabled',v)} label="Chat is open only during business hours"/>
   <Field label="Time zone"><input list="website-chat-tz" value={s.timezone} onChange={e=>set('timezone',e.target.value)}/><datalist id="website-chat-tz">{timezones.map(t=><option key={t} value={t}/>)}</datalist></Field>
   <table className="cx-inbox-hours"><thead><tr><th scope="col">Day</th><th scope="col">Open</th><th scope="col">From</th><th scope="col">Until</th></tr></thead><tbody>
    {WEEK_ORDER.map(day=>{const slot=s.hours[day];return<tr key={day}><th scope="row">{DAY_LABEL[day]}</th>
     <td><input type="checkbox" aria-label={DAY_LABEL[day]+' open'} checked={!!slot} onChange={e=>setDay(day,e.target.checked?{open:'09:00',close:'18:00'}:null)}/></td>
     <td><input type="time" aria-label={DAY_LABEL[day]+' opens at'} disabled={!slot} value={slot?.open??''} onChange={e=>slot&&setDay(day,{...slot,open:e.target.value})}/></td>
     <td><input type="time" aria-label={DAY_LABEL[day]+' closes at'} disabled={!slot} value={slot?.close??''} onChange={e=>slot&&setDay(day,{...slot,close:e.target.value})}/></td></tr>})}
   </tbody></table>
   <Toggle checked={s.away_enabled} onChange={v=>set('away_enabled',v)} label="Outside these hours, show an away message"/>
   <Field label="Away message" hint="Outside hours the widget shows this and offers the request form instead of a chat."><textarea rows={2} maxLength={2000} value={s.away_message} onChange={e=>set('away_message',e.target.value)}/></Field>
  </fieldset>
  <fieldset><legend><Ticket size={14} aria-hidden="true"/> Chats as tickets</legend>
   <Field label="File each ended chat as a ticket in" hint="With the transcript as a private note and the chat's files attached. A chat nobody answered stays open.">
    <select value={s.ticket_group_id??''} onChange={e=>{const v=e.target.value?Number(e.target.value):null;setS(x=>x&&({...x,ticket_group_id:v,...(v===null?{transcript_email:false,followup_email:false}:{})}))}}>
     <option value="">Do not file chats (agents can still make a ticket by hand)</option>{groups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}
    </select></Field>
   <Toggle checked={s.transcript_email} disabled={s.ticket_group_id===null} onChange={v=>set('transcript_email',v)} label="Visitors can ask for the transcript by email"/>
   <Toggle checked={s.followup_email} disabled={s.ticket_group_id===null} onChange={v=>set('followup_email',v)} label="Email replies the visitor left before seeing"/>
   {s.ticket_group_id!==null&&(s.transcript_email||s.followup_email)?(mailbox?<p className="cx-setup-hint">Sent from {mailbox}. Queued emails are not delivered until the mail server accepts them (see Send log).</p>:<SetupNote>The chosen department has no sending mailbox yet, so these emails cannot go out. Add one under Email above.</SetupNote>):null}
  </fieldset>
  <fieldset><legend><BadgeCheck size={14} aria-hidden="true"/> Signed visitors</legend>
   <p className="cx-setup-hint">Your website can tell the widget who a signed-in customer is. Agents then see “Verified” and the chat is filed under that customer. The website signs the customer's id with a secret on its server; a missing or wrong signature makes the visitor a guest.</p>
   {secret?<div className="cx-website-secret" role="status"><strong>Copy this secret now. It will not be shown again.</strong><code>{secret}</code><button type="button" onClick={()=>void navigator.clipboard?.writeText(secret)}><Copy size={13}/> Copy</button></div>:null}
   {confirmSecret?<div className="cx-setup-confirm"><p>Make a new secret? The old one stops working at once, so signed visitors are guests until your website uses the new one.</p><button type="button" onClick={()=>void makeSecret()} disabled={busy}>Make a new secret</button><button type="button" onClick={()=>setConfirmSecret(false)}>Cancel</button></div>:
    <div className="cx-setup-row-actions"><button type="button" disabled={busy} onClick={()=>s.identity_secret_set?setConfirmSecret(true):void makeSecret()}><KeyRound size={13}/> {s.identity_secret_set?'Make a new identity secret':'Make the identity secret'}</button></div>}
   <Toggle checked={s.identity_enabled} disabled={!s.identity_secret_set} onChange={v=>set('identity_enabled',v)} label="Accept signed visitors from the website"/>
   <details><summary>How the website signs a visitor</summary><pre className="cx-website-code">{signingExample()}</pre></details>
  </fieldset>
  {problem?<p className="cx-setup-error" role="alert">{problem}</p>:null}
  {error?<p className="cx-setup-error" role="alert">{error}</p>:null}{notice?<p className="cx-setup-notice" role="status">{notice}</p>:null}
  <div className="cx-setup-row-actions"><button className="cx-setup-primary" type="submit" disabled={busy||!!problem}>{busy?'Saving…':'Save website chat settings'}</button></div>
 </form>
}
