// Round 2.9 — Setup › Personal › API tokens: personal tokens for Priyo's API (/priyo/cx/api/v1/…), shown once.
// A token acts as its owner with their rights. Administrators also see and revoke everyone's tokens.
import {useEffect,useState} from 'react'
import {Copy,KeyRound} from 'lucide-react'
import {api} from './types'
import {Section} from './SetupShared'

type Token={id:string;name:string;created_at:string|null;last_used_at:string|null;user_id:number;user_name:string}
type TokenList={items:Token[];others:Token[];can_manage_all:boolean;max:number}

const when=(v:string|null)=>v?new Date(v).toLocaleString():'never'

export default function ApiTokens(){
 const [list,setList]=useState<TokenList|null>(null);const [hidden,setHidden]=useState(false);const [error,setError]=useState('')
 const [name,setName]=useState('');const [busy,setBusy]=useState(false);const [shown,setShown]=useState<{name:string;token:string}|null>(null)
 async function load(){try{setList(await api<TokenList>('/desk/me/api-tokens'));setError('')}catch(e){const err=e as Error&{status?:number};if(err.status===404)setHidden(true);else setError(err.message)}}
 useEffect(()=>{void load()},[])
 async function create(){setBusy(true);setError('');try{const r=await api<Token&{token:string}>('/desk/me/api-tokens','POST',{name:name.trim()});setShown({name:r.name,token:r.token});setName('');await load()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 async function revoke(t:Token){if(!window.confirm(`Revoke "${t.name}"${t.user_name?` of ${t.user_name}`:''}? Anything using it stops working at once.`))return
  setBusy(true);setError('');try{await api(`/desk/me/api-tokens/${t.id}/revoke`,'POST',{});await load()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 if(hidden)return null
 const table=(rows:Token[],owner:boolean)=><table className="customer-table"><thead><tr><th scope="col">Name</th>{owner?<th scope="col">Person</th>:null}<th scope="col">Made</th><th scope="col">Last used</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
  <tbody>{rows.map(t=><tr key={t.id}><th scope="row">{t.name}</th>{owner?<td>{t.user_name}</td>:null}<td>{when(t.created_at)}</td><td>{when(t.last_used_at)}</td><td><button type="button" className="desk-secondary" disabled={busy} onClick={()=>void revoke(t)}>Revoke</button></td></tr>)}</tbody></table>
 return<Section title="API tokens" blurb="For your own scripts and other systems. A token signs in as you, with your rights, on Priyo's API at /priyo/cx/api/v1/ (header Authorization: Token token=…). It is shown once; keep it like a password.">
  {error?<p className="cx-setup-error" role="alert">{error}</p>:null}
  {shown?<div className="webhook-secret" role="status"><strong>Token “{shown.name}” — shown only now</strong><code>{shown.token}</code>
   <span className="cx-setup-row-actions"><button type="button" className="desk-secondary" onClick={()=>void navigator.clipboard?.writeText(shown.token)}><Copy size={14}/> Copy</button><button type="button" className="desk-secondary" onClick={()=>setShown(null)}>I have stored it</button></span></div>:null}
  {!list&&!error?<p className="cx-setup-empty" role="status">Loading your tokens…</p>:null}
  {list?<>
   {list.items.length?table(list.items,false):<p className="cx-setup-empty">You have no API tokens.</p>}
   <form className="cx-setup-form" onSubmit={e=>{e.preventDefault();if(name.trim().length>=2)void create()}}>
    <label className="cx-setup-field"><span>Token name</span><input value={name} maxLength={100} aria-label="Token name" placeholder="For example: Billing sync" onChange={e=>setName(e.target.value)} disabled={busy||list.items.length>=list.max}/></label>
    <button className="cx-setup-primary" type="submit" disabled={busy||name.trim().length<2||list.items.length>=list.max}><KeyRound size={14}/> Make token</button>
    {list.items.length>=list.max?<p className="cx-setup-meta">You have {list.max} tokens, the most allowed. Revoke one first.</p>:null}
   </form>
   {list.can_manage_all?<><h4>Other people's tokens</h4>{list.others.length?table(list.others,true):<p className="cx-setup-empty">Nobody else has API tokens.</p>}</>:null}
  </>:null}
 </Section>
}
