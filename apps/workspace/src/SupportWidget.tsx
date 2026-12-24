import {formatDateTime} from './datetime'
import {useCallback,useEffect,useRef,useState} from 'react'
import {ArrowLeft,BookOpen,MessageCircle,Minus,RefreshCw,Search,TicketPlus,X} from 'lucide-react'
import {api,ApiError} from './types'
import NewPortalRequest from './NewPortalRequest'
import VisitorChat from './VisitorChat'
import type {VisitorIdentity} from './VisitorChat'
import {applyFixedTheme} from './hqTypes'
import {availableWidgetModes,identityFromMessage,resolveWidgetTheme,widgetModeAvailability,widgetStyle} from './widgetTypes'
import type {PublicWidget,WidgetMode} from './widgetTypes'
import {initialWidgetLang,saveWidgetLang,widgetStrings,type WidgetLang} from './widgetI18n'
import {LoadingState} from './States'
import AttachmentDownload from './AttachmentDownload'

type Mode=WidgetMode
const parentOrigin=(()=>{
 try{return new URL(new URLSearchParams(location.search).get('parent')||location.origin).origin}
 catch{return location.origin}
})()
function notify(state:'closed'|'open'|'hidden',position:PublicWidget['position']){
 if(window.parent!==window)window.parent.postMessage({type:'priyo-support:resize',state,position},parentOrigin)
}
/* Diagnostics (D66/D67): a hidden widget always says why — to the host
   page console via the loader, and to the admin detection list via ping. */
function reportDiagnostic(reason:string,detail:string){
 console.warn('[Priyo widget] hidden: '+reason+' '+detail)
 if(window.parent!==window)window.parent.postMessage({type:'priyo-support:diagnostic',reason,detail},parentOrigin)
 void api('/widget/ping','POST',{origin:parentOrigin,state:reason}).catch(e=>console.warn('[Priyo widget] detection ping failed',e))
}

const modeIcons={chat:MessageCircle,ticket:TicketPlus,knowledge:BookOpen}
export function widgetModes(settings:PublicWidget){
 return widgetModeAvailability(settings).filter(row=>row.available)
  .map(row=>({mode:row.mode,label:row.label,icon:modeIcons[row.mode],available:true}))
}

/* Guest tickets kept on this widget origin: id + HMAC token + last seen
   support message, so agent public replies are visible in the widget
   (and counted on the launcher badge) without any sign-in. */
type StoredTicket={id:number;number:string;subject:string;token:string;seen:number}
const storeKey='priyo-widget-guest-tickets'
function storedTickets():StoredTicket[]{
 try{const rows=JSON.parse(localStorage.getItem(storeKey)||'[]');return Array.isArray(rows)?rows.filter(r=>r&&typeof r.id==='number'&&typeof r.token==='string'):[]}
 catch{return []}
}
function saveTickets(rows:StoredTicket[]){
 try{localStorage.setItem(storeKey,JSON.stringify(rows.slice(0,10)))}catch{/* private mode: thread still works this visit */}
}
type Thread={ticket:{id:number;number:string;subject:string;state:string;source:string};messages:{id:number;from:string;body:string;created_at:string|null;attachments?:{id:number;filename:string;size:number}[]}[]}
async function fetchThread(row:StoredTicket):Promise<Thread>{
 const response=await fetch('/priyo/cx/widget/guest/tickets/'+row.id+'?origin='+encodeURIComponent(parentOrigin),
  {headers:{'X-Priyo-Guest-Token':row.token}})
 const data=await response.json().catch(()=>null)
 if(!response.ok)throw new ApiError(typeof data?.detail==='string'?data.detail:'Could not load this ticket.',response.status)
 return data as Thread
}

