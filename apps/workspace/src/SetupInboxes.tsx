// Setup › Channels › Inbox settings (local core, administrators): for each mailbox and messenger connection,
// who gets its new conversations, automatic assignment in turn, a greeting, business hours and an away message.
// Everything starts switched off. Automatic messages are queued like replies: queued is not delivered.
import {useCallback,useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Clock,Inbox,Users} from 'lucide-react'
import {api} from './types'
import {Field,Section,SetupNote,Toggle} from './SetupShared'

type Slot={open:string;close:string}|null
export type InboxSettings={agents:number[];auto_assign:boolean;max_open:number;greeting_enabled:boolean;greeting:string;hours_enabled:boolean;timezone:string;hours:Record<string,Slot>;away_enabled:boolean;away_message:string}
type Agent={id:number;name:string;email:string}
type InboxRow={kind:'mail'|'channel';id:number;name:string;address:string;channel:string;label:string;group_id:number;group_name:string;active:boolean;sends:boolean;settings:InboxSettings;agents_available:Agent[]}

export const DAY_LABEL:Record<string,string>={mon:'Monday',tue:'Tuesday',wed:'Wednesday',thu:'Thursday',fri:'Friday',sat:'Saturday',sun:'Sunday'}
const CHANGED='priyo:channels-changed'
/** Mailboxes or messenger connections were (re)loaded: the inbox list refreshes itself. */
export function connectionsChanged(){window.dispatchEvent(new Event(CHANGED))}
const WEEK_ORDER=['sun','mon','tue','wed','thu','fri','sat']

/** One line for the list: what this inbox does on its own. */
export function inboxSummary(s:InboxSettings,agentCount:number):string{
 const parts:string[]=[]
 parts.push(s.auto_assign?`Assigns in turn to ${s.agents.length?s.agents.length:agentCount} agent${(s.agents.length||agentCount)===1?'':'s'}${s.max_open?` (at most ${s.max_open} open each)`:''}`:'No automatic assignment')
 if(s.greeting_enabled)parts.push('greeting on')
 if(s.hours_enabled)parts.push(s.away_enabled?'away message outside hours':'business hours set')
 return parts.join(' · ')
}

/** Client-side check matching the server's rules, so the administrator sees the reason before saving. */
export function inboxProblem(s:InboxSettings):string{
 if(s.greeting_enabled&&!s.greeting.trim())return 'Write the greeting, or switch it off.'
 if(s.away_enabled&&!s.away_message.trim())return 'Write the away message, or switch it off.'
 if(s.away_enabled&&!s.hours_enabled)return 'The away message needs business hours.'
 if(s.hours_enabled){
  const days=Object.values(s.hours).filter(Boolean) as {open:string;close:string}[]
  if(!days.length)return 'Business hours need at least one open day.'
  if(days.some(d=>d.open>=d.close))return 'Each day must close after it opens.'
 }
 if(s.max_open<0||s.max_open>500)return 'The open-ticket limit is a number from 0 (no limit) to 500.'
 return ''
}

