import {useEffect,useRef,useState} from 'react'
import {Mail,Paperclip,Send} from 'lucide-react'
import ChatFileLink from './ChatFileLink'
import {CHAT_FILE_ACCEPT,chatFileProblem,readBase64,typingSignal} from './chatFiles'
import {api} from './types'
import {chatHtml,chatText} from './LiveChatClient'
import type {ChatMessage} from './LiveChatClient'
import {timeOfDay} from './chartMath'

type SwitchMode=(mode:'chat'|'ticket'|'knowledge')=>void
/** Who the website says the visitor is, signed on its server (round 2.5). The bridge checks the signature. */
export type VisitorIdentity={identifier:string;hash:string;name?:string;email?:string}

export default function VisitorChat({topic,site,identity,onAgentMessage,onSwitchMode}:{topic:number;site:string;identity?:VisitorIdentity|null;onAgentMessage?:()=>void;onSwitchMode?:SwitchMode}){
 const [state,setState]=useState('connecting'),[messages,setMessages]=useState<ChatMessage[]>([]),[draft,setDraft]=useState('')
 const [waiting,setWaiting]=useState(0),[unconfirmed,setUnconfirmed]=useState(false),[revision,setRevision]=useState(0)
 // Optional details the visitor may give before starting; an agent can then reply by email or make a ticket.
 const [name,setName]=useState(''),[email,setEmail]=useState(''),[problem,setProblem]=useState(''),[confirmEnd,setConfirmEnd]=useState(false)
 // The session id of the chat that just closed, kept so the visitor can
 // rate it. The native close event wipes the live session id, so it is
 // captured here first. Ratings are posted straight to the bridge
 // (same origin as this widget) and land in the reports aggregate at
 // once — there is no sync step for them to lag behind.
 const [closedSession,setClosedSession]=useState('')
 const [rating,setRating]=useState(''),[feedback,setFeedback]=useState('')
 const [rated,setRated]=useState(false),[ratingError,setRatingError]=useState('')
 // Round 2.5: greeting, away message, typing, files and the transcript by email.
 const [greeting,setGreeting]=useState(''),[awayMessage,setAwayMessage]=useState<string|null>(null)
 const [filesOn,setFilesOn]=useState(false),[transcriptOn,setTranscriptOn]=useState(false),[peerTyping,setPeerTyping]=useState(false)
 const [uploading,setUploading]=useState(false),[transcript,setTranscript]=useState(''),[transcriptEmail,setTranscriptEmail]=useState(''),[transcriptBusy,setTranscriptBusy]=useState(false)
 const typingSent=useRef<number|null>(null),fileInput=useRef<HTMLInputElement>(null)
 const known=!!(identity?.identifier&&(identity.name||identity.email))
 function signalTyping(on:boolean){const now=Date.now();if(session.current&&typingSignal(typingSent.current,now,on)&&send('chat_session_typing',{session_id:session.current,typing:on}))typingSent.current=on?now:null}
 async function sendFile(file:File){
  const problem=chatFileProblem(file.name,file.size);if(problem){setProblem(problem);return}
  setUploading(true);setProblem('')
  try{await api('/chat/visitor/files','POST',{session_id:session.current,filename:file.name,data:await readBase64(file)})}
  catch(e){setProblem((e as Error).message+' The file was not sent.')}
  finally{setUploading(false);if(fileInput.current)fileInput.current.value=''}
 }
 async function askTranscript(){
  if(!closedSession||transcriptBusy)return
  setTranscriptBusy(true)
  try{const r=await api<{state:string}>('/chat/visitor/transcript','POST',{session_id:closedSession,...(transcriptEmail.trim()?{email:transcriptEmail.trim()}:{})});setTranscript(r.state==='already'?'already':'sent')}
  catch(e){setTranscript('error:'+((e as Error).message||'The transcript could not be requested.'))}
  finally{setTranscriptBusy(false)}
 }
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
  setProblem('')
  if(send('chat_session_init',{chat_id:topic,url:site,...(name.trim()?{name:name.trim()}:{}),...(email.trim()?{email:email.trim()}:{}),...(identity?.identifier?{identity}:{})})){
   initializing.current=true
   setMessages([])
   setState('joining')
  }
 }
 useEffect(()=>{
  setState('connecting')
  presenceOffline.current=false
  void api<{operators:unknown[];available_count:number}>('/chat/presence').then(d=>{if(d.operators.length>0&&d.available_count===0){presenceOffline.current=true;setState(current=>['connecting','online','offline'].includes(current)?'offline':current)}}).catch(()=>{})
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
      }else if(data.state==='invalid_email'){
       initializing.current=false
       setProblem('That email address does not look right. Check it, or leave it empty.')
       setState('online')
      }else{
       if(session.current)remember('')
       // A refusal to start (nobody available, queue full, chat switched off) is a known answer, not an unknown one.
       const refused=['offline','no_seats_available','chat_disabled'].includes(data.state)
       if(data.state==='online'){setGreeting(typeof data.greeting==='string'?data.greeting:'');setFilesOn(data.files===true);setTranscriptOn(data.transcript===true);setAwayMessage(null)}
       else if(data.state==='offline')setAwayMessage(data.away===true?(typeof data.message==='string'?data.message:''):null)
       setState(initializing.current&&!refused?'start-unknown':presenceOffline.current?'offline':data.state==='online'?'online':'offline')
       if(refused&&initializing.current)setProblem(data.state==='no_seats_available'?'Everyone is busy right now. Leave a request and we will reply.':'')
       initializing.current=false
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
      if(message.created_by_id){agentMessageRef.current?.();setPeerTyping(false)}
      if(data.self_written===true)setUnconfirmed(false)
     }else if(event==='chat_session_typing'&&data.session_id===session.current){
      setPeerTyping(data.typing===true)
     }else if(event==='chat_session_message_refused'){
      setUnconfirmed(false)
      setProblem((typeof data.message==='string'&&data.message?data.message:'Your message was not sent.')+' It was not delivered.')
     }else if(event==='chat_session_closed'){
      setConfirmEnd(false)
      if(session.current)setClosedSession(session.current)
      setRated(false);setRating('');setFeedback('');setRatingError('');setTranscript('');setPeerTyping(false)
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
  {problem&&<p role="alert">{problem}</p>}
  {state==='online'&&<div className="widget-welcome"><span className="widget-brand-mark" aria-hidden="true">P</span><h2>How can we help?</h2><p>{greeting||'Chat with our support team — replies appear here in real time.'}</p><form className="widget-chat-details" onSubmit={e=>{e.preventDefault();startChat()}}>{known?<p className="widget-known">Chatting as {identity?.name||identity?.email}</p>:<><label>Your name (optional)<input value={name} maxLength={120} autoComplete="name" onChange={e=>setName(e.target.value)}/></label><label>Email (optional, for a copy of our reply)<input type="email" value={email} maxLength={200} autoComplete="email" onChange={e=>setEmail(e.target.value)}/></label></>}<button className="widget-primary">Start chat</button></form><div className="widget-welcome-links"><button type="button" onClick={()=>onSwitchMode?.('ticket')}>Submit a request instead</button><button type="button" onClick={()=>onSwitchMode?.('knowledge')}>Browse help articles</button></div></div>}
  {state==='joining'&&<p role="status">Joining the queue…</p>}
  {state==='queue'&&<div className="widget-queue" role="status"><span className="widget-typing" aria-hidden="true"><i/><i/><i/></span><p>{waiting?('You are #'+waiting+' in line. An agent will be with you shortly.'):'Waiting for an agent.'}</p><button type="button" className="widget-secondary" onClick={()=>onSwitchMode?.('ticket')}>Submit a request while you wait</button><button type="button" className="widget-secondary" onClick={()=>send('chat_session_close',{session_id:session.current})}>Leave the queue</button></div>}
  {state==='offline'&&<div className="widget-offline" role="status"><h2>{awayMessage!==null?'We\u2019re away right now.':'We\u2019re not available right now.'}</h2><p>{awayMessage||'Leave a message and we\u2019ll get back to you.'}</p><div className="widget-welcome-links"><button type="button" className="widget-primary" onClick={()=>onSwitchMode?.('ticket')}>Submit a request</button><button type="button" className="widget-secondary" onClick={()=>onSwitchMode?.('knowledge')}>Browse help articles</button></div></div>}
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
  {state==='closed'&&closedSession&&transcriptOn&&<div className="widget-transcript">{transcript==='sent'||transcript==='already'?<p role="status"><Mail size={14} aria-hidden="true"/> {transcript==='already'?'The transcript was already requested.':'The transcript will be emailed to you shortly.'}</p>:<form onSubmit={e=>{e.preventDefault();void askTranscript()}}>{!email.trim()&&<label>Email for the transcript{known?' (optional)':''}<input type="email" required={!known} value={transcriptEmail} maxLength={200} autoComplete="email" onChange={e=>setTranscriptEmail(e.target.value)}/></label>}<button className="widget-secondary" disabled={transcriptBusy}><Mail size={14} aria-hidden="true"/> {transcriptBusy?'Requesting…':'Email me a transcript'}</button>{transcript.startsWith('error:')&&<p role="alert">{transcript.slice(6)}</p>}</form>}</div>}
  {state==='start-unknown'&&<p role="alert">We could not confirm that the chat started. You can create a ticket while we are unavailable.</p>}
  {state==='disconnected'&&<p role="alert">Chat disconnected. Reconnect to check conversation history.</p>}
  {['offline','closed','disconnected'].includes(state)&&<button type="button" className="widget-secondary" onClick={()=>setRevision(n=>n+1)}>Check chat again</button>}
  {messages.length>0&&<ul className="widget-messages" aria-label="Chat messages" aria-live="polite">{messages.map(row=>{const fromAgent=!!row.created_by_id;return <li key={row.id} className={fromAgent?'widget-message-agent':'widget-message-visitor'}><span className="widget-message-author">{fromAgent?'Support':'You'}</span>{row.file?<ChatFileLink file={row.file}/>:<p>{chatText(row.content)}</p>}<time>{timeOfDay(row.created_at)}</time></li>})}</ul>}
  {state==='running'&&peerTyping&&<p className="widget-peer-typing" role="status"><span className="widget-typing" aria-hidden="true"><i/><i/><i/></span>Support is typing…</p>}
  {unconfirmed&&<p role="status">Your message is awaiting confirmation. Check history before sending it again.</p>}
  {state==='running'&&<form onSubmit={e=>{
   e.preventDefault()
   if(draft.trim()&&!unconfirmed&&send('chat_session_message',{session_id:session.current,content:chatHtml(draft.trim())})){
    setUnconfirmed(true);setDraft('');typingSent.current=null
   }
  }}><label>Your message<textarea value={draft} maxLength={4000} rows={2} onChange={e=>{setDraft(e.target.value);signalTyping(!!e.target.value.trim())}} onBlur={()=>signalTyping(false)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();e.currentTarget.form?.requestSubmit()}}}/></label>
  <div className="widget-composer-row">{filesOn&&<><input ref={fileInput} type="file" hidden accept={CHAT_FILE_ACCEPT} onChange={e=>{const f=e.target.files?.[0];if(f)void sendFile(f)}}/><button type="button" className="widget-attach" disabled={uploading} aria-label={uploading?'Checking the file…':'Send a file'} title="Send a picture, PDF or text file" onClick={()=>fileInput.current?.click()}><Paperclip size={16}/></button></>}<span className="widget-composer-hint">{uploading?'Checking the file…':'Enter to send · Shift+Enter for a new line'}</span><button className="widget-send" disabled={!draft.trim()||unconfirmed} aria-label="Send message"><Send size={16}/></button></div>
  {unconfirmed&&<button type="button" className="widget-secondary" onClick={()=>setRevision(n=>n+1)}>Check history</button>}
  {confirmEnd?<div className="widget-end-confirm"><p>End this chat? You can start a new one later.</p><button type="button" className="widget-secondary" onClick={()=>setConfirmEnd(false)}>Keep chatting</button><button type="button" className="widget-secondary" onClick={()=>send('chat_session_close',{session_id:session.current})}>End chat</button></div>:<button type="button" className="widget-secondary widget-end" onClick={()=>setConfirmEnd(true)}>End chat</button>}</form>}
 </div>
}