export default function SupportWidget(){
 const [settings,setSettings]=useState<PublicWidget|null>(null)
 const [loadError,setLoadError]=useState('')
 const [identity,setIdentity]=useState<VisitorIdentity|null>(null)
 const [osDark,setOsDark]=useState(()=>typeof window!=='undefined'&&typeof window.matchMedia==='function'&&window.matchMedia('(prefers-color-scheme: dark)').matches)
 useEffect(()=>{if(window.parent===window)return
  const listen=(event:MessageEvent)=>{if(event.source!==window.parent||event.origin!==parentOrigin)return;const found=identityFromMessage(event.data);if(found!==undefined)setIdentity(found)}
  window.addEventListener('message',listen);window.parent.postMessage({type:'priyo-support:ready'},parentOrigin)
  return()=>window.removeEventListener('message',listen)},[])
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
 const load=useCallback(()=>{
  setLoadError('')
  void api<PublicWidget>('/widget/config').then(data=>{
   if(!data.enabled){
    reportDiagnostic('unpublished','The support widget is not published. Publish it in the widget settings to show it to visitors.')
    notify('hidden','right');return
   }
   if(availableWidgetModes(data).length===0){
    reportDiagnostic('no-modes','The widget is published but no visitor action is available (tickets off, live chat off, and no knowledge base with published articles).')
    notify('hidden',data.position);return
   }
   setSettings(data)
   void api('/widget/ping','POST',{origin:parentOrigin,state:'ready'}).catch(e=>console.warn('[Priyo widget] detection ping failed',e))
  }).catch((e:unknown)=>{
   const status=e instanceof ApiError?e.status:0
   console.error('[Priyo widget] config failed'+(status?' (HTTP '+status+')':'')+': '+(e as Error).message)
   reportDiagnostic('config-error','Widget config could not be loaded'+(status?' (HTTP '+status+')':'')+'. Check the widget host is reachable and not blocked by a bot challenge.')
   setLoadError('Support is temporarily unavailable. '+(e as Error).message)
  })
 },[])
 useEffect(()=>{load()},[load])
 if(loadError&&!settings){
  // Visible fallback (never silent): a launcher that opens an honest
  // error panel with a retry, instead of a hidden frame.
  const fallback:PublicWidget={enabled:true,title:'Priyo Support',greeting:'How can we help?',launcher:'Support',
   chat_label:'Live chat',ticket_label:'Create a ticket',knowledge_label:'Help articles',accent:'#196e4b',
   background:'#ffffff',text:'#263d2d',theme:'system',font:'manrope',font_size:14,radius:16,position:'right',
   chat_topic:null,tickets:true,knowledge_base:null,knowledge_locale:'en-us'}
  return <SupportWidgetPanel settings={fallback} theme={theme} identity={identity}
   notice={loadError} onRetry={load}/>
 }
 if(!settings)return null
 return <SupportWidgetPanel settings={settings} theme={theme} identity={identity}/>
}

/* The real panel, shared by production and the admin preview (D60/D64):
   preview renders this exact component with the server-resolved config,
   so preview = production. Preview only differs where an action would
   create real data (chat socket, ticket submit, search), and each such
   action says so instead of being silently disabled. */
