import {useEffect,useRef,useState} from 'react'
import {Users,X} from 'lucide-react'
import {api} from './types'
import {presenceLine} from './inc28Validation'
import type {PresentAgent} from './inc28Validation'
import './zoho-inc28.css'

/** Increment 28 — live presence warning for a ticket.
 *
 * The live half of the post-write collision detection (Increment 1):
 * while an agent has this ticket open, the bridge heartbeats every
 * 30 seconds and this banner shows the other agents currently on
 * the same ticket — who, and whether they are viewing or editing.
 *
 * Best-effort and never blocking: a missed heartbeat, a closed tab
 * or a slow network can leave the list stale or empty, so the banner
 * says "also here", never "only you are here". It never stops the
 * agent from working — the 409 conflict is still the enforcement
 * when two agents do save over each other. Dismissing hides the
 * banner for this ticket view only; the heartbeat keeps running.
 */
export default function TicketPresence({ticketId, agentId, mode='viewing'}:{
 ticketId:number
 agentId:number
 mode?:'viewing'|'editing'
}){
 const [present,setPresent]=useState<PresentAgent[]>([])
 const [dismissed,setDismissed]=useState(false)
 const [failed,setFailed]=useState(false)
 const timer=useRef<number|null>(null)
 useEffect(()=>{
  setDismissed(false)
  setPresent([])
  setFailed(false)
  let alive=true
  async function beat(){
   try{await api(`/desk/tickets/${ticketId}/presence`,'POST',{mode})}catch{/* best-effort: a missed heartbeat is not an error to show */}
   try{
    const data=await api<{present:PresentAgent[]}>(`/desk/tickets/${ticketId}/presence`)
    if(alive)setPresent(data.present.filter(person=>person.agent_id!==agentId))
   }catch{if(alive)setFailed(true)}
  }
  void beat()
  timer.current=window.setInterval(()=>void beat(),30000)
  return ()=>{
   alive=false
   if(timer.current!==null)window.clearInterval(timer.current)
   void api(`/desk/tickets/${ticketId}/presence`,'DELETE').catch(()=>{})
  }
 },[ticketId,agentId,mode])
 if(dismissed||failed||present.length===0)return null
 return <div className="inc28-presence" role="status">
  <Users size={15} aria-hidden="true"/>
  <div>
   <strong>Also here on this request</strong>
   <ul>{present.map(person=><li key={person.agent_id}>{presenceLine(person)}</li>)}</ul>
   <p>Your changes are still yours to make — if someone else saves first, you will be asked to refresh before saving.</p>
  </div>
  <button type="button" className="desk-icon" aria-label="Dismiss presence warning" title="Dismiss presence warning" onClick={()=>setDismissed(true)}><X size={15}/></button>
 </div>
}
