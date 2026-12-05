import {useEffect,useRef,useState} from 'react'
import {Send} from 'lucide-react'
import {api} from './types'
import {chatHtml,chatText} from './LiveChatClient'
import type {ChatMessage} from './LiveChatClient'
import {timeOfDay} from './chartMath'

type SwitchMode=(mode:'chat'|'ticket'|'knowledge')=>void

export default function VisitorChat({topic,site,onAgentMessage,onSwitchMode}:{topic:number;site:string;onAgentMessage?:()=>void;onSwitchMode?:SwitchMode}){
 const [state,setState]=useState('connecting'),[messages,setMessages]=useState<ChatMessage[]>([]),[draft,setDraft]=useState('')
 const [waiting,setWaiting]=useState(0),[unconfirmed,setUnconfirmed]=useState(false),[revision,setRevision]=useState(0)
 // The session id of the chat that just closed, kept so the visitor can
 // rate it. The native close event wipes the live session id, so it is
 // captured here first. Ratings are posted straight to the bridge
 // (same origin as this widget) and land in the reports aggregate at
 // once — there is no sync step for them to lag behind.
 const [closedSession,setClosedSession]=useState('')
 const [rating,setRating]=useState(''),[feedback,setFeedback]=useState('')
 const [rated,setRated]=useState(false),[ratingError,setRatingError]=useState('')
 async function submitRating(){
  if(!closedSession||!rating)return
  try{
   const res=await fetch('/priyo/cx/desk/reports/chat/ratings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({session_id:closedSession,rating,feedback:feedback.trim()})})
   if(res.status===409){setRated(true);return}
   if(!res.ok)throw new Error('rating failed')
   setRated(true)
  }catch{setRatingError('We could not save your rating. You can try again.')}
 }
 const socket=useRef<WebSocket|null>(null),session=useRef(''),initializing=useRef(false)
 // Zoho rebuild consolidation — increment 29: the unified presence
 // record (GET /cx/chat/presence) is the widget's online/offline
 // source. It needs an agent session, so an anonymous visitor gets a
 // 401 and this simply falls back to the native socket state below.
 // When presence rows exist and none is available, the widget stays
 // offline even if the native socket reports online.
 const presenceOffline=useRef(false)
 const agentMessageRef=useRef(onAgentMessage);agentMessageRef.current=onAgentMessage
 const storageKey='priyo-widget-chat:'+topic
 function remember(value:string){
  session.current=value
  try{if(value)sessionStorage.setItem(storageKey,value);else sessionStorage.removeItem(storageKey)}catch{}
 }
 function send(event:string,data:Record<string,unknown>={}){
  if(socket.current?.readyState!==WebSocket.OPEN)return false
  try{socket.current.send(JSON.stringify({event,data}));return true}catch{return false}
 }
 function startChat(){
  if(initializing.current)return
  if(send('chat_session_init',{chat_id:topic,url:site})){
   initializing.current=true
   setMessages([])
   setState('joining')
  }
 }
 useEffect(()=>{
  setState('connecting')
  presenceOffline.current=false
  void api<{operators:unknown[];available_count:number}>('/cx/chat/presence').then(d=>{if(d.operators.length>0&&d.available_count===0){presenceOffline.current=true;setState(current=>['connecting','online','offline'].includes(current)?'offline':current)}}).catch(()=>{})
  try{session.current=sessionStorage.getItem(storageKey)||session.current}catch{}
  const url=new URL('/ws',location.href)
  url.protocol=location.protocol==='https:'?'wss:':'ws:'
  const ws=new WebSocket(url)
  socket.current=ws
  let timer:ReturnType<typeof setInterval>|undefined
  ws.onopen=()=>{
   send('chat_status_customer',{chat_id:topic,...(session.current?{session_id:session.current}:{}),url:site})
   timer=setInterval(()=>send('ping'),30000)
  }
  ws.onmessage=e=>{
   try{
    const payload=JSON.parse(e.data)
    for(const {event,data} of Array.isArray(payload)?payload:[payload]){
     if(event==='chat_status_customer'){
      if(data.state==='reconnect'){
       setMessages(Array.isArray(data.session)?data.session:[])
       setUnconfirmed(false)
       setState('running')
      }else if(data.state==='queue'){
       setWaiting(Number(data.position)||0)
       setState('queue')
      }else if(data.state==='running'&&session.current){
       setState('running')
      }else{
       if(session.current)remember('')
       setState(initializing.current?'start-unknown':presenceOffline.current?'offline':data.state==='online'?'online':'offline')
      }
     }else if(event==='chat_session_queue'){
      initializing.current=false
      if(typeof data.session_id==='string')remember(data.session_id)
      setWaiting(Number(data.position)||0)
      setState('queue')
     }else if(event==='chat_session_start'){
      if(typeof data.session_id==='string')remember(data.session_id)
      setState('running')
     }else if(event==='chat_session_message'&&data.message&&(data.session_id===session.current)){
      const message:ChatMessage=data.message
      setMessages(previous=>previous.some(row=>row.id===message.id)?previous:[...previous,message])
      if(message.created_by_id)agentMessageRef.current?.()
      if(data.self_written===true)setUnconfirmed(false)
     }else if(event==='chat_session_closed'){
      if(session.current)setClosedSession(session.current)
      setRated(false);setRating('');setFeedback('');setRatingError('')
      remember('')
      setUnconfirmed(false)
      setState('closed')
     }else if(event==='chat_error'){
      setState(initializing.current?'start-unknown':'offline')
     }
    }
   }catch{setState('disconnected')}
  }
  ws.onerror=()=>setState('disconnected')
  ws.onclose=()=>{if(timer)clearInterval(timer);setState('disconnected')}
  return ()=>{
   if(timer)clearInterval(timer)
   ws.onopen=ws.onmessage=ws.onerror=ws.onclose=null
   ws.close()
   socket.current=null
  }
 },[topic,site,revision])
 return <div className="widget-chat">
  {state==='connecting'&&<p role="status">Checking live chat availability…</p>}
  {state==='online'&&<div className="widget-welcome"><span className="widget-brand-mark" aria-hidden="true">P</span><h2>How can we help?</h2><p>Chat with our support team — replies appear here in real time.</p><button type="button" className="widget-primary" onClick={startChat}>Start chat</button><div className="widget-welcome-links"><button type="button" onClick={()=>onSwitchMode?.('ticket')}>Create a ticket instead</button><button type="button" onClick={()=>onSwitchMode?.('knowledge')}>Browse help articles</button></div></div>}
  {state==='joining'&&<p role="status">Joining the queue…</p>}
  {state==='queue'&&<div className="widget-queue" role="status"><span className="widget-typing" aria-hidden="true"><i/><i/><i/></span><p>{waiting?('You are #'+waiting+' in line. An agent will be with you shortly.'):'Waiting for an agent.'}</p><button type="button" className="widget-secondary" onClick={()=>onSwitchMode?.('ticket')}>Create a ticket while you wait</button></div>}
  {state==='offline'&&<div className="widget-offline" role="status"><h2>Live chat is unavailable right now.</h2><p>Our team is away. Create a ticket or browse help articles — we will pick it up when we are back.</p><div className="widget-welcome-links"><button type="button" className="widget-primary" onClick={()=>onSwitchMode?.('ticket')}>Create a ticket</button><button type="button" className="widget-secondary" onClick={()=>onSwitchMode?.('knowledge')}>Browse help articles</button></div></div>}
  {state==='closed'&&<p role="status">This chat has ended.</p>}
  {state==='closed'&&closedSession&&!rated&&<div className="widget-rating">
   <p>How was this chat?</p>
   <div>
    {(['good','okay','bad'] as const).map(value=><button key={value} type="button" className="widget-secondary" aria-pressed={rating===value} onClick={()=>{setRating(value);setRatingError('')}}>{value[0]?.toUpperCase()+value.slice(1)}</button>)}
   </div>
   {rating&&<form onSubmit={e=>{e.preventDefault();void submitRating()}}>
    <label>Anything to add? (optional)<textarea value={feedback} maxLength={1000} onChange={e=>setFeedback(e.target.value)}/></label>
    <button className="widget-primary">Send rating</button>
   </form>}
   {ratingError&&<p role="alert">{ratingError}</p>}
  </div>}
  {state==='closed'&&rated&&<p role="status">Thank you — your rating has been recorded.</p>}
  {state==='start-unknown'&&<p role="alert">We could not confirm that the chat started. You can create a ticket while we are unavailable.</p>}
  {state==='disconnected'&&<p role="alert">Chat disconnected. Reconnect to check conversation history.</p>}
  {['offline','closed','disconnected'].includes(state)&&<button type="button" className="widget-secondary" onClick={()=>setRevision(n=>n+1)}>Check chat again</button>}
  {messages.length>0&&<ul className="widget-messages" aria-label="Chat messages" aria-live="polite">{messages.map(row=>{const fromAgent=!!row.created_by_id;return <li key={row.id} className={fromAgent?'widget-message-agent':'widget-message-visitor'}><span className="widget-message-author">{fromAgent?'Support':'You'}</span><p>{chatText(row.content)}</p><time>{timeOfDay(row.created_at)}</time></li>})}</ul>}
  {unconfirmed&&<p role="status">Your message is awaiting confirmation. Check history before sending it again.</p>}
  {state==='running'&&<form onSubmit={e=>{
   e.preventDefault()
   if(draft.trim()&&!unconfirmed&&send('chat_session_message',{session_id:session.current,content:chatHtml(draft.trim())})){
    setUnconfirmed(true);setDraft('')
   }
  }}><label>Your message<textarea value={draft} maxLength={4000} rows={2} onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();e.currentTarget.form?.requestSubmit()}}}/></label>
  <div className="widget-composer-row"><span className="widget-composer-hint">Enter to send · Shift+Enter for a new line</span><button className="widget-send" disabled={!draft.trim()||unconfirmed} aria-label="Send message"><Send size={16}/></button></div>
  {unconfirmed&&<button type="button" className="widget-secondary" onClick={()=>setRevision(n=>n+1)}>Check history</button>}</form>}
 </div>
}
