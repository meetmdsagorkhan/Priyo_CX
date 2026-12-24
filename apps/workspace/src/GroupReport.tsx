// Round 2.10 — tickets per inbox (mailbox or messenger/API connection, else channel) or per team.
import {useCallback,useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Download,Inbox,RefreshCw,Users} from 'lucide-react'
import {api,ApiError} from './types'
import {hoursText} from './LabelReport'
import {groupCsv,ratingText} from './insightReports'
import type {GroupReport as Report} from './insightReports'

const TEXT={
 inboxes:{title:'Inboxes',icon:Inbox,blurb:'Tickets created in the period, by the mailbox or connection they came in through; others by channel.',first:'Inbox',second:'Channel',empty:'No tickets came in during this period.'},
 teams:{title:'Teams',icon:Users,blurb:'Tickets created in the period that are now given to each team (Setup › People › Teams).',first:'Team',second:'Department',empty:'No teams yet. Make one in Setup › People › Teams.'},
}

export default function GroupReport({mode,preview}:{mode:'inboxes'|'teams';preview:boolean}){
 const text=TEXT[mode];const Icon=text.icon
 const [days,setDays]=useState(30)
 const [report,setReport]=useState<Report|null>(null)
 const [loading,setLoading]=useState(false);const [error,setError]=useState('');const [unavailable,setUnavailable]=useState(false)
 const load=useCallback(async(alive:()=>boolean=()=>true)=>{
  setLoading(true);setError('')
  try{const r=await api<Report>(`/desk/reports/${mode}?days=${days}`);if(alive()){setReport(r);setUnavailable(false)}}
  catch(e){if(!alive())return;if(e instanceof ApiError&&e.status===404)setUnavailable(true);else setError((e as Error).message||'Could not build the report.')}
  finally{if(alive())setLoading(false)}
 },[days,mode])
 useEffect(()=>{let live=true;void load(()=>live);return()=>{live=false}},[load])
 function exportCsv(){if(!report)return;const blob=new Blob([groupCsv(report.items,mode)],{type:'text/csv'});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=`priyo-${mode}-${report.to}.csv`;a.click();URL.revokeObjectURL(a.href)}
 const top=report?Math.max(1,...report.items.map(i=>i.tickets)):1
 const shown=report?report.items.filter(i=>mode==='teams'||i.tickets>0||i.kind!=='other'):[]
 return<section className="cx-label-report" aria-busy={loading}>
  <header className="cx-label-report-head">
   <div><h2><Icon size={17} aria-hidden="true"/> {text.title}</h2><p>{text.blurb}</p></div>
   <label>Period<select value={days} onChange={e=>setDays(Number(e.target.value))}>{[7,30,90].map(d=><option key={d} value={d}>Last {d} days</option>)}</select></label>
   <button type="button" className="desk-secondary" disabled={loading||unavailable} onClick={()=>void load()}><RefreshCw size={15} className={loading?'spin':''}/>Refresh</button>
   <button type="button" className="desk-secondary" disabled={!report||shown.length===0} onClick={exportCsv}><Download size={15}/>Export CSV</button>
  </header>
  {preview?<p className="composer-channel-note">Sample workspace: figures come from the sample data.</p>:null}
  {unavailable?<EmptyState><Icon size={28}/><h2>Not available here</h2><p>This report needs Priyo's own core, where mailboxes, connections and teams live.</p></EmptyState>:null}
  {error?<div className="desk-error" role="alert">{error}<button type="button" onClick={()=>void load()}>Retry</button></div>:null}
  {loading&&!report&&!unavailable?<LoadingState>Building the report…</LoadingState>:null}
  {report&&!unavailable?<>
   <p className="cx-label-report-summary">{report.tickets_in_window} ticket{report.tickets_in_window===1?'':'s'} created {report.from} to {report.to}.{report.capped?' Only the first 1,000 tickets of the period were counted.':''}</p>
   {shown.length===0||(mode==='teams'&&report.items.length<=1)?<EmptyState><Icon size={28}/><h2>Nothing to show</h2><p>{text.empty}</p></EmptyState>:
    <table className="customer-table cx-label-table"><thead><tr><th scope="col">{text.first}</th><th scope="col">{text.second}</th><th scope="col">Tickets</th><th scope="col">Open</th><th scope="col">Closed</th><th scope="col">First response</th><th scope="col">Resolution</th><th scope="col">Rating</th></tr></thead>
     <tbody>{shown.map(r=><tr key={r.key}>
      <th scope="row" data-label={text.first}>{r.name}{r.active===false?<small> · switched off</small>:null}{mode==='teams'&&r.members!=null?<small> · {r.members} member{r.members===1?'':'s'}</small>:null}</th>
      <td data-label={text.second}>{(mode==='inboxes'?r.channel:r.group_name)||'—'}</td>
      <td data-label="Tickets"><span className="cx-label-bar" aria-hidden="true"><span style={{width:`${Math.round(r.tickets/top*100)}%`}}/></span>{r.tickets}</td>
      <td data-label="Open">{r.open}</td><td data-label="Closed">{r.closed}</td>
      <td data-label="First response">{hoursText(r.avg_first_response_hours)}</td><td data-label="Resolution">{hoursText(r.avg_resolution_hours)}</td>
      <td data-label="Rating">{r.csat_responses?`${ratingText(r.csat_average)} (${r.csat_responses})`:'—'}</td>
     </tr>)}</tbody></table>}
  </>:null}
 </section>
}
