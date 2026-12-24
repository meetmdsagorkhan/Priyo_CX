// Snooze a ticket until a time: it comes back open (and its owner is told), or closes then.
// The waking is done by the server's background work; this only sets the state and the time.
import {useState} from 'react'
import {AlarmClock} from 'lucide-react'
import {isSnoozeState,pendingTimeLabel,snoozePresets,toIsoFromLocalInput} from './snooze'
import {formatDateTime,getDisplayTimezone,isoToWallInput} from './datetime'

type State={id:number;name:string}
function localInputValue(at:Date){return isoToWallInput(at)}

export default function SnoozeControl({states,stateId,pendingTime,canWrite,busy,onSnooze,onWake}:{states:State[];stateId:number;pendingTime:string|null|undefined;canWrite:boolean;busy:boolean;onSnooze:(stateId:number,iso:string)=>Promise<void>;onWake:()=>Promise<void>}){
 const reminder=states.find(s=>s.name==='pending reminder')
 const close=states.find(s=>s.name==='pending close')
 const current=states.find(s=>s.id===stateId)
 const snoozed=isSnoozeState(current?.name)
 const plainPending=current?.name==='pending'
 const [then,setThen]=useState<'open'|'close'>('open')
 const [custom,setCustom]=useState('')
 const [preset,setPreset]=useState('')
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
 return<>{plainPending&&<div className="property-owner snooze-state" role="status"><span>Pending</span><strong>Waiting on the customer — no wake-up time is set.</strong></div>}<details className="owner-reassign snooze-picker">
  <summary><AlarmClock size={13} aria-hidden="true"/> Snooze</summary>
  <div className="snooze-presets">{snoozePresets(new Date()).map(p=><button key={p.label} type="button" className={'desk-secondary'+(preset===p.label?' selected':'')} aria-pressed={preset===p.label} disabled={busy} onClick={()=>{setPreset(p.label);setCustom(localInputValue(p.at));setError('')}}>{p.label}<small>{formatDateTime(p.at)}</small></button>)}</div>
  <label>Until ({getDisplayTimezone()})<input type="datetime-local" lang="en-GB" value={custom} onChange={e=>{setCustom(e.target.value);setPreset('')}}/></label>
  {custom&&<p className="snooze-chosen" role="status">Comes back {formatDateTime(toIsoFromLocalInput(custom),{labelled:true})}. You can undo with Wake now after snoozing.</p>}
  {close&&<fieldset className="snooze-then"><legend>Then</legend>
   <label><input type="radio" name="snooze-then" checked={then==='open'} onChange={()=>setThen('open')}/> Bring it back open and tell the owner</label>
   <label><input type="radio" name="snooze-then" checked={then==='close'} onChange={()=>setThen('close')}/> Close it if nobody wrote</label>
  </fieldset>}
  <button type="button" className="desk-primary" disabled={busy||!custom} onClick={()=>void go(toIsoFromLocalInput(custom))}>Snooze until this time</button>
  {error&&<p className="desk-error" role="alert">{error}</p>}
 </details></>
}
