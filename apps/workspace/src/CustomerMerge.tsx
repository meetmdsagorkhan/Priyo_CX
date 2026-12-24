// Merge a duplicate customer into another (managers, Priyo's own core). The customer shown is the one merged away;
// the one picked here is kept. The server moves tickets and messenger identities, fills the kept customer's empty
// fields and keeps the stricter privacy choices. A merge cannot be undone, so it is confirmed first, and a lost
// answer is reported as unconfirmed (the same request id is sent again, so a retry never merges twice).
import {useEffect,useRef,useState} from 'react'
import {EmptyState} from './States'
import {GitMerge,LoaderCircle} from 'lucide-react'
import {api} from './types'
import type {Customer} from './deskTypes'
import {isUncertainWriteError} from './adminValidation'

export type DuplicateSuggestion={id:number;name:string;email:string|null;phone:string|null;tickets:number;reasons:('phone'|'email'|'name')[]}
const REASON:Record<string,string>={phone:'same phone number',email:'same email address',name:'same name'}
export const reasonText=(reasons:string[])=>reasons.map(r=>REASON[r]||r).join(', ')

export type MergeOutcome={source_id:number;target_id:number;tickets_moved:number;messenger_identities_moved:number;fields_filled:string[];sign_in_moved:boolean;duplicate?:boolean}

export function mergeSummary(o:MergeOutcome,keptName:string):string{
 const parts=[`${o.tickets_moved} ticket${o.tickets_moved===1?'':'s'}`]
 if(o.messenger_identities_moved)parts.push(`${o.messenger_identities_moved} messenger contact${o.messenger_identities_moved===1?'':'s'}`)
 const filled=o.fields_filled.length?` Filled in: ${o.fields_filled.join(', ')}.`:''
 return `Merged into ${keptName}: moved ${parts.join(' and ')}.${filled}${o.sign_in_moved?' Portal sign-in moved too.':''}`
}

export default function CustomerMerge({customer,onMerged,onClose}:{customer:{id:number;name:string;email:string|null};onMerged:(keptId:number,message:string)=>void;onClose:()=>void}){
 const [query,setQuery]=useState('');const [hits,setHits]=useState<Customer[]>([]);const [searching,setSearching]=useState(false)
 const [kept,setKept]=useState<Customer|null>(null);const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [uncertain,setUncertain]=useState(false)
 const requestId=useRef(crypto.randomUUID())
 const [suggested,setSuggested]=useState<DuplicateSuggestion[]|null>(null)
 useEffect(()=>{let current=true;api<{items:DuplicateSuggestion[]}>(`/desk/customers/${customer.id}/duplicates`).then(d=>{if(current)setSuggested(d.items)}).catch(()=>{if(current)setSuggested([])});return()=>{current=false}},[customer.id])
 useEffect(()=>{let current=true;setHits([]);if(query.trim().length<2||kept)return;setSearching(true)
  const timer=setTimeout(()=>api<{items:Customer[]}>('/desk/customers?q='+encodeURIComponent(query.trim())).then(d=>{if(current)setHits(d.items.filter(c=>c.id!==customer.id).slice(0,8))}).catch(e=>{if(current)setError((e as Error).message)}).finally(()=>{if(current)setSearching(false)}),250)
  return()=>{current=false;clearTimeout(timer)}},[query,kept,customer.id])
 async function merge(){if(!kept||busy)return;setBusy(true);setError('')
  try{const o=await api<MergeOutcome>(`/desk/customers/${customer.id}/merge`,'POST',{into:kept.id,request_id:requestId.current});setUncertain(false);onMerged(kept.id,mergeSummary(o,kept.name))}
  catch(e){if(isUncertainWriteError(e)){setUncertain(true);setError('The merge was not confirmed. Try again: the same request is sent, so nothing is merged twice.')}else setError((e as Error).message)}
  finally{setBusy(false)}}
 return <section className="customer-merge" aria-label="Merge this customer into another">
  <h3><GitMerge size={16}/> Merge {customer.name} into another customer</h3>
  <p>Use this when the same person came in twice, for example once by email and once on WhatsApp. {customer.name} becomes inactive; their tickets and messenger contacts move to the customer you keep.</p>
  {!kept?<>
   {suggested===null?<p role="status"><LoaderCircle size={14} className="spin"/> Looking for possible duplicates…</p>:suggested.length?<div className="customer-merge-suggested"><h4>Possible duplicates</h4><ul>{suggested.map(c=><li key={c.id}><button type="button" onClick={()=>setKept({id:c.id,name:c.name,email:c.email??'',phone:c.phone??'',organization_id:null})}><strong>{c.name}</strong><small>{[c.email,c.phone].filter(Boolean).join(' · ')||'No email or phone'} · {c.tickets} ticket{c.tickets===1?'':'s'} · {reasonText(c.reasons)}</small></button></li>)}</ul></div>:<EmptyState compact>No likely duplicates found. Search for the customer to keep instead.</EmptyState>}
   <label>Customer to keep<input type="search" value={query} placeholder="Search name, email or phone…" onChange={e=>setQuery(e.target.value)}/></label>
   {searching&&<p role="status"><LoaderCircle size={14} className="spin"/> Searching…</p>}
   {!searching&&query.trim().length>=2&&hits.length===0&&!error&&<EmptyState compact>No other customer matches.</EmptyState>}
   <ul>{hits.map(c=><li key={c.id}><button type="button" onClick={()=>setKept(c)}><strong>{c.name}</strong><small>{[c.email,c.phone].filter(Boolean).join(' · ')||'No email or phone'}</small></button></li>)}</ul>
  </>:<div className="customer-merge-confirm" role="alert">
   <p><strong>Merge {customer.name}{customer.email?` (${customer.email})`:''} into {kept.name}{kept.email?` (${kept.email})`:''}?</strong></p>
   <ul>
    <li>All tickets of {customer.name} move to {kept.name}. Replies on those tickets then go to {kept.name}{kept.email?` at ${kept.email}`:''}.</li>
    <li>Email from {customer.email||'their old address'} keeps arriving under {kept.name}.</li>
    <li>Privacy choices: the stricter one is kept, so nobody is subscribed again.</li>
    <li>This cannot be undone.</li>
   </ul>
   <button type="button" className="desk-primary" disabled={busy} onClick={()=>void merge()}>{busy?'Merging…':uncertain?'Check and merge again':'Merge customers'}</button> <button type="button" className="desk-secondary" disabled={busy} onClick={()=>{setKept(null);setError('')}}>Choose another</button>
  </div>}
  {error&&<p className="desk-error" role="alert">{error}</p>}
  <button type="button" className="desk-secondary" disabled={busy} onClick={onClose}>Cancel</button>
 </section>
}
