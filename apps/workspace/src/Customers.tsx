import {useEffect,useRef,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Search,Users,Mail,Phone,ArrowUpRight,X,Star,Flag,Trash2,GitMerge,Building2,UserPlus,UserMinus,KeyRound,Copy,ArrowLeft} from 'lucide-react'
import {api,dateTime} from './types'
import NewCustomer from './NewCustomer'
import type {User} from './types'
import {initials} from './deskTypes'
import type {Customer} from './deskTypes'
import {isUncertainWriteError} from './adminValidation'

import CustomerAccounts from './CustomerAccounts'
import CustomerDataAdmin from './CustomerDataAdmin'
import CustomerProfileTabs from './CustomerProfileTabs'
import CustomerStats from './CustomerStats'
import CustomerMerge from './CustomerMerge'
import CustomerLabels from './CustomerLabels'
import {AZ_LETTERS,VIEW_LABELS,SORT_LABELS,directoryQuery,isDirectorySort,isDirectoryView} from './customerDirectory'
import type {DirectorySort,DirectoryView} from './customerDirectory'
import {expiryLine,expiryTone} from './contractValidation'

type CustomerProfile={id:number;firstname:string;lastname:string;name:string;email:string|null;phone:string;note:string;vip:boolean;organization:string|null;active:boolean}
type ConsentLedger={email_updates:boolean;whatsapp_updates:boolean;sms_updates:boolean;proactive_campaigns:boolean;suppression_reason:string;updated_at:string|null}
type DirectoryRow=Customer&{labels?:string[];followed?:boolean;favorite?:boolean;spam?:boolean;organization?:string|null;active?:boolean;updated_at?:string}
type SavedView={id:string;name:string;view:DirectoryView;sort:DirectorySort;initial:string}
type ProfileTab='overview'|'history'|'activities'|'interactions'|'tickets'
const PROFILE_TABS:{key:ProfileTab;label:string}[]=[
 {key:'overview',label:'Overview'},
 {key:'history',label:'History'},
 {key:'activities',label:'Activities'},
 {key:'interactions',label:'Conversations'},
 {key:'tickets',label:'Tickets'},
]


/* Increment 22 — contracts for the account this customer belongs to.
 * The endpoint resolves the customer's native organisation server-side;
 * the profile only ever shows the account's contracts, never a guess. */
type CustomerContract={id:string;name:string;number:string;account_name:string|null;product:string;end_date:string|null;expiry_status:string;days_left:number|null;status:string}


