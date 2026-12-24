import {formatDateTime} from './datetime'
// Round 2.9 — Setup › Developer space › Webhooks: subscriptions that Priyo really sends (by the worker) when
// Setup › Channels › Advanced › Webhooks is on. Signing secret shown once; delivery log with "Send again" for
// failed or uncertain deliveries. Queued is never shown as delivered.
import {useCallback,useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Copy,Plus,RefreshCw,Send,Trash2} from 'lucide-react'
import {api} from './types'
import {Field,setupDelete} from './SetupShared'
import {deliveryText,draftPayload,draftProblem,emptyDraft,eventLabel} from './webhookHelpers'
import type {Delivery,Draft,Subscription,SubscriptionList} from './webhookHelpers'

export default function WebhooksAdmin({groupId,canManage}:{groupId:number;canManage:boolean}){
 const [list,setList]=useState<SubscriptionList|null>(null);const [error,setError]=useState('');const [notice,setNotice]=useState('')
 const [draft,setDraft]=useState<Draft|null>(null);const [editing,setEditing]=useState<string|null>(null);const [busy,setBusy]=useState(false)
 const [secret,setSecret]=useState<{name:string;value:string}|null>(null);const [open,setOpen]=useState<string|null>(null)
 const [log,setLog]=useState<Delivery[]|null>(null);const [logError,setLogError]=useState('')
 const load=useCallback(async()=>{try{setList(await api<SubscriptionList>(`/desk/setup/dev/webhooks/subscriptions?group_id=${groupId}`));setError('')}catch(e){setError((e as Error).message)}},[groupId])
 useEffect(()=>{setList(null);void load()},[load])
 const loadLog=useCallback(async(id:string)=>{setLogError('');try{setLog((await api<{items:Delivery[]}>(`/desk/setup/dev/webhooks/subscriptions/${id}/deliveries?group_id=${groupId}`)).items)}catch(e){setLogError((e as Error).message)}},[groupId])
 useEffect(()=>{if(!open)return;setLog(null);void loadLog(open);const t=setInterval(()=>void loadLog(open),5000);return()=>clearInterval(t)},[open,loadLog])

 async function run(what:()=>Promise<void>){setBusy(true);setError('');setNotice('');try{await what()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 const save=()=>run(async()=>{
  if(!draft)return
  if(editing){await api(`/desk/setup/dev/webhooks/subscriptions/${editing}`,'PUT',draftPayload(groupId,draft));setNotice('Subscription saved.')}
  else{const made=await api<Subscription&{signing_secret:string|null}>('/desk/setup/dev/webhooks/subscriptions','POST',draftPayload(groupId,draft))
   if(made.signing_secret)setSecret({name:made.data.name,value:made.signing_secret});setNotice('Subscription created.')}
  setDraft(null);setEditing(null);await load()})
 const ping=(s:Subscription)=>run(async()=>{const r=await api<{test:string;note:string}>(`/desk/setup/dev/webhooks/subscriptions/${s.id}/test`,'POST',{group_id:groupId})
  if(r.test==='queued'){setNotice(r.note);setOpen(s.id);void loadLog(s.id)}else setError(r.note)})
 const newSecret=(s:Subscription)=>run(async()=>{if(!window.confirm(`Make a new signing secret for "${s.data.name}"? The old one stops working at once.`))return
  const r=await api<{signing_secret:string}>(`/desk/setup/dev/webhooks/subscriptions/${s.id}/secret`,'POST',{group_id:groupId});setSecret({name:s.data.name,value:r.signing_secret});await load()})
 const remove=(s:Subscription)=>run(async()=>{if(!window.confirm(`Delete "${s.data.name}"? Nothing more is sent to it.`))return
  await setupDelete(`/desk/setup/dev/webhooks/subscriptions/${s.id}/delete`,groupId);setNotice('Subscription removed (kept in the recycle bin).');await load()})
 const resend=(d:Delivery)=>run(async()=>{await api(`/desk/setup/dev/webhooks/deliveries/${d.id}/resend`,'POST',{group_id:groupId});setNotice('Queued again with the same delivery id.');if(open)await loadLog(open)})

 if(error&&!list)return<p className="cx-setup-error" role="alert">{error} <button type="button" className="desk-secondary" onClick={()=>void load()}>Try again</button></p>
 if(!list)return<LoadingState>Loading webhooks…</LoadingState>
 const sent=new Set(list.sent_events)
 return<div className="webhooks-admin">
  {!list.local_core?<p className="cx-setup-note">Webhooks are sent only by Priyo's own core; this server uses Zammad, so nothing is sent.</p>
   :!list.switched_on?<p className="cx-setup-note">Webhooks are switched off for the helpdesk: nothing is queued or sent. An administrator turns them on in Setup › Channels › Advanced › Webhooks.</p>:null}
  {!list.secret_key_configured?<p className="cx-setup-error">The server has no core secret key, so subscriptions cannot get a signing secret and nothing can be sent.</p>:null}
  {error?<p className="cx-setup-error" role="alert">{error}</p>:null}
  {notice?<p className="cx-setup-notice" role="status">{notice}</p>:null}
  {secret?<div className="webhook-secret" role="status"><strong>Signing secret for “{secret.name}” — shown only now</strong>
   <code>{secret.value}</code>
   <span>Store it in the receiving system. Each request carries <code>X-Priyo-Signature: sha256=HMAC(secret, timestamp + "." + body)</code> and <code>X-Priyo-Timestamp</code>; drop duplicates by <code>X-Priyo-Delivery</code>.</span>
   <span className="cx-setup-row-actions"><button type="button" className="desk-secondary" onClick={()=>void navigator.clipboard?.writeText(secret.value)}><Copy size={14}/> Copy</button><button type="button" className="desk-secondary" onClick={()=>setSecret(null)}>I have stored it</button></span></div>:null}
  {list.items.length===0?<EmptyState compact title="No outgoing webhooks yet."/>:<ul className="cx-setup-list webhook-list">{list.items.map(s=><li key={s.id}>
   <div className="webhook-head"><strong>{s.data.name}</strong><span className="webhook-state" data-on={s.data.active&&list.switched_on?'yes':'no'}>{!s.data.active?'Off':list.switched_on?'On':'On, but webhooks are switched off'}</span>
    <span className="webhook-url">{s.data.url}</span>
    <span className="webhook-events">{s.data.events.map(eventLabel).join(' · ')}{s.data.include_text?' · with text and contact details':''}{s.data.has_secret?'':' · no signing secret yet'}</span></div>
   <span className="cx-setup-row-actions">
    <button type="button" className="desk-secondary" disabled={!canManage||busy} onClick={()=>void ping(s)}><Send size={14}/> Send test ping</button>
    <button type="button" className="desk-secondary" aria-expanded={open===s.id} onClick={()=>setOpen(o=>o===s.id?null:s.id)}>Delivery log</button>
    <button type="button" className="desk-secondary" disabled={!canManage||busy} onClick={()=>{setEditing(s.id);setDraft({name:s.data.name,url:s.data.url,events:s.data.events,active:s.data.active,include_text:!!s.data.include_text})}}>Edit</button>
    <button type="button" className="desk-secondary" disabled={!canManage||busy||!list.secret_key_configured} onClick={()=>void newSecret(s)}><RefreshCw size={14}/> {s.data.has_secret?'New secret':'Make secret'}</button>
    <button type="button" className="desk-icon" disabled={!canManage||busy} onClick={()=>void remove(s)} aria-label={`Delete ${s.data.name}`} title={`Delete ${s.data.name}`}><Trash2 size={14}/></button></span>
   {open===s.id?<div className="webhook-log">{logError?<p className="cx-setup-error" role="alert">{logError}</p>:log===null?<LoadingState>Reading the delivery log…</LoadingState>:log.length===0?<EmptyState compact>Nothing sent to this address in the last 14 days.</EmptyState>:
    <table className="customer-table"><thead><tr><th scope="col">When</th><th scope="col">Event</th><th scope="col">Result</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
     <tbody>{log.map(d=><tr key={d.id} data-status={d.status}><td>{d.last_try_at||d.created_at?formatDateTime(d.last_try_at||d.created_at!,{labelled:true}):'—'}</td><td>{eventLabel(d.event)}{d.ticket_id?<> · <a href={'#tickets?ticket='+d.ticket_id}>ticket</a></>:null}</td><td>{deliveryText(d)}</td>
      <td>{(d.status==='failed'||d.status==='uncertain')&&canManage?<button type="button" className="desk-secondary" disabled={busy} onClick={()=>void resend(d)}>Send again</button>:null}</td></tr>)}</tbody></table>}</div>:null}
  </li>)}</ul>}
  {draft?<form className="cx-setup-form webhook-form" onSubmit={e=>{e.preventDefault();if(!draftProblem(draft))void save()}}>
   <h4>{editing?'Edit subscription':'New subscription'}</h4>
   <Field label="Name"><input value={draft.name} onChange={e=>setDraft({...draft,name:e.target.value})} maxLength={80}/></Field>
   <Field label="Address" hint="https:// only; never a private or local network address"><input value={draft.url} onChange={e=>setDraft({...draft,url:e.target.value})} maxLength={500} inputMode="url"/></Field>
   <fieldset className="webhook-event-choice"><legend>Send when</legend>{list.events.map(ev=><label key={ev}><input type="checkbox" checked={draft.events.includes(ev)} disabled={!sent.has(ev)&&!draft.events.includes(ev)}
    onChange={e=>setDraft({...draft,events:e.target.checked?[...draft.events,ev]:draft.events.filter(x=>x!==ev)})}/> {eventLabel(ev)}{sent.has(ev)?null:<small> — not sent yet</small>}</label>)}</fieldset>
   <label className="hq-check"><input type="checkbox" checked={draft.include_text} onChange={e=>setDraft({...draft,include_text:e.target.checked})}/> Include message text and customer contact details (otherwise only ids)</label>
   <label className="hq-check"><input type="checkbox" checked={draft.active} onChange={e=>setDraft({...draft,active:e.target.checked})}/> Subscription on</label>
   {draftProblem(draft)?<p className="cx-setup-meta">{draftProblem(draft)}</p>:null}
   <span className="cx-setup-row-actions"><button className="cx-setup-primary" type="submit" disabled={busy||!!draftProblem(draft)}>{busy?'Saving…':editing?'Save subscription':'Create subscription'}</button>
    <button type="button" className="desk-secondary" disabled={busy} onClick={()=>{setDraft(null);setEditing(null)}}>Cancel</button></span>
  </form>:canManage?<button type="button" className="cx-setup-primary" onClick={()=>{setEditing(null);setDraft(emptyDraft())}}><Plus size={14}/> New subscription</button>:null}
 </div>
}
