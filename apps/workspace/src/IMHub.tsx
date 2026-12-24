import {useEffect,useRef,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {ChevronLeft,MessageCircle,RefreshCw,Send} from 'lucide-react'
import {api,dateTime} from './types'
import type {User} from './types'
import Channel from './ChannelIcon'
import {initials,shortcutLabel} from './deskTypes'
// Increment 23: the IM hub. One "All Conversations" list for WhatsApp,
// Telegram, LINE, WeChat, WeCom, Messenger and Instagram — including
// Business Messaging, which is Meta's umbrella name for business
// messaging on Messenger, Instagram and WhatsApp, not a separate
// channel. This is a panel TicketDesk renders when an IM channel
// filter is on (the increment-10 LiveChatPanel pattern); it is not a
// second inbox and has no route of its own. Conversations that become
// tickets move into the normal ticket queue. All traffic runs on the
// test transport; delivery only ever advances from a provider receipt.
type ImChannel={channel:string;label:string;window_hours:number|null;connection:{status:string;health:string}}
type ImMessage={id:string;conversation_id:string;channel:string;direction:string;body:string;provider_message_id:string|null;state:string;uncertain:boolean;created_at:string}
type ImConversation={id:string;channel:string;sender:string;state:string;unread:number;last_message:ImMessage|null;last_customer_at:string|null;created_at:string}
const imChannels=['whatsapp','telegram','line','wechat','wecom','messenger','instagram'] as const
const channelType=(channel:string)=>channel==='whatsapp'?'whatsapp message':channel==='messenger'?'facebook direct-message':channel==='instagram'?'instagram direct-message':channel==='telegram'?'telegram personal-message':channel==='line'?'line message':channel==='wechat'?'wechat message':channel==='wecom'?'wecom message':'discord message'
const deliveryLabel=(state:string)=>state==='delivered'?'Delivered':state==='read'?'Read':state==='failed'?'Send attempt failed':state==='transport_accepted'?'Sent in test mode':state==='received'?'Received':state==='queued'?'Queued':'Delivery unconfirmed'
export default function IMHub({user,preview}:{user:User;preview:boolean}){
 const [channels,setChannels]=useState<ImChannel[]>([]);const [filter,setFilter]=useState('all');const [items,setItems]=useState<ImConversation[]>([]);const [loading,setLoading]=useState(true);const [error,setError]=useState('')
 // deskTypes.channelName has no entries for the new IM channels (and
 // deskTypes.ts is outside this increment), so labels come from the
 // /cx/im/channels response instead of falling back to "Ticket".
 const imLabel=(channel:string)=>channels.find(x=>x.channel===channel)?.label||channel
 const [selected,setSelected]=useState('');const [messages,setMessages]=useState<ImMessage[]>([]);const [detailLoading,setDetailLoading]=useState(false);const [detailError,setDetailError]=useState('')
 const [draft,setDraft]=useState('');const [pending,setPending]=useState(false);const [uncertain,setUncertain]=useState('');const [notice,setNotice]=useState('')
 const log=useRef<HTMLDivElement|null>(null)
 const chosen=items.find(c=>c.id===selected)
 async function loadChannels(){try{const data=await api<{items:ImChannel[]}>('/im/channels');setChannels(data.items)}catch(e){setError((e as Error).message)}}
 async function loadList(){setLoading(true);setError('');try{const query=filter==='all'?'':'&channel='+filter;const data=await api<{items:ImConversation[]}>(`/im/conversations?state=open&limit=50${query}`);setItems(data.items)}catch(e){setError((e as Error).message)}finally{setLoading(false)}}
 async function loadDetail(id:string){setDetailLoading(true);setDetailError('');try{const data=await api<{conversation:ImConversation;messages:ImMessage[]}>(`/im/conversations/${id}`);setMessages(data.messages);void api(`/im/conversations/${id}/read`,'POST').catch(()=>undefined)}catch(e){setDetailError((e as Error).message)}finally{setDetailLoading(false)}}
 useEffect(()=>{void loadChannels()},[])
 useEffect(()=>{void loadList()},[filter])
 useEffect(()=>{if(selected)void loadDetail(selected)},[selected])
 useEffect(()=>{const el=log.current;if(el)el.scrollTop=el.scrollHeight},[messages.length,selected])
 function send(){if(!chosen||!draft.trim()||pending)return;const body=draft;setDraft('');setPending(true);setUncertain('');setError('');api<ImMessage>(`/im/conversations/${chosen.id}/messages`,'POST',{body}).then(message=>{setMessages(all=>[...all,message]);if(message.uncertain)setUncertain('The message was not confirmed. Check the provider conversation before sending again; it will not be resent automatically.');void loadList()}).catch(e=>{setDraft(body);setError((e as Error).message)}).finally(()=>setPending(false))}
 async function close(){if(!chosen)return;setError('');try{await api(`/im/conversations/${chosen.id}/close`,'POST');setNotice('Conversation closed. A new inbound message reopens it.');setSelected('');void loadList()}catch(e){setError((e as Error).message)}}
 const windowNote=chosen?channels.find(c=>c.channel===chosen.channel)?.window_hours:null
 return<div className="desk-ticket-columns im-panel">
  <section className="desk-ticket-list" aria-label="All IM conversations">
   <header className="inbox-queue-header"><div><h1>All Conversations</h1></div><button className="desk-icon" aria-label="Refresh conversations" title="Refresh conversations" onClick={()=>{void loadChannels();void loadList()}}><RefreshCw size={13}/></button></header>
   {preview&&<div className="inbox-preview">Sample workspace · synthetic data</div>}
   {error&&<p className="desk-error" role="alert">{error}</p>}
   <div className="im-channel-chips" role="group" aria-label="Filter by channel"><button type="button" className={filter==='all'?'selected':''} onClick={()=>{setFilter('all');setSelected('')}} aria-pressed={filter==='all'}>All</button>{imChannels.map(c=><button key={c} type="button" className={filter===c?'selected':''} onClick={()=>{setFilter(c);setSelected('')}} aria-pressed={filter===c}>{channels.find(x=>x.channel===c)?.label||c}</button>)}</div>
   <div className="im-channel-states" role="status">{channels.length?channels.map(c=><span key={c.channel}>{c.label}: {c.connection.status==='connected_test'?'Test connected':c.connection.status==='pending_live'?'Live requested — not connected':c.connection.status}</span>):<span>Checking channel connections…</span>}</div>
   <div className="ticket-list-heading"><span>Open conversations · {items.length}</span></div>
   {loading?<LoadingState>Loading conversations…</LoadingState>:!items.length?<EmptyState compact>No open IM conversations yet. Inbound test messages appear here once ingested.</EmptyState>:items.map(c=><button key={c.id} type="button" className={'live-chat-session '+(c.id===selected?'selected':'')} onClick={()=>{setSelected(c.id);setUncertain('');setNotice('')}} aria-current={c.id===selected?'true':undefined}><Channel type={channelType(c.channel)} size={16}/><span><strong>{c.sender}</strong><small>{imLabel(c.channel)} · {c.last_message?c.last_message.body.slice(0,60):'No messages yet'}</small></span>{c.unread>0&&<span className="im-unread" aria-label={`${c.unread} unread messages`}>{c.unread}</span>}</button>)}
   <p className="channel-filter-hint">Pre-ticket conversations. A conversation that becomes a ticket moves into the normal ticket queue.</p>
  </section>
  <section className="desk-conversation" aria-label="IM conversation">
   {!chosen?<EmptyState><MessageCircle size={32}/><h2>Pick a conversation</h2><p>Choose a conversation on the left to read and reply. Replies are sent in test mode, and only inside the channel’s messaging window when it has one.</p></EmptyState>:<>
   <header className="conversation-heading">
    <div className="conversation-person"><button className="desk-icon conversation-back" aria-label="Back to conversation list" title="Back to conversation list" onClick={()=>setSelected('')}><ChevronLeft size={18}/></button><span className={'thread-person-avatar color-'+(chosen.id.charCodeAt(3)%5)}>{initials(chosen.sender)}</span><div><strong>{chosen.sender}</strong><span><Channel type={channelType(chosen.channel)}/>{imLabel(chosen.channel)}{preview&&<span className="conversation-sample">Sample</span>}</span></div></div>
    <div className="conversation-head-actions"><button className="desk-icon" aria-label="Refresh conversation" title="Refresh conversation" onClick={()=>void loadDetail(chosen.id)}><RefreshCw size={16}/></button></div>
   </header>
   <div className="conversation-case-title"><h2>IM conversation</h2><span className="desk-state state-open"><span/>Open</span></div>
   {windowNote&&<p className="composer-channel-note">This channel has a {windowNote}-hour messaging window. {chosen.last_customer_at?'Last customer message: '+dateTime(chosen.last_customer_at)+'.':'No customer message recorded yet — replies are refused until one arrives.'}</p>}
   {notice&&<p className="desk-toast" role="status">{notice}</p>}
   {detailError&&<p className="desk-error" role="alert">{detailError}</p>}
   <div className="conversation-timeline" ref={log} role="log" aria-label="IM messages" aria-live="polite">{detailLoading?<LoadingState label="Loading messages…"/>:!messages.length?<EmptyState compact>No messages in this conversation yet.</EmptyState>:messages.map(m=><article className={'desk-message '+(m.direction==='outbound'?'agent-message':'customer-message')} key={m.id}><div className="message-avatar">{m.direction==='outbound'?initials(user.name):initials(chosen.sender)}</div><div className="message-main"><header><strong>{m.direction==='outbound'?'Support agent':chosen.sender}</strong><span className="message-role">{m.direction==='outbound'?'Support agent':'Customer'}</span><span className="message-channel"><Channel type={channelType(m.channel)}/>{imLabel(m.channel)}</span><time>{dateTime(m.created_at)}</time></header><p>{m.body}</p><small>{deliveryLabel(m.state)}{m.uncertain?' — not confirmed':''}</small></div></article>)}</div>
   {uncertain&&<div className="live-chat-uncertain" role="status"><p>{uncertain}</p><button type="button" className="desk-secondary" onClick={()=>{setUncertain('');if(chosen)void loadDetail(chosen.id)}}>I checked the conversation — compose a new message</button></div>}
   <section className="desk-composer" aria-label="IM reply composer">
    <div className="composer-type"><div><span>IM reply</span></div><small>Visible to the customer</small></div>
    <textarea aria-label="Reply to customer" maxLength={10000} rows={3} value={draft} disabled={pending} placeholder="Write a reply…" onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){e.preventDefault();send()}}}/>
    <footer><span><MessageCircle size={12}/> IM reply<span className="composer-shortcut">{shortcutLabel('Enter')} to send</span></span><div className="queue-display-actions"><button type="button" className="desk-secondary" onClick={()=>void close()}>End conversation</button><button type="button" className="desk-primary" disabled={!draft.trim()||pending} onClick={send}><Send size={14}/> {pending?'Awaiting confirmation…':'Send reply'}</button></div></footer>
   </section>
   </>}
  </section>
 </div>
}
