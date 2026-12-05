import {useState} from 'react'
import {TicketPlus} from 'lucide-react'
import {api} from './types'
import './zoho-inc29.css'

// One-click chat -> ticket conversion (increment 29, the
// differentiator — Zoho has no manual button for this anywhere).
// One click from the operator side creates a native ticket from the
// chat with the full transcript attached. Converting the same chat
// twice returns the first ticket: the button disables while it works
// and the backend is idempotent on the chat id.
export default function ChatConvertButton({sessionId, groupId, visitorName, visitorEmail, disabled}: {sessionId:string; groupId:number; visitorName?:string; visitorEmail?:string; disabled?:boolean}){
 const [state,setState]=useState<'idle'|'working'|'done'|'error'>('idle')
 const [ticket,setTicket]=useState<{id:number;number?:string}|null>(null)
 const [error,setError]=useState('');const [duplicate,setDuplicate]=useState(false)
 async function convert(){
  setState('working');setError('');setDuplicate(false)
  try{
   const result=await api<{ticket_id:number;ticket_number?:string;duplicate:boolean;already_converted:boolean}>(`/cx/chat/sessions/${sessionId}/convert-to-ticket`,'POST',{group_id:groupId,visitor_name:visitorName||'',visitor_email:visitorEmail||''})
   setTicket({id:result.ticket_id,number:result.ticket_number});setDuplicate(!!result.duplicate);setState('done')
  }catch(e){setError((e as Error).message);setState('error')}
 }
 if(state==='done'&&ticket)return <span className="kb29-converted" role="status">{duplicate?'Already converted to ticket ':'Converted to ticket '}<a href={`#tickets?view=all&ticket=${ticket.id}`}>#{ticket.number||ticket.id}</a></span>
 return <span className="kb29-convert">
  <button type="button" className="desk-primary" disabled={disabled||state==='working'} onClick={()=>void convert()} title="Create a ticket from this chat with the full transcript attached"><TicketPlus size={14}/> {state==='working'?'Converting…':'Convert to ticket'}</button>
  {state==='error'&&<span className="kb29-convert-error" role="alert">{error} <button type="button" className="desk-secondary" onClick={()=>void convert()}>Try again</button></span>}
 </span>
}
