import {useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {BarChart3} from 'lucide-react'
import {api} from './types'

type DashboardData={native_unavailable:boolean;articles_by_visibility:{public:number;internal:number;draft:number;archived:number};drafts_by_status:{draft:number;approved:number;published:number;revoked:number};total_views:number;total_likes:number;total_dislikes:number;helpfulness_pct:number|null;feedback_total:number;feedback_helpful:number;comments_pending:number;comments_total:number;templates_published:number;templates_draft:number;categories_active:number;categories_total:number;top_articles:{article_id:number;title:string;category:string;views:number;likes:number;dislikes:number;helpful_yes:number;helpful_no:number}[];views_by_category:{category:string;views:number}[]}

// KB dashboard (increment 21): Priyo's own overview from bridge data
// plus a live read of native articles. Zoho's own KB dashboard iframe
// was blank in the audit, so this is not a copy of a Zoho page — it is
// built from what Priyo actually records: views, votes, feedback and
// draft states. When the native service is unavailable the bridge
// counts still show and the gap is labelled, never invented.
export default function KbDashboard(){
 const [data,setData]=useState<DashboardData|null>(null)
 const [error,setError]=useState('');const [loading,setLoading]=useState(true)
 useEffect(()=>{void api<DashboardData>('/desk/knowledge/dashboard').then(setData).catch(e=>setError((e as Error).message)).finally(()=>setLoading(false))},[])
 if(loading)return <LoadingState>Loading knowledge dashboard…</LoadingState>
 if(error||!data)return <p className="desk-error" role="alert">{error||'The knowledge dashboard is unavailable.'}</p>
 const maxViews=Math.max(1,...data.views_by_category.map(row=>row.views))
 const cards:{label:string;value:string;hint:string}[]=[
  {label:'Published articles',value:String(data.articles_by_visibility.public),hint:`${data.articles_by_visibility.internal} internal · ${data.articles_by_visibility.draft} native drafts`},
  {label:'Article views',value:String(data.total_views),hint:`${data.total_likes} likes · ${data.total_dislikes} dislikes`},
  {label:'Helpfulness',value:data.helpfulness_pct===null?'—':data.helpfulness_pct+'%',hint:`${data.feedback_helpful} of ${data.feedback_total} feedback answers were helpful`},
  {label:'Drafts awaiting approval',value:String(data.drafts_by_status.draft),hint:`${data.drafts_by_status.approved} approved · ${data.drafts_by_status.published} published`},
  {label:'Comments waiting',value:String(data.comments_pending),hint:`${data.comments_total} comments in total`},
  {label:'Templates',value:String(data.templates_published),hint:`${data.templates_draft} drafts · ${data.categories_active} of ${data.categories_total} categories active`},
 ]
 return <div className="kb21-section">
  <div className="kb21-section-head"><div><h2>Knowledge dashboard</h2><p>How the help center is doing — articles, views and whether readers found them helpful.</p></div></div>
  {data.native_unavailable&&<p className="desk-error" role="alert">Article counts from the knowledge base are unavailable right now. The other counts below are current; the missing ones show as zero rather than a guess.</p>}
  <div className="kb21-stats">{cards.map(card=><div key={card.label} className="kb21-stat"><strong>{card.value}</strong><span>{card.label}</span><small>{card.hint}</small></div>)}</div>
  <h3>Most viewed articles</h3>
  {!data.top_articles.length?<EmptyState><BarChart3 size={28}/><h2>No article views recorded yet</h2><p>Views are counted when an article is opened. Nothing has been opened since counting started.</p></EmptyState>
  :<div className="knowledge-list kb21-cards">{data.top_articles.map(article=><div key={article.article_id} className="new-customer-intake"><strong>{article.title}</strong><p>{article.category} · {article.views} views · {article.likes} likes · {article.dislikes} dislikes</p></div>)}</div>}
  <h3>Views by category</h3>
  {!data.views_by_category.length?<p className="kb21-hint">No views by category yet.</p>
  :<div className="kb21-bars">{data.views_by_category.map(row=><div key={row.category} className="kb21-bar-row"><span>{row.category}</span><div className="kb21-bar"><span style={{width:Math.round((100*row.views)/maxViews)+'%'}}/></div><strong>{row.views}</strong></div>)}</div>}
 </div>
}
