import {useEffect,useRef,useState} from 'react'
import {BookOpen,MessageCircle,TicketPlus,X} from 'lucide-react'
import {api,ApiError} from './types'
import NewPortalRequest from './NewPortalRequest'
import VisitorChat from './VisitorChat'
import {identityFromMessage} from './widgetTypes'
import type {VisitorIdentity} from './VisitorChat'
import {applyFixedTheme} from './hqTypes'
import {resolveWidgetTheme,widgetStyle} from './widgetTypes'
import type {PublicWidget} from './widgetTypes'

type Mode='chat'|'ticket'|'knowledge'
const parentOrigin=(()=>{
 try{return new URL(new URLSearchParams(location.search).get('parent')||location.origin).origin}
 catch{return location.origin}
})()
function notify(state:'closed'|'open'|'hidden',position:PublicWidget['position']){
 if(window.parent!==window)window.parent.postMessage({type:'priyo-support:resize',state,position},parentOrigin)
}

export function widgetModes(settings:PublicWidget){
 return [
  {mode:'chat' as const,label:settings.chat_label,icon:MessageCircle,available:!!settings.chat_topic},
  {mode:'ticket' as const,label:settings.ticket_label,icon:TicketPlus,available:settings.tickets},
  {mode:'knowledge' as const,label:settings.knowledge_label,icon:BookOpen,available:!!settings.knowledge_base},
 ].filter(row=>row.available)
}

