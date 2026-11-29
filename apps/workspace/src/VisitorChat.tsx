import {useEffect,useRef,useState} from 'react'
import {chatHtml,chatText} from './LiveChatClient'
import type {ChatMessage} from './LiveChatClient'

export default function VisitorChat({topic,site}:{topic:number;site:string}){
 const [state,setState]=useState('connecting'),[messages,setMessages]=useState<ChatMessage[]>([]),[draft,setDraft]=useState('')
 const [waiting,setWaiting]=useState(0),[unconfirmed,setUnconfirmed]=useState(false),[revision,setRevision]=useState(0)
 const socket=useRef<WebSocket|null>(null),session=useRef(''),initializing=useRef(false)
 const storageKey='priyo-widget-chat:'+topic
 function remember(value:string){
  session.current=value
  try{if(value)sessionStorage.setItem(storageKey,value);else sessionStorage.removeItem(storageKey)}catch{}
 }
 function send(event:string,data:Record<string,unknown>={}){
  if(socket.current?.readyState!==WebSocket.OPEN)return false
  try{socket.current.send(JSON.stringify({event,data}));return true}catch{return false}
 }
 useEffect(()=>{
  setState('connecting')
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
       setState(initializing.current?'start-unknown':data.state==='online'?'online':'offline')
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
      if(data.self_written===true)setUnconfirmed(false)
     }else if(event==='chat_session_closed'){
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
  {state==='online'&&<button type="button" className="widget-primary" onClick={()=>{
   if(initializing.current)return
   if(send('chat_session_init',{chat_id:topic,url:site})){
    initializing.current=true
    setMessages([])
    setState('joining')
   }
  }}>Start chat</button>}
  {state==='joining'&&<p role="status">Joining the queue…</p>}
  {state==='queue'&&<p role="status">{waiting?('Waiting for an agent. Queue position '+waiting+'.'):'Waiting for an agent.'}</p>}
  {state==='offline'&&<p role="status">Live chat is unavailable. You can create a ticket or browse help articles.</p>}
  {state==='closed'&&<p role="status">This chat has ended.</p>}
  {state==='start-unknown'&&<p role="alert">We could not confirm that the chat started. You can create a ticket while we are unavailable.</p>}
  {state==='disconnected'&&<p role="alert">Chat disconnected. Reconnect to check conversation history.</p>}
  {['offline','closed','disconnected'].includes(state)&&<button type="button" className="widget-secondary" onClick={()=>setRevision(n=>n+1)}>Check chat again</button>}
  {messages.length>0&&<ul className="widget-messages" aria-label="Chat messages" aria-live="polite">{messages.map(row=><li key={row.id}><strong>{row.created_by_id?'Support':'You'}</strong><p>{chatText(row.content)}</p></li>)}</ul>}
  {unconfirmed&&<p role="status">Your message is awaiting confirmation. Check history before sending it again.</p>}
  {state==='running'&&<form onSubmit={e=>{
   e.preventDefault()
   if(draft.trim()&&!unconfirmed&&send('chat_session_message',{session_id:session.current,content:chatHtml(draft.trim())})){
    setUnconfirmed(true);setDraft('')
   }
  }}><label>Your message<textarea value={draft} maxLength={4000} onChange={e=>setDraft(e.target.value)}/></label>
  <button className="widget-primary" disabled={!draft.trim()||unconfirmed}>Send</button>
  {unconfirmed&&<button type="button" className="widget-secondary" onClick={()=>setRevision(n=>n+1)}>Check history</button>}</form>}
 </div>
}
