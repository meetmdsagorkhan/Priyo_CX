import {useEffect,useState} from 'react'
import {Clock} from 'lucide-react'
import {api} from './types'
import {formatMinutes,timeEntryCost} from './ticketCore'

type TimeItem={id:string;agent_id:number;minutes:number;category:string;billable:boolean;note:string;entry_date?:string;cost_per_hour?:number;charge_type?:string;mode?:string;cost?:number;created_at:string}

type TimeList={items:TimeItem[];total_minutes:number;total_cost:number;billable_minutes:number;billable_cost:number;currency:string}

export default function TimeEntries({ticketId,canWrite}:{ticketId:number;canWrite:boolean}){
 const [items,setItems]=useState<TimeItem[]>([]),[total,setTotal]=useState(0),[totalCost,setTotalCost]=useState(0),[billableMinutes,setBillableMinutes]=useState(0),[billableCost,setBillableCost]=useState(0),[currency,setCurrency]=useState('BDT')
 const [minutes,setMinutes]=useState('15'),[category,setCategory]=useState<'investigation'|'customer_call'|'escalation'|'resolution'>('investigation'),[note,setNote]=useState(''),[billable,setBillable]=useState(false),[entryDate,setEntryDate]=useState(''),[costPerHour,setCostPerHour]=useState(''),[chargeType,setChargeType]=useState<'none'|'hourly'|'fixed'>('none'),[mode,setMode]=useState<'manual'|'automatic'>('manual')
 const [filter,setFilter]=useState<'all'|'billable'|'non_billable'>('all'),[sort,setSort]=useState<'newest'|'total_time'>('newest')
 const [busy,setBusy]=useState(false),[error,setError]=useState('')
 function load(){
  const params=new URLSearchParams({sort})
  if(filter==='billable')params.set('billable','true')
  if(filter==='non_billable')params.set('billable','false')
  void api<TimeList>(`/desk/tickets/${ticketId}/time-entries?${params}`).then(d=>{setItems(d.items);setTotal(d.total_minutes);setTotalCost(d.total_cost);setBillableMinutes(d.billable_minutes);setBillableCost(d.billable_cost);setCurrency(d.currency)}).catch(()=>{})
 }
 useEffect(()=>{load()},[ticketId,filter,sort])
 async function add(e:React.FormEvent){
  e.preventDefault();const mins=Number(minutes);if(!mins||busy)return
  if(chargeType==='none'&&Number(costPerHour)>0){setError('Set a charge type (hourly or fixed) to record a cost per hour.');return}
  setBusy(true);setError('')
  try{await api(`/desk/tickets/${ticketId}/time-entries`,'POST',{minutes:mins,category,billable,note:note.trim(),entry_date:entryDate||undefined,cost_per_hour:Number(costPerHour)||0,charge_type:chargeType,mode});setNote('');setCostPerHour('');load()}
  catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 const previewCost=chargeType==='none'||!costPerHour?0:timeEntryCost({minutes:Number(minutes)||0,cost_per_hour:Number(costPerHour)||0,charge_type:chargeType})
 return <section className="desk-ticket-properties" aria-label="Time tracking">
  <h3><Clock size={13}/> Time logged ({formatMinutes(total)} · {totalCost.toLocaleString()} {currency})</h3>
  {error&&<p className="desk-error" role="alert">{error}</p>}
  <div className="inc16-view-controls" role="group" aria-label="Time entry filter">
   <label>Show<select value={filter} disabled={busy} onChange={e=>setFilter(e.target.value as typeof filter)}><option value="all">All entries</option><option value="billable">Billable</option><option value="non_billable">Non-billable</option></select></label>
   <label>Sort<select value={sort} disabled={busy} onChange={e=>setSort(e.target.value as typeof sort)}><option value="newest">Newest first</option><option value="total_time">Most time first</option></select></label>
   <span className="composer-channel-note">Billable: {formatMinutes(billableMinutes)} · {billableCost.toLocaleString()} {currency}</span>
  </div>
  {items.length>0&&<div className="case-links-list">{items.slice(0,10).map(i=><div key={i.id} className="case-link-row"><span>{formatMinutes(i.minutes)} · {i.category.replace('_',' ')}{i.billable?' · Billable':' · Non-billable'}{i.entry_date?` · ${i.entry_date}`:''}{i.cost?` · ${i.cost.toLocaleString()} ${currency}`:''}{i.note?` — ${i.note}`:''}</span></div>)}</div>}
  {canWrite&&<form className="case-links-form" onSubmit={e=>void add(e)}>
   <label>Minutes<input type="number" min={1} max={1440} value={minutes} disabled={busy} onChange={e=>setMinutes(e.target.value)}/></label>
   <label>Activity<select value={category} disabled={busy} onChange={e=>setCategory(e.target.value as typeof category)}><option value="investigation">Investigation</option><option value="customer_call">Customer call</option><option value="escalation">Escalation</option><option value="resolution">Resolution</option></select></label>
   <label>Date<input type="date" value={entryDate} disabled={busy} onChange={e=>setEntryDate(e.target.value)} aria-label="Entry date (defaults to today)"/></label>
   <label className="inc16-check"><input type="checkbox" checked={billable} disabled={busy} onChange={e=>setBillable(e.target.checked)}/> Billable</label>
   <label>Charge type<select value={chargeType} disabled={busy} onChange={e=>setChargeType(e.target.value as typeof chargeType)}><option value="none">No charge</option><option value="hourly">Hourly</option><option value="fixed">Fixed</option></select></label>
   {chargeType!=='none'&&<label>Cost per hour ({currency})<input type="number" min={0} max={100000} step="0.01" value={costPerHour} disabled={busy} onChange={e=>setCostPerHour(e.target.value)} placeholder="0"/></label>}
   {chargeType!=='none'&&costPerHour&&<p className="composer-channel-note" role="status">This entry will cost {previewCost.toLocaleString()} {currency}.</p>}
   <label>Mode<select value={mode} disabled={busy} onChange={e=>setMode(e.target.value as typeof mode)}><option value="manual">Manual</option><option value="automatic">Automatic</option></select></label>
   <input type="text" maxLength={500} placeholder="Optional note…" aria-label="Time entry note" value={note} disabled={busy} onChange={e=>setNote(e.target.value)}/>
   <button type="submit" className="desk-secondary" disabled={busy}>{busy?'Logging…':'Log time'}</button>
  </form>}
 </section>
}
