// Round 2.3 — labels on a customer (same spelling rules as ticket tags), with suggestions from labels in use.
import {useCallback,useEffect,useId,useState} from 'react'
import {LoadingState} from './States'
import {Tag,X} from 'lucide-react'
import {api} from './types'

export const MAX_LABELS=20

/** Lower-case, trimmed, single spaces; '' when it cannot be a label. Mirrors normalize_tag on the server. */
export function cleanLabel(value:string):string{
 const label=value.trim().toLowerCase().split(/\s+/).filter(Boolean).join(' ')
 return !label||label.length>40||/[,\u0000-\u001f\u007f]/.test(label)?'':label
}

/** The label list after adding typed text (comma-separated allowed); returns the list and any problem. */
export function addLabels(current:string[],typed:string):{labels:string[];problem:string}{
 const parts=typed.split(',').map(p=>p.trim()).filter(Boolean)
 const labels=[...current]
 for(const part of parts){
  const label=cleanLabel(part)
  if(!label)return {labels:current,problem:`“${part}” cannot be a label (at most 40 characters, no commas).`}
  if(!labels.includes(label))labels.push(label)
 }
 if(labels.length>MAX_LABELS)return {labels:current,problem:`Use at most ${MAX_LABELS} labels.`}
 return {labels,problem:''}
}

export default function CustomerLabels({customerId,canWrite}:{customerId:number;canWrite:boolean}){
 const [labels,setLabels]=useState<string[]|null>(null)
 const [known,setKnown]=useState<string[]>([])
 const [typed,setTyped]=useState('')
 const [error,setError]=useState('');const [busy,setBusy]=useState(false);const [uncertain,setUncertain]=useState(false)
 const listId=useId()
 const load=useCallback(async()=>{
  try{setLabels((await api<{labels:string[]}>(`/desk/customers/${customerId}/labels`)).labels);setError('')}
  catch(e){setError((e as Error).message||'Could not load labels.')}
 },[customerId])
 useEffect(()=>{setLabels(null);setUncertain(false);void load()},[load])
 useEffect(()=>{api<{items:{tag:string}[]}>('/desk/tags').then(r=>setKnown(r.items.map(i=>i.tag))).catch(()=>setKnown([]))},[])
 async function save(next:string[]){
  setBusy(true);setError('')
  try{setLabels((await api<{labels:string[]}>(`/desk/customers/${customerId}/labels`,'PUT',{labels:next})).labels);setTyped('')}
  catch(e){
   const message=(e as Error).message||''
   if(/network|fetch|timeout|50[234]/i.test(message)){setUncertain(true);setError('We could not confirm the change. Check the saved labels before trying again.')}
   else setError(message||'Labels not saved.')
  }finally{setBusy(false)}
 }
 function add(){const {labels:next,problem}=addLabels(labels||[],typed);if(problem){setError(problem);return}if(next.length!==(labels||[]).length)void save(next);else setTyped('')}
 return<section className="new-customer-intake cx-customer-labels" aria-label="Customer labels" aria-busy={busy||labels===null}>
  <header><div><h3><Tag size={15} aria-hidden="true"/> Labels</h3><p>Group customers, for example “vip” or “late payer”. The same labels are used on tickets.</p></div></header>
  {labels===null&&!error?<LoadingState label="Loading labels…"/>:null}
  {labels!==null?<div className="cx-label-chips">
   {labels.length===0?<span className="cx-setup-hint">No labels yet.</span>:labels.map(label=><span key={label} className="cx-label-chip"><a href={'#customers?label='+encodeURIComponent(label)}>{label}</a>
    {canWrite?<button type="button" disabled={busy||uncertain} aria-label={`Remove label ${label}`} onClick={()=>void save(labels.filter(l=>l!==label))}><X size={12}/></button>:null}</span>)}
  </div>:null}
  {canWrite&&labels!==null?<form className="cx-label-add" onSubmit={e=>{e.preventDefault();add()}}>
   <input aria-label="Add a label" list={listId} placeholder="Add a label…" maxLength={200} value={typed} disabled={busy||uncertain} onChange={e=>{setTyped(e.target.value);setError('')}}/>
   <datalist id={listId}>{known.filter(k=>!labels.includes(k)).map(k=><option key={k} value={k}/>)}</datalist>
   <button type="submit" className="desk-secondary" disabled={busy||uncertain||!typed.trim()}>{busy?'Saving…':'Add'}</button>
  </form>:null}
  {!canWrite?<p className="composer-channel-note" role="status">Read-only department access: labels need a writable support department.</p>:null}
  {error?<div className="desk-error" role="alert">{error}{uncertain||labels===null?<button type="button" onClick={()=>{setUncertain(false);void load()}}>{labels===null?'Retry':'Check saved labels'}</button>:null}</div>:null}
 </section>
}
