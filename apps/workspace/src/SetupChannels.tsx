// Setup › Channels (local core only): every way customers reach the helpdesk, configured here and nowhere else.
// Messenger forms are drawn from the field definitions the server sends (/core/channels kinds), and the advanced
// settings from /core/config, so a new provider field or tunable needs no change in this file.
// Every connection starts switched off; an administrator switches it on once its settings are complete.
import {useCallback,useEffect,useState} from 'react'
import {Copy,Mail,MessageCircle,Plus,RefreshCw,RotateCcw,Send,Trash2,Webhook} from 'lucide-react'
import {api} from './types'
import {Empty,Field,Section,SetupNote,Toggle} from './SetupShared'
import InboxSettingsSection,{connectionsChanged} from './SetupInboxes'
import WebsiteChatInbox from './WebsiteChatInbox'

type Department={id:number;name:string;active:boolean;email_address:string}
type FieldDef={key:string;label:string;help:string;type:'text'|'secret'|'bool'|'int';required:boolean;pattern?:string;default?:unknown;min?:number;max?:number}
type Kind={channel:string;label:string;provider:string;guide:string;max_text:number;webhook:'meta'|'telegram'|'api';fields:FieldDef[]}
type Connection={id:number;channel:string;label:string;name:string;group_id:number;active:boolean;settings:Record<string,unknown>;secrets_set:Record<string,boolean>;secrets_unreadable:boolean;webhook_url:string;verify_token:string|null;missing:string[];last_error:string;last_check:{ok?:boolean;detail?:string};last_check_at:string|null;last_inbound_at:string|null;events_waiting:number}
type Mailbox={id:number;email:string;display_name:string;group_id:number;username:string;has_password:boolean;imap_host:string;imap_port:number;imap_folder:string;smtp_host:string;smtp_port:number;smtp_security:'starttls'|'ssl';smtp_username:string;has_smtp_password:boolean;mode:'live'|'import_only';active:boolean;last_fetch_at:string|null;last_error:string}
type OutboxRow={id:number;channel:string;purpose:string;recipient:string;state:string;attempts:number;last_error:string;created_at:string;sent_at:string|null}
type Tunable={key:string;section:string;type:'int'|'int_list'|'text'|'textarea'|'url'|'bool';label:string;help:string;value:unknown;default:unknown;min?:number;max?:number;maxlength?:number}

function when(value:string|null){if(!value)return '—';const d=new Date(value);return Number.isNaN(d.getTime())?'—':d.toLocaleString()}
function message(e:unknown){return (e as Error).message||'Something went wrong. Check the saved result before trying again.'}
export function useRunner(){
 const [error,setError]=useState('');const [notice,setNotice]=useState('');const [busy,setBusy]=useState(false)
 const run=useCallback(async(action:()=>Promise<void>)=>{setBusy(true);setError('');setNotice('');try{await action()}catch(e){setError(message(e))}finally{setBusy(false)}},[])
 const feedback=<>{error?<p className="cx-setup-error" role="alert">{error}</p>:null}{notice?<p className="cx-setup-notice" role="status">{notice}</p>:null}</>
 return {busy,run,setNotice,feedback}
}
function CopyField({label,value,hint}:{label:string;value:string;hint?:string}){
 const [copied,setCopied]=useState(false)
 return<Field label={label} hint={hint}><span className="cx-setup-copy"><input readOnly value={value} onFocus={e=>e.target.select()}/><button type="button" aria-label={'Copy '+label.toLowerCase()} onClick={()=>{void navigator.clipboard?.writeText(value).then(()=>{setCopied(true);setTimeout(()=>setCopied(false),1500)})}}><Copy size={14}/>{copied?'Copied':'Copy'}</button></span></Field>
}

// ------------------------------------------------------------------ messengers

type ConnectionForm={id?:number;channel:string;name:string;group_id:number;settings:Record<string,unknown>;secrets:Record<string,string>}

