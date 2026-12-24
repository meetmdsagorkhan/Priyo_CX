import {formatDate,formatDateTime} from './datetime'
import {useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {BarChart3,RefreshCw} from 'lucide-react'
import {api} from './types'
import './zoho-inc29.css'

// KB Insights (increment 29) — the parity layer on top of increment
// 21's KbDashboard. Same live bridge data, plus the Zoho-dashboard
// pieces inc-21 did not have: date ranges, keyword search stats, a
// views-over-time chart split by audience, time to re-visit, trending
// tabs and effectiveness — computed live on every read, so counts
// never lag and never paint as "undefined" / NaN. A missing number
// is shown as 0 or "—", never invented.
type Range='24h'|'7d'|'30d'|'365d'|'custom'
type Article={article_id:number;title:string;category:string;views_in_window:number;views_total:number;likes:number;dislikes:number;helpfulness_pct:number|null}
type Insights={range:string;from:string;to:string;native_unavailable:boolean;computed_at:string;counting:string;cards:{articles:number;articles_new_in_range:number;articles_updated_in_range:number;likes_total:number;dislikes_total:number;feedback_in_range:number;feedback_helpful_in_range:number;article_usage_views_in_range:number;article_usage_views_total:number};keyword_search_stats:{total_searches:number;failed_searches:number;failed_pct:number|null;popular:{query:string;searches:number;failed:number}[]};article_views_series:{date:string;all:number;registered:number;anonymous:number}[];views_by_source:{source:string;views:number}[];registered_feedback:{helpful:number;unhelpful:number;note:string};article_usage_metrics:{articles_viewed_in_range:number;articles_total:number;viewed_pct:number|null;comments_total:number;comments_pending:number;sync_note:string;reads_without_detail?:number};time_to_revisit_days:number|null;time_to_revisit_note:string;most_used:Article[];trending:{by_views:Article[];by_likes:Article[];by_dislikes:Article[]};article_effectiveness:{helpfulness_pct:number|null;helpful_yes:number;helpful_no:number;feedback_total:number}}
const RANGES:{id:Range;label:string}[]=[{id:'24h',label:'Last 24 hours'},{id:'7d',label:'Last 7 days'},{id:'30d',label:'Last 30 days'},{id:'365d',label:'Last 365 days'},{id:'custom',label:'Custom'}]

export default function KbInsights(){
 const [range,setRange]=useState<Range>('7d')
 const [from,setFrom]=useState('');const [to,setTo]=useState('')
 const [data,setData]=useState<Insights|null>(null)
 const [error,setError]=useState('');const [loading,setLoading]=useState(true)
 const [trending,setTrending]=useState<'by_views'|'by_likes'|'by_dislikes'>('by_views')
 async function load(r:Range=range, f=from, t=to){
  setLoading(true);setError('')
  const params=new URLSearchParams({range:r})
  if(r==='custom'){params.set('from_iso',f);params.set('to_iso',t)}
  try{setData(await api<Insights>(`/desk/knowledge/insights?${params}`))}catch(e){setError((e as Error).message)}finally{setLoading(false)}
 }
 useEffect(()=>{void load()},[]) // eslint-disable-line react-hooks/exhaustive-deps
 const maxViews=Math.max(1,...(data?.article_views_series.map(s=>s.all)??[0]))
 const cards=data?[
  {label:'Articles',value:String(data.cards.articles),hint:`${data.cards.articles_new_in_range} new · ${data.cards.articles_updated_in_range} updated in this range`},
  {label:'Likes',value:String(data.cards.likes_total),hint:'All-time total from article votes'},
  {label:'Dislikes',value:String(data.cards.dislikes_total),hint:'All-time total from article votes'},
  {label:'Feedback',value:String(data.cards.feedback_in_range),hint:`${data.cards.feedback_helpful_in_range} helpful answers in this range`},
  {label:'Article usage',value:String(data.cards.article_usage_views_in_range),hint:`${data.cards.article_usage_views_total} reads in total · in this range above`},
 ]:[]
 return <div className="kb29-section">
  <div className="kb29-section-head"><div><h2>Knowledge insights</h2><p>How readers find and use help articles — counted live, with no sync delay.</p></div>
   <button className="desk-secondary" onClick={()=>void load()} disabled={loading}><RefreshCw size={14}/> Refresh</button></div>
  <div className="kb29-range" role="group" aria-label="Date range">
   {RANGES.map(r=><button key={r.id} aria-pressed={range===r.id} className={range===r.id?'selected':''} onClick={()=>{setRange(r.id);if(r.id!=='custom')void load(r.id)}}>{r.label}</button>)}
   {range==='custom'&&<span className="kb29-custom-range"><input type="date" aria-label="Range start" value={from} onChange={e=>setFrom(e.target.value)}/><input type="date" aria-label="Range end" value={to} onChange={e=>setTo(e.target.value)}/><button className="desk-primary" disabled={!from||!to} onClick={()=>void load()}>Apply</button></span>}
  </div>
  {loading&&<LoadingState>Loading insights…</LoadingState>}
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {data&&<>
   {data.native_unavailable&&<p className="desk-error" role="alert">Article titles are unavailable right now. The counts below are current; articles are listed by id instead.</p>}
   <div className="kb29-stats">{cards.map(card=><div key={card.label} className="kb29-stat"><strong>{card.value}</strong><span>{card.label}</span><small>{card.hint}</small></div>)}</div>
   <h3>Article views</h3>
   {!data.article_views_series.length||data.article_views_series.every(s=>s.all===0)?<p className="kb29-hint">No article reads with day/source detail in this range yet.{data.article_usage_metrics.reads_without_detail?` ${data.article_usage_metrics.reads_without_detail} earlier read(s) are in the total count but were recorded before day/source detail existed.`:''}</p>
   :<div className="kb29-bars">{data.article_views_series.map(row=><div key={row.date} className="kb29-bar-row"><span>{row.date}</span><div className="kb29-bar"><span style={{width:Math.round((100*row.all)/maxViews)+'%'}}/></div><strong>{row.all}</strong><small>{row.registered} registered · {row.anonymous} anonymous</small></div>)}</div>}
   <p className="kb29-hint">Views by source: {data.views_by_source.map(s=>`${({help_center:'Help centre',widget:'Widget',chat:'Live chat',portal:'Portal',agent:'Agent workspace'} as Record<string,string>)[s.source]||s.source} ${s.views}`).join(' · ') || 'none yet'}.</p>
   <h3>Keyword search stats</h3>
   {data.keyword_search_stats.total_searches===0?<p className="kb29-hint">No keywords to display yet — searches are logged when readers search the help center.</p>
   :<><p>Failed searches: {data.keyword_search_stats.failed_pct===null?'—':data.keyword_search_stats.failed_pct+'%'} ({data.keyword_search_stats.failed_searches} of {data.keyword_search_stats.total_searches}).</p>
   <ul className="kb29-list">{data.keyword_search_stats.popular.map(p=><li key={p.query}><strong>{p.query}</strong> — {p.searches} searches{p.failed?` · ${p.failed} with no results`:''}</li>)}</ul></>}
   <h3>Likes and dislikes of registered readers</h3>
   <p>{data.registered_feedback.helpful} helpful · {data.registered_feedback.unhelpful} unhelpful in this range. <small>{data.registered_feedback.note}</small></p>
   <h3>Article usage</h3>
   <p>{data.article_usage_metrics.articles_viewed_in_range} of {data.article_usage_metrics.articles_total} articles read in this range{data.article_usage_metrics.viewed_pct===null?'':' ('+data.article_usage_metrics.viewed_pct+'%)'} · {data.article_usage_metrics.comments_total} comments ({data.article_usage_metrics.comments_pending} waiting). <small>{data.article_usage_metrics.sync_note}</small></p>
   <h3>Articles to revisit</h3>
   <p>{data.time_to_revisit_days===null?'Not enough repeat visits yet — shown once an article has been read twice.':`Median ${data.time_to_revisit_days} days between repeat reads.`} <small>{data.time_to_revisit_note}</small></p>
   <h3>Most used articles</h3>
   {!data.most_used.length?<p className="kb29-hint">No article usage recorded yet.</p>
   :<ul className="kb29-list">{data.most_used.map(a=><li key={a.article_id}><strong>{a.title}</strong> — {a.category} · {a.views_total} reads · {a.likes} likes · {a.dislikes} dislikes · helpful {a.helpfulness_pct===null?'—':a.helpfulness_pct+'%'}</li>)}</ul>}
   <h3>Trending articles</h3>
   <div className="kb29-tabs" role="tablist" aria-label="Trending by">
    {([['by_views','Views'],['by_likes','Likes'],['by_dislikes','Dislikes']] as const).map(([id,label])=><button key={id} role="tab" aria-selected={trending===id} className={trending===id?'selected':''} onClick={()=>setTrending(id)}>{label}</button>)}
   </div>
   {!data.trending[trending].length?<EmptyState><BarChart3 size={28}/><h2>No trending articles yet</h2><p>Trending appears once articles have reads, likes or dislikes.</p></EmptyState>
   :<ul className="kb29-list">{data.trending[trending].map(a=><li key={a.article_id}><strong>{a.title}</strong> — {a.views_in_window} reads in range · {a.likes} likes · {a.dislikes} dislikes</li>)}</ul>}
   <h3>Article helpfulness</h3>
   <p>Helpfulness: {data.article_effectiveness.helpfulness_pct===null?'—':data.article_effectiveness.helpfulness_pct+'%'} ({data.article_effectiveness.helpful_yes} yes · {data.article_effectiveness.helpful_no} no · {data.article_effectiveness.feedback_total} feedback answers in total).</p>
   <p className="kb29-hint">{data.counting}</p>
   <p className="kb29-hint">Computed {formatDateTime(data.computed_at,{labelled:true})} · range {formatDate(data.from)} to {formatDate(data.to)}.</p>
  </>}
 </div>
}
