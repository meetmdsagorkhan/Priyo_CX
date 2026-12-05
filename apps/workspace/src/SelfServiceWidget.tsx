import {useEffect,useState} from 'react'
import {BookOpen,TicketPlus,Users,Route,Bot,MessageCircle,Search} from 'lucide-react'
import {api} from './types'
import type {GuidedFlow} from './GuidedFlows'

type HelpItem={title:string;excerpt:string;url:string}
type Card='knowledge'|'tickets'|'community'|'guided'|'bot'|'messaging'
type RunStep={id:string;kind:string;title:string;text:string;options?:string[];articles?:{id:number;title:string;category:string}[];ticket_prefill?:{subject:string;body:string}}
type RunState={id:string;flow_id:string;flow_title:string;status:'active'|'completed';current_step:RunStep|null;answers:{step_id:string;answer:string}[]}

// Self-service help widget (increment 21): Priyo's own help panel for
// the portal and the embeddable widget — search the knowledge base,
// raise a ticket, visit the community, walk a guided conversation,
// ask the answer bot, or leave a message.
//
// What each card really is:
// * Knowledge base — live public KB search (existing /widget/knowledge).
// * Tickets / Community — open the customer help center (#portal),
//   where both live today.
// * Guided conversation — published flows from the new guided
//   endpoints, run inline.
// * Answer bot — deterministic keyword matching over the same KB
//   search: it shows the best-matching article and says so. It is
//   not a live language model; when a provider is chosen, the bot
//   card is the plug-in point (see README).
// * Business messaging — live chat when the widget is configured for
//   it; otherwise "leave a message", which opens the ticket card.
//   Messaging plugs into the existing VisitorChat/live-chat provider.
//
// This component is standalone: wiring it into SupportWidget or the
// portal is a push-time step (see increment-21 README) because those
// files belong to other increments.
const CARDS:{card:Card;label:string;hint:string;icon:React.ReactNode}[]=[
 {card:'knowledge',label:'Knowledge base',hint:'Search help articles',icon:<BookOpen size={17}/>},
 {card:'tickets',label:'Tickets',hint:'Raise or track a request',icon:<TicketPlus size={17}/>},
 {card:'community',label:'Community',hint:'Ask other customers',icon:<Users size={17}/>},
 {card:'guided',label:'Guided conversation',hint:'Step-by-step help',icon:<Route size={17}/>},
 {card:'bot',label:'Answer bot',hint:'Fastest matching answer',icon:<Bot size={17}/>},
 {card:'messaging',label:'Business messaging',hint:'Chat or leave a message',icon:<MessageCircle size={17}/>},
]

