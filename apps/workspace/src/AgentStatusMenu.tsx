// Round 2.7 — my status in the top bar (Available / Busy / On a break / Offline; "Away" when set automatically),
// and the heartbeat that tells the helpdesk a Priyo tab is open and how long it has not been used.
import {useEffect,useRef,useState} from 'react'
import {Check} from 'lucide-react'
import {api} from './types'
import {HEARTBEAT_MS,STATUS_CHOICES,idleSeconds,statusLabel,statusTone} from './agentStatus'
import type {AgentStatus,StatusView} from './agentStatus'

export default function AgentStatusMenu(){
 const [view,setView]=useState<StatusView|null>(null);const [open,setOpen]=useState(false)
 const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [settings,setSettings]=useState<{routing:boolean;minutes:number}>({routing:false,minutes:0})
 const lastActivity=useRef(Date.now());const hiddenSince=useRef<number|null>(document.hidden?Date.now():null);const wrap=useRef<HTMLDivElement>(null)
 useEffect(()=>{let live=true
  api<StatusView&{routing_by_status:boolean;auto_away_minutes:number}>('/desk/me/status').then(r=>{if(live){setView(r);setSettings({routing:r.routing_by_status,minutes:r.auto_away_minutes})}}).catch(()=>{if(live)setView(null)})
  return()=>{live=false}},[])
 // Heartbeat: once a minute, and at once when the agent comes back to an idle tab.
 useEffect(()=>{
  let stopped=false
  const beat=()=>{if(stopped)return;const idle=idleSeconds(lastActivity.current,Date.now(),hiddenSince.current)
   api<StatusView&{changed:string|null}>('/desk/me/heartbeat','POST',{idle_seconds:idle}).then(r=>{if(!stopped)setView(r)}).catch(()=>{})}
  const used=()=>{const wasIdle=Date.now()-lastActivity.current>=HEARTBEAT_MS;lastActivity.current=Date.now();if(wasIdle)beat()}
  const visibility=()=>{if(document.hidden)hiddenSince.current=Date.now();else{hiddenSince.current=null;used()}}
  const events=['pointerdown','keydown','wheel','touchstart']
  events.forEach(e=>window.addEventListener(e,used,{passive:true}));document.addEventListener('visibilitychange',visibility)
  const timer=window.setInterval(beat,HEARTBEAT_MS);beat()
  return()=>{stopped=true;clearInterval(timer);events.forEach(e=>window.removeEventListener(e,used));document.removeEventListener('visibilitychange',visibility)}
 },[])
 useEffect(()=>{if(!open)return;const close=(e:MouseEvent)=>{if(!wrap.current?.contains(e.target as Node))setOpen(false)};const esc=(e:KeyboardEvent)=>{if(e.key==='Escape')setOpen(false)}
  document.addEventListener('mousedown',close);document.addEventListener('keydown',esc);return()=>{document.removeEventListener('mousedown',close);document.removeEventListener('keydown',esc)}},[open])
 async function choose(status:AgentStatus){
  setBusy(true);setError('')
  try{setView(await api<StatusView>('/desk/me/status','PUT',{status}));setOpen(false)}
  catch(e){setError((e as Error).message||'Your status was not changed.')}
  finally{setBusy(false)}
 }
 if(!view)return null
 const label=statusLabel(view)
 return<div className="hq-menu-wrap agent-status" ref={wrap}>
  <button type="button" className="agent-status-button" aria-haspopup="menu" aria-expanded={open} aria-label={'My status: '+label} onClick={()=>setOpen(o=>!o)}>
   <span className="agent-status-dot" data-tone={statusTone(view)} aria-hidden="true"/><span className="agent-status-label">{label}</span></button>
  {open&&<div className="hq-menu agent-status-menu" role="menu" aria-label="My status">
   <div className="hq-menu-head agent-status-head"><strong>My status</strong><span>{view.auto_away?'Set to Away because Priyo was not used for a while. Using it again brings you back.':settings.routing?'New tickets go only to Available agents.':'Shown to your team; website chats go only to Available agents.'}</span></div>
   {STATUS_CHOICES.map(c=><button key={c.value} type="button" role="menuitemradio" aria-checked={!view.auto_away&&view.status===c.value} disabled={busy} onClick={()=>void choose(c.value)}>
    <span className="agent-status-dot" data-tone={statusTone({status:c.value,auto_away:false})} aria-hidden="true"/><span><strong>{c.label}</strong><small>{c.hint}</small></span>{!view.auto_away&&view.status===c.value?<Check size={14} aria-hidden="true"/>:null}</button>)}
   {settings.minutes?<p className="agent-status-note">Away after {settings.minutes} idle minutes.</p>:null}
   {error?<p className="desk-error" role="alert">{error}</p>:null}
  </div>}
 </div>
}
