import {AlertTriangle,RefreshCw,RotateCcw,X} from 'lucide-react'
import type {TicketConflict} from './types'
import type {Ticket} from './deskTypes'

/** Increment 1 — ticket conflict panel.
 *
 * Shown when a status / priority / department / owner change is
 * refused because the ticket changed in Zammad while the agent was
 * working on it, or when the post-write re-read disagreed with what
 * was requested. It never silently overwrites, never retries on its
 * own, and never invents the current values: everything shown comes
 * from the bridge's structured 409 payload.
 *
 * The agent has three explicit choices:
 * - Refresh ticket: take the server's current values (theirs).
 * - Retry with current values: re-apply the same field change on top
 *   of the freshly loaded ticket (mine, on top of theirs).
 * - Dismiss: keep the local view and the in-progress draft exactly
 *   as they are; nothing is sent.
 *
 * Tickets core adds labels for the bridge field-overlay fields
 * (subject, due date, classification, product, language, tags,
 * channel), which share the same precheck and 409 shape.
 */
const fieldLabels:Record<string,string>={
 state_id:'Status',
 priority_id:'Priority',
 group_id:'Department',
 owner_id:'Owner',
 title:'Subject',
 due_date:'Due date',
 classification:'Classification',
 product:'Product',
 language:'Language',
 tags:'Tags',
 channel:'Channel',
}

function describe(conflict:TicketConflict, ticket:Ticket|null){
 const current=conflict.current as Record<string, unknown>
 const rows=Object.entries(conflict.attempted).map(([field, value])=>{
  const currentValue=current[field]
  return {field, label:fieldLabels[field]??field, attempted:value, current:currentValue}
 })
 return {rows, updatedAt:typeof current.updated_at==='string'?current.updated_at:ticket?.updated_at}
}

export default function TicketConflict({conflict, ticket, onRefresh, onRetry, onDismiss}:{
 conflict:TicketConflict
 ticket:Ticket|null
 onRefresh:()=>void
 onRetry:(field:string, value:number)=>void
 onDismiss:()=>void
}){
 const {rows, updatedAt}=describe(conflict, ticket)
 const single=rows.length===1?rows[0]:null
 return <div className="desk-conflict" role="alert" aria-live="assertive">
  <div className="desk-conflict-heading">
   <AlertTriangle size={16} aria-hidden="true"/>
   <strong>This ticket changed while you were working</strong>
  </div>
  <p>{conflict.outcome==='post_write_mismatch'
   ?'Your update may not have landed as requested. Nothing was retried automatically.'
   :'Someone else changed this ticket before your update was saved. Your change was not applied.'}</p>
  <dl className="desk-conflict-values">
   {rows.map(row=><div key={row.field}>
    <dt>{row.label}</dt>
    <dd>Yours: {Array.isArray(row.attempted)?row.attempted.join(', '):String(row.attempted)}</dd>
    <dd>Current: {row.current===undefined||row.current===null?'—':Array.isArray(row.current)?row.current.join(', '):String(row.current)}</dd>
   </div>)}
  </dl>
  {updatedAt&&<p className="desk-conflict-meta">Current version saved {updatedAt}. Refresh to see the latest conversation before deciding.</p>}
  <div className="desk-conflict-actions">
   <button type="button" className="desk-primary" onClick={onRefresh}>
    <RefreshCw size={14}/> Refresh ticket
   </button>
   {single&&typeof single.attempted==='number'&&<button type="button" className="desk-secondary" onClick={()=>onRetry(single.field, single.attempted as number)}>
    <RotateCcw size={14}/> Retry with current values
   </button>}
   <button type="button" className="desk-secondary" onClick={onDismiss}>
    <X size={14}/> Dismiss — keep my view
   </button>
  </div>
 </div>
}
