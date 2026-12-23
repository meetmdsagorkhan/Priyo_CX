// Snooze a ticket until a time: it comes back open (and its owner is told), or closes then.
// The waking is done by the server's background work; this only sets the state and the time.
import {useState} from 'react'
import {AlarmClock} from 'lucide-react'
import {pendingTimeLabel,snoozePresets,toIsoFromLocalInput} from './snooze'

type State={id:number;name:string}

export default function SnoozeControl({states,stateId,pendingTime,canWrite,busy,onSnooze,onWake}:{states:State[];stateId:number;pendingTime:string|null|undefined;canWrite:boolean;busy:boolean;onSnooze:(stateId:number,iso:string)=>Promise<void>;onWake:()=>Promise<void>}){
 const reminder=states.find(s=>s.name==='pending reminder')
 const close=states.find(s=>s.name==='pending close')
 const current=states.find(s=>s.id===stateId)
 const snoozed=!!current&&current.name.startsWith('pending')
 const [then,setThen]=useState<'open'|'close'>('open')
 const [custom,setCustom]=useState('')
 const [error,setError]=useState('')
 if(!reminder)return null
 const target=then==='close'&&close?close.id:reminder.id
 async function go(iso:string|null){setError('');if(!iso){setError('Choose a date and time.');return}if(new Date(iso).getTime()<=Date.now()){setError('Choose a time in the future.');return}await onSnooze(target,iso)}
 if(snoozed)return<div className="property-owner snooze-state" role="status">
  <span><AlarmClock size={13} aria-hidden="true"/> Snoozed</span>
  <strong>{pendingTimeLabel(pendingTime)} · then {current!.name==='pending close'?'closes':'comes back open'}</strong>
  {canWrite&&<div className="owner-actions"><button type="button" className="desk-secondary" disabled={busy} onClick={()=>void onWake()}>Wake now</button></div>}
 </div>
 if(!canWrite)return null
 return<details className="owner-reassign snooze-picker">
  <summary><AlarmClock size={13} aria-hidden="true"/> Snooze</summary>
  <div className="snooze-presets">{snoozePresets(new Date()).map(p=><button key={p.label} type="button" className="desk-secondary" disabled={busy} onClick={()=>void go(p.at.toISOString())}>{p.label}<small>{p.at.toLocaleString([], {weekday:'short',hour:'2-digit',minute:'2-digit'})}</small></button>)}</div>
  <label>Until<input type="datetime-local" value={custom} onChange={e=>setCustom(e.target.value)}/></label>
  {close&&<fieldset className="snooze-then"><legend>Then</legend>
   <label><input type="radio" name="snooze-then" checked={then==='open'} onChange={()=>setThen('open')}/> Bring it back open and tell the owner</label>
   <label><input type="radio" name="snooze-then" checked={then==='close'} onChange={()=>setThen('close')}/> Close it if nobody wrote</label>
  </fieldset>}
  <button type="button" className="desk-primary" disabled={busy||!custom} onClick={()=>void go(toIsoFromLocalInput(custom))}>Snooze until this time</button>
  {error&&<p className="desk-error" role="alert">{error}</p>}
 </details>
}
