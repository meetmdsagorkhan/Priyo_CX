import {formatDateTime} from './datetime'
// Round 2.9 — Setup › Personal › API tokens: personal tokens for Priyo's API (/priyo/cx/api/v1/…), shown once.
// A token acts as its owner, but only within its scopes (read / write / admin, least privilege —
// read-only by default) and until its optional expiry. Administrators also see and revoke everyone's
// tokens, and only they can grant the admin scope. Revoke asks in-app (never a browser confirm, which
// some browsers suppress), then confirms with a notice; the server deletes the token at once.
import {useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Copy,KeyRound} from 'lucide-react'
import {api} from './types'
import {Section} from './SetupShared'

type Token={id:string;name:string;created_at:string|null;last_used_at:string|null;user_id:number;user_name:string;scopes?:string[];expires_at?:string|null;expired?:boolean}
type TokenList={items:Token[];others:Token[];can_manage_all:boolean;max:number}

const when=(v:string|null|undefined)=>v?formatDateTime(v,{labelled:true}):'never'
const SCOPE_LABELS:Record<string,string>={read:'Read only',write:'Read and write',admin:'Admin'}
const scopeText=(t:Token)=>t.scopes?.length?t.scopes.map(s=>SCOPE_LABELS[s]||s).join(', '):'Read and write'

export default function ApiTokens(){
 const [list,setList]=useState<TokenList|null>(null);const [hidden,setHidden]=useState(false);const [error,setError]=useState('')
 const [name,setName]=useState('');const [busy,setBusy]=useState(false);const [shown,setShown]=useState<{name:string;token:string}|null>(null)
 const [scope,setScope]=useState('read');const [expiry,setExpiry]=useState('90');const [notice,setNotice]=useState('')
 const [confirming,setConfirming]=useState<Token|null>(null)
 async function load(){try{setList(await api<TokenList>('/desk/me/api-tokens'));setError('')}catch(e){const err=e as Error&{status?:number};if(err.status===404)setHidden(true);else setError(err.message)}}
 useEffect(()=>{void load()},[])
 // R-3: Esc closes the revoke confirm, like every other dialog.
 useEffect(()=>{if(!confirming)return;const onKey=(e:KeyboardEvent)=>{if(e.key==='Escape')setConfirming(null)};window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey)},[confirming])
 async function create(){setBusy(true);setError('');setNotice('');try{const scopes=scope==='read'?['read']:scope==='write'?['read','write']:['read','write','admin'];const r=await api<Token&{token:string}>('/desk/me/api-tokens','POST',{name:name.trim(),scopes,expires_in_days:expiry?Number(expiry):null});setShown({name:r.name,token:r.token});setName('');setNotice(`Token “${r.name}” made (${scopeText(r)}${r.expires_at?`, expires ${when(r.expires_at)}`:''}).`);await load()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 async function revoke(t:Token){
  setBusy(true);setError('');setNotice('')
  try{await api(`/desk/me/api-tokens/${t.id}/revoke`,'POST',{});setConfirming(null);await load();setNotice(`Token “${t.name}” revoked. Anything using it has stopped working.`)}
  catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 if(hidden)return null
 const table=(rows:Token[],owner:boolean)=><table className="customer-table"><thead><tr><th scope="col">Name</th>{owner?<th scope="col">Person</th>:null}<th scope="col">Scope</th><th scope="col">Expires</th><th scope="col">Made</th><th scope="col">Last used</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
  <tbody>{rows.map(t=><tr key={t.id}><th scope="row">{t.name}{t.expired?' (expired)':''}</th>{owner?<td>{t.user_name}</td>:null}<td>{scopeText(t)}</td><td>{t.expires_at?when(t.expires_at):'Never'}</td><td>{when(t.created_at)}</td><td>{when(t.last_used_at)}</td><td><button type="button" className="desk-secondary" disabled={busy} onClick={()=>setConfirming(t)}>Revoke</button></td></tr>)}</tbody></table>
 return<Section title="API tokens" blurb="For your own scripts and other systems. A token signs in as you on Priyo's API at /priyo/cx/api/v1/ (header Authorization: Token token=…), but only with the scope you give it and until it expires. It is shown once; keep it like a password.">
  {error?<p className="cx-setup-error" role="alert">{error}</p>:null}
  {notice?<p className="cx-setup-notice" role="status">{notice}</p>:null}
  {confirming?<div className="cx-setup-notice" role="alertdialog" aria-label={`Revoke token ${confirming.name}`}>
   <p>Revoke “{confirming.name}”{confirming.user_name&&list?.can_manage_all?` of ${confirming.user_name}`:''}? Anything using it stops working at once. This is recorded in the audit log.</p>
   <span className="cx-setup-row-actions"><button type="button" className="desk-primary" disabled={busy} onClick={()=>void revoke(confirming)}>{busy?'Revoking…':'Yes, revoke it'}</button><button type="button" className="desk-secondary" disabled={busy} onClick={()=>setConfirming(null)}>Keep token</button></span>
  </div>:null}
  {shown?<div className="webhook-secret" role="status"><strong>Token “{shown.name}” — shown only now</strong><code>{shown.token}</code>
   <span className="cx-setup-row-actions"><button type="button" className="desk-secondary" onClick={()=>void navigator.clipboard?.writeText(shown.token)}><Copy size={14}/> Copy</button><button type="button" className="desk-secondary" onClick={()=>setShown(null)}>I have stored it</button></span></div>:null}
  {!list&&!error?<LoadingState>Loading your tokens…</LoadingState>:null}
  {list?<>
   {list.items.length?table(list.items,false):<EmptyState compact>You have no API tokens.</EmptyState>}
   <form className="cx-setup-form" onSubmit={e=>{e.preventDefault();if(name.trim().length>=2)void create()}}>
    <label className="cx-setup-field"><span>Token name</span><input value={name} maxLength={100} aria-label="Token name" placeholder="For example: Billing sync" onChange={e=>setName(e.target.value)} disabled={busy||list.items.length>=list.max}/></label>
    <label className="cx-setup-field"><span>Scope</span><select aria-label="Token scope" value={scope} onChange={e=>setScope(e.target.value)} disabled={busy}>
     <option value="read">Read only</option><option value="write">Read and write</option>
     {list.can_manage_all?<option value="admin">Admin (staff administration)</option>:null}
    </select></label>
    <label className="cx-setup-field"><span>Expires</span><select aria-label="Token expiry" value={expiry} onChange={e=>setExpiry(e.target.value)} disabled={busy}>
     <option value="30">In 30 days</option><option value="90">In 90 days</option><option value="365">In 1 year</option><option value="">Never</option>
    </select></label>
    <button className="cx-setup-primary" type="submit" disabled={busy||name.trim().length<2||list.items.length>=list.max}><KeyRound size={14}/> Make token</button>
    {list.items.length>=list.max?<p className="cx-setup-meta">You have {list.max} tokens, the most allowed. Revoke one first.</p>:null}
   </form>
   {list.can_manage_all?<><h4>Other people's tokens</h4>{list.others.length?table(list.others,true):<EmptyState compact>Nobody else has API tokens.</EmptyState>}</>:null}
  </>:null}
 </Section>
}