function InboxEditor({row,timezones,busy,onSave,onCancel}:{row:InboxRow;timezones:string[];busy:boolean;onSave:(s:InboxSettings)=>void;onCancel:()=>void}){
 const [s,setS]=useState<InboxSettings>(row.settings)
 const set=<K extends keyof InboxSettings>(k:K,v:InboxSettings[K])=>setS(x=>({...x,[k]:v}))
 const problem=inboxProblem(s)
 const toggleAgent=(id:number,on:boolean)=>set('agents',on?[...s.agents,id].sort((a,b)=>a-b):s.agents.filter(a=>a!==id))
 const setDay=(day:string,slot:Slot)=>set('hours',{...s.hours,[day]:slot})
 const listId='inbox-tz-'+row.kind+'-'+row.id
 return<form className="cx-setup-form cx-inbox-editor" onSubmit={e=>{e.preventDefault();if(!problem)onSave(s)}}>
  <h4>Settings for {row.name} <small>{row.label} · {row.group_name}</small></h4>
  <fieldset><legend><Users size={14} aria-hidden="true"/> Assignment</legend>
   <Toggle checked={s.auto_assign} onChange={v=>set('auto_assign',v)} label="Give each new conversation to the next agent in turn"/>
   <p className="cx-setup-hint">Department routing rules are tried first. Agents on leave or marked unavailable are skipped. When nobody can take it, the conversation stays unassigned.</p>
   <Field label="Agents for this inbox" hint="None ticked: everyone who can own tickets in the department.">
    {row.agents_available.length===0?<span className="cx-setup-hint">Nobody can own tickets in {row.group_name} yet.</span>:
     <span className="cx-inbox-agents">{row.agents_available.map(a=><label key={a.id}><input type="checkbox" checked={s.agents.includes(a.id)} onChange={e=>toggleAgent(a.id,e.target.checked)}/>{a.name}</label>)}</span>}
   </Field>
   <Field label="Most open tickets per agent" hint="0 means no limit."><input type="number" min={0} max={500} value={s.max_open} onChange={e=>set('max_open',Math.max(0,Number(e.target.value)||0))}/></Field>
  </fieldset>
  <fieldset><legend><Inbox size={14} aria-hidden="true"/> Greeting</legend>
   {!row.sends?<SetupNote>This mailbox is import-only: it never sends, so no greeting or away message goes out.</SetupNote>:null}
   <Toggle checked={s.greeting_enabled} onChange={v=>set('greeting_enabled',v)} label="Answer a new conversation automatically"/>
   <Field label="Greeting" hint={'Placeholders: {customer_name} {number} {title} {product_name}.'+(row.kind==='mail'?' Replaces the helpdesk acknowledgement for this mailbox.':'')}>
    <textarea rows={3} maxLength={2000} value={s.greeting} onChange={e=>set('greeting',e.target.value)}/></Field>
  </fieldset>
  <fieldset><legend><Clock size={14} aria-hidden="true"/> Business hours</legend>
   <Toggle checked={s.hours_enabled} onChange={v=>set('hours_enabled',v)} label="This inbox has business hours"/>
   <Field label="Time zone"><input list={listId} value={s.timezone} onChange={e=>set('timezone',e.target.value)}/><datalist id={listId}>{timezones.map(t=><option key={t} value={t}/>)}</datalist></Field>
   <table className="cx-inbox-hours"><thead><tr><th scope="col">Day</th><th scope="col">Open</th><th scope="col">From</th><th scope="col">Until</th></tr></thead><tbody>
    {WEEK_ORDER.map(day=>{const slot=s.hours[day];return<tr key={day}><th scope="row">{DAY_LABEL[day]}</th>
     <td><input type="checkbox" aria-label={DAY_LABEL[day]+' open'} checked={!!slot} onChange={e=>setDay(day,e.target.checked?{open:'09:00',close:'18:00'}:null)}/></td>
     <td><input type="time" aria-label={DAY_LABEL[day]+' opens at'} disabled={!slot} value={slot?.open??''} onChange={e=>slot&&setDay(day,{...slot,open:e.target.value})}/></td>
     <td><input type="time" aria-label={DAY_LABEL[day]+' closes at'} disabled={!slot} value={slot?.close??''} onChange={e=>slot&&setDay(day,{...slot,close:e.target.value})}/></td></tr>})}
   </tbody></table>
   <Toggle checked={s.away_enabled} onChange={v=>set('away_enabled',v)} label="Outside these hours, send the away message instead of the greeting"/>
   <Field label="Away message" hint="Placeholders as for the greeting."><textarea rows={3} maxLength={2000} value={s.away_message} onChange={e=>set('away_message',e.target.value)}/></Field>
  </fieldset>
  {problem?<p className="cx-setup-error" role="alert">{problem}</p>:null}
  <div className="cx-setup-row-actions"><button className="cx-setup-primary" type="submit" disabled={busy||!!problem}>{busy?'Saving…':'Save inbox settings'}</button><button type="button" onClick={onCancel}>Cancel</button></div>
 </form>
}

export default function InboxSettingsSection(){
 const [items,setItems]=useState<InboxRow[]|null>(null);const [timezones,setTimezones]=useState<string[]>([])
 const [editing,setEditing]=useState<string|null>(null)
 const [error,setError]=useState('');const [notice,setNotice]=useState('');const [busy,setBusy]=useState(false)
 const load=useCallback(async()=>{const r=await api<{items:InboxRow[];timezones:string[]}>('/core/inboxes');setItems(r.items);setTimezones(r.timezones)},[])
 useEffect(()=>{
  let timer=0
  const refresh=()=>load().catch(e=>setError((e as Error).message||'Could not load the inboxes.'))
  const later=()=>{clearTimeout(timer);timer=window.setTimeout(()=>void refresh(),300)}
  void refresh();window.addEventListener(CHANGED,later)
  return()=>{clearTimeout(timer);window.removeEventListener(CHANGED,later)}
 },[load])
 async function save(row:InboxRow,s:InboxSettings){
  setBusy(true);setError('');setNotice('')
  try{await api(`/core/inboxes/${row.kind}/${row.id}`,'PUT',{settings:s});setNotice(`Settings for ${row.name} saved.`);setEditing(null);await load()}
  catch(e){setError((e as Error).message||'Not saved. Check the settings and try again.')}
  finally{setBusy(false)}
 }
 const key=(r:InboxRow)=>r.kind+':'+r.id
 const open=items?.find(r=>key(r)===editing)
 return<Section title="Inbox settings" blurb="For each mailbox and messenger connection: who gets its new conversations, a greeting, business hours and an away message. All switched off until you turn them on.">
  {error?<p className="cx-setup-error" role="alert">{error}</p>:null}{notice?<p className="cx-setup-notice" role="status">{notice}</p>:null}
  {items===null?(error?null:<LoadingState label="Loading inboxes…"/>):items.length===0?<EmptyState compact title="No mailbox or messenger connection yet. Add one above first."/>:
   <ul className="cx-setup-list">{items.map(r=><li key={key(r)}>
    <strong>{r.name} <small>{r.label}</small></strong>
    <span>{r.group_name} · {inboxSummary(r.settings,r.agents_available.length)}</span>
    <span className="cx-setup-row-actions"><button type="button" disabled={busy} aria-expanded={editing===key(r)} onClick={()=>setEditing(editing===key(r)?null:key(r))}>{editing===key(r)?'Close':'Edit settings'}</button></span>
   </li>)}</ul>}
  {open?<InboxEditor key={editing!} row={open} timezones={timezones} busy={busy} onSave={s=>void save(open,s)} onCancel={()=>setEditing(null)}/>:null}
 </Section>
}