export default function SupportWidget(){
 const [settings,setSettings]=useState<PublicWidget|null>(null),[open,setOpen]=useState(window.parent===window)
 const [selected,setSelected]=useState<Mode|null>(null),[started,setStarted]=useState<Mode[]>([])
 const [unread,setUnread]=useState(0),[greetingDismissed,setGreetingDismissed]=useState(false)
 // Zoho rebuild consolidation — increment 29: a proactive invite that
 // fired for this visitor (trigger greeting). Shown in the greeting
 // pill; opening the widget goes straight to chat.
 const [invite,setInvite]=useState('')
 // Round 2.5: who the website says the visitor is (signed on its server); only from the page that embeds us.
 const [identity,setIdentity]=useState<VisitorIdentity|null>(null)
 useEffect(()=>{if(window.parent===window)return
  const listen=(event:MessageEvent)=>{if(event.source!==window.parent||event.origin!==parentOrigin)return;const found=identityFromMessage(event.data);if(found!==undefined)setIdentity(found)}
  window.addEventListener('message',listen);window.parent.postMessage({type:'priyo-support:ready'},parentOrigin)
  return()=>window.removeEventListener('message',listen)},[])
 const inviteFired=useRef(false)
 const launcher=useRef<HTMLButtonElement>(null),heading=useRef<HTMLHeadingElement>(null)
 const openRef=useRef(open)
 // The widget's own theme (DARK-SPEC.md §3.7): the config setting
 // Light / Dark / Follow visitor's system — never the agent's
 // preference. For 'system' the OS theme (applied at entry by
 // applyOsTheme, live-updating) governs; an explicit choice is
 // applied as a fixed theme once the config loads.
 const [osDark,setOsDark]=useState(()=>typeof window!=='undefined'&&typeof window.matchMedia==='function'&&window.matchMedia('(prefers-color-scheme: dark)').matches)
 useEffect(()=>{
  if(typeof window==='undefined'||typeof window.matchMedia!=='function')return
  const query=window.matchMedia('(prefers-color-scheme: dark)')
  const onChange=(event:MediaQueryListEvent)=>setOsDark(event.matches)
  query.addEventListener('change',onChange)
  return ()=>query.removeEventListener('change',onChange)
 },[])
 const theme=settings?resolveWidgetTheme(settings.theme,osDark):'light'
 useEffect(()=>{
  if(!settings)return
  if((settings.theme??'system')!=='system')applyFixedTheme(theme)
 },[settings,theme])

 useEffect(()=>{
  const loadedAt=performance.now()
  let timer:ReturnType<typeof setTimeout>|undefined
  void api<PublicWidget>('/widget/config').then(data=>{
   const preferred=new URLSearchParams(location.search).get('action')
   const modes=data.enabled?widgetModes(data):[]
   const first=modes.find(row=>row.mode===preferred)?.mode??modes[0]?.mode??null
   if(first){setSelected(first);setSettings(data);if(window.parent===window)setStarted([first])}else notify('hidden','right')
   // Zoho rebuild consolidation — increment 29: report this visit and
   // evaluate proactive triggers. Both endpoints need an agent
   // session, so an anonymous visitor gets a 401 and both calls are
   // silently skipped — the widget itself keeps working.
   void api('/chat/visitors','POST',{page_title:document.title,origin:parentOrigin,referrer:document.referrer||''}).catch(()=>{})
   if(data.chat_topic){
    const evaluate=()=>{if(inviteFired.current)return;void api<{fire:boolean;action?:string;greeting?:string}>('/chat/triggers/evaluate','POST',{page_title:document.title,referrer:document.referrer||'',page_url:location.href,seconds_on_page:Math.floor((performance.now()-loadedAt)/1000)}).then(d=>{if(d.fire&&d.action==='invite'){inviteFired.current=true;setInvite(d.greeting||'Hi! Need help?');setSelected('chat')}}).catch(()=>{})}
    void evaluate()
    timer=setTimeout(evaluate,10000)
   }
  }).catch(()=>notify('hidden','right'))
  return ()=>{if(timer)clearTimeout(timer)}
 },[])
 useEffect(()=>{
  if(!settings)return
  notify(open?'open':'closed',settings.position)
 },[open,settings])
 function toggle(value:boolean){
  openRef.current=value
  setOpen(value)
  if(value){setUnread(0);setGreetingDismissed(true)}
  if(value&&selected&&!started.includes(selected))setStarted([...started,selected])
  requestAnimationFrame(()=>value?heading.current?.focus():launcher.current?.focus())
 }
 function choose(mode:Mode){
  setSelected(mode)
  if(!started.includes(mode))setStarted([...started,mode])
 }
 if(!settings||!selected)return null
 return <div className={'support-widget '+(open?'widget-expanded':'widget-collapsed')} style={widgetStyle(settings,theme)} onKeyDown={e=>{if(e.key==='Escape'&&open)toggle(false)}}>
  {!open&&<div className="widget-launcher-wrap" data-position={settings.position}>
   {!greetingDismissed&&<div className="widget-greeting" role="status"><span>{invite||settings.greeting}</span><button type="button" aria-label="Dismiss greeting" onClick={()=>setGreetingDismissed(true)}><X size={13}/></button></div>}
   <button ref={launcher} className="widget-launcher widget-primary" data-position={settings.position} onClick={()=>toggle(true)} aria-label={settings.launcher}><MessageCircle size={22}/>{unread>0&&<span className="widget-unread" aria-label={unread+' unread message'+(unread===1?'':'s')}>{unread>9?'9+':unread}</span>}</button>
  </div>}
  <section className="widget-panel" aria-label={settings.title} hidden={!open}>
   <header><span className="widget-brand-mark" aria-hidden="true">P</span><div><h1 ref={heading} tabIndex={-1}>{settings.title}</h1><p>{settings.greeting}</p></div><button type="button" className="widget-close" aria-label="Close support" onClick={()=>toggle(false)}><X size={20}/></button></header>
   <nav aria-label="Support options">{widgetModes(settings).map(({mode,label,icon:Icon})=><button key={mode} type="button" aria-pressed={selected===mode} onClick={()=>choose(mode)}><Icon size={17}/>{label}</button>)}</nav>
   <div className="widget-content">
    {(started.includes('chat')||(open&&selected==='chat'))&&settings.chat_topic&&<div hidden={selected!=='chat'}><VisitorChat key={identity?.identifier||'guest'} topic={settings.chat_topic} site={parentOrigin} identity={identity} onAgentMessage={()=>{if(!openRef.current)setUnread(n=>n+1)}} onSwitchMode={choose}/></div>}
    {(started.includes('ticket')||(open&&selected==='ticket'))&&<div hidden={selected!=='ticket'}><WidgetTicket preview={settings.preview===true}/></div>}
    {(started.includes('knowledge')||(open&&selected==='knowledge'))&&<div hidden={selected!=='knowledge'}><WidgetKnowledge/></div>}
   </div>
  </section>
 </div>
}

function WidgetTicket({preview}:{preview:boolean}){
 const [user,setUser]=useState<number|null>(null),[checked,setChecked]=useState(false),[error,setError]=useState(''),[saved,setSaved]=useState('')
 async function connect(retry=false){
  setChecked(false);setError('')
  try{
   const result=await api<{id:number}>('/portal/me')
   sessionStorage.getItem('priyo-widget-storage')
   setUser(result.id)
  }catch(e){
   setUser(null)
   if(e instanceof ApiError&&[401,403].includes(e.status)){
    if(retry)setError('Your support session is unavailable in this panel. Sign in or open the form in a separate tab.')
   }else setError((e as Error).message)
  }finally{setChecked(true)}
 }
 useEffect(()=>{void connect()},[])
 if(saved)return <div><p className="widget-success" role="status">{saved}</p><button className="widget-secondary" onClick={()=>setSaved('')}>Create another ticket</button></div>
 if(user!==null)return <NewPortalRequest userId={user} embedded onBack={()=>{setUser(null);setChecked(true)}} onSaved={(_id,message)=>setSaved(message)} onExpired={message=>{setUser(null);setError(message)}}/>
 return <div className="widget-auth">
  {!checked?<p role="status">Checking your customer session…</p>:<>
   {preview?<button className="widget-primary" onClick={()=>void api('/preview/customer-session','POST',{}).then(()=>connect()).catch(e=>setError(e.message))}>Use sample customer</button>
   :<><p>Sign in to attach this ticket to your support account.</p><a className="widget-primary" href="/" target="_blank" rel="noopener">Sign in to support</a></>}
   <button className="widget-secondary" onClick={()=>{
    void (async()=>{
     if(window.parent!==window&&document.requestStorageAccess){
      try{await document.requestStorageAccess()}catch{}
     }
     await connect(true)
    })()
   }}>Check sign-in again</button>
  </>}
  {error&&<p role="alert">{error}</p>}
  {error&&!preview&&window.parent!==window&&<a href="/priyo/workspace/widget.html?action=ticket" target="_blank" rel="noopener">Open ticket form in a new tab</a>}
 </div>
}

