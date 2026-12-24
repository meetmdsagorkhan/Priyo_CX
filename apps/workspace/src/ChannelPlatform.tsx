import {formatDateTime} from './datetime'
// Setup › Channels platform shell (Wave 2, E1): connection cards with
// Test / Reconnect / Disconnect, the Google/Microsoft OAuth and
// forwarding-address connect panels, and the ChannelConnectPanels
// registry where E2/E3/E4 panels plug in. Manual IMAP/app-password
// mailboxes live under Advanced legacy in SetupChannels.tsx.
import {useCallback,useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Copy,Mail,PlugZap,RefreshCw,Send,ShieldCheck,Unplug} from 'lucide-react'
import {api} from './types'
import {Field,Section,SetupNote} from './SetupShared'
import {STATUS_LABEL,statusHint} from './channelPlatformTypes'
import type {ChannelConnectPanel,ChannelConnection,ChannelDepartment} from './channelPlatformTypes'
import SendGridConnect from './SendGridConnect'
import SmtpAdvancedConnect from './SmtpAdvancedConnect'
import WhatsAppConnect from './WhatsAppConnect'
import MessengerConnect from './MessengerConnect'

/** Registry of provider connect panels. E2/E3/E4 add their panel here;
 * the platform renders them under the cards in this order. */
export const ChannelConnectPanels: ChannelConnectPanel[] = [
  {kind:'sendgrid',label:'SendGrid',blurb:'Send and receive email through SendGrid.',component:SendGridConnect},
  {kind:'whatsapp',label:'WhatsApp',blurb:'Connect a WhatsApp number with Embedded Signup.',component:WhatsAppConnect},
  {kind:'messenger',label:'Messenger & Instagram',blurb:'Connect a Facebook Page and its Instagram account.',component:MessengerConnect},
  {kind:'smtp',label:'SMTP (Advanced)',blurb:'Advanced legacy sending for relays without an API.',component:SmtpAdvancedConnect},
]

const KIND_LABEL: Record<string,string> = {google:'Google',microsoft:'Microsoft',forwarding:'Forwarding address',
  sendgrid:'SendGrid',smtp:'SMTP (Advanced)',whatsapp:'WhatsApp',messenger:'Messenger',instagram:'Instagram'}
/** Panels own their connection state: one card/entry per channel, so
 * panel kinds never also render as a platform card above their panel. */
export const PANEL_OWNED_KINDS = ['sendgrid','smtp','whatsapp','messenger','instagram']

function when(value:unknown){if(!value||typeof value!=='string')return '—';return formatDateTime(value,{labelled:true})}
function plainError(e:unknown):string{
  const detail=(e as {detail?:{message?:string;fix?:string}})?.detail
  if(detail?.message)return detail.message+(detail.fix?' '+detail.fix:'')
  return (e as Error).message||'Something went wrong. Check the saved result before trying again.'
}
function useRunner(){
  const [error,setError]=useState('');const [notice,setNotice]=useState('');const [busy,setBusy]=useState(false)
  const run=useCallback(async(action:()=>Promise<void>)=>{setBusy(true);setError('');setNotice('');try{await action()}catch(e){setError(plainError(e))}finally{setBusy(false)}},[])
  const feedback=<>{error?<p className="cx-setup-error" role="alert">{error}</p>:null}{notice?<p className="cx-setup-notice" role="status">{notice}</p>:null}</>
  return {busy,run,setNotice,feedback}
}
function CopyField({label,value,hint}:{label:string;value:string;hint?:string}){
  const [copied,setCopied]=useState(false)
  return<Field label={label} hint={hint}><span className="cx-setup-copy"><input readOnly value={value} onFocus={e=>e.target.select()}/><button type="button" aria-label={'Copy '+label.toLowerCase()} onClick={()=>{void navigator.clipboard?.writeText(value).then(()=>{setCopied(true);setTimeout(()=>setCopied(false),1500)})}}><Copy size={14}/>{copied?'Copied':'Copy'}</button></span></Field>
}

type DeadLetter={id:string;provider:string;connection_id:string;attempts:number;last_error:string;created_at:string}
type PlatformState={items:ChannelConnection[];oauth:{google_configured:boolean;microsoft_configured:boolean};
  forwarding_domain:string|null;forwarding_configured:boolean;forwarding_fix:string;
  secret_key_configured:boolean;dead_letters:DeadLetter[]}
