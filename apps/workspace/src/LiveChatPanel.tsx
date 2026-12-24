import {formatTime} from './datetime'
import {useEffect,useRef,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import type {RefObject} from 'react'
import {BadgeCheck,ChevronLeft,MessageCircle,Paperclip,RefreshCw,Send,PanelRightClose,PanelRightOpen,PanelLeft} from 'lucide-react'
import ChatFileLink from './ChatFileLink'
import {CHAT_FILE_ACCEPT,chatFileProblem,readBase64,typingSignal} from './chatFiles'
import {api,dateTime} from './types'
import type {User,Group} from './types'
import ChatCannedPicker from './ChatCannedPicker'
import ChatOperatorConsole from './ChatOperatorConsole'
import ChatOpsAdmin from './ChatOpsAdmin'
import ChatConvertButton from './ChatConvertButton'
import type {Ticket} from './deskTypes'
import {channelName,initials,shortcutLabel} from './deskTypes'
import Channel from './ChannelIcon'
import useModalPanel from './useModalPanel'
import {LiveChatClient,chatText} from './LiveChatClient'
import {timeOfDay} from './chartMath'
import type {ChatSnapshot} from './LiveChatClient'
// Increment 10: live chat lives inside the unified TicketDesk. This panel is
// rendered by TicketDesk when the Live chat channel filter is on; it is not a
// separate route or screen. A chat session is a conversation: waiting chats
// appear in the queue, an accepted session opens in the same central
// conversation pane with the same composer, and the visitor is shown in the
// same customer inspector. Chat sessions remain native Zammad records; the
// socket, availability, accept-next, acknowledgement and uncertain-send
// behaviour is unchanged from the former standalone LiveChat screen.
type Draft={body:string;pending:boolean}
const empty:ChatSnapshot={connection:'disconnected',active:false,waiting:0,sessions:[],error:''}
export default function LiveChatPanel({user,groups,preview,heading,onToggleNavigation,viewsToggleRef,navigationOpen=false}:{user:User;groups:Group[];preview:boolean;heading:string;onToggleNavigation:()=>void;viewsToggleRef?:RefObject<HTMLButtonElement|null>;navigationOpen?:boolean}){
 const groupId=groups[0]?.id??0
 const [state,setState]=useState(empty);const [error,setError]=useState('');const [enabled,setEnabled]=useState<boolean|null>(null);const [setupLink,setSetupLink]=useState('');const [selection,setSelection]=useState('');const [closeConfirm,setCloseConfirm]=useState(false)
 const key='priyo-chat-drafts:'+user.id
 const [drafts,setDrafts]=useState<Record<string,Draft>>(()=>{try{const value=JSON.parse(sessionStorage.getItem(key)||'{}');return Object.fromEntries(Object.entries(value??{}).filter(([,d]:any)=>typeof d?.body==='string'&&typeof d?.pending==='boolean')) as Record<string,Draft>}catch{return{}}})
 const [waiting,setWaiting]=useState(false);const client=useRef<LiveChatClient|null>(null);const acknowledgements=useRef<Record<string,ReturnType<typeof setTimeout>>>({})
 const [chatUpdated,setChatUpdated]=useState<string|null>(null)
 const [chatTickets,setChatTickets]=useState<Ticket[]>([]);const [ticketsLoading,setTicketsLoading]=useState(true);const [ticketsError,setTicketsError]=useState('')
 const [settingsOpen,setSettingsOpen]=useState(false)
 const typingSent=useRef<Record<string,number|null>>({});const fileInput=useRef<HTMLInputElement>(null);const [uploading,setUploading]=useState(false)
 function signalTyping(id:string,on:boolean){const now=Date.now();if(typingSignal(typingSent.current[id]??null,now,on)&&client.current?.typing(id,on))typingSent.current[id]=on?now:null}
 async function sendFile(file:File){if(!chosen||chosen.state!=='running')return;const problem=chatFileProblem(file.name,file.size);if(problem){setError(problem);return}
  setUploading(true);setError('');try{await api(`/chat/sessions/${chosen.session_id}/files`,'POST',{filename:file.name,data:await readBase64(file)})}catch(e){setError((e as Error).message+' The file was not sent.')}finally{setUploading(false);if(fileInput.current)fileInput.current.value=''}}
 const [context,setContext]=useState(()=>window.matchMedia('(min-width:1101px)').matches);const [compact,setCompact]=useState(()=>window.matchMedia('(max-width:1100px)').matches);const panel=useRef<HTMLElement>(null)
 useEffect(()=>{const media=window.matchMedia('(max-width:1100px)');const changed=()=>setCompact(media.matches);media.addEventListener('change',changed);return()=>media.removeEventListener('change',changed)},[])
 /* Round 2: same crossing fix as TicketDesk — when the viewport crosses
    into compact widths, close the visitor-details panel instead of
    leaving it open as a fixed modal that inerts the workspace. */
 useEffect(()=>{const media=window.matchMedia('(max-width:1100px)');const changed=()=>{if(media.matches)setContext(false)};media.addEventListener('change',changed);return()=>media.removeEventListener('change',changed)},[])
 const chosen=state.sessions.find(s=>s.session_id===selection)||state.sessions[0]
 useModalPanel(panel,compact&&context&&!!chosen,()=>setContext(false),viewsToggleRef)
 useEffect(()=>{sessionStorage.setItem(key,JSON.stringify(drafts))},[key,drafts])
 async function loadChatTickets(){setTicketsLoading(true);setTicketsError('');try{const data=await api<{items:Ticket[]}>('/desk/tickets?view=all&source=chat');setChatTickets(data.items)}catch(e){setTicketsError((e as Error).message)}finally{setTicketsLoading(false)}}
 useEffect(()=>{void loadChatTickets()},[])
 useEffect(()=>{let current=true;void api<{enabled:boolean;websocket_path:string;setup?:string}>('/desk/live-chat').then(options=>{
  if(!current)return;setEnabled(options.enabled);setSetupLink(options.setup??'');if(!options.enabled)return
  const url=new URL(options.websocket_path,location.origin);url.protocol=location.protocol==='https:'?'wss:':'ws:'
  const connection=new LiveChatClient(url.href,s=>{if(current){setState(s);setWaiting(false);setChatUpdated(new Date().toISOString())}},(id,message)=>{
   if(acknowledgements.current[id])clearTimeout(acknowledgements.current[id]);setDrafts(all=>all[id]?.pending&&all[id].body===chatText(message.content)?{...all,[id]:{body:'',pending:false}}:all)
  });connection.refused=id=>{if(acknowledgements.current[id])clearTimeout(acknowledgements.current[id]);setDrafts(all=>all[id]?{...all,[id]:{...all[id],pending:false}}:all)}
  client.current=connection;connection.connect()
 }).catch(e=>{if(current)setError(e.message)});return()=>{current=false;client.current?.disconnect();for(const timer of Object.values(acknowledgements.current))clearTimeout(timer)}},[])
 const draft=chosen?drafts[chosen.session_id]??{body:'',pending:false}:{body:'',pending:false}
 const messageLog=useRef<HTMLDivElement|null>(null);const followLatest=useRef(true);const previousSession=useRef('');const [newMessages,setNewMessages]=useState(false)
 function latest(){const log=messageLog.current;if(log){log.scrollTop=log.scrollHeight;followLatest.current=true;setNewMessages(false)}}
 useEffect(()=>{const log=messageLog.current;if(!log||!chosen)return
  if(previousSession.current!==chosen.session_id){previousSession.current=chosen.session_id;latest()}
  else if(followLatest.current)latest()
  else setNewMessages(true)
 },[chosen?.session_id,chosen?.messages.at(-1)?.id,selection])
 const ready=state.connection==='ready'
 // Zoho rebuild consolidation — increment 29: keep the native socket
 // availability and the unified presence record in agreement. The
 // toggle above writes both; this poll reconciles when the operator
 // console (a separate component) changes presence on its own.
 useEffect(()=>{if(!ready||preview)return;let live=true;async function reconcile(){try{const me=await api<{status:string}>('/chat/presence/me');if(!live)return;if(me.status==='available'&&!state.active)client.current?.availability(true);else if(me.status!=='available'&&state.active)client.current?.availability(false)}catch{}}void reconcile();const timer=setInterval(()=>void reconcile(),30000);return()=>{live=false;clearInterval(timer)}},[ready,state.active,preview])
 const runningCount=state.sessions.filter(s=>s.state==='running').length
 const endedCount=state.sessions.length-runningCount
 function send(){if(!chosen||!draft.body.trim()||draft.pending||!ready||chosen.state!=='running')return
  const id=chosen.session_id;typingSent.current[id]=null;setDrafts(all=>({...all,[id]:{body:draft.body,pending:true}}));setError('')
  if(!client.current?.message(id,draft.body)){setError('Sending was not confirmed. Check the conversation before composing another message.');return}
  acknowledgements.current[id]=setTimeout(()=>setError('The message has no acknowledgement yet. It will not be resent automatically. Refresh the conversation and check before continuing.'),15000)
 }
 return<div className={'desk-ticket-columns chat-panel '+(chosen?'chat-selected':'')}>
  <section className="desk-ticket-list" aria-label="Live chat queue">
   <header className="inbox-queue-header"><div><button ref={viewsToggleRef} type="button" className="desk-icon inbox-views-open" aria-label="Open ticket views" title="Open ticket views" aria-controls="ticket-views" aria-expanded={navigationOpen} onClick={onToggleNavigation}><PanelLeft size={17}/><span className="inbox-views-open-label">Views</span></button><h1 title={heading}>{heading}</h1></div><button className="desk-icon" aria-label="Refresh live chat" title="Refresh live chat" onClick={()=>{client.current?.refresh();void loadChatTickets()}}><RefreshCw size={13}/></button></header>
   {(error||state.error)&&<p className="desk-error" role="alert">{error||state.error}</p>}
   {preview&&<div className="inbox-preview">Sample workspace · synthetic data</div>}
   <div className="live-chat-controls" role="status"><span className={'chat-presence chat-'+state.connection}>{enabled===null?'Checking chat access…':!enabled?'Chat unavailable':ready?'Connected':state.connection==='connecting'?'Connecting…':'Disconnected'}</span>{ready&&chatUpdated&&<span className="chat-updated">Updated {timeOfDay(chatUpdated)}</span>}{enabled&&<><button className="desk-secondary" onClick={()=>client.current?.connect()}>Reconnect</button><button className={state.active?'desk-secondary':'desk-primary'} disabled={!ready} onClick={()=>{const next=!state.active;client.current?.availability(next);void api('/chat/presence','POST',{status:next?'available':'offline',note:''}).catch(()=>{})}}>{state.active?'Stop accepting chats':'Accept new chats'}</button></>}</div>
   <div className="live-chat-queue"><h2>Waiting conversations</h2><strong className={state.waiting>0?'chat-waiting-pulse':''}>{state.waiting}</strong><button className="desk-primary" disabled={!ready||!state.active||state.waiting<1||waiting} onClick={()=>{setWaiting(true);client.current?.accept()}}>Accept next conversation</button><p>{state.active?(setupLink?'Visitors are accepted in the order they arrived.':'Your chat topics determine which visitors you can accept.'):'Turn on availability when you are ready to accept visitors.'}</p>{state.sessions.length>0&&<div className="chat-sessions-bar" role="img" aria-label={`${runningCount} conversations in progress, ${endedCount} ended`}><i className="chat-sessions-running" style={{width:(runningCount/state.sessions.length*100)+'%'}}/><i className="chat-sessions-ended" style={{width:(endedCount/state.sessions.length*100)+'%'}}/></div>}{state.sessions.length>0&&<p className="chat-sessions-summary">{runningCount} in progress · {endedCount} ended</p>}</div>
   <div className="ticket-list-heading"><span>Your conversations · {state.sessions.length}</span></div>
   {state.sessions.length?state.sessions.map(s=><button className={'live-chat-session '+(chosen?.session_id===s.session_id?'selected':'')} key={s.session_id} onClick={()=>{setSelection(s.session_id);setCloseConfirm(false);setError('')}} aria-current={chosen?.session_id===s.session_id?'true':undefined}><MessageCircle size={16}/><span><strong>{s.name||'Website visitor'}</strong><small>{s.state==='closed'?'Ended':'In progress'} · {s.messages.length} messages</small>{s.messages.length>0&&<small className="chat-last-message">{chatText(s.messages.at(-1)?.content??'')}</small>}</span></button>):<EmptyState compact>Accepted conversations appear here.</EmptyState>}
   <div className="ticket-list-heading"><span>Earlier chat tickets · {chatTickets.length}</span></div>
   {ticketsLoading?<LoadingState>Loading chat tickets…</LoadingState>:ticketsError?<p className="desk-error" role="alert">Chat tickets are unavailable: {ticketsError} <button onClick={()=>void loadChatTickets()}>Try again</button></p>:!chatTickets.length?<EmptyState compact>No tickets were created from live chat yet.</EmptyState>:chatTickets.map(t=><a key={t.id} className="ticket-list-item" href={'#tickets?view=all&ticket='+t.id}><span className={'ticket-avatar color-'+t.customer_id%5}>{initials(t.customer||'Customer')}</span><span className="ticket-item-copy"><span className="ticket-item-meta"><strong>{t.customer||'Customer'}</strong><time>{formatTime(t.updated_at)}</time></span><span className="ticket-item-title">{t.title}</span><span className="ticket-item-bottom"><span>#{t.number}</span><span>{t.state||'open'}</span></span></span></a>)}
   {groupId>0&&<details className="live-chat-ops"><summary>Operator console</summary><ChatOperatorConsole groupId={groupId} userId={user.id}/></details>}
   {groupId>0&&user.manager&&<details className="live-chat-ops" open={settingsOpen} onToggle={e=>setSettingsOpen(e.currentTarget.open)}><summary>Chat settings</summary><ChatOpsAdmin groupId={groupId}/></details>}
  </section>
  <section className="desk-conversation" aria-label="Live chat conversation">
   {enabled===false?<EmptyState><MessageCircle size={28}/><h2>Live chat is not enabled</h2>{setupLink?<><p>An administrator switches website chat on in Setup › Channels › Website chat.</p>{user.manager&&<a className="desk-primary" href={setupLink}>Open Website chat settings</a>}</>:<p>An administrator must enable the website chat in Setup › Channels, configure website topics and assign your account.</p>}{user.manager&&!setupLink&&<><button type="button" className="desk-primary" onClick={()=>setSettingsOpen(true)}>Enable live chat</button><p className="composer-channel-note">Enabling records you as the owner — chat-to-ticket actions use your account.</p></>}</EmptyState>:!chosen?<EmptyState><MessageCircle size={32}/><h2>No chats right now</h2><p>Chats appear here when visitors write in.</p>{user.manager&&<button type="button" className="desk-secondary" onClick={()=>setSettingsOpen(true)}>Open the widget settings</button>}</EmptyState>:<>
   <header className="conversation-heading">
    <div className="conversation-person"><button className="desk-icon conversation-back" aria-label="Back to live chat queue" title="Back to live chat queue" onClick={()=>setSelection('')}><ChevronLeft size={18}/></button><span className={'thread-person-avatar color-'+(chosen.chat_id%5)}>{initials(chosen.name||'Website visitor')}</span><div><strong>{chosen.name||'Website visitor'}{chosen.verified&&<BadgeCheck size={14} className="chat-verified-icon" aria-label="Verified by your website"/>}</strong><span><Channel type="chat"/>{channelName('chat')}{preview&&<span className="conversation-sample">Sample</span>}</span></div></div>
    <div className="conversation-head-actions"><ChatConvertButton sessionId={chosen.session_id} groupId={groupId} visitorName={chosen.name||'Website visitor'} visitorEmail={chosen.email}/><button className="desk-icon" aria-label="Refresh conversation" title="Refresh conversation" disabled={!ready} onClick={()=>client.current?.refresh()}><RefreshCw size={16}/></button><button className="desk-icon" onClick={()=>setContext(v=>!v)} aria-label={context?'Hide visitor details':'Show visitor details'} title={context?'Hide visitor details':'Show visitor details'}>{context?<PanelRightClose size={18}/>:<PanelRightOpen size={18}/>}</button></div>
   </header>
   <div className="conversation-case-title"><h2>Live chat conversation</h2><span className={'desk-state state-'+(chosen.state==='closed'?'closed':'open')}><span/>{chosen.state==='closed'?'Ended':'In progress'}</span></div>
   <div className="conversation-timeline" ref={messageLog} onScroll={()=>{const log=messageLog.current;if(log){followLatest.current=log.scrollHeight-log.scrollTop-log.clientHeight<80;if(followLatest.current)setNewMessages(false)}}} role="log" aria-label="Live chat messages" aria-live="polite">{chosen.messages.map(m=><article className={'desk-message '+(m.created_by_id?'agent-message':'customer-message')} key={m.id}><div className="message-avatar">{m.created_by_id?initials(user.name):initials(chosen.name||'Website visitor')}</div><div className="message-main"><header><strong>{m.created_by_id?'Support agent':'Visitor'}</strong><span className="message-role">{m.created_by_id?'Support agent':'Visitor'}</span><span className="message-channel"><Channel type="chat"/>{channelName('chat')}</span><time>{dateTime(m.created_at)}</time></header>{m.file?<ChatFileLink file={m.file}/>:<p>{chatText(m.content)}</p>}</div></article>)}{chosen.typing&&chosen.state==='running'&&<p className="chat-typing" role="status"><span className="widget-typing" aria-hidden="true"><i/><i/><i/></span>{chosen.name||'The visitor'} is typing…</p>}</div>
   {newMessages&&<button className="desk-secondary live-chat-new-messages" aria-label="New messages. Jump to latest message" title="New messages. Jump to latest message" onClick={latest}>New messages · Jump to latest</button>}
   {chosen.state==='closed'&&<div className="live-chat-completed" role="status"><span>Chat completed · This conversation has ended.</span><button type="button" className="text-button" onClick={()=>setContext(true)}>Show details</button></div>}
   {closeConfirm&&<div className="live-chat-close"><p>End this visitor’s live conversation? They will need to start another chat to continue.</p><button className="desk-secondary" onClick={()=>setCloseConfirm(false)}>Keep chatting</button><button className="desk-primary" onClick={()=>{client.current?.end(chosen.session_id);setCloseConfirm(false)}}>End this conversation</button></div>}
   <section className="desk-composer" aria-label="Live chat composer">
    <div className="composer-type"><div><span>Live chat reply</span></div><small>Visible to the visitor</small></div>
    <p className="composer-channel-note">Private notes are not supported in this live-chat composer. Files: PNG, JPEG, PDF or text, when file sharing is on.</p>
    <textarea aria-label="Reply to visitor" maxLength={4000} rows={3} value={draft.body} disabled={!ready||draft.pending||chosen.state!=='running'} placeholder="Write a reply to the visitor…" onChange={e=>{const body=e.target.value;setDrafts(all=>({...all,[chosen.session_id]:{body,pending:false}}));signalTyping(chosen.session_id,!!body.trim())}} onBlur={()=>signalTyping(chosen.session_id,false)} onKeyDown={e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){e.preventDefault();send()}}}/>
    <ChatCannedPicker draft={draft.body} onInsert={next=>setDrafts(all=>({...all,[chosen.session_id]:{body:next,pending:false}}))}/>
    {draft.pending&&<div className="live-chat-uncertain"><p>This message is awaiting confirmation or has an unknown outcome. Refresh and read the conversation before starting another message.</p><button type="button" className="desk-secondary" disabled={!ready} onClick={()=>{client.current?.refresh();setDrafts(all=>({...all,[chosen.session_id]:{...draft,body:'',pending:false}}));setError('')}}>I checked the conversation — compose a new message</button></div>}
    <footer><span><MessageCircle size={12}/> Live chat reply<span className="composer-shortcut">{shortcutLabel('Enter')} to send</span></span><div className="queue-display-actions">{chosen.state==='running'&&<><input ref={fileInput} type="file" hidden accept={CHAT_FILE_ACCEPT} onChange={e=>{const f=e.target.files?.[0];if(f)void sendFile(f)}}/><button type="button" className="desk-secondary" disabled={!ready||uploading} onClick={()=>fileInput.current?.click()}><Paperclip size={14}/> {uploading?'Checking file…':'Send a file'}</button></>}{chosen.state==='running'&&<button type="button" className="desk-secondary" disabled={!ready} onClick={()=>setCloseConfirm(true)}>End conversation</button>}<button type="button" className="desk-primary" disabled={!ready||!draft.body.trim()||draft.pending||chosen.state!=='running'} onClick={send}><Send size={14}/> {draft.pending?'Awaiting acknowledgement…':'Send reply'}</button></div></footer>
   </section>
   </>}
  </section>
  {context&&chosen&&<aside ref={panel} tabIndex={-1} role={compact?'dialog':undefined} aria-modal={compact?true:undefined} className="desk-customer-panel" aria-label="Visitor details">
   <div className="context-tabs"><strong>Visitor details</strong><button className="desk-icon" aria-label="Close visitor details" title="Close visitor details" onClick={()=>setContext(false)}><PanelRightClose size={16}/></button></div>
   <section className="customer-profile"><div className="profile-cover" aria-hidden="true"/><span className={'profile-avatar color-'+(chosen.chat_id%5)}>{initials(chosen.name||'Website visitor')}</span><h3>{chosen.name||'Website visitor'}</h3>{chosen.verified?<p className="chat-verified"><BadgeCheck size={14} aria-hidden="true"/> Verified by your website · {chosen.identifier}</p>:chosen.identifier?<p className="chat-unverified">Not verified: the website's signature did not match. Treat the details as the visitor's own.</p>:null}<p>Website visitor · Live chat</p>{chosen.email&&<p>{chosen.email}</p>}{chosen.url&&<p>From {chosen.url}</p>}</section>
   <section className="desk-ticket-properties"><h3>Conversation details</h3>
    <div className="property-owner"><span>Session</span><strong>{chosen.state==='closed'?'Ended':'In progress'}</strong></div>
    <div className="property-owner"><span>Messages</span><strong>{chosen.messages.length}</strong></div>
    <div className="property-owner"><span>Session ID</span><span className="chat-session-id">{chosen.session_id}</span></div>
    <div className="property-owner"><span>Actions</span><div className="owner-actions"><button disabled={!ready} onClick={()=>client.current?.refresh()}>Refresh</button>{chosen.state==='running'&&<button disabled={!ready} onClick={()=>setCloseConfirm(true)}>End conversation</button>}{chosen.state==='closed'&&groupId>0&&<ChatConvertButton sessionId={chosen.session_id} groupId={groupId} visitorName={chosen.name||'Website visitor'} visitorEmail={chosen.email}/>}</div></div>
   </section>
   <footer>Live chat sessions are Priyo Helpdesk records. Leaving this view disconnects the chat connection.</footer>
  </aside>}
 </div>
}
