import {useCallback,useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {presentDate} from './present'
import {AlertTriangle,CalendarClock,FileText,Plus,Search,ShieldCheck,Trash2,X} from 'lucide-react'
import {api,dateTime} from './types'
import {ticketByNumber,ticketIdFor,ticketNumberOf} from './ticketNumber'
import {stateLabel} from './ticketCore'
import type {Group,User} from './types'
import {isUncertainWriteError} from './adminValidation'
import {expiryLine,expiryTone,parseTypedDate,validateContractInput,validateSupportPlanInput} from './contractValidation'

type Contract={id:string;group_id:number;owner_id:number|null;name:string;number:string;account_id:number;account_name:string|null;product:string;start_date:string;end_date:string|null;support_plan_id:string;support_plan_name:string|null;description:string;notify_agent_ids:number[];ticket_id:number|null;linked_ticket_count:number;status:string;expiry_status:string;days_left:number|null;created_at:string;updated_at:string}
type LinkedTicket={id:number;number:string|null;title:string|null;state:string|null}
type ContractDetail=Contract&{linked_tickets:LinkedTicket[];owner_name:string;notify_agents:{id:number;name:string}[];sla_policy:{id:string;name:string;first_response_minutes:number;resolution_minutes:number}|null}
type SupportPlan={id:string;group_id:number;name:string;kind:'ticket_based'|'unlimited';sla_policy_id:string;sla_policy_name:string|null;first_response_minutes:number|null;resolution_minutes:number|null;ticket_allowance:number|null;description:string;active:boolean;created_at:string}
type SlaPolicy={id:string;name:string;first_response_minutes:number;resolution_minutes:number}
type Account={id:number;name:string;active:boolean}
type AgentHit={id:number;name:string}
type ExpiryNotification={id:string;contract_id:string;contract_name:string;contract_number:string;ticket_id:number|null;end_date:string;days_left:number|null;expiry_status:string;contract_missing:boolean;notified_at:string}

const VIEWS=[['all','All contracts'],['active','Active'],['expiring_soon','Expiring soon'],['expired','Expired'],['cancelled','Cancelled'],['no_expiry','No end date']] as const
type View=typeof VIEWS[number][0]

/** Account lookup that matches existing accounts first.
 *
 * Zoho's contract form offered to create a NEW account when the
 * agent typed an existing account's name (audit §11). This picker
 * searches first and only shows "Create new account" when the
 * search genuinely returns no match; the server re-checks and
 * returns the existing account on an exact name match. */
function AccountPicker({value,onChange}:{value:Account|null;onChange:(account:Account|null)=>void}){
 const [query,setQuery]=useState(value?.name||'')
 const [hits,setHits]=useState<Account[]>([])
 const [searched,setSearched]=useState(false)
 const [searching,setSearching]=useState(false)
 const [creating,setCreating]=useState(false)
 const [error,setError]=useState('')
 const [notice,setNotice]=useState('')
 useEffect(()=>{
  if(query.trim().length<2||(value&&query===value.name)){setHits([]);setSearched(false);return}
  setSearching(true)
  const timer=setTimeout(()=>{
   api<{items:Account[]}>('/desk/accounts?q='+encodeURIComponent(query.trim()))
    .then(res=>{setHits(res.items);setSearched(true);setError('')})
    .catch(e=>setError((e as Error).message))
    .finally(()=>setSearching(false))
  },250)
  return()=>clearTimeout(timer)
 },[query,value])
 function pick(account:Account){onChange(account);setQuery(account.name);setHits([]);setSearched(false);setNotice('')}
 async function createNew(){
  const name=query.trim()
  if(!name||creating)return
  setCreating(true);setError('');setNotice('')
  try{
   const res=await api<{account:Account;duplicate:boolean}>('/desk/accounts','POST',{name})
   if(res.duplicate)setNotice(`Matched the existing account “${res.account.name}” — no duplicate was created.`)
   pick(res.account)
  }catch(e){setError((e as Error).message)}
  finally{setCreating(false)}
 }
 return<div className="cx-account-picker">
  <div className="cx-account-row">
   <input aria-label="Account name" autoComplete="off" placeholder="Type an account name to search…" value={query} onChange={e=>{setQuery(e.target.value);if(value)onChange(null);setNotice('')}}/>
   {value&&<button type="button" className="desk-icon" aria-label="Clear account" title="Clear account" onClick={()=>{onChange(null);setQuery('');setHits([]);setSearched(false)}}><X size={16}/></button>}
  </div>
  {searching&&<p role="status">Searching accounts…</p>}
  {hits.length>0&&<ul className="cx-picker-results" role="listbox" aria-label="Matching accounts">{hits.map(account=><li key={account.id}><button type="button" onClick={()=>pick(account)}>{account.name}<small>{account.active?'Account':'Inactive account'}</small></button></li>)}</ul>}
  {searched&&hits.length===0&&query.trim().length>=2&&<div className="cx-no-match" role="status"><p>No account matches “{query.trim()}”.</p><button type="button" className="desk-secondary" disabled={creating} onClick={()=>void createNew()}>{creating?'Creating…':`Create new account “${query.trim()}”`}</button></div>}
  {notice&&<p className="library-visibility" role="status">{notice}</p>}
  {error&&<p className="desk-error" role="alert">{error}</p>}
 </div>
}

/** Support-plan picker with real search over the loaded plans — typing
 * "Standard" finds the Standard plan instead of scrolling a long select. */
function PlanPicker({plans,value,onChange}:{plans:SupportPlan[];value:string;onChange:(id:string)=>void}){
 const selected=plans.find(p=>p.id===value)||null
 const [query,setQuery]=useState(selected?.name||'')
 const [open,setOpen]=useState(false)
 const hits=query.trim().length===0?plans:plans.filter(p=>p.name.toLowerCase().includes(query.trim().toLowerCase()))
 function pick(plan:SupportPlan){onChange(plan.id);setQuery(plan.name);setOpen(false)}
 return<div className="cx-account-picker">
  <div className="cx-account-row">
   <input aria-label="Support plan" autoComplete="off" placeholder="Type a plan name to search…" value={query} onFocus={()=>setOpen(true)} onChange={e=>{setQuery(e.target.value);if(value)onChange('');setOpen(true)}}/>
   {selected&&<button type="button" className="desk-icon" aria-label="Clear support plan" title="Clear support plan" onClick={()=>{onChange('');setQuery('');setOpen(false)}}><X size={16}/></button>}
  </div>
  {open&&hits.length>0&&<ul className="cx-picker-results" role="listbox" aria-label="Matching support plans">{hits.map(plan=><li key={plan.id}><button type="button" onClick={()=>pick(plan)}>{plan.name}<small>{plan.kind==='ticket_based'?`${plan.ticket_allowance} tickets`:'unlimited'} · {plan.sla_policy_name||'SLA'}</small></button></li>)}</ul>}
  {open&&hits.length===0&&<p className="cx-no-match" role="status">No support plan matches “{query.trim()}”.</p>}
  {selected&&<p className="library-visibility" role="status">Selected: {selected.name} — {selected.kind==='ticket_based'?`${selected.ticket_allowance} tickets`:'unlimited'} · {selected.sla_policy_name||'SLA'}</p>}
 </div>
}


/** A date field that accepts typed dates.
 *
 * Zoho's picker rejected typed dates (audit §11). This field is a
 * plain text input first — type YYYY-MM-DD, 31 Dec 2026 or
 * 31/12/2026 and it is validated live — with a native date picker
 * beside it for agents who prefer to pick. */
function DateField({label,value,onChange,required,hint}:{label:string;value:string;onChange:(value:string)=>void;required?:boolean;hint?:string}){
 const parsed=parseTypedDate(value)
 const iso=parsed.ok?parsed.iso:''
 const showError=value.trim()!==''&&!parsed.ok
 return<label className="cx-date-field"><span>{label}{required?' *':''}</span>
  <span className="cx-date-inputs">
   <input type="text" inputMode="numeric" autoComplete="off" placeholder="2026-12-31 or 31 Dec 2026" value={value} required={required} aria-invalid={showError} onChange={e=>onChange(e.target.value)}/>
   <input type="date" aria-label={label+' — pick a date'} value={iso} onChange={e=>{if(e.target.value)onChange(e.target.value)}}/>
  </span>
  {hint&&<small>{hint}</small>}
  {showError&&!parsed.ok&&<small className="error" role="alert">{parsed.error}</small>}
 </label>
}

function NotifyAgentsPicker({value,onChange}:{value:AgentHit[];onChange:(agents:AgentHit[])=>void}){
 const [query,setQuery]=useState('')
 const [hits,setHits]=useState<AgentHit[]>([])
 const [error,setError]=useState('')
 const pickedIds=value.map(agent=>agent.id).join(',')
 useEffect(()=>{
  if(query.trim().length<2){setHits([]);return}
  let cancelled=false
  const timer=setTimeout(()=>{
   api<AgentHit[]>('/people?q='+encodeURIComponent(query.trim()))
    .then(rows=>{if(!cancelled)setHits(rows.filter(row=>!pickedIds.split(',').includes(String(row.id))))})
    .catch(e=>{if(!cancelled)setError((e as Error).message)})
  },250)
  return()=>{cancelled=true;clearTimeout(timer)}
 },[query,pickedIds])
 return<div className="cx-notify-picker">
  <div className="cx-chip-row">{value.map(agent=><span className="cx-chip" key={agent.id}>{agent.name}<button type="button" aria-label={`Remove ${agent.name}`} onClick={()=>onChange(value.filter(item=>item.id!==agent.id))}><X size={13}/></button></span>)}{value.length===0&&<EmptyState compact>No agents chosen — nobody will be told when this contract nears expiry.</EmptyState>}</div>
  {value.length<8&&<input aria-label="Search agents to notify" autoComplete="off" placeholder="Search agents to notify about expiry…" value={query} onChange={e=>setQuery(e.target.value)}/>}
  {hits.length>0&&<ul className="cx-picker-results" role="listbox" aria-label="Matching agents">{hits.map(agent=><li key={agent.id}><button type="button" onClick={()=>{onChange([...value,agent]);setQuery('');setHits([])}}>{agent.name}<small>Team member</small></button></li>)}</ul>}
  {error&&<p className="desk-error" role="alert">{error}</p>}
 </div>
}

function ExpiryBadge({contract}:{contract:{expiry_status:string;days_left:number|null;status:string}}){
 if(contract.status==='cancelled')return<span className="cx-expiry-badge cx-expiry-muted">Cancelled</span>
 const tone=expiryTone(contract.expiry_status)
 return<span className={`cx-expiry-badge cx-expiry-${tone}`}>{expiryLine(contract.expiry_status,contract.days_left)}</span>
}

export default function Contracts({user,groups}:{user:User;groups:Group[]}){
 const writableGroups=groups.filter(g=>g.can_write!==false)
 const canCreate=writableGroups.length>0
 const canManage=user.manager&&writableGroups.length>0
 const [tab,setTab]=useState<'contracts'|'plans'>('contracts')
 const [contracts,setContracts]=useState<Contract[]>([])
 const [total,setTotal]=useState(0)
 const [loading,setLoading]=useState(true)
 const [error,setError]=useState('')
 const [notice,setNotice]=useState('')
 const [view,setView]=useState<View>('all')
 const [query,setQuery]=useState('')
 const [search,setSearch]=useState('')
 const [sort,setSort]=useState('created')
 const [direction,setDirection]=useState('desc')
 const [groupFilter,setGroupFilter]=useState(0)
 const [layout,setLayout]=useState<'classic'|'table'>('classic')
 const [selected,setSelected]=useState<ContractDetail|null>(null)
 const [detailLoading,setDetailLoading]=useState(false)
 const [showForm,setShowForm]=useState(false)
 const [formKey,setFormKey]=useState(0)
 const [editing,setEditing]=useState<Contract|null>(null)
 const [confirmDeleteId,setConfirmDeleteId]=useState('')
 const [linkTicketId,setLinkTicketId]=useState('')
 const [linkError,setLinkError]=useState('')
 const [notifications,setNotifications]=useState<ExpiryNotification[]>([])
 const [notifLoading,setNotifLoading]=useState(false)
 const [checking,setChecking]=useState(false)

 const [plans,setPlans]=useState<SupportPlan[]>([])
 const [policies,setPolicies]=useState<SlaPolicy[]>([])
 const [plansLoading,setPlansLoading]=useState(false)
 const [planError,setPlanError]=useState('')
 const [showPlanForm,setShowPlanForm]=useState(false)
 const [editingPlan,setEditingPlan]=useState<SupportPlan|null>(null)
 const [planName,setPlanName]=useState('')
 const [planKind,setPlanKind]=useState<'ticket_based'|'unlimited'>('ticket_based')
 const [planPolicyId,setPlanPolicyId]=useState('')
 const [planAllowance,setPlanAllowance]=useState('10')
 const [planDescription,setPlanDescription]=useState('')
 const [planActive,setPlanActive]=useState(true)
 const [planGroupId,setPlanGroupId]=useState(writableGroups[0]?.id||0)
 const [planFormError,setPlanFormError]=useState('')
 const [planSaving,setPlanSaving]=useState(false)
 const [planUncertain,setPlanUncertain]=useState(false)

 const [name,setName]=useState('')
 const [number,setNumber]=useState('')
 const [account,setAccount]=useState<Account|null>(null)
 const [product,setProduct]=useState('')
 const [startDate,setStartDate]=useState('')
 const [endDate,setEndDate]=useState('')
 const [planId,setPlanId]=useState('')
 const [editTicket,setEditTicket]=useState<{id:number;number:string|null}|null>(null)
 const [description,setDescription]=useState('')
 const [notifyAgents,setNotifyAgents]=useState<AgentHit[]>([])
 const [ticketId,setTicketId]=useState('')
 const [formGroupId,setFormGroupId]=useState(writableGroups[0]?.id||0)
 const [formError,setFormError]=useState('')
 const [saving,setSaving]=useState(false)
 const [uncertain,setUncertain]=useState(false)

 useEffect(()=>{
  const timer=setTimeout(()=>setSearch(query),250)
  return()=>clearTimeout(timer)
 },[query])

 const load=useCallback(async()=>{
  setLoading(true);setError('')
  try{
   const params=new URLSearchParams({view,sort,direction,limit:'50',offset:'0'})
   if(search.trim())params.set('q',search.trim())
   if(groupFilter>0)params.set('group_id',String(groupFilter))
   const res=await api<{items:Contract[];total:number}>('/desk/contracts?'+params.toString())
   setContracts(res.items);setTotal(res.total)
  }catch(e){setError((e as Error).message)}
  finally{setLoading(false)}
 },[view,search,sort,direction,groupFilter])

 useEffect(()=>{void load()},[load])

 const loadPlans=useCallback(async()=>{
  setPlansLoading(true);setPlanError('')
  try{
   const [planRes,policyRes]=await Promise.all([
    api<{items:SupportPlan[]}>('/desk/support-plans'),
    api<{items:SlaPolicy[]}>('/desk/sla-policies'),
   ])
   setPlans(planRes.items);setPolicies(policyRes.items)
  }catch(e){setPlanError((e as Error).message)}
  finally{setPlansLoading(false)}
 },[])

 // Plans feed the contract form's plan picker as well as the plans
 // tab, so they load with the page — not only when the tab opens.
 useEffect(()=>{void loadPlans()},[loadPlans])

 const loadNotifications=useCallback(async()=>{
  setNotifLoading(true)
  try{
   const res=await api<{items:ExpiryNotification[]}>('/desk/contracts/expiry-notifications')
   setNotifications(res.items)
  }catch{setNotifications([])}
  finally{setNotifLoading(false)}
 },[])

 useEffect(()=>{void loadNotifications()},[loadNotifications])

 function openNew(){
  setEditing(null);setName('');setNumber('');setAccount(null);setProduct('');setStartDate('');setEndDate('');setPlanId('');setDescription('');setNotifyAgents([]);setTicketId('');setFormGroupId(writableGroups[0]?.id||0);setFormError('');setUncertain(false);setFormKey(key=>key+1);setShowForm(true)
 }

 function openEdit(contract:Contract){
  setEditing(contract);setName(contract.name);setNumber(contract.number);setAccount(contract.account_id?{id:contract.account_id,name:contract.account_name||'Account',active:true}:null);setProduct(contract.product);setStartDate(contract.start_date);setEndDate(contract.end_date||'');setPlanId(contract.support_plan_id);setDescription(contract.description)
  // Keep the chosen notify agents: names from the open detail when
  // available, otherwise the ids with a plain label (the server
  // validates the ids; names are display-only here).
  setNotifyAgents(selected?.id===contract.id?selected.notify_agents:contract.notify_agent_ids.map(id=>({id,name:'Team member'})))
  setTicketId('');setEditTicket(contract.ticket_id?{id:contract.ticket_id,number:null}:null);if(contract.ticket_id){const linked=contract.ticket_id;ticketNumberOf(linked).then(n=>{setEditTicket(t=>t&&t.id===linked?{...t,number:n}:t);setTicketId(v=>v===''?n:v)},()=>{})};setFormGroupId(contract.group_id);setFormError('');setUncertain(false);setFormKey(key=>key+1);setShowForm(true)
 }

 async function openDetail(contract:Contract){
  setDetailLoading(true);setSelected(null)
  try{
   const detail=await api<ContractDetail>('/desk/contracts/'+contract.id)
   setSelected(detail)
  }catch(e){setError((e as Error).message)}
  finally{setDetailLoading(false)}
 }

 async function submitContract(e:React.FormEvent){
  e.preventDefault()
  if(!canCreate||saving||uncertain||!account)return
  const start=parseTypedDate(startDate)
  const end=endDate.trim()?parseTypedDate(endDate):{ok:true as const,iso:''}
  const validation=validateContractInput({name,number,account_id:account.id,product,start_date:startDate,end_date:endDate,support_plan_id:planId,description,notify_agent_ids:notifyAgents.map(a=>a.id),ticket_id:ticketId})
  if(validation){setFormError(validation);return}
  setSaving(true);setFormError('');setNotice('')
  // Editing keeps the linked ticket unless the field was changed (its number may still be loading).
  const linkedTicketId=async()=>{const typed=ticketId.trim();if(editing&&editTicket&&(editTicket.number===null?typed==='':typed===editTicket.number))return editTicket.id;return ticketIdFor(typed)}
  try{
   const shared={name:name.trim(),number:number.trim(),product:product.trim(),start_date:start.ok?start.iso:startDate,end_date:end.ok&&end.iso?end.iso:null,support_plan_id:planId,description:description.trim(),notify_agent_ids:notifyAgents.map(a=>a.id),ticket_id:await linkedTicketId()}
   if(editing){
    // The update model forbids group/account creation fields; the
    // account can still change, through its own update field.
    await api('/desk/contracts/'+editing.id,'PUT',{...shared,account_id:account.id})
    setNotice(`Contract “${name.trim()}” saved.`)
   }else{
    const created=await api<Contract>('/desk/contracts','POST',{...shared,group_id:formGroupId,account_id:account.id})
    setNotice(`Contract “${created.name}” created as ${created.number}.`)
   }
   setShowForm(false);setEditing(null);setUncertain(false)
   await load()
   if(editing)await openDetail(editing)
  }catch(err){
   if(isUncertainWriteError(err)){setUncertain(true);setFormError((err as Error).message+' Reload the contracts list before submitting again.')}
   else setFormError((err as Error).message)
  }finally{setSaving(false)}
 }

 async function removeContract(contract:Contract){
  if(confirmDeleteId!==contract.id){setConfirmDeleteId(contract.id);return}
  setConfirmDeleteId('');setError('');setNotice('')
  try{
   await api(`/desk/contracts/${contract.id}/delete`,'POST',{})
   setNotice(`Contract “${contract.name}” deleted.`)
   if(selected?.id===contract.id)setSelected(null)
   await load()
  }catch(err){
   if(isUncertainWriteError(err)){setUncertain(true);setError((err as Error).message+' Reload the list to confirm whether it was removed.')}
   else setError((err as Error).message)
  }
 }

 async function cancelContract(contract:Contract){
  setError('');setNotice('')
  try{
   await api('/desk/contracts/'+contract.id,'PUT',{status:'cancelled'})
   setNotice(`Contract “${contract.name}” cancelled. Its history is kept.`)
   await load();await openDetail(contract)
  }catch(e){setError((e as Error).message)}
 }

 async function linkTicket(contract:Contract){
  setLinkError('')
  try{
   const {id:ticketDbId,number:id}=await ticketByNumber(linkTicketId)
   const res=await api<{duplicate:boolean}>('/desk/contracts/'+contract.id+'/tickets','POST',{ticket_id:ticketDbId})
   setNotice(res.duplicate?`Ticket #${id} is already linked to this contract.`:`Ticket #${id} linked to this contract.`)
   setLinkTicketId('')
   await openDetail(contract);await load()
  }catch(e){setLinkError((e as Error).message)}
 }

 async function unlinkTicket(contract:Contract,ticket:LinkedTicket){
  setLinkError('')
  try{
   await api(`/desk/contracts/${contract.id}/tickets/${ticket.id}/delete`,'POST',{})
   setNotice(`Ticket #${ticket.number??ticket.id} unlinked from this contract.`)
   await openDetail(contract);await load()
  }catch(e){setLinkError((e as Error).message)}
 }

 async function runExpiryCheck(){
  if(!canManage||checking)return
  setChecking(true);setError('');setNotice('')
  try{
   const res=await api<{checked:number;expiring:number;notified:number;already_notified:number}>('/desk/contracts/expiry-check','POST',{window_days:30})
   setNotice(`Checked ${res.checked} contracts — ${res.expiring} expiring within 30 days, ${res.notified} agents notified (${res.already_notified} already notified).`)
   await loadNotifications()
  }catch(e){setError((e as Error).message)}
  finally{setChecking(false)}
 }

 async function acknowledge(note:ExpiryNotification){
  try{
   await api(`/desk/contracts/expiry-notifications/${note.id}/acknowledge`,'POST',{})
   setNotifications(old=>old.filter(item=>item.id!==note.id))
  }catch(e){setError((e as Error).message)}
 }

 function openPlanNew(){
  setEditingPlan(null);setPlanName('');setPlanKind('ticket_based');setPlanPolicyId('');setPlanAllowance('10');setPlanDescription('');setPlanActive(true);setPlanGroupId(writableGroups[0]?.id||0);setPlanFormError('');setPlanUncertain(false);setShowPlanForm(true)
 }

 function openPlanEdit(plan:SupportPlan){
  setEditingPlan(plan);setPlanName(plan.name);setPlanKind(plan.kind);setPlanPolicyId(plan.sla_policy_id);setPlanAllowance(plan.ticket_allowance===null?'':String(plan.ticket_allowance));setPlanDescription(plan.description);setPlanActive(plan.active);setPlanGroupId(plan.group_id);setPlanFormError('');setPlanUncertain(false);setShowPlanForm(true)
 }

 async function submitPlan(e:React.FormEvent){
  e.preventDefault()
  if(!canManage||planSaving||planUncertain)return
  const validation=validateSupportPlanInput({name:planName,kind:planKind,sla_policy_id:planPolicyId,ticket_allowance:planAllowance,description:planDescription})
  if(validation){setPlanFormError(validation);return}
  setPlanSaving(true);setPlanFormError('');setNotice('')
  const shared={name:planName.trim(),kind:planKind,sla_policy_id:planPolicyId,ticket_allowance:planKind==='ticket_based'?Number(planAllowance):null,description:planDescription.trim(),active:planActive}
  try{
   if(editingPlan){
    // The update model forbids group_id; the plan stays in its group.
    await api('/desk/support-plans/'+editingPlan.id,'PUT',shared)
    setNotice(`Support plan “${planName.trim()}” saved.`)
   }else{
    await api('/desk/support-plans','POST',{...shared,group_id:planGroupId})
    setNotice(`Support plan “${planName.trim()}” created.`)
   }
   setShowPlanForm(false);setEditingPlan(null);setPlanUncertain(false)
   await loadPlans()
  }catch(err){
   if(isUncertainWriteError(err)){setPlanUncertain(true);setPlanFormError((err as Error).message+' Reload the plans before submitting again.')}
   else setPlanFormError((err as Error).message)
  }finally{setPlanSaving(false)}
 }

 async function removePlan(plan:SupportPlan){
  if(!canManage)return
  setPlanError('');setNotice('')
  try{
   await api(`/desk/support-plans/${plan.id}/delete`,'POST',{})
   setNotice(`Support plan “${plan.name}” deleted.`)
   await loadPlans()
  }catch(e){setPlanError((e as Error).message)}
 }

 const groupName=(id:number)=>groups.find(g=>g.id===id)?.name||'Department'

 return<section className="desk-customers cx-contracts" aria-label="Contracts and support plans">
  <header className="cx-sticky-head"><div><h1>Contracts</h1><p>Support cover per account, with the plan and SLA behind it — and a warning before it runs out.</p></div>
   {tab==='contracts'&&<label className="desk-search"><Search size={16}/><input aria-label="Search contracts" placeholder="Search contracts…" value={query} onChange={e=>setQuery(e.target.value)}/></label>}
   {tab==='contracts'&&canCreate&&!showForm&&<button className="desk-primary" onClick={openNew}><Plus size={16}/> New contract</button>}
   {tab==='plans'&&canManage&&!showPlanForm&&<button className="desk-primary" onClick={openPlanNew}><Plus size={16}/> New support plan</button>}
  </header>

  <div className="cx-contracts-tabs" role="tablist" aria-label="Contracts sections">
   <button type="button" role="tab" aria-selected={tab==='contracts'} className={tab==='contracts'?'selected':''} onClick={()=>setTab('contracts')}><FileText size={15}/> Contracts</button>
   <button type="button" role="tab" aria-selected={tab==='plans'} className={tab==='plans'?'selected':''} onClick={()=>setTab('plans')}><ShieldCheck size={15}/> Support plans</button>
  </div>

  {notice&&<p className="library-visibility" role="status">{notice}</p>}
  {error&&<p className="desk-error" role="alert">{error}</p>}

  {tab==='contracts'&&<>
   <section className="cx-expiry-panel" aria-label="Contract expiry">
    <header><div><h2><CalendarClock size={16}/> Expiry warnings</h2><p>Contracts ending within 30 days. The check notifies each contract's chosen agents once per end date — it never notifies twice for the same expiry.</p></div>
    {canManage&&<button className="desk-secondary" disabled={checking} onClick={()=>void runExpiryCheck()}>{checking?'Checking…':'Run expiry check'}</button>}</header>
    {notifLoading?<LoadingState label="Loading expiry warnings…"/>:notifications.length===0?<p className="cx-expiry-none">Nothing expiring soon for you. {canManage?'Run the check to refresh this list.':'Ask a manager to run the check.'}</p>:<ul className="cx-expiry-list">{notifications.map(note=><li key={note.id}><span><strong>{note.contract_name}</strong> · {note.contract_number} — {expiryLine(note.expiry_status,note.days_left)}{note.contract_missing?' · contract no longer exists':''}</span><span className="cx-expiry-actions"><a className="desk-secondary" href={'#contracts/'+note.contract_id}>View contract</a><button type="button" className="desk-secondary" onClick={()=>void acknowledge(note)}>Acknowledge</button></span></li>)}</ul>}
    {!canManage&&<p className="composer-channel-note">Only managers run the expiry check. The warnings above are the ones addressed to you.</p>}
   </section>

   <div className="cx-contracts-controls">
    <div className="cx-view-row" role="group" aria-label="Contract views">{VIEWS.map(([key,label])=><button key={key} type="button" className={view===key?'selected':''} aria-pressed={view===key} onClick={()=>setView(key)}>{label}</button>)}</div>
    <label>Department <select value={groupFilter} onChange={e=>setGroupFilter(Number(e.target.value))}><option value={0}>All departments</option>{groups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}</select></label>
    <label>Sort <select value={sort} onChange={e=>setSort(e.target.value)}><option value="created">Recently added</option><option value="end_date">End date</option><option value="name">Name</option><option value="days_left">Days left</option></select></label>
    <label>Order <select value={direction} onChange={e=>setDirection(e.target.value)}><option value="desc">Latest first</option><option value="asc">Oldest first</option></select></label>
    <label>View <select value={layout} onChange={e=>setLayout(e.target.value as 'classic'|'table')}><option value="classic">Classic</option><option value="table">Table</option></select></label>
   </div>

   {showForm&&<form key={formKey} className="new-customer-intake cx-contract-form" onSubmit={e=>void submitContract(e)} aria-label={editing?'Edit contract':'New contract'}>
    <header><div><h2>{editing?'Edit contract':'New contract'}</h2><p>{editing?`Editing ${editing.number} — the contract number stays unique in this department.`:'The number is assigned automatically unless you enter one.'}</p></div><button type="button" className="desk-icon" aria-label="Close contract form" title="Close contract form" onClick={()=>{setShowForm(false);setEditing(null)}}><X size={17}/></button></header>
    <div className="new-ticket-pair"><label>Department<select value={formGroupId} onChange={e=>setFormGroupId(Number(e.target.value))}>{writableGroups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}</select></label><label>Contract number<span>Optional — leave blank to auto-assign</span><input maxLength={40} placeholder="e.g. CTR-1-0001" value={number} onChange={e=>setNumber(e.target.value)}/></label></div>
    <label>Contract name *<input required maxLength={120} placeholder="e.g. Acme annual support" value={name} onChange={e=>setName(e.target.value)}/></label>
    <label>Account *<span>Search first — an existing account is matched, never duplicated</span><AccountPicker value={account} onChange={setAccount}/></label>
    <label>Product<span>The product this cover is for, as customers know it</span><input maxLength={120} placeholder="e.g. Priyo Business" value={product} onChange={e=>setProduct(e.target.value)}/></label>
    <div className="new-ticket-pair"><DateField label="Contract start date" required value={startDate} onChange={setStartDate} hint="Type the date or pick it — typed dates are accepted."/><DateField label="Contract end date" value={endDate} onChange={setEndDate} hint="Leave blank for a contract with no end date."/></div>
    <label>Support plan *<PlanPicker plans={plans} value={planId} onChange={setPlanId}/>{plans.length===0&&<small>No support plans yet. <button type="button" className="cx-link-button" onClick={()=>{setShowForm(false);setTab('plans');openPlanNew()}}>Create a support plan first</button>, then come back to this contract.</small>}</label>
    <label>Description<textarea rows={3} maxLength={8000} value={description} onChange={e=>setDescription(e.target.value)}/></label>
    <label>Notify before expiry — choose agents<NotifyAgentsPicker value={notifyAgents} onChange={setNotifyAgents}/></label>
    <label>Link a ticket now<span>Optional — the ticket number, e.g. the case this contract was sold on</span><input inputMode="numeric" placeholder="e.g. 10002" value={ticketId} onChange={e=>setTicketId(e.target.value)}/></label>
    {formError&&<p className="desk-error" role="alert">{formError}</p>}
    {uncertain&&<div className="new-ticket-recovery" role="alert"><p>This contract save has no confirmed result. It will not be retried automatically.</p><button type="button" className="desk-secondary" disabled={loading} onClick={()=>void load()}>Reload contracts</button><button type="button" className="new-ticket-restart" onClick={()=>{setUncertain(false);setFormError('')}}>Dismiss and continue editing</button></div>}
    <footer><span>{editing?'Saving edits the contract in place.':'The owner defaults to you.'}</span><button type="submit" className="desk-primary" disabled={saving||uncertain||!account}>{saving?'Saving…':editing?'Save changes':'Create contract'}</button></footer>
   </form>}

   {selected&&<article className="new-customer-intake cx-contract-detail" aria-label="Contract detail">
    <header><div><h2>{selected.name}</h2><p>{selected.number} · {selected.account_name||'Account'} · {groupName(selected.group_id)}</p></div><button type="button" className="desk-icon" aria-label="Close contract detail" title="Close contract detail" onClick={()=>setSelected(null)}><X size={17}/></button></header>
    <p><ExpiryBadge contract={selected}/></p>
    <dl className="cx-contract-fields">
     <div><dt>Owner</dt><dd>{selected.owner_name}</dd></div>
     <div><dt>Product</dt><dd>{selected.product||'—'}</dd></div>
     <div><dt>Start date</dt><dd>{presentDate(selected.start_date, selected.start_date)}</dd></div>
     <div><dt>End date</dt><dd>{selected.end_date?presentDate(selected.end_date, selected.end_date):'No end date'}</dd></div>
     <div><dt>Support plan</dt><dd>{selected.support_plan_name||'—'}{selected.sla_policy?` — ${selected.sla_policy.name} SLA (first response ${selected.sla_policy.first_response_minutes} min, resolution ${selected.sla_policy.resolution_minutes} min)`:''}</dd></div>
     <div><dt>Notify on expiry</dt><dd>{selected.notify_agents.length?selected.notify_agents.map(a=>a.name).join(', '):'Nobody'}</dd></div>
     <div><dt>Created</dt><dd>{dateTime(selected.created_at)}</dd></div>
    </dl>
    {selected.description&&<p className="cx-contract-description">{selected.description}</p>}
    <h3>Linked tickets</h3>
    {selected.linked_tickets.length===0?<p className="cx-expiry-none">No tickets linked yet.</p>:<ul className="cx-linked-tickets">{selected.linked_tickets.map(ticket=><li key={ticket.id}><a href={'#tickets?ticket='+ticket.id}>#{ticket.number||ticket.id} — {ticket.title||'Untitled ticket'}</a><span>{ticket.state?stateLabel(ticket.state):''}</span>{canCreate&&<button type="button" className="desk-secondary" onClick={()=>void unlinkTicket(selected,ticket)}>Unlink</button>}</li>)}</ul>}
    {canCreate&&<div className="cx-link-ticket"><label>Link another ticket<input inputMode="numeric" placeholder="Ticket number, e.g. 10002" value={linkTicketId} onChange={e=>setLinkTicketId(e.target.value)}/></label><button type="button" className="desk-secondary" onClick={()=>void linkTicket(selected)}>Link ticket</button></div>}
    {linkError&&<p className="desk-error" role="alert">{linkError}</p>}
    {detailLoading&&<LoadingState label="Loading contract…"/>}
    <footer className="cx-detail-footer">{canCreate&&<><button type="button" className="desk-secondary" onClick={()=>openEdit(selected)}>Edit contract</button>{selected.status!=='cancelled'&&<button type="button" className="desk-secondary" onClick={()=>void cancelContract(selected)}>Cancel contract</button>}<button type="button" className="desk-secondary cx-danger-action" onClick={()=>void removeContract(selected)}>{confirmDeleteId===selected.id?'Click again to confirm delete':'Delete contract'}</button></>}</footer>
   </article>}

   {!loading&&<p className="cx-list-count" role="status">{total} {total===1?'contract':'contracts'}{total>contracts.length?` — showing ${contracts.length}`:''}</p>}
   {loading?<LoadingState>Loading contracts…</LoadingState>:contracts.length===0?<EmptyState><svg className="cx-empty-mark" width="64" height="64" viewBox="0 0 64 64" aria-hidden="true"><rect x="12" y="6" width="32" height="52" rx="4" fill="var(--cx-color-subtle-surface)" stroke="var(--cx-color-primary)" strokeWidth="2"/><path d="M44 6v10a2 2 0 0 0 2 2h10" fill="none" stroke="var(--cx-color-primary)" strokeWidth="2"/><rect x="20" y="22" width="16" height="4" rx="2" fill="var(--cx-color-primary)"/><rect x="20" y="32" width="16" height="4" rx="2" fill="var(--cx-color-primary)" opacity=".55"/><rect x="20" y="42" width="10" height="4" rx="2" fill="var(--cx-color-primary)" opacity=".55"/></svg><h2>No contracts {view==='all'?'yet':'in this view'}</h2><p>{view==='all'?'Contracts link an account to a support plan with dates and an SLA.':'Try another view, or clear the search.'}</p>{canCreate&&view==='all'&&!showForm&&<p>Use “New contract” above to add the first one.</p>}</EmptyState>:layout==='table'?<table className="customer-table cx-contract-table"><thead className="cx-sticky-head"><tr><th>Contract</th><th>Account</th><th>Support plan</th><th>End date</th><th>Expiry</th><th>Tickets</th></tr></thead><tbody>{contracts.map(contract=><tr key={contract.id}><td data-label="Contract"><button type="button" className="text-button customer-name" onClick={()=>void openDetail(contract)}>{contract.name}</button><br/><small>{contract.number}</small></td><td data-label="Account">{contract.account_name||'—'}</td><td data-label="Support plan">{contract.support_plan_name||'—'}</td><td data-label="End date">{contract.end_date?presentDate(contract.end_date, contract.end_date):'No end date'}</td><td data-label="Expiry"><ExpiryBadge contract={contract}/></td><td data-label="Tickets">{contract.linked_ticket_count}</td></tr>)}</tbody></table>:<ul className="cx-contract-list">{contracts.map(contract=><li key={contract.id}><button type="button" className="cx-contract-card" onClick={()=>void openDetail(contract)}><span className="cx-contract-card-head"><strong>{contract.name}</strong><ExpiryBadge contract={contract}/></span><span className="cx-contract-card-meta">{contract.number} · {contract.account_name||'Account'} · {contract.support_plan_name||'No plan'}</span><span className="cx-contract-card-meta">{contract.product||'No product'} · {contract.linked_ticket_count} linked ticket{contract.linked_ticket_count===1?'':'s'} · {groupName(contract.group_id)}</span></button></li>)}</ul>}
  </>}

  {tab==='plans'&&<>
   {plansLoading?<LoadingState>Loading support plans…</LoadingState>:<>
    {planError&&<p className="desk-error" role="alert">{planError}</p>}
    {showPlanForm&&<form className="new-customer-intake cx-plan-form" onSubmit={e=>void submitPlan(e)} aria-label={editingPlan?'Edit support plan':'New support plan'}>
     <header><div><h2>{editingPlan?'Edit support plan':'New support plan'}</h2><p>Each plan follows one SLA policy — the response and resolution targets come from that policy, not from the plan.</p></div><button type="button" className="desk-icon" aria-label="Close support plan form" title="Close support plan form" onClick={()=>{setShowPlanForm(false);setEditingPlan(null)}}><X size={17}/></button></header>
     <div className="new-ticket-pair"><label>Department<select value={planGroupId} onChange={e=>setPlanGroupId(Number(e.target.value))}>{writableGroups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}</select></label><label>Plan name *<input required maxLength={120} placeholder="e.g. Standard" value={planName} onChange={e=>setPlanName(e.target.value)}/></label></div>
     <fieldset className="cx-plan-kind"><legend>Plan type</legend><label className="checkbox"><input type="radio" name="plan-kind" checked={planKind==='ticket_based'} onChange={()=>setPlanKind('ticket_based')}/> Ticket based — a fixed number of tickets</label><label className="checkbox"><input type="radio" name="plan-kind" checked={planKind==='unlimited'} onChange={()=>setPlanKind('unlimited')}/> Unlimited — no ticket limit</label></fieldset>
     <label>SLA policy *<select required value={planPolicyId} onChange={e=>setPlanPolicyId(e.target.value)}><option value="">Choose an SLA policy…</option>{policies.map(policy=><option key={policy.id} value={policy.id}>{policy.name} — first response {policy.first_response_minutes} min, resolution {policy.resolution_minutes} min</option>)}</select>{policies.length===0&&<small>No SLA policies yet — create one under Operations → SLA policies first.</small>}</label>
     {planKind==='ticket_based'&&<label>Ticket allowance *<input required inputMode="numeric" placeholder="e.g. 10" value={planAllowance} onChange={e=>setPlanAllowance(e.target.value)}/></label>}
     <label>Description<textarea rows={2} maxLength={4000} value={planDescription} onChange={e=>setPlanDescription(e.target.value)}/></label>
     <label className="checkbox"><input type="checkbox" checked={planActive} onChange={e=>setPlanActive(e.target.checked)}/> Active — new contracts can use this plan</label>
     {planFormError&&<p className="desk-error" role="alert">{planFormError}</p>}
     {planUncertain&&<div className="new-ticket-recovery" role="alert"><p>This support plan save has no confirmed result. It will not be retried automatically.</p><button type="button" className="desk-secondary" onClick={()=>void loadPlans()}>Reload plans</button><button type="button" className="new-ticket-restart" onClick={()=>{setPlanUncertain(false);setPlanFormError('')}}>Dismiss and continue editing</button></div>}
     <footer><span>{editingPlan?'Saving edits the plan in place.':'Plans are per department.'}</span><button type="submit" className="desk-primary" disabled={planSaving||planUncertain}>{planSaving?'Saving…':editingPlan?'Save changes':'Create support plan'}</button></footer>
    </form>}
    {plans.length===0?<EmptyState><ShieldCheck size={30}/><h2>No support plans yet</h2><p>Support plans are the services offered to your customers — ticket based or unlimited, each following an SLA policy. Contracts need one.</p>{canManage&&!showPlanForm&&<p>Use “New support plan” above to create the first one.</p>}</EmptyState>:<ul className="cx-plan-list">{plans.map(plan=><li key={plan.id} className="cx-plan-row"><span><strong>{plan.name}</strong> {plan.active?'':'· Inactive'}<small>{plan.kind==='ticket_based'?`${plan.ticket_allowance} tickets`:'Unlimited'} · {plan.sla_policy_name||'SLA policy'} {plan.first_response_minutes!==null?`· first response ${plan.first_response_minutes} min, resolution ${plan.resolution_minutes} min`:''}</small>{plan.description&&<small>{plan.description}</small>}</span><span className="cx-plan-actions">{canManage&&<><button type="button" className="desk-secondary" onClick={()=>openPlanEdit(plan)}>Edit</button><button type="button" className="desk-secondary cx-danger-action" onClick={()=>void removePlan(plan)}><Trash2 size={14}/> Delete</button></>}</span></li>)}</ul>}
   </>}
  </>}

  {!canCreate&&<p className="composer-channel-note" role="status"><AlertTriangle size={14}/> Read-only department access: creating contracts needs a writable support department. Support plans need a manager.</p>}
 </section>
}