type HelpItem={title:string;excerpt:string;url:string}
function WidgetKnowledge(){
 const [query,setQuery]=useState(''),[results,setResults]=useState<HelpItem[]|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('')
 const [article,setArticle]=useState<HelpItem|null>(null),[articleBody,setArticleBody]=useState(''),[reading,setReading]=useState(false)
 const readingRequest=useRef(0)
 // Zoho rebuild consolidation — increment 29: Answer Hub FAQs and
 // knowledge articles in the help tab. These endpoints need an agent
 // session, so an anonymous visitor gets a 401 and the section stays
 // hidden — the widget search below keeps working.
 type HubFaq={id:string;question:string;answer:string}
 type HubArticle={id:number;title:string;category:string}
 const [faqs,setFaqs]=useState<HubFaq[]|null>(null),[hubArticles,setHubArticles]=useState<HubArticle[]|null>(null)
 useEffect(()=>{void api<{items:HubFaq[]}>('/chat/answer-hub/faqs?published_only=true').then(d=>setFaqs(d.items)).catch(()=>setFaqs(null));void api<{items:HubArticle[]}>('/chat/answer-hub/articles').then(d=>setHubArticles(d.items)).catch(()=>setHubArticles(null))},[])
 async function read(item:HelpItem){
  const request=++readingRequest.current
  setArticle(item);setArticleBody('');setError('');setReading(true)
  try{
   const result=await api<{body:string}>('/widget/article?path='+encodeURIComponent(item.url))
   if(request===readingRequest.current)setArticleBody(result.body)
  }catch(e){if(request===readingRequest.current)setError((e as Error).message)}
  finally{if(request===readingRequest.current)setReading(false)}
 }
 if(article)return <div className="widget-knowledge">
  <button className="widget-secondary" onClick={()=>{readingRequest.current++;setArticle(null);setError('')}}>Back to results</button>
  <h2>{article.title}</h2>{reading?<p role="status">Opening article…</p>:error?<p role="alert">{error}</p>:<p className="widget-article-body">{articleBody}</p>}
  <a href={article.url} target="_blank" rel="noopener">Open in Help Center</a>
 </div>
 return <div className="widget-knowledge">
  {faqs&&faqs.length>0&&<div className="widget-answer-hub"><h2>Frequently asked</h2>{faqs.map(f=><details key={f.id}><summary>{f.question}</summary><p>{f.answer}</p></details>)}</div>}
  {hubArticles&&hubArticles.length>0&&<div className="widget-answer-hub"><h2>From the knowledge base</h2><ul>{hubArticles.slice(0,5).map(a=><li key={a.id}><a href="/help" target="_blank" rel="noopener">{a.title}</a><span> · {a.category}</span></li>)}</ul></div>}
  <form onSubmit={e=>{
   e.preventDefault()
   if(!query.trim()||busy)return
   setBusy(true);setError('');setResults(null)
   void api<{items:HelpItem[]}>('/widget/knowledge?q='+encodeURIComponent(query.trim())).then(data=>setResults(data.items)).catch(e=>setError(e.message)).finally(()=>setBusy(false))
  }}><label>Search help articles<input type="search" value={query} maxLength={160} onChange={e=>setQuery(e.target.value)}/></label>
   <button className="widget-primary" disabled={busy||!query.trim()}>{busy?'Searching…':'Search'}</button>
  </form>
  {error&&<p role="alert">{error}</p>}
  {results?.length===0&&<p role="status">No matching help articles.</p>}
  {results&&results.length>0&&<ul className="widget-results">{results.map(item=><li key={item.url}>
   <button type="button" className="widget-result-title" onClick={()=>void read(item)}>{item.title}</button><p>{item.excerpt}</p></li>)}</ul>}
  <a href="/help" target="_blank" rel="noopener">Browse the Help Center</a>
 </div>
}
