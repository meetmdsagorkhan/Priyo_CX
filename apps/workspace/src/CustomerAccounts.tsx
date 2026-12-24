import {useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {ArrowUpRight,Building2,Mail,Phone,Search} from 'lucide-react'
import {api} from './types'

type AccountMatch={id:number;name:string;active:boolean}
type AccountContact={id:number;name:string;email:string|null;phone:string;active:boolean;spam:boolean}
type AccountDetail={id:number;name:string;active:boolean;domain?:string|null;note?:string|null;contacts:AccountContact[];contacts_capped:boolean}

/** Accounts (organisations) — the Zoho §7 accounts list, Priyo style.
 *
 * Account search and creation live in increment 22
 * (``GET/POST /desk/accounts`` in the contracts module, match-first:
 * create is only offered when the search genuinely finds nothing).
 * This component owns the list/detail/contacts surface on top of
 * those endpoints plus increment 19's ``/desk/customer-accounts/{id}``.
 */
export default function CustomerAccounts(){
 const [query,setQuery]=useState('')
 const [matches,setMatches]=useState<AccountMatch[]>([])
 const [searched,setSearched]=useState(false)
 const [searching,setSearching]=useState(false)
 const [detail,setDetail]=useState<AccountDetail|null>(null)
 const [detailLoading,setDetailLoading]=useState(false)
 const [error,setError]=useState('')
 const [creating,setCreating]=useState(false)
 const [createNotice,setCreateNotice]=useState('')

 async function search(q:string){
  setQuery(q);setCreateNotice('')
  if(q.trim().length<2){setMatches([]);setSearched(false);setError('');return}
  setSearching(true);setError('')
  try{
   const page=await api<{items:AccountMatch[]}>(`/desk/accounts?q=${encodeURIComponent(q.trim())}`)
   setMatches(page.items);setSearched(true)
  }catch(e){setError((e as Error).message)}
  finally{setSearching(false)}
 }

 async function openAccount(id:number){
  setDetailLoading(true);setError('')
  try{
   setDetail(await api<AccountDetail>(`/desk/customer-accounts/${id}`))
  }catch(e){setError((e as Error).message)}
  finally{setDetailLoading(false)}
 }

 async function createAccount(){
  if(!query.trim()||creating)return
  setCreating(true);setError('');setCreateNotice('')
  try{
   const created=await api<{id:number;name:string;duplicate?:boolean}>('/desk/accounts','POST',{name:query.trim()})
   setCreateNotice(created.duplicate?'Matched the existing account — no duplicate was created.':'Account created.')
   setMatches([{id:created.id,name:created.name,active:true}])
   await openAccount(created.id)
  }catch(e){setError((e as Error).message)}
  finally{setCreating(false)}
 }

 return <section className="cx-accounts" aria-label="Accounts">
  <header><div><h2>Accounts</h2><p>Organisations your contacts belong to, with their people and support cover.</p></div>
   <label className="desk-search"><Search size={16}/><input aria-label="Search accounts" placeholder="Search account name…" value={query} onChange={e=>void search(e.target.value)}/></label>
  </header>
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {createNotice&&<p className="library-visibility" role="status">{createNotice}</p>}
  {query.trim().length<2?<EmptyState><Building2 size={30}/><h2>Find an account</h2><p>Enter at least two characters of the organisation name.</p></EmptyState>
  :searching?<LoadingState>Searching accounts…</LoadingState>
  :matches.length===0&&searched?<EmptyState><Building2 size={30}/><h2>No account matches “{query.trim()}”</h2><p>Check the spelling, or create the account — the server re-checks first, so an existing account is never duplicated.</p><button type="button" className="desk-primary" disabled={creating} onClick={()=>void createAccount()}>{creating?'Creating…':'Create account'}</button></EmptyState>
  :<ul className="cx-account-list">{matches.map(account=><li key={account.id}><button type="button" onClick={()=>void openAccount(account.id)}><Building2 size={16}/><span><strong>{account.name}</strong>{!account.active&&<small> · Inactive</small>}</span><ArrowUpRight size={14}/></button></li>)}</ul>}
  {detailLoading&&<LoadingState label="Loading account…"/>}
  {detail&&<article className="cx-account-detail" aria-label="Account detail">
   <header><div><h3>{detail.name}</h3><p>{detail.domain||'No domain on file'}{detail.active?'':' · Inactive'}</p></div><a className="desk-secondary" href="#contracts">View contracts<ArrowUpRight size={14}/></a></header>
   {detail.note&&<p>{detail.note}</p>}
   <h4>People at this account ({detail.contacts.length})</h4>
   {detail.contacts.length===0?<EmptyState compact>No contacts linked to this account yet.</EmptyState>
   :<table className="customer-table"><thead><tr><th>Contact</th><th>Email</th><th>Phone</th></tr></thead><tbody>{detail.contacts.map(contact=><tr key={contact.id}><td>{contact.name}{contact.spam&&<span className="cx-spam-badge">Flagged as spam</span>}</td><td><Mail size={14}/>{contact.email||'—'}</td><td><Phone size={14}/>{contact.phone||'—'}</td></tr>)}</tbody></table>}
   {detail.contacts_capped&&<p className="cx-stat-note">Showing the first 100 contacts from the directory scan.</p>}
  </article>}
 </section>
}