type DnsState={domain:string;spf:{status:string;detail:string;fix:string};dkim:{status:string;detail:string;fix:string};dmarc:{status:string;detail:string;fix:string}}

function ConnectionCard({c,departments,busy,run,setNotice,reload}:{c:ChannelConnection;departments:ChannelDepartment[];
  busy:boolean;run:(a:()=>Promise<void>)=>Promise<void>;setNotice:(s:string)=>void;reload:()=>Promise<void>}){
  const [dns,setDns]=useState<DnsState|null>(null)
  const [secretOnce,setSecretOnce]=useState('')
  const meta=c.meta||{}
  return<li>
    <strong><Mail size={14} aria-hidden="true"/> {c.identity} <small>{KIND_LABEL[c.kind]||c.kind} · {STATUS_LABEL[c.status]}</small></strong>
    <span>{departments.find(d=>d.id===c.group_id)?.name||'Department not set'} · health {c.health} · last event {when(c.last_event_at)}
      {meta.last_sync_at?` · last sync ${when(meta.last_sync_at)}`:''}
      {meta.watch_expiration?` · new-mail alerts renew by ${when(meta.watch_expiration)}`:''}</span>
    <span role="status">{statusHint(c)} Tests: outbound {c.test.outbound?'passed':'waiting'}, inbound {c.test.inbound?'passed':'waiting'}.</span>
    {c.last_error?<span role="alert">{c.last_error.message} {c.last_error.fix}</span>:null}
    {typeof meta.forwarding_address==='string'?<CopyField label="Forwarding address" value={meta.forwarding_address}
      hint="Forward your support mailbox here (keep a copy in the mailbox)."/>:null}
    {typeof meta.guidance==='string'?<span>{meta.guidance}</span>:null}
    {secretOnce?<div className="webhook-secret" role="status"><strong>Signing secret — shown only now</strong><code>{secretOnce}</code>
      <span>Give it to your inbound mail provider with the webhook address. It is stored securely and never shown again.</span>
      <span className="cx-setup-row-actions"><button type="button" onClick={()=>void navigator.clipboard?.writeText(secretOnce)}>Copy</button>
      <button type="button" onClick={()=>setSecretOnce('')}>I have stored it</button></span></div>:null}
    {dns?<ul className="cx-setup-steps">{(['spf','dkim','dmarc'] as const).map(k=>
      <li key={k} className={dns[k].status==='ok'?'ok':'failed'}>{dns[k].status==='ok'?'✓':'✗'} {k.toUpperCase()} ({dns.domain}): {dns[k].detail}{dns[k].fix?' '+dns[k].fix:''}</li>)}</ul>:null}
    <span className="cx-setup-row-actions">
      <button type="button" disabled={busy||c.status==='disconnected'} onClick={()=>void run(async()=>{
        const r=await api<{connection:ChannelConnection}>(`/core/channel-platform/${c.id}/test`,'POST',{})
        setNotice(r.connection.live?'Test passed both ways — this connection is live.'
          :r.connection.meta?.watch_status==='not_configured'?'Test message sent, but this connection is not live: new-mail alerts are not switched on yet (BRIDGE_GOOGLE_PUBSUB_TOPIC). See the card for the fix.'
          :'Test message sent to you. Reply to it (keep the subject) and this connection goes live when your reply arrives.')
        await reload()})}><Send size={14}/>Send test message to me</button>
      {c.kind==='forwarding'&&c.status!=='disconnected'?<button type="button" disabled={busy} onClick={()=>void run(async()=>{
        const r=await api<{instructions:string}>(`/core/channel-platform/${c.id}/verify`,'POST',{})
        setNotice(r.instructions);await reload()})}><ShieldCheck size={14}/>Verification ticket</button>:null}
      {(c.kind==='google'||c.kind==='microsoft'||c.kind==='forwarding')?<button type="button" disabled={busy} onClick={()=>void run(async()=>{
        const r=await api<{domain:string} & DnsState>(`/core/channel-platform/${c.id}/dns`);setDns(r)})}>Check SPF/DKIM/DMARC</button>:null}
      <button type="button" disabled={busy} onClick={()=>void run(async()=>{
        const r=await api<{auth_url?:string;signing_secret?:string}>(`/core/channel-platform/${c.id}/reconnect`,'POST',{})
        if(r.auth_url){window.location.href=r.auth_url;return}
        if(r.signing_secret)setSecretOnce(r.signing_secret)
        setNotice('Reconnected. Send a test message to go live again.');await reload()})}><RefreshCw size={14}/>Reconnect</button>
      {c.status!=='disconnected'?<button type="button" className="cx-danger-action" disabled={busy} onClick={()=>{
        if(!window.confirm(`Disconnect ${c.identity}? Its tokens are revoked and webhooks unsubscribed; history stays.`))return
        void run(async()=>{await api(`/core/channel-platform/${c.id}/disconnect`,'POST',{})
          setNotice('Disconnected. No provider is contacted for this connection now.');await reload()})}}><Unplug size={14}/>Disconnect</button>:null}
    </span>
  </li>
}