function connectionForm(kind:Kind,departments:Department[],c?:Connection):ConnectionForm{
 const settings:Record<string,unknown>={}
 for(const f of kind.fields)if(f.type!=='secret')settings[f.key]=c?.settings[f.key]??f.default??(f.type==='bool'?false:'')
 return {id:c?.id,channel:kind.channel,name:c?.name??'',group_id:c?.group_id??departments[0]?.id??0,settings,secrets:{}}
}

function ConnectionEditor({kind,departments,form,setForm,busy,onSave,onCancel}:{kind:Kind;departments:Department[];form:ConnectionForm;setForm:(f:ConnectionForm)=>void;busy:boolean;onSave:()=>void;onCancel:()=>void}){
 const setting=(key:string,value:unknown)=>setForm({...form,settings:{...form.settings,[key]:value}})
 return<form className="cx-setup-form" onSubmit={e=>{e.preventDefault();onSave()}}>
  <h4>{form.id?`Edit ${kind.label} connection`:`Add ${/^[AEIOU]/.test(kind.label)?"an":"a"} ${kind.label} connection`}</h4>
  <SetupNote>{kind.guide}</SetupNote>
  <Field label="Name" hint="Shown to agents, for example “Priyo WhatsApp (Bangladesh)”"><input required maxLength={120} value={form.name} onChange={e=>setForm({...form,name:e.target.value})}/></Field>
  <Field label="Department" hint="New conversations go here"><select value={form.group_id} onChange={e=>setForm({...form,group_id:Number(e.target.value)})}>{departments.map(d=><option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
  {kind.fields.map(f=>f.type==='bool'
   ?<Toggle key={f.key} checked={!!form.settings[f.key]} onChange={v=>setting(f.key,v)} label={f.label+' — '+f.help}/>
   :f.type==='secret'
   ?<Field key={f.key} label={f.label+(f.required?'':' (optional)')} hint={(form.id?'Leave empty to keep the stored value. ':'')+f.help+' Stored encrypted; never shown again.'}><input type="password" autoComplete="new-password" value={form.secrets[f.key]??''} onChange={e=>setForm({...form,secrets:{...form.secrets,[f.key]:e.target.value}})}/></Field>
   :f.type==='int'
   ?<Field key={f.key} label={f.label} hint={f.help}><input type="number" min={f.min} max={f.max} value={Number(form.settings[f.key]??f.default??0)} onChange={e=>setting(f.key,Number(e.target.value))}/></Field>
   :<Field key={f.key} label={f.label+(f.required?'':' (optional)')} hint={f.help}><input value={String(form.settings[f.key]??'')} pattern={f.pattern?.replace(/^\^|\$$/g,'')} onChange={e=>setting(f.key,e.target.value)}/></Field>)}
  <div className="cx-setup-row-actions"><button className="cx-setup-primary" type="submit" disabled={busy||!form.group_id}>{busy?'Saving…':form.id?'Save connection':'Add connection (switched off)'}</button><button type="button" onClick={onCancel}>Cancel</button></div>
 </form>
}

function MessengersSection({departments}:{departments:Department[]}){
 const [kinds,setKinds]=useState<Kind[]>([]);const [items,setItems]=useState<Connection[]|null>(null);const [keyOk,setKeyOk]=useState(true)
 const [form,setForm]=useState<ConnectionForm|null>(null);const [steps,setSteps]=useState<Record<number,{step:string;ok:boolean;detail:string}[]>>({})
 const {busy,run,setNotice,feedback}=useRunner();const [madeSecret,setMadeSecret]=useState<{name:string;value:string}|null>(null)
 const load=useCallback(async()=>{const r=await api<{kinds:Kind[];items:Connection[];secret_key_configured:boolean}>('/core/channels');setKinds(r.kinds);setItems(r.items);setKeyOk(r.secret_key_configured);connectionsChanged()},[])
 useEffect(()=>{void run(load)},[load,run])
 const kindOf=(channel:string)=>kinds.find(k=>k.channel===channel)
 function save(){if(!form)return;const {id,channel,secrets,...rest}=form;const kind=kindOf(channel)!
  const settings:Record<string,unknown>={};for(const f of kind.fields)if(f.type!=='secret'&&!(f.type==='text'&&!f.required&&form.settings[f.key]===''&&!id))settings[f.key]=form.settings[f.key]
  const filled=Object.fromEntries(Object.entries(secrets).filter(([,v])=>v.trim()))
  void run(async()=>{const r=await api<{name:string;generated_secret?:string}>(id?`/core/channels/${id}`:'/core/channels',id?'PUT':'POST',id?{...rest,settings,secrets:filled}:{channel,...rest,settings,secrets:filled});if(r.generated_secret)setMadeSecret({name:r.name,value:r.generated_secret});setNotice(id?'Connection saved.':'Connection added. It stays switched off until you switch it on.');setForm(null);await load()})}
 return<Section title="Messengers and API" blurb="WhatsApp, Facebook Messenger, Instagram, Telegram, and the API channel for your own systems. Each connection starts switched off; enter its settings, check it, register the webhook (not needed for the API channel), then switch it on.">
  {!keyOk?<SetupNote>The server has no BRIDGE_CORE_SECRET_KEY, so tokens cannot be stored. Ask the server operator to set it.</SetupNote>:null}
  {feedback}
  {madeSecret?<div className="webhook-secret" role="status"><strong>Signing secret for “{madeSecret.name}” — shown only now</strong><code>{madeSecret.value}</code><span>Give it to your system with the receive address. Requests carry <code>X-Priyo-Timestamp</code> and <code>X-Priyo-Signature: sha256=HMAC(secret, timestamp + "." + body)</code>; replies to your callback are signed the same way.</span><span className="cx-setup-row-actions"><button type="button" onClick={()=>void navigator.clipboard?.writeText(madeSecret.value)}>Copy</button><button type="button" onClick={()=>setMadeSecret(null)}>I have stored it</button></span></div>:null}
  {items===null?<Empty message="Loading connections…"/>:items.length===0?<Empty message="No messenger is connected. Add one when you have its settings."/>:<ul className="cx-setup-list">{items.map(c=>{const kind=kindOf(c.channel);return<li key={c.id}>
   <strong><MessageCircle size={14} aria-hidden="true"/> {c.name} <small>{c.label}</small></strong>
   <span>{departments.find(d=>d.id===c.group_id)?.name||'Department '+c.group_id} · {c.active?'On':'Off'} · last message {when(c.last_inbound_at)}{c.events_waiting?` · ${c.events_waiting} waiting to be filed`:''}</span>
   {c.secrets_unreadable?<span role="alert">The saved tokens cannot be read with this server’s key. Enter them again.</span>:c.missing.length?<span role="status">Still needed: {c.missing.join(', ')}</span>:null}
   {c.last_error?<span role="alert">{c.last_error}</span>:null}
   {c.last_check_at?<span role="status">Check {when(c.last_check_at)}: {c.last_check.ok?'connected':'failed'}{c.last_check.detail?' — '+c.last_check.detail:''}</span>:null}
   <details><summary>{c.channel==='api'?'Receive address':'Webhook settings'}</summary>
    <CopyField label={c.channel==='api'?'Receive address':'Callback URL'} value={c.webhook_url} hint={c.channel==='api'?'Your system posts {"contact": {"id", "name", "email", "phone"}, "message": {"id", "text"}} here, signed with the signing secret.':c.channel==='telegram'?'“Register webhook” gives this address to Telegram.':'Meta app › Webhooks. “Register webhook” sets it for you when the App ID is entered.'}/>
    {c.verify_token?<CopyField label="Verify token" value={c.verify_token} hint="Meta asks for this when you add the callback URL."/>:null}
   </details>
   {steps[c.id]?<ul className="cx-setup-steps">{steps[c.id].map(s=><li key={s.step} className={s.ok?'ok':'failed'}>{s.ok?'✓':'✗'} {s.step}{s.detail?' — '+s.detail:''}</li>)}</ul>:null}
   <span className="cx-setup-row-actions">
    <button type="button" disabled={busy} onClick={()=>void run(async()=>{const r=await api<{ok:boolean;detail:string}>(`/core/channels/${c.id}/check`,'POST',{});setNotice(r.ok?'Connected: '+r.detail:'Check failed: '+r.detail);await load()})}><RefreshCw size={14}/>Check connection</button>
    {c.channel==='api'?null:<button type="button" disabled={busy||c.missing.length>0} onClick={()=>void run(async()=>{const r=await api<{ok:boolean;steps:{step:string;ok:boolean;detail:string}[]}>(`/core/channels/${c.id}/register-webhook`,'POST',{});setSteps(s=>({...s,[c.id]:r.steps}));setNotice(r.ok?'Webhook registered.':'Some webhook steps did not work; see below.');await load()})}><Webhook size={14}/>Register webhook</button>}
    <button type="button" disabled={busy||(!c.active&&c.missing.length>0)} onClick={()=>void run(async()=>{await api(`/core/channels/${c.id}`,'PUT',{active:!c.active});setNotice(c.active?'Switched off. Replies wait until it is on again.':'Switched on.');await load()})}>{c.active?'Switch off':'Switch on'}</button>
    {kind?<button type="button" disabled={busy} onClick={()=>setForm(connectionForm(kind,departments,c))}>Edit</button>:null}
    {c.events_waiting?<button type="button" disabled={busy} onClick={()=>void run(async()=>{const r=await api<{requeued:number}>(`/core/channels/${c.id}/retry-events`,'POST',{});setNotice(`${r.requeued} message(s) tried again.`);await load()})}><RotateCcw size={14}/>File waiting messages</button>:null}
    <button type="button" disabled={busy} onClick={()=>{if(!window.confirm(`Delete “${c.name}”? Only a connection without conversations can be deleted.`))return;void run(async()=>{await api(`/core/channels/${c.id}/delete`,'POST',{});setNotice('Connection deleted.');await load()})}}><Trash2 size={14}/>Delete</button>
   </span></li>})}</ul>}
  {form?<ConnectionEditor kind={kindOf(form.channel)!} departments={departments} form={form} setForm={setForm} busy={busy} onSave={save} onCancel={()=>setForm(null)}/>
   :<div className="cx-setup-row-actions">{kinds.map(k=><button key={k.channel} type="button" disabled={busy||!departments.length} onClick={()=>setForm(connectionForm(k,departments))}><Plus size={14}/>Add {k.label}</button>)}</div>}
 </Section>
}

// ------------------------------------------------------------------ email

type MailboxForm={id?:number;email:string;display_name:string;group_id:number;username:string;password:string;imap_host:string;imap_port:number;imap_folder:string;smtp_host:string;smtp_port:number;smtp_security:'starttls'|'ssl';smtp_username:string;smtp_password:string;clear_smtp_password:boolean;mode:'live'|'import_only';active:boolean}
const emptyMailbox:MailboxForm={email:'',display_name:'',group_id:0,username:'',password:'',imap_host:'',imap_port:993,imap_folder:'INBOX',smtp_host:'',smtp_port:587,smtp_security:'starttls',smtp_username:'',smtp_password:'',clear_smtp_password:false,mode:'live',active:false}
// Convenience only: fills the server fields; every value stays editable.
const PRESETS:{label:string;imap_host:string;smtp_host:string;imap_port:number;smtp_port:number;smtp_security:'starttls'|'ssl'}[]=[
 {label:'Google Workspace / Gmail',imap_host:'imap.gmail.com',smtp_host:'smtp.gmail.com',imap_port:993,smtp_port:587,smtp_security:'starttls'},
 {label:'Microsoft 365 / Outlook',imap_host:'outlook.office365.com',smtp_host:'smtp.office365.com',imap_port:993,smtp_port:587,smtp_security:'starttls'},
]
const MAIL_ERRORS:Record<string,string>={smtp_auth_refused:'The mail server refused the sign-in. Check the username and password.',smtp_connect_failed:'Could not reach the sending server.',no_sending_mailbox:'No switched-on sending mailbox for this department.',imap_sign_in_refused:'The mailbox refused the sign-in. Check the username and password.',imap_connect_failed:'Could not reach the mailbox server.',imap_folder_missing:'The folder does not exist in this mailbox.',no_password:'No password is stored yet.',no_secret_key:'The server has no BRIDGE_CORE_SECRET_KEY, so it cannot use stored passwords.'}
const CHECK_LABEL:Record<string,string>={ok:'Signed in',not_used:'Not used',sign_in_refused:'Sign-in refused',cannot_connect:'Cannot connect',folder_missing:'Folder missing',no_password:'No password stored',no_secret_key:'Server key missing'}
function mailboxForm(m:Mailbox):MailboxForm{return {id:m.id,email:m.email,display_name:m.display_name,group_id:m.group_id,username:m.username,password:'',imap_host:m.imap_host,imap_port:m.imap_port,imap_folder:m.imap_folder,smtp_host:m.smtp_host,smtp_port:m.smtp_port,smtp_security:m.smtp_security,smtp_username:m.smtp_username,smtp_password:'',clear_smtp_password:false,mode:m.mode,active:m.active}}

function EmailSection({departments}:{departments:Department[]}){
 const [items,setItems]=useState<Mailbox[]|null>(null);const [keyOk,setKeyOk]=useState(true)
 const [form,setForm]=useState<MailboxForm|null>(null);const [checks,setChecks]=useState<Record<number,{imap:string;smtp:string}>>({})
 const {busy,run,setNotice,feedback}=useRunner()
 const load=useCallback(async()=>{const r=await api<{items:Mailbox[];secret_key_configured:boolean}>('/core/mail/accounts');setItems(r.items);setKeyOk(r.secret_key_configured);connectionsChanged()},[])
 useEffect(()=>{void run(load)},[load,run])
 const set=(patch:Partial<MailboxForm>)=>form&&setForm({...form,...patch})
 return<Section title="Email" blurb="Mailboxes the helpdesk reads (IMAP) and sends from (SMTP). A mailbox can read only, send only, or both. Use a test mailbox (for example cx@priyo.com) until the cut-over; support@priyo.com stays with Zendesk until then.">
  {!keyOk?<SetupNote>The server has no BRIDGE_CORE_SECRET_KEY, so mailbox passwords cannot be stored. Ask the server operator to set it.</SetupNote>:null}
  {feedback}
  {items===null?<Empty message="Loading mailboxes…"/>:items.length===0?<Empty message="No mailbox yet. Add one when you have its settings; it starts switched off."/>:<ul className="cx-setup-list">{items.map(m=><li key={m.id}>
   <strong><Mail size={14} aria-hidden="true"/> {m.email}</strong>
   <span>{departments.find(d=>d.id===m.group_id)?.name||'Department '+m.group_id} · {m.mode==='import_only'?'Import only, never sends':m.imap_host&&m.smtp_host?'Reads and sends':m.smtp_host?'Sends only':'Reads only'} · {m.active?'On':'Off'} · last read {when(m.last_fetch_at)}</span>
   {m.last_error?<span role="status">{MAIL_ERRORS[m.last_error]||m.last_error}</span>:null}
   {checks[m.id]?<span role="status">Reading: {CHECK_LABEL[checks[m.id].imap]||checks[m.id].imap} · Sending: {CHECK_LABEL[checks[m.id].smtp]||checks[m.id].smtp}</span>:null}
   <span className="cx-setup-row-actions">
    <button type="button" disabled={busy} onClick={()=>void run(async()=>{const r=await api<{imap:string;smtp:string}>(`/core/mail/accounts/${m.id}/check`,'POST',{});setChecks(c=>({...c,[m.id]:r}))})}><RefreshCw size={14}/>Check connection</button>
    <button type="button" disabled={busy} onClick={()=>setForm(mailboxForm(m))}>Edit</button>
   </span></li>)}</ul>}
  {form?<form className="cx-setup-form" onSubmit={e=>{e.preventDefault();const {id,...body}=form;void run(async()=>{await api(id?`/core/mail/accounts/${id}`:'/core/mail/accounts',id?'PUT':'POST',{...body,password:body.password||null,smtp_password:body.smtp_password||null});setNotice(id?'Mailbox saved.':'Mailbox added.');setForm(null);await load()})}}>
   <h4>{form.id?'Edit mailbox':'Add a mailbox'}</h4>
   <Field label="Fill in servers for" hint="Optional shortcut; you can change every value"><select value="" onChange={e=>{const p=PRESETS[Number(e.target.value)];if(p)set({imap_host:p.imap_host,smtp_host:p.smtp_host,imap_port:p.imap_port,smtp_port:p.smtp_port,smtp_security:p.smtp_security})}}><option value="">Choose a provider…</option>{PRESETS.map((p,i)=><option key={p.label} value={i}>{p.label}</option>)}</select></Field>
   <Field label="Email address" hint="The sender address customers see"><input type="email" required value={form.email} onChange={e=>set({email:e.target.value,username:form.username||e.target.value})}/></Field>
   <Field label="Sender name" hint="Customers see this name"><input maxLength={120} value={form.display_name} onChange={e=>set({display_name:e.target.value})}/></Field>
   <Field label="Department" hint="New tickets from this mailbox go here"><select value={form.group_id} onChange={e=>set({group_id:Number(e.target.value)})}>{departments.map(d=><option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
   <Field label="Mailbox username"><input required value={form.username} onChange={e=>set({username:e.target.value})}/></Field>
   <Field label="Mailbox password" hint={(form.id?'Leave empty to keep the stored password. ':'')+'For Google or Microsoft: an app password. Stored encrypted; never shown again.'}><input type="password" autoComplete="new-password" value={form.password} onChange={e=>set({password:e.target.value})}/></Field>
   <h4>Reading (IMAP)</h4>
   <Field label="IMAP server" hint="Empty: do not read mail (send only)"><input value={form.imap_host} onChange={e=>set({imap_host:e.target.value})}/></Field>
   <Field label="IMAP port"><input type="number" min={1} max={65535} value={form.imap_port} onChange={e=>set({imap_port:Number(e.target.value)})}/></Field>
   <Field label="Folder"><input required value={form.imap_folder} onChange={e=>set({imap_folder:e.target.value})}/></Field>
   <h4>Sending (SMTP)</h4>
   <Field label="SMTP server" hint="Empty: do not send (read only)"><input value={form.smtp_host} onChange={e=>set({smtp_host:e.target.value})}/></Field>
   <Field label="SMTP port"><input type="number" min={1} max={65535} value={form.smtp_port} onChange={e=>set({smtp_port:Number(e.target.value)})}/></Field>
   <Field label="SMTP security"><select value={form.smtp_security} onChange={e=>set({smtp_security:e.target.value as 'starttls'|'ssl'})}><option value="starttls">STARTTLS (usually port 587)</option><option value="ssl">SSL/TLS (usually port 465)</option></select></Field>
   <Field label="SMTP username (optional)" hint="Only when sending signs in differently, for example a relay service (SES, SendGrid, Brevo). Empty: the mailbox username"><input value={form.smtp_username} onChange={e=>set({smtp_username:e.target.value})}/></Field>
   <Field label="SMTP password (optional)" hint="Only with a separate SMTP username. Empty: keep the stored one, or use the mailbox password"><input type="password" autoComplete="new-password" value={form.smtp_password} onChange={e=>set({smtp_password:e.target.value,clear_smtp_password:false})}/></Field>
   {form.id&&items?.find(m=>m.id===form.id)?.has_smtp_password?<Toggle checked={form.clear_smtp_password} onChange={v=>set({clear_smtp_password:v,smtp_password:''})} label="Remove the separate SMTP password (use the mailbox password)"/>:null}
   <Field label="Mode" hint="Live starts with mail that arrives after you switch the mailbox on; older mail stays untouched. Import only also files everything already in the folder"><select value={form.mode} onChange={e=>set({mode:e.target.value as 'live'|'import_only'})}><option value="live">Live — reads and sends</option><option value="import_only">Import only — read and file mail, never send anything</option></select></Field>
   <Toggle checked={form.active} onChange={v=>set({active:v})} label="Switched on (the worker reads it and sends waiting mail; how often is under Advanced settings)"/>
   <div className="cx-setup-row-actions"><button className="cx-setup-primary" type="submit" disabled={busy||!form.group_id}>{busy?'Saving…':form.id?'Save mailbox':'Add mailbox'}</button><button type="button" onClick={()=>setForm(null)}>Cancel</button></div>
  </form>:<div className="cx-setup-row-actions"><button type="button" disabled={busy||!departments.length} onClick={()=>setForm({...emptyMailbox,group_id:departments[0]?.id||0})}><Plus size={14}/>Add mailbox</button></div>}
 </Section>
}

// ------------------------------------------------------------------ send log

const STATE_LABEL:Record<string,string>={queued:'Waiting to send',sending:'Sending',sent:'Accepted by the server',failed:'Failed',uncertain:'Uncertain — check before sending again'}
const CHANNEL_LABEL:Record<string,string>={email:'Email',whatsapp:'WhatsApp',messenger:'Messenger',instagram:'Instagram',telegram:'Telegram',api:'API channel'}

function SendLogSection(){
 const [items,setItems]=useState<OutboxRow[]|null>(null)
 const {busy,run,feedback}=useRunner()
 const load=useCallback(async()=>{setItems((await api<{items:OutboxRow[]}>('/core/mail/outbox')).items)},[])
 useEffect(()=>{void run(load)},[load,run])
 const decide=(o:OutboxRow,decision:string)=>void run(async()=>{await api(`/core/mail/outbox/${o.id}/decision`,'POST',{decision});await load()})
 return<Section title="Send log" blurb="Every email and messenger message the helpdesk sends, newest first.">
  <SetupNote>“Accepted by the server” is not proof the customer received it; a bounce or a failed receipt marks it failed later. An uncertain send is never repeated by itself: check the mailbox’s Sent folder or the messenger conversation, then decide.</SetupNote>
  {feedback}
  <div className="cx-setup-row-actions"><button type="button" disabled={busy} onClick={()=>void run(load)}><RefreshCw size={14}/>Refresh</button></div>
  {items===null?<Empty message="Loading…"/>:items.length===0?<Empty message="Nothing sent yet."/>:<ul className="cx-setup-list">{items.slice(0,100).map(o=><li key={o.id}>
   <strong><Send size={14} aria-hidden="true"/> {CHANNEL_LABEL[o.channel]||o.channel} · {o.recipient}</strong><span>{o.purpose.replaceAll('_',' ')} · {STATE_LABEL[o.state]||o.state} · tries {o.attempts} · {when(o.sent_at||o.created_at)}</span>
   {o.last_error&&o.state!=='sent'?<span>{MAIL_ERRORS[o.last_error]||o.last_error.replaceAll('_',' ')}</span>:null}
   {o.state==='uncertain'||o.state==='failed'?<span className="cx-setup-row-actions">
    {o.state==='uncertain'?<button type="button" disabled={busy} onClick={()=>decide(o,'confirmed_sent')}>It was sent</button>:null}
    <button type="button" disabled={busy} onClick={()=>{if(window.confirm('Send this again? If the first one arrived, the customer gets it twice.'))decide(o,'resend')}}>Send again</button>
    <button type="button" disabled={busy} onClick={()=>decide(o,'abandon')}>Give up</button>
   </span>:null}
  </li>)}</ul>}
 </Section>
}

// ------------------------------------------------------------------ advanced settings

function TunableRow({item,busy,onSave,onReset}:{item:Tunable;busy:boolean;onSave:(value:unknown)=>void;onReset:()=>void}){
 const show=(v:unknown)=>Array.isArray(v)?v.join(', '):String(v??'')
 const [draft,setDraft]=useState(show(item.value))
 useEffect(()=>setDraft(show(item.value)),[item.value])
 const changed=draft!==show(item.value)
 const differs=show(item.value)!==show(item.default)
 if(item.type==='bool')return<li><Toggle checked={!!item.value} disabled={busy} onChange={v=>onSave(v)} label={item.label}/><small>{item.help}</small></li>
 const value=item.type==='int'?Number(draft):draft
 return<li><form className="cx-setup-inline" onSubmit={e=>{e.preventDefault();onSave(value)}}>
  <Field label={item.label} hint={item.help}>{item.type==='textarea'?<textarea rows={5} maxLength={item.maxlength} value={draft} onChange={e=>setDraft(e.target.value)}/>:<input type={item.type==='int'?'number':'text'} min={item.min} max={item.max} maxLength={item.maxlength} value={draft} onChange={e=>setDraft(e.target.value)}/>}</Field>
  <span className="cx-setup-row-actions"><button type="submit" disabled={busy||!changed}>Save</button>{differs?<button type="button" disabled={busy} onClick={onReset}>Use default</button>:null}</span>
 </form></li>
}

const WEBSITE_CHAT='Website chat'
export const IMPORT_SECTION='Import'
export function useTunables(){
 const [items,setItems]=useState<Tunable[]|null>(null)
 const runner=useRunner()
 const {run,setNotice}=runner
 const load=useCallback(async()=>{setItems((await api<{items:Tunable[]}>('/core/config')).items)},[])
 useEffect(()=>{void run(load)},[load,run])
 const row=(item:Tunable)=><TunableRow key={item.key} item={item} busy={runner.busy}
  onSave={value=>void run(async()=>{await api(`/core/config/${item.key}`,'PUT',{value});setNotice(item.label+' saved.');await load()})}
  onReset={()=>void run(async()=>{await api(`/core/config/${item.key}/reset`,'POST',{});setNotice(item.label+' set back to the default.');await load()})}/>
 return {items,row,feedback:runner.feedback}
}

function AdvancedSection(){
 const {items,row,feedback}=useTunables()
 const shown=(items||[]).filter(i=>i.section!==WEBSITE_CHAT&&i.section!==IMPORT_SECTION)
 const sections=[...new Set(shown.map(i=>i.section))]
 return<Section title="Advanced settings" blurb="Tries and waiting times, time-outs, attachment size, how often mailboxes are read, the automatic email texts, and provider addresses. Defaults suit most setups.">
  {feedback}
  {items===null?<Empty message="Loading…"/>:sections.map(section=><details key={section}><summary>{section}</summary><ul className="cx-setup-list">{shown.filter(i=>i.section===section).map(row)}</ul></details>)}
 </Section>
}

// ------------------------------------------------------------------ website chat (the support widget)

function WebsiteChatSection(){
 const {items,row,feedback}=useTunables()
 const chat=(items||[]).filter(i=>i.section===WEBSITE_CHAT)
 const snippet='<script src="'+location.origin+'/priyo/workspace/widget.js" defer></script>'
 return<Section title="Website chat" blurb="Live chat in the support widget on Priyo websites. It starts switched off.">
  {feedback}
  <ol className="cx-setup-steps">
   <li>In <a href="#widget-admin">Support widget</a>, publish the widget and list each website address that may show it (for example https://www.priyo.com).</li>
   <li>Put the install script on those websites, just before the end of the page body.</li>
   <li>Switch website chat on below.</li>
   <li>Agents open Tickets › Live chat and turn on availability. Visitors see “Start chat” only while at least one agent is available; otherwise the widget offers a request form instead.</li>
  </ol>
  <CopyField label="Install script" value={snippet} hint="The same script as in Support widget."/>
  {items===null?<Empty message="Loading…"/>:<ul className="cx-setup-list">{chat.map(row)}</ul>}
  <WebsiteChatInbox/>
 </Section>
}

export default function SetupChannels(){
 const [departments,setDepartments]=useState<Department[]>([])
 const [admin,setAdmin]=useState<boolean|null>(null)
 useEffect(()=>{api<{departments:Department[]}>('/core/staff').then(r=>{setDepartments(r.departments.filter(d=>d.active));setAdmin(true)}).catch(()=>setAdmin(false))},[])
 if(admin===null)return<div className="cx-setup-page"><Empty message="Loading…"/></div>
 if(!admin)return<div className="cx-setup-page"><SetupNote>Channels are managed by administrators.</SetupNote></div>
 return<div className="cx-setup-page">
  {departments.length===0?<SetupNote>Add a department under Setup › Helpdesk first: every channel sends new conversations to a department.</SetupNote>:null}
  <EmailSection departments={departments}/>
  <MessengersSection departments={departments}/>
  <InboxSettingsSection/>
  <WebsiteChatSection/>
  <SendLogSection/>
  <AdvancedSection/>
 </div>
}
