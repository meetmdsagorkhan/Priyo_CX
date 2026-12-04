import {useEffect,useRef,useState} from 'react'
import {Search,Users,Mail,Phone,ArrowUpRight,X} from 'lucide-react'
import {api,dateTime} from './types'
import NewCustomer from './NewCustomer'
import type {User} from './types'
import {initials} from './deskTypes'
import type {Customer} from './deskTypes'
import {isUncertainWriteError} from './adminValidation'

type CustomerProfile={id:number;firstname:string;lastname:string;name:string;email:string|null;phone:string;note:string;vip:boolean;organization:string|null;active:boolean}
type ConsentLedger={email_updates:boolean;whatsapp_updates:boolean;sms_updates:boolean;proactive_campaigns:boolean;suppression_reason:string;updated_at:string|null}

export default function Customers({user,canCreate}:{user:User;canCreate:boolean}){
 const [adding,setAdding]=useState(false)
 const [query,setQuery]=useState('');const [rows,setRows]=useState<Customer[]>([]);const [error,setError]=useState('');const [loading,setLoading]=useState(false)
 const [selected,setSelected]=useState<CustomerProfile|null>(null),[profileLoading,setProfileLoading]=useState(false),[saving,setSaving]=useState(false),[profileError,setProfileError]=useState(''),[profileNotice,setProfileNotice]=useState(''),[profileUncertain,setProfileUncertain]=useState(false)
 const [consent,setConsent]=useState<ConsentLedger|null>(null),[consentDraft,setConsentDraft]=useState<ConsentLedger|null>(null),[consentLoading,setConsentLoading]=useState(false),[consentSaving,setConsentSaving]=useState(false),[consentError,setConsentError]=useState(''),[consentNotice,setConsentNotice]=useState(''),[consentUncertain,setConsentUncertain]=useState(false)
 const activeProfileId=useRef<number>(0)

 useEffect(()=>{let current=true;setRows([]);setError('');if(query.trim().length<2)return;setLoading(true);const timer=setTimeout(()=>api<{items:Customer[]}>('/desk/customers?q='+encodeURIComponent(query.trim())).then(page=>{if(current)setRows(page.items)}).catch(e=>{if(current)setError(e.message)}).finally(()=>{if(current)setLoading(false)}),250);return()=>{current=false;clearTimeout(timer)}},[query])

 async function loadConsent(id:number){
  setConsentLoading(true);setConsentError('')
  try{
   const res=await api<ConsentLedger>(`/desk/customers/${id}/consent`)
   if(activeProfileId.current!==id)return
   setConsent(res)
   setConsentDraft({...res})
   setConsentUncertain(false)
  }catch(e){
   if(activeProfileId.current!==id)return
   setConsentError((e as Error).message)
  }finally{
   if(activeProfileId.current===id)setConsentLoading(false)
  }
 }

 async function openProfile(id:number){
  activeProfileId.current=id
  setProfileLoading(true);setProfileError('');setProfileNotice('');setProfileUncertain(false)
  setConsent(null);setConsentDraft(null);setConsentError('');setConsentNotice('');setConsentUncertain(false)
  void loadConsent(id)
  try{
   const profile=await api<CustomerProfile>('/desk/customers/'+id)
   if(activeProfileId.current===id)setSelected(profile)
  }catch(e){
   if(activeProfileId.current===id)setProfileError((e as Error).message)
  }finally{
   if(activeProfileId.current===id)setProfileLoading(false)
  }
 }

 async function checkProfile(){
  if(!selected)return
  const id=selected.id
  setProfileLoading(true);setProfileError('')
  try{
   const profile=await api<CustomerProfile>('/desk/customers/'+id)
   if(activeProfileId.current!==id)return
   setSelected(profile);setProfileUncertain(false);setProfileNotice('Saved profile confirmed.')
  }catch(e){
   if(activeProfileId.current===id)setProfileError((e as Error).message)
  }finally{
   if(activeProfileId.current===id)setProfileLoading(false)
  }
 }

 async function saveProfile(e:React.FormEvent){
  e.preventDefault();if(!selected||saving||profileUncertain)return
  setSaving(true);setProfileError('');setProfileNotice('')
  try{
   const updated=await api<CustomerProfile>('/desk/customers/'+selected.id,'PUT',{firstname:selected.firstname,lastname:selected.lastname,phone:selected.phone,note:selected.note,vip:selected.vip})
   setSelected(updated)
   setRows(old=>old.map(r=>r.id===updated.id?{...r,name:updated.name,phone:updated.phone}:r))
   setProfileUncertain(false)
   setProfileNotice('Customer profile saved.')
  }catch(err){
   if(isUncertainWriteError(err)){
    setProfileUncertain(true)
    setProfileError((err as Error).message)
   }else{
    setProfileError((err as Error).message)
   }
  }finally{setSaving(false)}
 }

 async function saveConsent(e:React.FormEvent){
  e.preventDefault()
  if(!selected||!consentDraft||!canCreate||consentSaving||consentUncertain)return
  const id=selected.id
  setConsentSaving(true);setConsentError('');setConsentNotice('')
  try{
   const saved=await api<ConsentLedger>(`/desk/customers/${id}/consent`,'PUT',{
    email_updates:consentDraft.email_updates,
    whatsapp_updates:consentDraft.whatsapp_updates,
    sms_updates:consentDraft.sms_updates,
    proactive_campaigns:consentDraft.proactive_campaigns,
    suppression_reason:consentDraft.suppression_reason.trim(),
   })
   if(activeProfileId.current!==id)return
   setConsent(saved);setConsentDraft({...saved});setConsentNotice('Communication consent preferences saved.')
  }catch(err){
   if(activeProfileId.current!==id)return
   if(isUncertainWriteError(err)){
    setConsentUncertain(true)
    setConsentError((err as Error).message)
   }else{
    setConsentError((err as Error).message)
   }
  }finally{
   if(activeProfileId.current===id)setConsentSaving(false)
  }
 }

 const consentDirty=!!consent&&!!consentDraft&&(
  consent.email_updates!==consentDraft.email_updates||
  consent.whatsapp_updates!==consentDraft.whatsapp_updates||
  consent.sms_updates!==consentDraft.sms_updates||
  consent.proactive_campaigns!==consentDraft.proactive_campaigns||
  consent.suppression_reason.trim()!==consentDraft.suppression_reason.trim()
 )

 return<section className="desk-customers"><header><div><h1>Customers</h1><p>Find a customer and continue their support conversation.</p></div><label className="desk-search"><Search size={16}/><input aria-label="Search customers" placeholder="Search name or email…" value={query} onChange={e=>setQuery(e.target.value)}/></label>{canCreate&&!adding&&<button className="desk-primary" onClick={()=>setAdding(true)}>Add customer</button>}</header>{adding&&<NewCustomer user={user} onClose={()=>setAdding(false)} onSaved={customer=>{setAdding(false);setQuery(customer.email||customer.name)}}/>}{profileLoading&&!selected&&<p className="desk-empty" role="status">Loading customer profile…</p>}{!selected&&profileError&&<p className="desk-error" role="alert">{profileError}</p>}{selected&&<>
  <form className="new-customer-intake" onSubmit={e=>void saveProfile(e)} aria-label="Customer 360 profile"><header><div><h2>{selected.name}</h2><p>{selected.email||'No email'}{selected.organization?` · ${selected.organization}`:''}</p></div><button type="button" className="desk-icon" aria-label="Close customer profile" onClick={()=>{activeProfileId.current=0;setSelected(null);setConsent(null);setConsentDraft(null)}}><X size={17}/></button></header><fieldset disabled={!canCreate||saving||profileUncertain}><div className="new-ticket-pair"><label>First name<input required maxLength={80} value={selected.firstname} onChange={e=>setSelected({...selected,firstname:e.target.value})}/></label><label>Last name<input maxLength={80} value={selected.lastname} onChange={e=>setSelected({...selected,lastname:e.target.value})}/></label></div><label>Phone<input maxLength={100} value={selected.phone} onChange={e=>setSelected({...selected,phone:e.target.value})}/></label><label>Internal handling notes<span>Visible only to support staff</span><textarea rows={3} maxLength={4000} value={selected.note} onChange={e=>setSelected({...selected,note:e.target.value})}/></label><label className="checkbox"><input type="checkbox" checked={selected.vip} onChange={e=>setSelected({...selected,vip:e.target.checked})}/> VIP priority customer</label></fieldset>{profileError&&<p className="desk-error" role="alert">{profileError}</p>}{profileNotice&&<p className="library-visibility" role="status">{profileNotice}</p>}{profileUncertain&&<div className="new-ticket-recovery" role="alert"><p>This profile save has no confirmed result. It will not be retried automatically.</p><button type="button" className="desk-secondary" disabled={profileLoading} onClick={()=>void checkProfile()}>Check saved profile</button><button type="button" className="new-ticket-restart" onClick={()=>{setProfileUncertain(false);setProfileError('')}}>Dismiss and continue editing</button></div>}<footer><a className="desk-secondary" href={'#tickets?customer='+selected.id+'&view=all'}>View support history<ArrowUpRight size={14}/></a>{canCreate&&<button type="submit" className="desk-primary" disabled={saving||profileUncertain}>{saving?'Saving…':'Save profile'}</button>}</footer></form>

  <form className="new-customer-intake" onSubmit={e=>void saveConsent(e)} aria-label="Communication consent ledger" aria-busy={consentLoading||consentSaving}>
   <header><div><h3>Communication consent ledger</h3><p>{consent?(consent.updated_at?'Last updated '+dateTime(consent.updated_at):'Default preferences · not yet explicitly recorded'):consentLoading?'Loading consent status…':'Consent status unavailable'}</p></div></header>
   {consentLoading&&!consentDraft&&<p role="status">Loading communication consent…</p>}
   {consentError&&<div className="desk-error" role="alert">{consentError} {!consentDraft&&<button type="button" onClick={()=>void loadConsent(selected.id)}>Retry loading consent</button>}</div>}
   {consentDraft&&<>
    <fieldset disabled={!canCreate||consentSaving||consentUncertain}>
     <label className="checkbox"><input type="checkbox" checked={consentDraft.email_updates} onChange={e=>setConsentDraft({...consentDraft,email_updates:e.target.checked})}/> Email case updates</label>
     <label className="checkbox"><input type="checkbox" checked={consentDraft.whatsapp_updates} onChange={e=>setConsentDraft({...consentDraft,whatsapp_updates:e.target.checked})}/> WhatsApp updates</label>
     <label className="checkbox"><input type="checkbox" checked={consentDraft.sms_updates} onChange={e=>setConsentDraft({...consentDraft,sms_updates:e.target.checked})}/> SMS updates</label>
     <label className="checkbox"><input type="checkbox" checked={consentDraft.proactive_campaigns} onChange={e=>setConsentDraft({...consentDraft,proactive_campaigns:e.target.checked})}/> Proactive campaigns &amp; announcements</label>
     <label>Suppression or opt-out reason<span>Recorded in the consent audit log (max 300 characters)</span><textarea rows={2} maxLength={300} placeholder="Optional reason if opting out or suppressing outreach…" value={consentDraft.suppression_reason} onChange={e=>setConsentDraft({...consentDraft,suppression_reason:e.target.value})}/></label>
    </fieldset>
    {!canCreate&&<p className="composer-channel-note" role="status">Read-only department access: consent editing requires a writable support department.</p>}
   </>}
   {consentUncertain&&<div className="new-ticket-recovery" role="alert">
    <p>This consent update has no confirmed result. It will not be retried automatically.</p>
    <button type="button" className="desk-secondary" disabled={consentLoading} onClick={()=>void loadConsent(selected.id)}>Check saved consent</button>
    <button type="button" className="new-ticket-restart" onClick={()=>{setConsentUncertain(false);setConsentError('')}}>Dismiss and continue editing</button>
   </div>}
   {consentNotice&&<p className="library-visibility" role="status">{consentNotice}</p>}
   <footer><span>Changes are audited per customer account.</span>{canCreate&&consentDraft&&<button type="submit" className="desk-primary" disabled={consentSaving||consentUncertain||!consentDirty}>{consentSaving?'Saving…':'Save consent'}</button>}</footer>
  </form>
 </>}{error&&<p className="desk-error" role="alert">{error}</p>}{query.length<2?<div className="desk-empty"><Users size={30}/><h2>Find your customer</h2><p>Enter at least two characters of their name or email.</p></div>:loading?<div className="desk-empty" role="status">Searching the customer directory…</div>:!rows.length?<div className="desk-empty"><Users size={30}/><h2>No customers match this search</h2><p>Try a different name or email, or clear the search to start again.</p><button type="button" className="desk-secondary" onClick={()=>setQuery('')}>Clear search</button></div>:<table className="customer-table"><thead><tr><th>Customer</th><th>Email</th><th>Phone</th><th>Support history</th></tr></thead><tbody>{rows.map(c=><tr key={c.id}><td><button type="button" className="text-button customer-name" onClick={()=>void openProfile(c.id)}><span className="customer-avatar">{initials(c.name)}</span>{c.name}</button></td><td><Mail size={14}/>{c.email||'—'}</td><td><Phone size={14}/>{c.phone||'—'}</td><td><a href={'#tickets?customer='+c.id+'&view=all'}>View tickets<ArrowUpRight size={14}/></a></td></tr>)}</tbody></table>}</section>
}