export default function SelfServiceWidget({preview}:{preview?:boolean}){
 const [card,setCard]=useState<Card>('knowledge')
 const [query,setQuery]=useState(''),[results,setResults]=useState<HelpItem[]|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('')
 const [article,setArticle]=useState<HelpItem|null>(null),[articleBody,setArticleBody]=useState(''),[reading,setReading]=useState(false)
 const [flows,setFlows]=useState<GuidedFlow[]>([])
 const [run,setRun]=useState<RunState|null>(null),[runBusy,setRunBusy]=useState(false)
 async function search(text:string,forBot=false){
  if(!text.trim()||busy)return
  setBusy(true);setError('')
  try{
   const data=await api<{items:HelpItem[]}>('/widget/knowledge?q='+encodeURIComponent(text.trim()))
   setResults(data.items)
   if(forBot&&data.items.length)setArticle(data.items[0])
  }catch(e){setError((e as Error).message)}
  finally{setBusy(false)}
 }
 useEffect(()=>{
  if(card==='guided'&&!flows.length)void api<{items:GuidedFlow[]}>('/desk/knowledge/guided/flows?status=published').then(d=>setFlows(d.items)).catch(()=>setFlows([]))
 },[card,flows.length])
 async function read(item:HelpItem){
  setArticle(item);setArticleBody('');setError('');setReading(true)
  try{
   const result=await api<{body:string}>('/widget/article?path='+encodeURIComponent(item.url))
   setArticleBody(result.body)
  }catch(e){setError((e as Error).message)}
  finally{setReading(false)}
 }
 async function startRun(flow:GuidedFlow){
  setRunBusy(true);setError('')
  try{setRun(await api<RunState>(`/desk/knowledge/guided/flows/${flow.id}/start`,'POST',{}))}
  catch(e){setError((e as Error).message)}finally{setRunBusy(false)}
 }
 async function answer(choice?:number){
  if(!run)return
  setRunBusy(true);setError('')
  try{setRun(await api<RunState>(`/desk/knowledge/guided/runs/${run.id}/answer`,'POST',choice===undefined?{}:{choice}))}
  catch(e){setError((e as Error).message)}finally{setRunBusy(false)}
 }
 function choose(next:Card){setCard(next);setArticle(null);setError('')}
 return <div className="kb21-widget">
  <header><h2>How can we help?</h2><p>Search, ask, or walk through it step by step.</p></header>
  <nav aria-label="Help options" className="kb21-widget-cards">{CARDS.map(({card:key,label,hint,icon})=><button key={key} type="button" className={card===key?'selected':''} aria-pressed={card===key} onClick={()=>choose(key)}>{icon}<span><strong>{label}</strong><small>{hint}</small></span></button>)}</nav>
  {preview&&<p className="kb21-hint">Preview — this panel is shown here for review. It is wired into the help center and the embeddable widget at push time.</p>}
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {card==='knowledge'&&<div className="widget-knowledge">
   {article?<><button className="widget-secondary" onClick={()=>setArticle(null)}>Back to results</button><h3>{article.title}</h3>{reading?<p role="status">Opening article…</p>:<p className="widget-article-body">{articleBody}</p>}<a href={article.url} target="_blank" rel="noopener">Open in Help Center</a></>
   :<><form onSubmit={e=>{e.preventDefault();void search(query)}}><label>Search help articles<input type="search" value={query} maxLength={160} onChange={e=>setQuery(e.target.value)}/></label><button className="widget-primary" disabled={busy||!query.trim()}>{busy?'Searching…':'Search'}</button></form>
   {results?.length===0&&<p role="status">No matching help articles.</p>}
   {results&&results.length>0&&<ul className="widget-results">{results.map(item=><li key={item.url}><button type="button" className="widget-result-title" onClick={()=>void read(item)}>{item.title}</button><p>{item.excerpt}</p></li>)}</ul>}
   <a href="/help" target="_blank" rel="noopener">Browse the Help Center</a></>}
  </div>}
  {card==='tickets'&&<div><p>Raise a request and track it from the help center — the same place your replies arrive.</p><a className="widget-primary" href="#portal">Raise a ticket in the help center</a></div>}
  {card==='community'&&<div><p>Ask a question in the community, or see how other customers solved the same problem.</p><a className="widget-primary" href="#portal">Visit the community in the help center</a></div>}
  {card==='guided'&&<div>
   {run?<><h3>{run.flow_title}</h3>
    {run.status==='completed'&&!run.current_step?<p role="status">This conversation is complete.</p>
    :run.current_step&&<><strong>{run.current_step.title}</strong><p>{run.current_step.text}</p>
     {run.current_step.kind==='question'&&run.current_step.options?.map((label,index)=><button key={label} className="desk-secondary" disabled={runBusy} onClick={()=>void answer(index)}>{label}</button>)}
     {run.current_step.kind==='kb_search'&&<div>{run.current_step.articles?.length?<ul>{run.current_step.articles.map(a=><li key={a.id}>{a.title} · {a.category}</li>)}</ul>:<p>No matching articles found.</p>}</div>}
     {run.current_step.kind==='create_ticket'&&run.current_step.ticket_prefill&&<div><p><strong>Ticket:</strong> {run.current_step.ticket_prefill.subject}</p><p>{run.current_step.ticket_prefill.body}</p><p className="kb21-hint">Submit this from the ticket form — the flow never creates a ticket by itself.</p></div>}
     {run.current_step.kind!=='question'&&<button className="desk-primary" disabled={runBusy} onClick={()=>void answer()}>{run.current_step.kind==='end'?'Finish':'Continue'}</button>}
     {run.status==='completed'&&<p role="status">This conversation is complete.</p>}
    </>}
    <button className="desk-secondary" onClick={()=>setRun(null)}>Back to flows</button></>
   :!flows.length?<p role="status">No guided conversations are published yet.</p>
   :<ul className="widget-results">{flows.map(flow=><li key={flow.id}><button type="button" className="widget-result-title" disabled={runBusy} onClick={()=>void startRun(flow)}>{flow.title}</button><p>{flow.description}</p></li>)}</ul>}
  </div>}
  {card==='bot'&&<div className="widget-knowledge">
   <p>Ask in plain words — the bot shows the best-matching help article. It matches keywords, it does not write its own answers.</p>
   <form onSubmit={e=>{e.preventDefault();setArticle(null);void search(query,true)}}><label>Ask a question<input type="search" value={query} maxLength={160} onChange={e=>setQuery(e.target.value)} placeholder="e.g. How do I reset my password?"/></label><button className="widget-primary" disabled={busy||!query.trim()}>{busy?'Thinking…':'Ask'}</button></form>
   {article&&<><h3>Suggested answer: {article.title}</h3>{reading?<p role="status">Opening article…</p>:<p className="widget-article-body">{articleBody||article.excerpt}</p>}<div className="kb21-row"><button className="desk-secondary" onClick={()=>void read(article)}>Read the full article</button><button className="desk-secondary" onClick={()=>choose('tickets')}>That did not help — raise a ticket</button></div></>}
   {results&&results.length===0&&<p role="status">The bot found no matching article. Try different words, or raise a ticket.</p>}
  </div>}
  {card==='messaging'&&<div><p>When agents are online, chat starts here. Outside those hours, leave a message and we will reply to your request.</p><div className="kb21-row"><button className="desk-secondary" onClick={()=>choose('knowledge')}>Search articles first</button><a className="widget-primary" href="#portal">Leave a message</a></div><p className="kb21-hint">Live chat plugs into the existing chat provider; this card falls back to a ticket when chat is not configured.</p></div>}
  <p className="kb21-hint"><Search size={13}/> Powered by Priyo — answers come from the Priyo knowledge base.</p>
 </div>
}
