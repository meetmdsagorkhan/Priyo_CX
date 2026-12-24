import {useEffect,useState} from 'react'
import {LoadingState} from './States'
import {api,dateTime} from './types'
import type {Ticket} from './deskTypes'
import {stateLabel} from './ticketCore'

// The customer's other tickets, in the ticket's side panel: the most recently updated few, each opening in place.
// Only tickets in departments the agent can read are listed (the ticket list applies the same rule).
const SHOWN=5
export default function CustomerOtherTickets({customerId,ticketId,refresh,onOpen}:{customerId:number;ticketId:number;refresh:number;onOpen:(id:number)=>void}){
 const [items,setItems]=useState<Ticket[]|null>(null)
 const [more,setMore]=useState(false)
 const [error,setError]=useState('')
 const [attempt,setAttempt]=useState(0)
 useEffect(()=>{
  let current=true;setError('')
  api<{items:Ticket[];next_page:number|null}>('/desk/tickets?view=all&customer_id='+customerId)
   .then(d=>{if(!current)return;const others=d.items.filter(t=>t.id!==ticketId);setItems(others.slice(0,SHOWN));setMore(others.length>SHOWN||!!d.next_page)})
   .catch(e=>{if(current)setError((e as Error).message)})
  return()=>{current=false}
 },[customerId,ticketId,refresh,attempt])
 useEffect(()=>{setItems(null)},[customerId])
 return <section className="customer-other-tickets" aria-labelledby="customer-other-tickets-title">
  <h3 id="customer-other-tickets-title">Other tickets from this customer</h3>
  {error?<div className="desk-error" role="alert">Could not load them: {error} <button type="button" className="desk-secondary" onClick={()=>setAttempt(n=>n+1)}>Try again</button></div>
  :items===null?<LoadingState compact label="Loading…"/>
  :items.length===0?<p className="other-tickets-state">No other tickets.</p>
  :<ul>{items.map(t=><li key={t.id}><button type="button" onClick={()=>onOpen(t.id)} aria-label={`Open ticket #${t.number}: ${t.title}, ${stateLabel(t.state||'')}`}>
    <span className="other-ticket-title"><span className="other-ticket-number">#{t.number}</span>{t.title}</span>
    <span className="other-ticket-meta"><span className={'other-ticket-state state-'+(t.state||'').split(' ')[0]}>{stateLabel(t.state||'')}</span><time dateTime={t.updated_at}>{dateTime(t.updated_at)}</time></span>
   </button></li>)}</ul>}
  {more&&<a className="other-tickets-all" href={'#tickets?customer='+customerId+'&view=all'}>See all their tickets</a>}
 </section>
}
