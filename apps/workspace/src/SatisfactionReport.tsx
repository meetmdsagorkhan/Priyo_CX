// Round 2.10 — customer satisfaction ratings in the period: totals, stars, per department, agent and channel,
// and the latest comments. Portal and email ratings alike.
import {useCallback,useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Download,RefreshCw,Star} from 'lucide-react'
import {api,ApiError,dateTime} from './types'
import {distributionShares,percentText,ratingText,satisfactionCsv} from './insightReports'
import type {RatingGroup,SatisfactionReport as Report} from './insightReports'

function Groups({title,rows}:{title:string;rows:RatingGroup[]}){
 return<table className="customer-table cx-label-table"><caption>{title}</caption><thead><tr><th scope="col">{title}</th><th scope="col">Ratings</th><th scope="col">Average</th><th scope="col">Satisfied (4–5)</th></tr></thead>
  <tbody>{rows.map(g=><tr key={String(g.key)}><th scope="row" data-label={title}>{g.name}</th><td data-label="Ratings">{g.responses}</td><td data-label="Average">{ratingText(g.average)}</td><td data-label="Satisfied (4–5)">{percentText(g.satisfied_percent)}</td></tr>)}</tbody></table>
}

export default function SatisfactionReport({preview}:{preview:boolean}){
 const [days,setDays]=useState(30)
 const [report,setReport]=useState<Report|null>(null)
 const [loading,setLoading]=useState(false);const [error,setError]=useState('');const [unavailable,setUnavailable]=useState(false)
 const load=useCallback(async(alive:()=>boolean=()=>true)=>{
  setLoading(true);setError('')
  try{const r=await api<Report>(`/desk/reports/satisfaction?days=${days}`);if(alive()){setReport(r);setUnavailable(false)}}
  catch(e){if(!alive())return;if(e instanceof ApiError&&e.status===404)setUnavailable(true);else setError((e as Error).message||'Could not build the satisfaction report.')}
  finally{if(alive())setLoading(false)}
 },[days])
 useEffect(()=>{let live=true;void load(()=>live);return()=>{live=false}},[load])
 function exportCsv(){if(!report)return;const blob=new Blob([satisfactionCsv(report)],{type:'text/csv'});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=`priyo-satisfaction-${report.to}.csv`;a.click();URL.revokeObjectURL(a.href)}
 return<section className="cx-label-report" aria-busy={loading}>
  <header className="cx-label-report-head">
   <div><h2><Star size={17} aria-hidden="true"/> Satisfaction</h2><p>Ratings customers gave in the period, from the portal and from the rating email.</p></div>
   <label>Period<select value={days} onChange={e=>setDays(Number(e.target.value))}>{[7,30,90].map(d=><option key={d} value={d}>Last {d} days</option>)}</select></label>
   <button type="button" className="desk-secondary" disabled={loading||unavailable} onClick={()=>void load()}><RefreshCw size={15} className={loading?'spin':''}/>Refresh</button>
   <button type="button" className="desk-secondary" disabled={!report||report.responses===0} onClick={exportCsv}><Download size={15}/>Export CSV</button>
  </header>
  {preview?<p className="composer-channel-note">Sample workspace: figures come from the sample data.</p>:null}
  {unavailable?<EmptyState><Star size={28}/><h2>Not available here</h2><p>This report needs Priyo's own core.</p></EmptyState>:null}
  {error?<div className="desk-error" role="alert">{error}<button type="button" onClick={()=>void load()}>Retry</button></div>:null}
  {loading&&!report&&!unavailable?<LoadingState>Building the satisfaction report…</LoadingState>:null}
  {report&&!unavailable?(report.responses===0?<EmptyState><Star size={28}/><h2>No ratings in this period</h2><p>Ratings come from the customer portal and, when switched on, the rating email sent when a ticket is resolved (Setup › Channels › Advanced › Satisfaction).</p></EmptyState>:<>
   <p className="cx-label-report-summary">{report.responses} rating{report.responses===1?'':'s'} from {report.from} to {report.to}: average {ratingText(report.average)}, {percentText(report.satisfied_percent)} satisfied (4 or 5 stars).</p>
   <ul className="cx-csat-stars" aria-label="Ratings by stars">{distributionShares(report.distribution).map(d=><li key={d.star}><span>{d.star} ★</span><span className="cx-label-bar" aria-hidden="true"><span style={{width:`${d.share}%`}}/></span><span>{d.count} ({d.share}%)</span></li>)}</ul>
   <div className="cx-csat-groups"><Groups title="Department" rows={report.by_department}/><Groups title="Agent" rows={report.by_agent}/><Groups title="Channel" rows={report.by_channel}/></div>
   <h3>Latest comments</h3>
   {report.comments.length===0?<EmptyState>No comments in this period.</EmptyState>:<ul className="cx-csat-comments">{report.comments.map(c=><li key={c.ticket_id}>
    <a href={'#tickets?ticket='+c.ticket_id}>#{c.number||c.ticket_id}</a> <strong>{c.rating}/5</strong>{c.agent?<small> · {c.agent}</small>:null} <time>{dateTime(c.created_at)}</time><p>{c.comment}</p></li>)}</ul>}
  </>):null}
 </section>
}
