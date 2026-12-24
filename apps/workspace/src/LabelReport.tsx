// Round 2.3 — the label report: tickets created in the window per label (open, closed, average times)
// and how many customers carry each label. Only tickets the agent can read are counted.
import {useCallback,useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Download,RefreshCw,Tag} from 'lucide-react'
import {api} from './types'

export type LabelRow={label:string;tickets:number;open:number;closed:number;avg_first_response_hours:number|null;avg_resolution_hours:number|null;customers:number}
type Report={days:number;from:string;to:string;tickets_in_window:number;unlabelled_tickets:number;items:LabelRow[];capped:boolean}

export function hoursText(value:number|null):string{
 if(value===null)return '—'
 if(value<1)return `${Math.max(1,Math.round(value*60))} min`
 if(value<48)return `${value.toFixed(1)} h`
 return `${(value/24).toFixed(1)} days`
}

function cell(value:string|number){const text=String(value);const safe=typeof value==='number'?text:/^\s*[=+\-@＝＋－＠]/.test(text)?"'"+text:text;return '"'+safe.replace(/"/g,'""')+'"'}
export function labelCsv(rows:LabelRow[]):string{
 const head=['Label','Tickets','Open','Closed','Average first response (hours)','Average resolution (hours)','Customers']
 return [head,...rows.map(r=>[r.label,r.tickets,r.open,r.closed,r.avg_first_response_hours??'',r.avg_resolution_hours??'',r.customers])].map(r=>r.map(cell).join(',')).join('\r\n')
}

export default function LabelReport({preview}:{preview:boolean}){
 const [days,setDays]=useState(30)
 const [report,setReport]=useState<Report|null>(null)
 const [loading,setLoading]=useState(false);const [error,setError]=useState('')
 const load=useCallback(async(alive:()=>boolean=()=>true)=>{
  setLoading(true);setError('')
  try{const r=await api<Report>(`/desk/reports/labels?days=${days}`);if(alive())setReport(r)}
  catch(e){if(alive())setError((e as Error).message||'Could not build the label report.')}
  finally{if(alive())setLoading(false)}
 },[days])
 useEffect(()=>{let live=true;void load(()=>live);return()=>{live=false}},[load])
 function exportCsv(){if(!report)return;const blob=new Blob([labelCsv(report.items)],{type:'text/csv'});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=`priyo-labels-${report.to}.csv`;a.click();URL.revokeObjectURL(a.href)}
 const top=report?Math.max(1,...report.items.map(i=>i.tickets)):1
 return<section className="cx-label-report" aria-busy={loading}>
  <header className="cx-label-report-head">
   <div><h2><Tag size={17} aria-hidden="true"/> Labels</h2><p>Tickets created in the period, by label. A ticket with two labels counts under both.</p></div>
   <label>Period<select value={days} onChange={e=>setDays(Number(e.target.value))}>{[7,30,90].map(d=><option key={d} value={d}>Last {d} days</option>)}</select></label>
   <button type="button" className="desk-secondary" disabled={loading} onClick={()=>void load()}><RefreshCw size={15} className={loading?'spin':''}/>Refresh</button>
   <button type="button" className="desk-secondary" disabled={!report||report.items.length===0} onClick={exportCsv}><Download size={15}/>Export CSV</button>
  </header>
  {preview?<p className="composer-channel-note">Sample workspace: figures come from the sample data.</p>:null}
  {error?<div className="desk-error" role="alert">{error}<button type="button" onClick={()=>void load()}>Retry</button></div>:null}
  {loading&&!report?<LoadingState>Building the label report…</LoadingState>:null}
  {report?<>
   <p className="cx-label-report-summary">{report.tickets_in_window} ticket{report.tickets_in_window===1?'':'s'} created {report.from} to {report.to}; {report.unlabelled_tickets} without a label.{report.capped?' Only the first 1,000 tickets of the period were counted.':''}</p>
   {report.items.length===0?<EmptyState><Tag size={28}/><h2>No labels in this period</h2><p>Add labels to tickets in the conversation details, or to customers on their profile.</p></EmptyState>:
    <table className="customer-table cx-label-table"><thead><tr><th scope="col">Label</th><th scope="col">Tickets</th><th scope="col">Open</th><th scope="col">Closed</th><th scope="col">First response</th><th scope="col">Resolution</th><th scope="col">Customers</th></tr></thead>
     <tbody>{report.items.map(r=><tr key={r.label}>
      <th scope="row" data-label="Label"><a href={'#tickets?tag='+encodeURIComponent(r.label)+'&view=all'}>{r.label}</a></th>
      <td data-label="Tickets"><span className="cx-label-bar" aria-hidden="true"><span style={{width:`${Math.round(r.tickets/top*100)}%`}}/></span>{r.tickets}</td>
      <td data-label="Open">{r.open}</td><td data-label="Closed">{r.closed}</td>
      <td data-label="First response">{hoursText(r.avg_first_response_hours)}</td><td data-label="Resolution">{hoursText(r.avg_resolution_hours)}</td>
      <td data-label="Customers">{r.customers?<a href={'#customers?label='+encodeURIComponent(r.label)}>{r.customers}</a>:0}</td>
     </tr>)}</tbody></table>}
  </>:null}
 </section>
}