export function SupportWidgetPanel({settings,theme,preview=false,identity=null,notice='',onRetry}:{
 settings:PublicWidget;theme:'light'|'dark';preview?:boolean;identity?:VisitorIdentity|null;notice?:string;onRetry?:()=>void
}){
 const modes=widgetModes(settings)
 const preferred=typeof location!=='undefined'?new URLSearchParams(location.search).get('action'):null
 const [open,setOpen]=useState(preview||window.parent===window)
 const [selected,setSelected]=useState<Mode|null>(()=>modes.find(row=>row.mode===preferred)?.mode??null)
 const [started,setStarted]=useState<Mode[]>(()=>selected?[selected]:[])
 const [unread,setUnread]=useState(0),[greetingDismissed,setGreetingDismissed]=useState(false)
 const [homeQuery,setHomeQuery]=useState('')
 const [lang,setLang]=useState<WidgetLang>(()=>initialWidgetLang(settings.knowledge_locale))
 const t=widgetStrings[lang]
 function chooseLang(next:WidgetLang){setLang(next);saveWidgetLang(next)}
 const launcher=useRef<HTMLButtonElement>(null),heading=useRef<HTMLHeadingElement>(null)
 const openRef=useRef(open)
 useEffect(()=>{openRef.current=open;if(!preview)notify(open?'open':'closed',settings.position)},[open,settings.position,preview])
 /* Guest-reply unread badge: poll stored tickets while the panel is
    closed so an agent reply arriving then is counted, not missed. */
 useEffect(()=>{
  if(preview)return
  let live=true
  const check=async()=>{
   const rows=storedTickets();if(rows.length===0)return
   let count=0
   for(const row of rows){
    try{const thread=await fetchThread(row);count+=thread.messages.filter(m=>m.from==='support'&&m.id>row.seen).length}catch{/* stale token: thread view explains */}
   }
   if(live&&!openRef.current)setUnread(previous=>Math.max(previous,count))
  }
  void check()
  const timer=setInterval(()=>void check(),30000)
  return ()=>{live=false;clearInterval(timer)}
 },[preview])
 function toggle(value:boolean){
  openRef.current=value;setOpen(value)
  if(value){setUnread(0);setGreetingDismissed(true)}
  if(value&&selected&&!started.includes(selected))setStarted([...started,selected])
  requestAnimationFrame(()=>value?heading.current?.focus():launcher.current?.focus())
 }
 function choose(mode:Mode|null){
  setSelected(mode)
  if(mode&&!started.includes(mode))setStarted([...started,mode])
 }
 return <div className={'support-widget '+(open?'widget-expanded':'widget-collapsed')+(preview?' widget-preview':'')}
   style={widgetStyle(settings,theme)} data-widget-theme={theme}
   onKeyDown={e=>{if(e.key==='Escape'&&open)toggle(false)}}>
  {!open&&<div className="widget-launcher-wrap" data-position={settings.position}>
   {!greetingDismissed&&<div className="widget-greeting" role="status"><span>{settings.greeting}</span><button type="button" aria-label={t.dismissGreeting} onClick={()=>setGreetingDismissed(true)}><X size={13}/></button></div>}
   <button ref={launcher} className="widget-launcher widget-primary" data-position={settings.position} onClick={()=>toggle(true)} aria-label={settings.launcher}><MessageCircle size={22}/>{unread>0&&<span className="widget-unread" aria-label={unread+' '+t.unread}>{unread>9?'9+':unread}</span>}</button>
  </div>}
  <section className="widget-panel" aria-label={settings.title} hidden={!open}>
   <header><span className="widget-brand-mark" aria-hidden="true">P</span>
    <div><h1 ref={heading} tabIndex={-1}>{settings.title}</h1><p>{settings.greeting}</p></div>
    <label className="widget-lang-picker"><span className="sr-only">{t.language}</span>
     <select aria-label={t.language} value={lang} onChange={e=>chooseLang(e.target.value as WidgetLang)}>
      <option value="en">English</option><option value="bn">বাংলা</option></select></label>
    <button type="button" className="widget-close" aria-label={t.minimise} onClick={()=>toggle(false)}><Minus size={18}/></button>
    <button type="button" className="widget-close" aria-label={t.close} onClick={()=>toggle(false)}><X size={20}/></button>
   </header>
   {preview&&<p className="widget-preview-banner" role="status">{settings.enabled?t.previewExact:t.previewUnpublished}</p>}
   {selected!==null&&<div className="widget-subnav"><button type="button" className="widget-back" onClick={()=>choose(null)}><ArrowLeft size={15}/>{t.allOptions}</button>
    <nav aria-label={t.supportOptions}>{modes.map(({mode,label,icon:Icon})=><button key={mode} type="button" aria-pressed={selected===mode} onClick={()=>choose(mode)}><Icon size={15}/>{label}</button>)}</nav></div>}
   <div className="widget-content">
    {notice?<div className="widget-notice" role="alert"><p>{notice}</p>
      {onRetry&&<button type="button" className="widget-primary" onClick={onRetry}><RefreshCw size={15}/>{t.tryAgain}</button>}</div>
    :selected===null?<div className="widget-home">
      {modes.some(row=>row.mode==='knowledge')&&<form className="widget-home-search" onSubmit={e=>{e.preventDefault();choose('knowledge')}}>
       <label>{t.searchHelp}<span className="widget-search-row"><Search size={16} aria-hidden="true"/>
       <input type="search" value={homeQuery} maxLength={160} placeholder={t.howHelp} onChange={e=>setHomeQuery(e.target.value)}/></span></label>
      </form>}
      <div className="widget-home-actions">
       {modes.map(({mode,label,icon:Icon})=><button key={mode} type="button" className="widget-home-action" onClick={()=>choose(mode)}>
        <Icon size={19}/><span>{label}<small>{mode==='chat'?t.chatHint:mode==='ticket'?t.ticketHint:t.knowledgeHint}</small></span></button>)}
      </div>
      <div className="widget-home-card">
       <strong>{t.beforeWrite}</strong>
       <p>{t.beforeWriteBody}</p>
      </div>
      {!preview&&storedTickets().length>0&&modes.some(row=>row.mode==='ticket')&&
       <p className="widget-home-note">{t.youHave} {storedTickets().length} {storedTickets().length===1?t.ticketWord:t.ticketsWord} {t.ticketsHere} “{settings.ticket_label}” {t.toSeeReplies}</p>}
     </div>
    :<>
     {(started.includes('chat')||selected==='chat')&&settings.chat_topic&&<div hidden={selected!=='chat'}>
      {preview?<div className="widget-offline" role="status"><h2>{settings.chat_label}</h2>
        <p>{t.previewChat}</p></div>
      :<VisitorChat key={identity?.identifier||'guest'} topic={settings.chat_topic} site={parentOrigin} identity={identity}
        availableModes={modes.map(row=>row.mode)}
        onAgentMessage={()=>{if(!openRef.current)setUnread(n=>n+1)}} onSwitchMode={choose} lang={lang}/>}</div>}
     {(started.includes('ticket')||selected==='ticket')&&<div hidden={selected!=='ticket'}>
      <WidgetTicket settings={settings} preview={preview} lang={lang}/></div>}
     {(started.includes('knowledge')||selected==='knowledge')&&<div hidden={selected!=='knowledge'}>
      <WidgetKnowledge preview={preview} initialQuery={homeQuery} lang={lang}
       onCreateTicket={modes.some(row=>row.mode==='ticket')?()=>choose('ticket'):undefined}/></div>}
    </>}
   </div>
   <footer className="widget-footer"><span>{t.poweredBy}</span>{preview&&<span>{t.preview}</span>}</footer>
  </section>
 </div>
}

