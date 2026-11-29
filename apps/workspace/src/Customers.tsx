import {useEffect,useState} from 'react'
import {Search,Users,Mail,Phone,ArrowUpRight,X} from 'lucide-react'
import {api} from './types'
import NewCustomer from './NewCustomer'
import type {User} from './types'
import {initials} from './deskTypes'
import type {Customer} from './deskTypes'

type CustomerProfile={id:number;firstname:string;lastname:string;name:string;email:string|null;phone:string;note:string;vip:boolean;organization:string|null;active:boolean}

export default function Customers({user,canCreate}:{user:User;canCreate:boolean}){
 const [adding,setAdding]=useState(false)
 const [query,setQuery]=useState('');const [rows,setRows]=useState<Customer[]>([]);const [error,setError]=useState('');const [loading,setLoading]=useState(false)
 const [selected,setSelected]=useState<CustomerProfile|null>(null),[saving,setSaving]=useState(false),[profileError,setProfileError]=useState(''),[profileNotice,setProfileNotice]=useState('')
 useEffect(()=>{let current=true;setRows([]);setError('');if(query.trim().length<2)return;setLoading(true);const timer=setTimeout(()=>api<{items:Customer[]}>('/desk/customers?q='+encodeURIComponent(query.trim())).then(page=>{if(current)setRows(page.items)}).catch(e=>{if(current)setError(e.message)}).finally(()=>{if(current)setLoading(false)}),250);return()=>{current=false;clearTimeout(timer)}},[query])
 async function openProfile(id:number){
  setProfileError('');setProfileNotice('')
  try{setSelected(await api<CustomerProfile>('/desk/customers/'+id))}
  catch(e){setProfileError((e as Error).message)}
 }
 async function saveProfile(e:React.FormEvent){
  e.preventDefault();if(!selected||saving)return
  setSaving(true);setProfileError('');setProfileNotice('')
  try{
   const updated=await api<CustomerProfile>('/desk/customers/'+selected.id,'PUT',{firstname:selected.firstname,lastname:selected.lastname,phone:selected.phone,note:selected.note,vip:selected.vip})
   setSelected(updated)
   setRows(old=>old.map(r=>r.id===updated.id?{...r,name:updated.name,phone:updated.phone}:r))
   setProfileNotice('Customer profile saved.')
  }catch(err){setProfileError((err as Error).message)}finally{setSaving(false)}
 }
 return<section className="desk-customers"><header><div><h1>Customers</h1><p>Find a customer and continue their support conversation.</p></div><label className="desk-search"><Search size={16}/><input aria-label="Search customers" placeholder="Search name or email…" value={query} onChange={e=>setQuery(e.target.value)}/></label>{canCreate&&!adding&&<button className="desk-primary" onClick={()=>setAdding(true)}>Add customer</button>}</header>{adding&&<NewCustomer user={user} onClose={()=>setAdding(false)} onSaved={customer=>{setAdding(false);setQuery(customer.email||customer.name)}}/>}{selected&&<form className="new-customer-intake" onSubmit={e=>void saveProfile(e)} aria-label="Customer 360 profile"><header><div><h2>{selected.name}</h2><p>{selected.email||'No email'}{selected.organization?` · ${selected.organization}`:''}</p></div><button type="button" className="desk-icon" aria-label="Close customer profile" onClick={()=>setSelected(null)}><X size={17}/></button></header><fieldset disabled={!canCreate||saving}><div className="new-ticket-pair"><label>First name<input required maxLength={80} value={selected.firstname} onChange={e=>setSelected({...selected,firstname:e.target.value})}/></label><label>Last name<input maxLength={80} value={selected.lastname} onChange={e=>setSelected({...selected,lastname:e.target.value})}/></label></div><label>Phone<input maxLength={100} value={selected.phone} onChange={e=>setSelected({...selected,phone:e.target.value})}/></label><label>Internal handling notes<span>Visible only to support staff</span><textarea rows={3} maxLength={4000} value={selected.note} onChange={e=>setSelected({...selected,note:e.target.value})}/></label><label className="checkbox"><input type="checkbox" checked={selected.vip} onChange={e=>setSelected({...selected,vip:e.target.checked})}/> VIP priority customer</label></fieldset>{profileError&&<p className="desk-error" role="alert">{profileError}</p>}{profileNotice&&<p className="portal-notice" role="status">{profileNotice}</p>}<footer><a className="desk-secondary" href={'#tickets?customer='+selected.id+'&view=all'}>View support history<ArrowUpRight size={14}/></a>{canCreate&&<button type="submit" className="desk-primary" disabled={saving}>{saving?'Saving…':'Save profile'}</button>}</footer></form>}{error&&<p className="desk-error" role="alert">{error}</p>}{query.length<2?<div className="desk-empty"><Users size={30}/><h2>Find your customer</h2><p>Enter at least two characters of their name or email.</p></div>:loading?<div className="desk-empty" role="status">Searching the customer directory…</div>:!rows.length?<div className="desk-empty">No customers match this search.</div>:<table className="customer-table"><thead><tr><th>Customer</th><th>Email</th><th>Phone</th><th>Support history</th></tr></thead><tbody>{rows.map(c=><tr key={c.id}><td><button type="button" className="text-button customer-name" onClick={()=>void openProfile(c.id)}><span className="customer-avatar">{initials(c.name)}</span>{c.name}</button></td><td><Mail size={14}/>{c.email||'—'}</td><td><Phone size={14}/>{c.phone||'—'}</td><td><a href={'#tickets?customer='+c.id+'&view=all'}>View tickets<ArrowUpRight size={14}/></a></td></tr>)}</tbody></table>}</section>
}
