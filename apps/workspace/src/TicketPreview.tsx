import {useEffect,useRef,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {ExternalLink,LockKeyhole,X} from 'lucide-react'
import {api,dateTime} from './types'
import type {Conversation} from './deskTypes'
import {channelName} from './deskTypes'
import Channel from './ChannelIcon'
import useModalPanel from './useModalPanel'
import {htmlToPlainText,priorityLabel,stateLabel} from './ticketCore'

// Quick preview from the ticket table: the ticket's details and latest messages without leaving the list.
// Read only: it does not mark the ticket read and offers no reply; "Open ticket" goes to the full conversation.
const SHOWN=6
export default function TicketPreview({ticketId,onClose,onOpen}:{ticketId:number;onClose:()=>void;onOpen:(id:number)=>void}){
 const panel=useRef<HTMLElement>(null)
 const [data,setData]=useState<Conversation|null>(null)
 const [error,setError]=useState('')
 const [attempt,setAttempt]=useState(0)
 useModalPanel(panel,true,onClose)
 useEffect(()=>{
  let current=true;setData(null);setError('')
  api<Conversation>('/desk/tickets/'+ticketId).then(d=>{if(current)setData(d)}).catch(e=>{if(current)setError((e as Error).message)})
  return()=>{current=false}
 },[ticketId,attempt])
 useEffect(()=>{panel.current?.querySelector<HTMLElement>('.ticket-preview-close')?.focus()},[])
 const t=data?.ticket
 const messages=data?.messages??[]
 const latest=messages.slice(-SHOWN)
 const owner=t&&(t.owner_id===1||!t.owner||t.owner==='-')?'Unassigned':t?.owner
 return <>
  <div className="ticket-preview-scrim" onClick={onClose} aria-hidden="true"/>
  <aside ref={panel} className="ticket-preview" role="dialog" aria-modal="true" aria-labelledby="ticket-preview-title">
   <header>
    <div><small>{t?'#'+t.number:'Ticket'}</small><h2 id="ticket-preview-title">{t?.title??'Ticket preview'}</h2></div>
    <button type="button" className="desk-icon ticket-preview-close" aria-label="Close preview" title="Close preview" onClick={onClose}><X size={16}/></button>
   </header>
   {error?<div className="desk-error" role="alert">This ticket could not be loaded: {error} <button type="button" className="desk-secondary" onClick={()=>setAttempt(n=>n+1)}>Try again</button></div>
   :!data?<LoadingState label="Loading ticket…"/>
   :<>
    <dl className="ticket-preview-facts">
     <div><dt>Customer</dt><dd>{t?.customer||data.customer?.name||'—'}</dd></div>
     <div><dt>Status</dt><dd>{stateLabel(t?.state||'')}</dd></div>
     <div><dt>Priority</dt><dd>{priorityLabel(t?.priority||'')}</dd></div>
     <div><dt>Owner</dt><dd>{owner}</dd></div>
     <div><dt>Channel</dt><dd className="ticket-preview-channel"><Channel type={data.channel||t?.create_article_type||''}/>{channelName(data.channel||t?.create_article_type||'')}</dd></div>
     <div><dt>Department</dt><dd>{t?.group||'—'}</dd></div>
    </dl>
    <section className="ticket-preview-messages" aria-label="Latest messages">
     <h3>Latest messages{messages.length>SHOWN?` (last ${SHOWN} of ${messages.length})`:''}</h3>
     {latest.length===0?<EmptyState compact>No messages yet.</EmptyState>:<ol>{latest.map(m=>{
      const text=(m.body.includes('<')?htmlToPlainText(m.body):m.body).trim()
      const priv=m.internal||m.visibility==='private'
      return <li key={m.id} className={priv?'is-private':m.sender==='Customer'?'is-customer':'is-agent'}>
       <header><strong>{m.from||m.sender}</strong>{priv&&<span className="private-label"><LockKeyhole size={11}/>Private note</span>}<time dateTime={m.created_at}>{dateTime(m.created_at)}</time></header>
       <p>{text.length>600?text.slice(0,600)+'…':text||'(no text)'}</p>
       {m.attachments.length>0&&<small>{m.attachments.length} attachment{m.attachments.length===1?'':'s'}</small>}
      </li>})}</ol>}
    </section>
   </>}
   <footer><button type="button" className="desk-secondary" onClick={onClose}>Close</button><button type="button" className="desk-primary" onClick={()=>onOpen(ticketId)}><ExternalLink size={14}/>Open ticket</button></footer>
  </aside>
 </>
}