function WidgetTicket({settings,preview,lang}:{settings:PublicWidget;preview:boolean;lang:WidgetLang}){
 const t=widgetStrings[lang]
 const [rows,setRows]=useState<StoredTicket[]>(()=>preview?[]:storedTickets())
 const [view,setView]=useState<'form'|'thread'>('form')
 const [active,setActive]=useState<StoredTicket|null>(null)
 const [thread,setThread]=useState<Thread|null>(null)
 const [user,setUser]=useState<number|null>(null),[checked,setChecked]=useState(preview)
 const [signedInForm,setSignedInForm]=useState(false)
 const [error,setError]=useState(''),[saved,setSaved]=useState('')
 const [name,setName]=useState(''),[email,setEmail]=useState(''),[subject,setSubject]=useState(''),[message,setMessage]=useState('')
 const [website,setWebsite]=useState(''),[busy,setBusy]=useState(false),[reply,setReply]=useState('')
 const [files,setFiles]=useState<File[]>([])
 const requestId=useRef('')
 useEffect(()=>{
  if(preview)return
  // Signed-in path: only reachable same-site or in a top-level tab — the
  // session cookie is SameSite=Lax, so cross-site embeds use the guest
  // form below as the primary route (documented in the widget admin).
  void api<{id:number}>('/portal/me').then(result=>setUser(result.id)).catch(()=>setUser(null)).finally(()=>setChecked(true))
 },[preview])
 const openThread=useCallback(async(row:StoredTicket)=>{
  setActive(row);setView('thread');setThread(null);setError('')
  try{
   const data=await fetchThread(row);setThread(data)
   const seen=Math.max(row.seen,...data.messages.filter(m=>m.from==='support').map(m=>m.id),0)
   const next=storedTickets().map(item=>item.id===row.id?{...item,seen}:item)
   saveTickets(next);setRows(next)
  }catch(e){setError((e as Error).message)}
 },[])
 async function encode(file:File):Promise<{filename:string;data:string}>{
  const buffer=await file.arrayBuffer();let binary=''
  const bytes=new Uint8Array(buffer)
  for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192))
  return {filename:file.name,data:btoa(binary)}
 }
 async function submit(event:React.FormEvent){
  event.preventDefault()
  if(busy||preview)return
  setError('')
  if(!name.trim()||!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim())||!subject.trim()||!message.trim()){
   setError(t.enterDetails);return
  }
  if(files.some(file=>file.size>5*1024*1024)){setError(t.attachmentTooBig);return}
  setBusy(true)
  try{
   if(!requestId.current)requestId.current=crypto.randomUUID()
   const attachments=await Promise.all(files.map(encode))
   const data=await api<{ticket:{id:number;number:string;subject:string};token:string}>('/widget/guest/tickets','POST',{
    request_id:requestId.current,name:name.trim(),email:email.trim(),subject:subject.trim(),
    message:message.trim(),origin:parentOrigin,website,attachments})
   const row:StoredTicket={id:data.ticket.id,number:data.ticket.number,subject:data.ticket.subject,token:data.token,seen:0}
   const next=[row,...storedTickets().filter(item=>item.id!==row.id)]
   saveTickets(next);setRows(next);requestId.current=''
   setSaved('#'+data.ticket.number+' '+t.ticketCreated)
   setSubject('');setMessage('');setFiles([])
   await openThread(row)
  }catch(e){setError((e as Error).message)}
  finally{setBusy(false)}
 }
 async function sendReply(event:React.FormEvent){
  event.preventDefault()
  if(!active||busy||!reply.trim())return
  setBusy(true);setError('')
  try{
   const response=await fetch('/priyo/cx/widget/guest/tickets/'+active.id+'/messages',{method:'POST',
    headers:{'Content-Type':'application/json','X-Priyo-Request':'1','X-Priyo-Guest-Token':active.token},
    body:JSON.stringify({message:reply.trim(),origin:parentOrigin,website:''})})
   const data=await response.json().catch(()=>null)
   if(!response.ok)throw new ApiError(typeof data?.detail==='string'?data.detail:t.messageNotSent,response.status)
   setThread(data as Thread);setReply('')
  }catch(e){setError((e as Error).message)}
  finally{setBusy(false)}
 }
 if(view==='thread'&&active)return <div className="widget-thread">
  <button type="button" className="widget-secondary" onClick={()=>{setView('form');setSaved('')}}><ArrowLeft size={15}/>{t.yourTickets}</button>
  <h2>#{active.number} · {active.subject}</h2>
  {saved&&<p className="widget-success" role="status">{saved}</p>}
  {error&&<p role="alert">{error}</p>}
  {!thread&&!error&&<LoadingState compact label={t.loadingReplies}/>}
  {thread&&<><p className="widget-thread-state">{t.status}: {thread.ticket.state}</p>
   <ul className="widget-messages" aria-label="Ticket messages">
    {thread.messages.map(row=><li key={row.id} className={row.from==='support'?'widget-message-agent':'widget-message-visitor'}>
     <span className="widget-message-author">{row.from==='support'?t.support:t.you}</span><p>{row.body}</p>
     {(row.attachments??[]).map(file=><AttachmentDownload key={file.id}
       url={'/priyo/cx/widget/guest/tickets/'+active.id+'/attachments/'+file.id+'?origin='+encodeURIComponent(parentOrigin)}
       filename={file.filename} size={file.size} headers={{'X-Priyo-Guest-Token':active.token}}
       onRemove={async()=>{
        const response=await fetch('/priyo/cx/widget/guest/tickets/'+active.id+'/attachments/'+file.id+'/delete',{method:'POST',
         headers:{'Content-Type':'application/json','X-Priyo-Request':'1','X-Priyo-Guest-Token':active.token},
         body:JSON.stringify({origin:parentOrigin})})
        if(!response.ok){const data=await response.json().catch(()=>null);throw new Error(typeof data?.detail==='string'?data.detail:'The attachment could not be removed.')}
       }}
       onRemoved={()=>void openThread(active)}/>)}
     {row.created_at&&<time dateTime={row.created_at}>{formatDateTime(row.created_at,{labelled:true,timeZone:Intl.DateTimeFormat().resolvedOptions().timeZone})}</time>}</li>)}
   </ul>
   <button type="button" className="widget-secondary" onClick={()=>void openThread(active)}><RefreshCw size={14}/>{t.checkReplies}</button>
   <form onSubmit={e=>void sendReply(e)}>
    <label>{t.addMessage}<textarea value={reply} maxLength={20000} rows={3} onChange={e=>setReply(e.target.value)}/></label>
    <button className="widget-primary" disabled={busy||!reply.trim()}>{busy?t.sending:t.sendMessage}</button>
   </form></>}
 </div>
 if(signedInForm&&user!==null)return <div>
  <button type="button" className="widget-secondary" onClick={()=>setSignedInForm(false)}><ArrowLeft size={15}/>{t.createGuestInstead}</button>
  <NewPortalRequest userId={user} embedded onBack={()=>setSignedInForm(false)}
   onSaved={(_id,message)=>setSaved(message)} onExpired={message=>{setUser(null);setSignedInForm(false);setError(message)}}/>
  {saved&&<p className="widget-success" role="status">{saved}</p>}
 </div>
 return <div className="widget-ticket">
  {rows.length>0&&<div className="widget-ticket-list"><h2>{t.yourTickets}</h2>
   {rows.map(row=><button key={row.id} type="button" className="widget-ticket-row" onClick={()=>void openThread(row)}>
    <span>#{row.number} · {row.subject}</span><span>{t.viewReplies}</span></button>)}
  </div>}
  <h2>{settings.ticket_label}</h2>
  <p>{t.noAccount}</p>
  {checked&&user!==null&&<p className="widget-home-note">{t.signedIn} <button type="button" className="widget-inline-link" onClick={()=>setSignedInForm(true)}>{t.createOnAccount}</button></p>}
  {preview&&<p className="widget-preview-note" role="status">{t.previewTicket}</p>}
  <form onSubmit={e=>void submit(e)} noValidate>
   <label>{t.yourName}<input value={name} maxLength={120} autoComplete="name" onChange={e=>setName(e.target.value)}/></label>
   <label>{t.email}<input type="email" value={email} maxLength={254} autoComplete="email" onChange={e=>setEmail(e.target.value)}/></label>
   <label>{t.subject}<input value={subject} maxLength={200} onChange={e=>setSubject(e.target.value)}/></label>
   <label>{t.message}<textarea value={message} maxLength={20000} rows={5} onChange={e=>setMessage(e.target.value)}/></label>
   <label className="widget-honeypot" aria-hidden="true">Website<input tabIndex={-1} autoComplete="off" value={website} onChange={e=>setWebsite(e.target.value)}/></label>
   {settings.guest_attachments?<label>{t.attachments}
    <input type="file" multiple onChange={e=>setFiles([...(e.target.files??[])].slice(0,3))}/></label>
   :<p className="widget-home-note">Attachments cannot be added right now because attachment scanning is unavailable. You can still send the request and add files later.</p>}
   {error&&<p role="alert">{error}</p>}
   {saved&&<p className="widget-success" role="status">{saved}</p>}
   <button className="widget-primary" disabled={busy||preview}
    title={preview?t.previewTicket:undefined}>
    {busy?t.sending:preview?t.createTicketPreview:t.createTicket}</button>
  </form>
 </div>
}

type HelpItem={title:string;excerpt:string;url:string}
function WidgetKnowledge({preview,initialQuery,onCreateTicket,lang}:{preview:boolean;initialQuery:string;onCreateTicket?:()=>void;lang:WidgetLang}){
 const t=widgetStrings[lang]
 const [query,setQuery]=useState(initialQuery),[results,setResults]=useState<HelpItem[]|null>(null)
 const [busy,setBusy]=useState(false),[error,setError]=useState('')
 const [article,setArticle]=useState<HelpItem|null>(null),[articleBody,setArticleBody]=useState(''),[reading,setReading]=useState(false)
 const readingRequest=useRef(0)
 async function search(value:string){
  if(!value.trim()||busy)return
  if(preview){setError(t.previewSearch);return}
  setBusy(true);setError('');setResults(null)
  try{const data=await api<{items:HelpItem[]}>('/widget/knowledge?q='+encodeURIComponent(value.trim()));setResults(data.items)}
  catch(e){setError((e as Error).message)}
  finally{setBusy(false)}
 }
 useEffect(()=>{if(initialQuery.trim())void search(initialQuery)},[]) // eslint-disable-line react-hooks/exhaustive-deps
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
  <button className="widget-secondary" onClick={()=>{readingRequest.current++;setArticle(null);setError('')}}><ArrowLeft size={15}/>{t.backResults}</button>
  <h2>{article.title}</h2>{reading?<LoadingState compact label={t.openingArticle}/>:error?<p role="alert">{error}</p>:<p className="widget-article-body">{articleBody}</p>}
  <a href={article.url} target="_blank" rel="noopener">{t.openHelpCenter}</a>
 </div>
 return <div className="widget-knowledge">
  <form onSubmit={e=>{e.preventDefault();void search(query)}}>
   <label>{t.searchHelp}<input type="search" value={query} maxLength={160} onChange={e=>setQuery(e.target.value)}/></label>
   <button className="widget-primary" disabled={busy||!query.trim()}>{busy?t.searching:t.search}</button>
  </form>
  {error&&<p role="alert">{error}</p>}
  {results?.length===0&&<div role="status"><p>{t.noArticles} “{query.trim()}”. {t.tryDifferent}{onCreateTicket?t.orCreateTicket:''}.</p>
   {onCreateTicket&&<button type="button" className="widget-primary" onClick={onCreateTicket}>{t.createTicket}</button>}</div>}
  {results&&results.length>0&&<ul className="widget-results">{results.map(item=><li key={item.url}>
   <button type="button" className="widget-result-title" onClick={()=>void read(item)}>{item.title}</button><p>{item.excerpt}</p></li>)}</ul>}
  <a href="/help" target="_blank" rel="noopener">{t.browseHelpCenter}</a>
 </div>
}
