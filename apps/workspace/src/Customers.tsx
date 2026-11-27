import {useEffect,useState} from 'react'
import {Search,Users,Mail,Phone,ArrowUpRight} from 'lucide-react'
import {api} from './types'
import NewCustomer from './NewCustomer'
import type {User} from './types'
import {initials} from './deskTypes'
import type {Customer} from './deskTypes'
export default function Customers({user,canCreate}:{user:User;canCreate:boolean}){
 const [adding,setAdding]=useState(false)
 const [query,setQuery]=useState('');const [rows,setRows]=useState<Customer[]>([]);const [error,setError]=useState('');const [loading,setLoading]=useState(false)
 useEffect(()=>{let current=true;setRows([]);setError('');if(query.trim().length<2)return;setLoading(true);const timer=setTimeout(()=>api<{items:Customer[]}>('/desk/customers?q='+encodeURIComponent(query.trim())).then(page=>{if(current)setRows(page.items)}).catch(e=>{if(current)setError(e.message)}).finally(()=>{if(current)setLoading(false)}),250);return()=>{current=false;clearTimeout(timer)}},[query])
 return<section className="desk-customers"><header><div><h1>Customers</h1><p>Find a customer and continue their support conversation.</p></div><label className="desk-search"><Search size={16}/><input aria-label="Search customers" placeholder="Search name or email…" value={query} onChange={e=>setQuery(e.target.value)}/></label>{canCreate&&!adding&&<button className="desk-primary" onClick={()=>setAdding(true)}>Add customer</button>}</header>{adding&&<NewCustomer user={user} onClose={()=>setAdding(false)} onSaved={customer=>{setAdding(false);setQuery(customer.email||customer.name)}}/>}{error&&<p className="desk-error" role="alert">{error}</p>}{query.length<2?<div className="desk-empty"><Users size={30}/><h2>Find your customer</h2><p>Enter at least two characters of their name or email.</p></div>:loading?<div className="desk-empty" role="status">Searching the customer directory…</div>:!rows.length?<div className="desk-empty">No customers match this search.</div>:<table className="customer-table"><thead><tr><th>Customer</th><th>Email</th><th>Phone</th><th>Support history</th></tr></thead><tbody>{rows.map(c=><tr key={c.id}><td><span className="customer-name"><span className="customer-avatar">{initials(c.name)}</span>{c.name}</span></td><td><Mail size={14}/>{c.email||'—'}</td><td><Phone size={14}/>{c.phone||'—'}</td><td><a href={'#tickets?customer='+c.id+'&view=all'}>View tickets<ArrowUpRight size={14}/></a></td></tr>)}</tbody></table>}</section>
}