function EmailConnectPanel({departments,state,reload}:{departments:ChannelDepartment[];state:PlatformState;reload:()=>Promise<void>}){
  const [groupId,setGroupId]=useState(departments[0]?.id||0)
  const [fromAddress,setFromAddress]=useState('')
  const [secretOnce,setSecretOnce]=useState<{secret:string;webhook:string;address:string}|null>(null)
  const {busy,run,setNotice,feedback}=useRunner()
  useEffect(()=>{if(!groupId&&departments[0])setGroupId(departments[0].id)},[departments,groupId])
  const oauth=(kind:'google'|'microsoft')=>void run(async()=>{
    const r=await api<{auth_url:string}>(`/core/channel-platform/oauth/${kind}/start`,'POST',{group_id:groupId})
    window.location.href=r.auth_url})
  return<div>
    {feedback}
    <Field label="Department" required hint="New conversations from these mailboxes go here">
      <select value={groupId} onChange={e=>setGroupId(Number(e.target.value))}>
        {departments.map(d=><option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
    <div className="cx-setup-row-actions">
      <button type="button" className="cx-setup-primary" disabled={busy||!groupId} onClick={()=>oauth('google')}>
        <PlugZap size={14}/>Connect with Google</button>
      <button type="button" className="cx-setup-primary" disabled={busy||!groupId} onClick={()=>oauth('microsoft')}>
        <PlugZap size={14}/>Connect with Microsoft</button>
    </div>
    {!state.oauth.google_configured?<SetupNote>Google sign-in is not set up on this server yet. An administrator adds Priyo’s Google OAuth app credentials; until then this button explains what is missing instead of pretending.</SetupNote>:null}
    {!state.oauth.microsoft_configured?<SetupNote>Microsoft sign-in is not set up on this server yet. An administrator adds Priyo’s Microsoft OAuth app credentials.</SetupNote>:null}
    <h4>Or use a forwarding address</h4>
    <p>Simplest option: we generate an address, you forward your support mailbox to it. No password is shared.</p>
    {!state.forwarding_configured?<SetupNote>{state.forwarding_fix||'Forwarding is not set up on this server yet. An administrator sets BRIDGE_CHANNEL_FORWARDING_DOMAIN to the inbound mail domain.'}</SetupNote>:null}
    <Field label="From address customers see" hint="Optional, for example your support address. Replies need SPF to allow Priyo Helpdesk, or connect Google/Microsoft for sending.">
      <input type="email" value={fromAddress} onChange={e=>setFromAddress(e.target.value)} placeholder="support@your-domain.example"/></Field>
    <div className="cx-setup-row-actions">
      <button type="button" disabled={busy||!groupId||!state.forwarding_configured}
        title={state.forwarding_configured?'':'Forwarding is not set up yet (BRIDGE_CHANNEL_FORWARDING_DOMAIN)'} onClick={()=>void run(async()=>{
        const r=await api<ChannelConnection&{signing_secret:string;webhook_url:string}>('/core/channel-platform/forwarding','POST',
          {group_id:groupId,from_address:fromAddress})
        setSecretOnce({secret:r.signing_secret,webhook:r.webhook_url,address:String(r.meta.forwarding_address||'')})
        setNotice('Forwarding address created. It is not live until the verification and test pass.')
        await reload()})}>Generate forwarding address</button>
    </div>
    {secretOnce?<div>
      <CopyField label="Forwarding address" value={secretOnce.address} hint="Forward your support mailbox here (keep a copy in the mailbox), then use Verification ticket on its card."/>
      <CopyField label="Inbound webhook address" value={secretOnce.webhook} hint="For your inbound mail provider. Signed with the secret below."/>
      <div className="webhook-secret" role="status"><strong>Signing secret — shown only now</strong><code>{secretOnce.secret}</code>
        <span>Stored securely; never shown again.</span>
        <span className="cx-setup-row-actions"><button type="button" onClick={()=>void navigator.clipboard?.writeText(secretOnce.secret)}>Copy</button>
        <button type="button" onClick={()=>setSecretOnce(null)}>I have stored it</button></span></div>
    </div>:null}
  </div>
}

export default function ChannelPlatformSection({departments}:{departments:ChannelDepartment[]}){
  const [state,setState]=useState<PlatformState|null>(null)
  const {busy,run,setNotice,feedback}=useRunner()
  const reload=useCallback(async()=>{setState(await api<PlatformState>('/core/channel-platform'))},[])
  useEffect(()=>{void run(reload)},[reload,run])
  // OAuth return lands back here with ?connected= / ?channel_error=
  useEffect(()=>{
    const query=window.location.hash.split('?')[1]||''
    const params=new URLSearchParams(query)
    if(params.get('connected'))setNotice('Mailbox connected. Send a test message to me on its card to go live.')
    if(params.get('channel_error'))setNotice('That sign-in did not finish ('+params.get('channel_error')+'). Try Connect again.')
  },[setNotice])
  return<Section title="Connected channels" blurb="Connect email the updated way — Google or Microsoft sign-in, a forwarding address, or SendGrid. WhatsApp and Messenger connect below too; custom SMTP is Advanced, last. A connection is not live until its required tests pass.">
    {feedback}
    {state===null?<LoadingState label="Loading connections…"/>:<>
      {!state.secret_key_configured?<SetupNote>Secret storage is not switched on for this workspace yet, so tokens cannot be saved. Ask an administrator to switch it on.</SetupNote>:null}
      {state.items.filter(c=>!PANEL_OWNED_KINDS.includes(c.kind)).length===0?<EmptyState compact title="No Google, Microsoft or forwarding connection yet. Connect one below — SendGrid, WhatsApp, Messenger and SMTP (Advanced) have their own cards further down."/>:
        <ul className="cx-setup-list">{state.items.filter(c=>!PANEL_OWNED_KINDS.includes(c.kind)).map(c=>
          <ConnectionCard key={c.id} c={c} departments={departments} busy={busy} run={run} setNotice={setNotice} reload={reload}/>)}</ul>}
      {state.dead_letters.length?<div>
        <h4>Webhook messages that could not be filed ({state.dead_letters.length})</h4>
        <p>These provider messages failed filing after every retry and are waiting in the dead-letter queue. Replay tries to file one again; nothing is sent to customers by replaying.</p>
        <ul className="cx-setup-list">{state.dead_letters.map(letter=><li key={letter.id}>
          <strong>{KIND_LABEL[letter.provider]||letter.provider} webhook</strong>
          <span>{state.items.find(c=>c.id===letter.connection_id)?.identity||letter.connection_id}
            {' · '}{letter.attempts} attempt(s) · received {when(letter.created_at)}
            {letter.last_error?` · last failure: ${letter.last_error}`:''}</span>
          <span className="cx-setup-row-actions">
            <button type="button" disabled={busy} onClick={()=>void run(async()=>{
              const r=await api<{state:string}>(`/core/channel-platform/webhooks/${letter.id}/replay`,'POST',{})
              setNotice(r.state==='done'?'Replayed and filed. It is out of the dead-letter queue.'
                :r.state==='dead'?'Replay tried again but it still could not be filed; it is back in the dead-letter queue below.'
                :'Replay tried again but it still could not be filed; it is back in the automatic retry queue and will return to the list below only if every retry fails.')
              await reload()})}><RefreshCw size={14}/>Replay</button>
          </span>
        </li>)}</ul>
      </div>:null}
      <EmailConnectPanel departments={departments} state={state} reload={reload}/>
      {/* Each panel renders its own Section heading; no duplicate label here. */}
      {ChannelConnectPanels.map(panel=><panel.component key={panel.kind} departments={departments} onChanged={()=>void reload()}/>)}
    </>}
  </Section>
}