export default function Customers({user,canCreate}:{user:User;canCreate:boolean}){
 const [adding,setAdding]=useState(false)
 useEffect(()=>{const open=()=>{if(window.location.hash.includes('?new=1'))setAdding(true)};open();window.addEventListener('hashchange',open);return()=>window.removeEventListener('hashchange',open)},[])
 const [query,setQuery]=useState('');const [rows,setRows]=useState<DirectoryRow[]>([]);const [error,setError]=useState('');const [loading,setLoading]=useState(false)
 const [selected,setSelected]=useState<CustomerProfile|null>(null),[profileLoading,setProfileLoading]=useState(false),[saving,setSaving]=useState(false),[profileError,setProfileError]=useState(''),[profileNotice,setProfileNotice]=useState(''),[profileUncertain,setProfileUncertain]=useState(false)
 const [consent,setConsent]=useState<ConsentLedger|null>(null),[consentDraft,setConsentDraft]=useState<ConsentLedger|null>(null),[consentLoading,setConsentLoading]=useState(false),[consentSaving,setConsentSaving]=useState(false),[consentError,setConsentError]=useState(''),[consentNotice,setConsentNotice]=useState(''),[consentUncertain,setConsentUncertain]=useState(false)
 const [contracts,setContracts]=useState<CustomerContract[]>([]),[contractsLoading,setContractsLoading]=useState(false),[contractsError,setContractsError]=useState('')
 const activeProfileId=useRef<number>(0)
 // Increment 19 — directory browsing, views, A–Z jump, accounts, tabs, flags.
 const [mode,setMode]=useState<'contacts'|'accounts'>('contacts')
 const [view,setView]=useState<DirectoryView>('all')
 const [sort,setSort]=useState<DirectorySort>('name')
 const [initial,setInitial]=useState('')
 const [page,setPage]=useState(1)
 const [label,setLabel]=useState(()=>new URLSearchParams(location.hash.split('?')[1]).get('label')||'')
 const [labelsInUse,setLabelsInUse]=useState<string[]>([])
 useEffect(()=>{const read=()=>{const value=new URLSearchParams(location.hash.split('?')[1]).get('label')||'';setLabel(value);setPage(1)};window.addEventListener('hashchange',read);return()=>window.removeEventListener('hashchange',read)},[])
 const [browseMeta,setBrowseMeta]=useState<{next_page:number|null;total_in_scan:number;scan_capped:boolean}|null>(null)
 const [savedViews,setSavedViews]=useState<SavedView[]>([])
 const [viewName,setViewName]=useState('')
 const [viewNotice,setViewNotice]=useState('')
 const [directoryRefresh,setDirectoryRefresh]=useState(0)
 useEffect(()=>{api<{items:{tag:string;customers?:number}[]}>('/desk/tags').then(r=>setLabelsInUse(r.items.filter(i=>(i.customers??0)>0).map(i=>i.tag))).catch(()=>setLabelsInUse([]))},[directoryRefresh])
 const [profileTab,setProfileTab]=useState<ProfileTab>('overview')
 const [followed,setFollowed]=useState(false)
 const [favorite,setFavorite]=useState(false)
 const [spam,setSpam]=useState(false)
 const [flagBusy,setFlagBusy]=useState(false)
 const [deleteConfirm,setDeleteConfirm]=useState(false);const [portal,setPortal]=useState<{busy:boolean;link:string;error:string;copied:boolean}>({busy:false,link:'',error:'',copied:false});const [merging,setMerging]=useState(false)
 const [deleteBusy,setDeleteBusy]=useState(false)

 useEffect(()=>{let current=true;setRows([]);setError('');if(query.trim().length<2)return;setLoading(true);const timer=setTimeout(()=>api<{items:Customer[]}>('/desk/customers?q='+encodeURIComponent(query.trim())).then(page=>{if(current)setRows(page.items.map(item=>({...item,followed:false,favorite:false,spam:false})))}).catch(e=>{if(current)setError(e.message)}).finally(()=>{if(current)setLoading(false)}),250);return()=>{current=false;clearTimeout(timer)}},[query])

 useEffect(()=>{
  if(query.trim().length>=2||mode!=='contacts')return
  let current=true;setLoading(true);setError('')
  api<{items:DirectoryRow[];next_page:number|null;total_in_scan:number;scan_capped:boolean}>('/desk/customer-directory'+directoryQuery({view,sort,initial,page,label}))
   .then(data=>{if(!current)return;setRows(data.items);setBrowseMeta({next_page:data.next_page,total_in_scan:data.total_in_scan,scan_capped:data.scan_capped})})
   .catch(e=>{if(current)setError((e as Error).message)})
   .finally(()=>{if(current)setLoading(false)})
  return ()=>{current=false}
 },[query,mode,view,sort,initial,page,label,directoryRefresh])

 useEffect(()=>{let current=true;api<{items:SavedView[]}>('/desk/customer-views').then(data=>{if(current)setSavedViews(data.items)}).catch(()=>{/* saved views are optional; the directory works without them */});return()=>{current=false}},[])

 function applyView(saved:SavedView){
  setView(isDirectoryView(saved.view)?saved.view:'all')
  setSort(isDirectorySort(saved.sort)?saved.sort:'name')
  setInitial(saved.initial||'');setPage(1)
 }

 async function saveCurrentView(){
  if(!viewName.trim())return
  setViewNotice('')
  try{
   const saved=await api<SavedView>('/desk/customer-views','POST',{name:viewName.trim(),view,sort,initial})
   setSavedViews(old=>[...old,saved]);setViewName('');setViewNotice('View saved.')
  }catch(e){setViewNotice((e as Error).message)}
 }

 async function removeView(id:string){
  try{await api('/desk/customer-views/'+id+'/delete','POST',{});setSavedViews(old=>old.filter(item=>item.id!==id))}catch(e){setViewNotice((e as Error).message)}
 }

 async function loadFlags(id:number){
  try{
   const flags=await api<{followed:boolean;favorite:boolean;spam:boolean}>(`/desk/customers/${id}/flags`)
   if(activeProfileId.current!==id)return
   setFollowed(flags.followed);setFavorite(flags.favorite);setSpam(flags.spam)
  }catch{/* flags are optional; the profile works without them */}
 }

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

 async function loadContracts(id:number){
  setContractsLoading(true);setContractsError('')
  try{
   const res=await api<{items:CustomerContract[];account_id:number|null}>(`/desk/customers/${id}/contracts`)
   if(activeProfileId.current!==id)return
   setContracts(res.items)
  }catch(e){
   if(activeProfileId.current!==id)return
   setContractsError((e as Error).message)
  }finally{
   if(activeProfileId.current===id)setContractsLoading(false)
  }
 }

 async function openProfile(id:number){
  activeProfileId.current=id
  setProfileLoading(true);setProfileError('');setProfileNotice('');setProfileUncertain(false)
  setConsent(null);setConsentDraft(null);setConsentError('');setConsentNotice('');setConsentUncertain(false)
  setProfileTab('overview');setDeleteConfirm(false)
  setFollowed(false);setFavorite(false);setSpam(false)
  setContracts([]);setContractsError('')
  void loadConsent(id)
  void loadFlags(id)
  void loadContracts(id)

  try{
   const profile=await api<CustomerProfile>('/desk/customers/'+id)
   if(activeProfileId.current===id){setSelected(profile);setPortal({busy:false,link:'',error:'',copied:false})}
  }catch(e){
   if(activeProfileId.current===id)setProfileError((e as Error).message)
  }finally{
   if(activeProfileId.current===id)setProfileLoading(false)
  }
 }

 function closeProfile(){
  activeProfileId.current=0;setSelected(null);setMerging(false);setConsent(null);setConsentDraft(null);setDeleteConfirm(false);setContracts([]);setContractsError('')
 }

 async function toggleFlag(kind:'follow'|'favorite'|'spam'){
  if(!selected||flagBusy)return
  setFlagBusy(true);setProfileError('')
  const id=selected.id
  try{
   if(kind==='follow'){
    const res=await api<{followed:boolean}>(`/desk/customers/${id}/${followed?'unfollow':'follow'}`,'POST',{})
    setFollowed(res.followed)
   }else if(kind==='favorite'){
    const res=await api<{favorite:boolean}>(`/desk/customers/${id}/${favorite?'unfavorite':'favorite'}`,'POST',{})
    setFavorite(res.favorite)
   }else{
    const res=await api<{spam:boolean}>(`/desk/customers/${id}/${spam?'unspam':'spam'}`,'POST',{reason:''})
    setSpam(res.spam)
   }
   setRows(old=>old.map(row=>row.id===id?{...row,followed:kind==='follow'? !followed:row.followed,favorite:kind==='favorite'? !favorite:row.favorite,spam:kind==='spam'? !spam:row.spam}:row))
  }catch(e){setProfileError((e as Error).message)}
  finally{setFlagBusy(false)}
 }

 async function deleteCustomer(){
  if(!selected||deleteBusy)return
  setDeleteBusy(true);setProfileError('')
  const id=selected.id
  try{
   await api(`/desk/customers/${id}/delete`,'POST',{})
   closeProfile();setPage(1);setDirectoryRefresh(n=>n+1)
   setProfileNotice('Customer deleted.')
  }catch(e){setProfileError((e as Error).message)}
  finally{setDeleteBusy(false)}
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

 return<section className="desk-customers"><header><div><h1>Customers</h1><p>Find a customer and continue their support conversation.</p></div><label className="desk-search"><Search size={16}/><input aria-label="Search customers" placeholder="Search name or email…" value={query} onChange={e=>setQuery(e.target.value)}/></label>{canCreate&&!adding&&<button className="desk-primary" onClick={()=>setAdding(true)}>Add customer</button>}</header>{adding&&<NewCustomer user={user} onClose={()=>setAdding(false)} onSaved={customer=>{setAdding(false);setQuery(customer.email||customer.name)}}/>}{profileLoading&&!selected&&<LoadingState>Loading customer profile…</LoadingState>}{!selected&&profileError&&<p className="desk-error" role="alert">{profileError}</p>}{selected&&<>

  <div className="cx-profile-head"><button type="button" className="desk-secondary" onClick={()=>closeProfile()}><ArrowLeft size={14}/> All customers</button><h2>{selected.name}</h2>{selected.email&&<span>{selected.email}</span>}</div>
  <div className="cx-profile-tabs-bar" role="tablist" aria-label="Customer profile">
   {PROFILE_TABS.map(tab=><button key={tab.key} role="tab" aria-selected={profileTab===tab.key} className={profileTab===tab.key?'selected':''} onClick={()=>setProfileTab(tab.key)}>{tab.label}</button>)}
   <span className="cx-profile-flag-actions">
    <button type="button" className="desk-secondary" disabled={flagBusy||!canCreate} aria-pressed={followed} onClick={()=>void toggleFlag('follow')}>{followed?<UserMinus size={14}/>:<UserPlus size={14}/>} {followed?'Following':'Follow'}</button>
    <button type="button" className="desk-secondary" disabled={flagBusy||!canCreate} aria-pressed={favorite} aria-label={favorite?'Remove from favourites':'Mark as favourite'} title={favorite?'Remove from favourites':'Mark as favourite'} onClick={()=>void toggleFlag('favorite')}><Star size={14} fill={favorite?'currentColor':'none'}/> {favorite?'Favourited':'Favourite'}</button>
    <button type="button" className="desk-secondary" disabled={flagBusy||!canCreate} aria-pressed={spam} onClick={()=>void toggleFlag('spam')}><Flag size={14}/> {spam?'Flagged as spam':'Mark as spam'}</button>
    {user.manager&&<button type="button" className="desk-secondary" aria-expanded={merging} onClick={()=>setMerging(v=>!v)}><GitMerge size={14}/> Merge</button>}
    {user.manager&&<button type="button" className="desk-secondary" disabled={portal.busy} title="Make a one-time link for this customer to choose a password for the customer portal" onClick={()=>{const id=selected.id;setPortal({busy:true,link:'',error:'',copied:false});void api<{link:string}>(`/core/customers/${id}/portal-link`,'POST',{}).then(r=>setPortal({busy:false,link:r.link,error:'',copied:false})).catch(e=>setPortal({busy:false,link:'',error:(e as Error).message,copied:false}))}}><KeyRound size={14}/> {portal.busy?'Making link…':'Portal access link'}</button>}
    {user.manager&&<button type="button" className="desk-secondary cx-danger-action" disabled={deleteBusy} onClick={()=>setDeleteConfirm(v=>!v)}><Trash2 size={14}/> Delete</button>}
   </span>
  </div>
  {portal.error&&<p className="desk-error" role="alert">{portal.error}</p>}{portal.link&&<div className="cx-portal-link" role="status"><p>Give this one-time link to the customer yourself (valid 48 hours, works once). They choose a password, then sign in to the customer portal with their email address.</p><div className="cx-portal-link-row"><input readOnly value={portal.link} aria-label="Portal access link" onFocus={e=>e.currentTarget.select()}/><button type="button" className="desk-secondary" onClick={()=>{void navigator.clipboard?.writeText(portal.link).then(()=>setPortal(p=>({...p,copied:true}))).catch(()=>undefined)}}><Copy size={14}/> {portal.copied?'Copied':'Copy'}</button><button type="button" className="desk-icon" aria-label="Hide link" title="Hide link" onClick={()=>setPortal({busy:false,link:'',error:'',copied:false})}><X size={14}/></button></div></div>}
  {merging&&<CustomerMerge customer={selected} onClose={()=>setMerging(false)} onMerged={(keptId,message)=>{setMerging(false);setDirectoryRefresh(n=>n+1);void openProfile(keptId).then(()=>setProfileNotice(message))}}/>}
  {deleteConfirm&&<div className="desk-error" role="alert"><p>Delete this customer? This cannot be undone, and it is refused while they still have open tickets.</p><button type="button" className="desk-secondary cx-danger-action" disabled={deleteBusy} onClick={()=>void deleteCustomer()}>{deleteBusy?'Deleting…':'Delete customer'}</button> <button type="button" className="desk-secondary cx-danger-action" onClick={()=>setDeleteConfirm(false)}>Keep customer</button></div>}
  {profileTab==='overview'&&<>
  <CustomerStats customerId={selected.id}/>
  <CustomerLabels customerId={selected.id} canWrite={canCreate}/>
  <form className="new-customer-intake" onSubmit={e=>void saveProfile(e)} aria-label="Customer 360 profile"><header><div><h2>{selected.name}</h2><p>{selected.email||'No email'}{selected.organization?` · ${selected.organization}`:''}</p></div><button type="button" className="desk-icon" aria-label="Close customer profile" title="Close customer profile" onClick={()=>closeProfile()}><X size={17}/></button></header><fieldset disabled={!canCreate||saving||profileUncertain}><div className="new-ticket-pair"><label>First name<input required maxLength={80} value={selected.firstname} onChange={e=>setSelected({...selected,firstname:e.target.value})}/></label><label>Last name<input maxLength={80} value={selected.lastname} onChange={e=>setSelected({...selected,lastname:e.target.value})}/></label></div><label>Phone<input maxLength={100} value={selected.phone} onChange={e=>setSelected({...selected,phone:e.target.value})}/></label><label>Internal handling notes<span>Visible only to support staff</span><textarea rows={3} maxLength={4000} value={selected.note} onChange={e=>setSelected({...selected,note:e.target.value})}/></label><label className="checkbox"><input type="checkbox" checked={selected.vip} onChange={e=>setSelected({...selected,vip:e.target.checked})}/> VIP priority customer</label></fieldset>{profileError&&<p className="desk-error" role="alert">{profileError}</p>}{profileNotice&&<p className="library-visibility" role="status">{profileNotice}</p>}{profileUncertain&&<div className="new-ticket-recovery" role="alert"><p>This profile save has no confirmed result. It will not be retried automatically.</p><button type="button" className="desk-secondary" disabled={profileLoading} onClick={()=>void checkProfile()}>Check saved profile</button><button type="button" className="new-ticket-restart" onClick={()=>{setProfileUncertain(false);setProfileError('')}}>Dismiss and continue editing</button></div>}<footer><a className="desk-secondary" href={'#tickets?customer='+selected.id+'&view=all'}>View support history<ArrowUpRight size={14}/></a>{canCreate&&<button type="submit" className="desk-primary" disabled={saving||profileUncertain}>{saving?'Saving…':'Save profile'}</button>}</footer></form>


  <form className="new-customer-intake" onSubmit={e=>void saveConsent(e)} aria-label="Communication consent ledger" aria-busy={consentLoading||consentSaving}>
   <header><div><h3>Communication consent ledger</h3>{!consent&&consentLoading?<LoadingState compact label="Loading consent status…"/>:<p>{consent?(consent.updated_at?'Last updated '+dateTime(consent.updated_at):'Default preferences · not yet explicitly recorded'):'Consent status unavailable'}</p>}</div></header>
   {consentLoading&&!consentDraft&&<LoadingState label="Loading communication consent…"/>}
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


  <section className="new-customer-intake cx-customer-contracts" aria-label="Customer contracts">
   <header><div><h3>Contracts</h3>{contractsLoading?<LoadingState compact label="Loading contracts…"/>:<p>{contracts.length?`Support cover for ${selected.organization||'this customer’s account'}`:'No contracts for this customer’s account'}</p>}</div></header>
   {contractsError&&<p className="desk-error" role="alert">{contractsError} <button type="button" onClick={()=>void loadContracts(selected.id)}>Retry loading contracts</button></p>}
   {contracts.length>0&&contracts.map(contract=><div className="cx-customer-contract-row" key={contract.id}><span><strong>{contract.name}</strong><small>{contract.number}{contract.account_name?` · ${contract.account_name}`:''}{contract.product?` · ${contract.product}`:''}</small></span><span><span className={`cx-expiry-badge cx-expiry-${contract.status==='cancelled'?'muted':expiryTone(contract.expiry_status)}`}>{contract.status==='cancelled'?'Cancelled':expiryLine(contract.expiry_status,contract.days_left)}</span> <a href={'#contracts/'+contract.id}>View contract</a></span></div>)}
  </section>
  </>}
  {profileTab!=='overview'&&<CustomerProfileTabs key={profileTab+selected.id} customerId={selected.id} initialTab={profileTab}/>}
 </>}
 <div className="cx-mode-toggle" role="tablist" aria-label="Directory">
  <button role="tab" aria-selected={mode==='contacts'} className={mode==='contacts'?'selected':''} onClick={()=>setMode('contacts')}><Users size={15}/> Contacts</button>
  <button role="tab" aria-selected={mode==='accounts'} className={mode==='accounts'?'selected':''} onClick={()=>setMode('accounts')}><Building2 size={15}/> Accounts</button>
 </div>
 {mode==='accounts'?<CustomerAccounts/>:<>
  <div className="cx-directory-bar">
   <div className="cx-view-row" role="group" aria-label="Contact views">
    {(Object.keys(VIEW_LABELS) as DirectoryView[]).map(item=><button key={item} type="button" className={view===item?'selected':''} aria-pressed={view===item} onClick={()=>{setView(item);setPage(1)}}>{VIEW_LABELS[item]}</button>)}
   </div>
   {(labelsInUse.length>0||label)&&<label>Label <select aria-label="Filter contacts by label" value={label} onChange={e=>{setLabel(e.target.value);setPage(1)}}><option value="">Any label</option>{[...new Set([...labelsInUse,...(label?[label]:[])])].map(item=><option key={item} value={item}>{item}</option>)}</select></label>}
   <label>Sort <select aria-label="Sort contacts" value={sort} onChange={e=>{setSort(e.target.value as DirectorySort);setPage(1)}}>{(Object.keys(SORT_LABELS) as DirectorySort[]).map(item=><option key={item} value={item}>{SORT_LABELS[item]}</option>)}</select></label>
   {savedViews.length>0&&<div className="cx-saved-views" aria-label="Saved views">{savedViews.map(saved=><span key={saved.id}><button type="button" onClick={()=>applyView(saved)}>{saved.name}</button><button type="button" aria-label={'Delete saved view '+saved.name} onClick={()=>void removeView(saved.id)}>×</button></span>)}</div>}
   <span className="cx-save-view"><input aria-label="Name for this view" placeholder="Save this view as…" value={viewName} maxLength={80} onChange={e=>setViewName(e.target.value)}/><button type="button" className="desk-secondary" disabled={!viewName.trim()} onClick={()=>void saveCurrentView()}>Save view</button></span>
  </div>
  {viewNotice&&<p className="library-visibility" role="status">{viewNotice}</p>}
  <div className="cx-az-strip" role="group" aria-label="Jump to a letter">
   <button type="button" className={initial===''?'selected':''} aria-pressed={initial===''} onClick={()=>{setInitial('');setPage(1)}}>All</button>
   {AZ_LETTERS.map(letter=><button key={letter} type="button" className={initial===letter?'selected':''} aria-pressed={initial===letter} onClick={()=>{setInitial(letter);setPage(1)}}>{letter}</button>)}
  </div>
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {query.trim().length>=2?(
   loading?<LoadingState>Searching the customer directory…</LoadingState>
   :!rows.length?<EmptyState><Users size={30}/><h2>No customers match this search</h2><p>Try a different name or email, or clear the search to start again.</p><button type="button" className="desk-secondary" onClick={()=>setQuery('')}>Clear search</button></EmptyState>
   :<DirectoryTable rows={rows} onOpen={id=>void openProfile(id)}/>
  ):(
   loading&&rows.length===0?<LoadingState>Loading the customer directory…</LoadingState>
   :!rows.length?<EmptyState><Users size={30}/><h2>No customers in this view</h2><p>{view==='spam'?'No contacts are flagged as spam.':view==='favorites'?'No favourites yet — mark a contact as a favourite from their profile.':view==='mine'?'You are not following any contacts yet.':'No contacts found for this letter or view.'}</p>{initial&&<button type="button" className="desk-secondary" onClick={()=>{setInitial('');setPage(1)}}>Clear letter filter</button>}{label&&<button type="button" className="desk-secondary" onClick={()=>{setLabel('');setPage(1)}}>Clear label filter</button>}</EmptyState>
   :<><DirectoryTable rows={rows} onOpen={id=>void openProfile(id)}/>
    <div className="cx-directory-footer">
     <span>{browseMeta?`${browseMeta.total_in_scan} ${browseMeta.total_in_scan===1?'customer':'customers'} shown`:''}{browseMeta?.scan_capped?' · only the first 300 are listed; search to find anyone else.':''}</span>
     {browseMeta?.next_page&&<button type="button" className="desk-secondary" disabled={loading} onClick={()=>setPage(browseMeta.next_page!)}>Next page</button>}
     {page>1&&<button type="button" className="desk-secondary" disabled={loading} onClick={()=>setPage(page-1)}>Previous page</button>}
    </div></>
  )}
  <CustomerDataAdmin canCreate={canCreate}/>
 </>}
</section>
}

function DirectoryTable({rows,onOpen}:{rows:DirectoryRow[];onOpen:(id:number)=>void}){
 return <table className="customer-table"><thead><tr><th>Customer</th><th>Email</th><th>Phone</th><th>Support history</th></tr></thead><tbody>{rows.map(c=><tr key={c.id}><td data-label="Customer"><button type="button" className="text-button customer-name" onClick={()=>onOpen(c.id)}><span className="customer-avatar">{initials(c.name)}</span>{c.name}{c.favorite&&<Star size={13} aria-label="Favourite"/>}{c.spam&&<span className="cx-spam-badge">Flagged as spam</span>}</button>{c.labels&&c.labels.length>0&&<span className="cx-label-chips cx-label-chips-small">{c.labels.map(l=><span key={l} className="cx-label-chip">{l}</span>)}</span>}</td><td data-label="Email"><Mail size={14}/>{c.email||'—'}</td><td data-label="Phone"><Phone size={14}/>{c.phone||'—'}</td><td data-label="Support history"><a href={'#tickets?customer='+c.id+'&view=all'}>View tickets<ArrowUpRight size={14}/></a></td></tr>)}</tbody></table>

}
