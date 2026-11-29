import {useEffect,useRef,useState} from 'react'
import {BookOpen,MessageCircle,TicketPlus,X} from 'lucide-react'
import {api,ApiError} from './types'
import NewPortalRequest from './NewPortalRequest'
import VisitorChat from './VisitorChat'
import {widgetStyle} from './widgetTypes'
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
 const launcher=useRef<HTMLButtonElement>(null),heading=useRef<HTMLHeadingElement>(null)

 useEffect(()=>{
  void api<PublicWidget>('/widget/config').then(data=>{
   const preferred=new URLSearchParams(location.search).get('action')
   const modes=data.enabled?widgetModes(data):[]
   const first=modes.find(row=>row.mode===preferred)?.mode??modes[0]?.mode??null
   if(first){setSelected(first);setSettings(data);if(window.parent===window)setStarted([first])}else notify('hidden','right')
  }).catch(()=>notify('hidden','right'))
 },[])
 useEffect(()=>{
  if(!settings)return
  notify(open?'open':'closed',settings.position)
 },[open,settings])
 function toggle(value:boolean){
  setOpen(value)
  if(value&&selected&&!started.includes(selected))setStarted([...started,selected])
  requestAnimationFrame(()=>value?heading.current?.focus():launcher.current?.focus())
 }
 function choose(mode:Mode){
  setSelected(mode)
  if(!started.includes(mode))setStarted([...started,mode])
 }
 if(!settings||!selected)return null
 return <div className={'support-widget '+(open?'widget-expanded':'widget-collapsed')} style={widgetStyle(settings)} onKeyDown={e=>{if(e.key==='Escape'&&open)toggle(false)}}>
  {!open&&<button ref={launcher} className="widget-launcher widget-primary" data-position={settings.position} onClick={()=>toggle(true)}><MessageCircle size={20}/>{settings.launcher}</button>}
  <section className="widget-panel" aria-label={settings.title} hidden={!open}>
   <header><div><h1 ref={heading} tabIndex={-1}>{settings.title}</h1><p>{settings.greeting}</p></div><button type="button" className="widget-close" aria-label="Close support" onClick={()=>toggle(false)}><X size={20}/></button></header>
   <nav aria-label="Support options">{widgetModes(settings).map(({mode,label,icon:Icon})=><button key={mode} type="button" aria-pressed={selected===mode} onClick={()=>choose(mode)}><Icon size={17}/>{label}</button>)}</nav>
   <div className="widget-content">
    {(started.includes('chat')||(open&&selected==='chat'))&&settings.chat_topic&&<div hidden={selected!=='chat'}><VisitorChat topic={settings.chat_topic} site={parentOrigin}/></div>}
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
