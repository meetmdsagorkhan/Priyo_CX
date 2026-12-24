// Round 2.7 — "Agents now" on the live board: each agent's status (Away when set automatically), open tickets
// and active chats, for the departments the viewer can read. Reloads with the live board.
import {useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Users} from 'lucide-react'
import {api} from './types'
import {statusLabel,statusTone} from './agentStatus'
import type {StatusView} from './agentStatus'
import {formatWait} from './chartMath'

type Row=StatusView&{agent_id:number;name:string;group_ids:number[];open_tickets:number;active_chats:number}

/** Counts per status for the heading ("2 available · 1 away"). */
export function statusCounts(rows:Pick<Row,'status'|'auto_away'>[]):string{
 const counts=new Map<string,number>()
 for(const r of rows){const label=statusLabel(r).toLowerCase();counts.set(label,(counts.get(label)||0)+1)}
 return [...counts].map(([label,n])=>`${n} ${label}`).join(' · ')
}

/** "5m ago", "just now" or a dash. */
export function lastActive(at:string|null,now:number):string{
 if(!at)return '—'
 const text=formatWait(now-Date.parse(at))
 return text==='just now'||text==='—'?text:text+' ago'
}

export default function AgentBoard({refreshKey}:{refreshKey:string|null}){
 const [rows,setRows]=useState<Row[]|null>(null);const [error,setError]=useState('');const [hidden,setHidden]=useState(false);const [routing,setRouting]=useState(false)
 useEffect(()=>{let live=true
  api<{items:Row[];local_core:boolean;routing_by_status?:boolean}>('/desk/agent-statuses')
   .then(r=>{if(!live)return;if(!r.local_core){setHidden(true);return}setRows(r.items);setRouting(!!r.routing_by_status);setError('')})
   .catch(e=>{if(live)setError((e as Error).message||'Agent statuses are unavailable.')})
  return()=>{live=false}},[refreshKey])
 if(hidden)return null
 return<section className="pulse-waiting agent-board" aria-label="Agents now">
  <h3><Users size={15} aria-hidden="true"/> Agents now{rows&&rows.length?<small>{statusCounts(rows)}</small>:null}</h3>
  {error?<p className="desk-error" role="alert">{error}</p>:rows===null?<LoadingState>Reading agent statuses…</LoadingState>:rows.length===0?<EmptyState compact>No agents in your departments.</EmptyState>:
   <table className="customer-table agent-board-table"><thead><tr><th scope="col">Agent</th><th scope="col">Status</th><th scope="col">Open tickets</th><th scope="col">Active chats</th><th scope="col">Last active</th></tr></thead>
    <tbody>{rows.map(r=><tr key={r.agent_id}><th scope="row">{r.name}</th>
     <td><span className="agent-status-dot" data-tone={statusTone(r)} aria-hidden="true"/> {statusLabel(r)}{r.auto_away?<small> (automatic)</small>:null}{!r.set?<small> (never set)</small>:null}{r.note?<small> · {r.note}</small>:null}</td>
     <td>{r.open_tickets}</td><td>{r.active_chats}</td><td>{lastActive(r.last_active_at,Date.now())}</td></tr>)}</tbody></table>}
  <p className="analytics-note">{routing?'New tickets are assigned only to Available agents.':'Status does not limit ticket assignment (Setup › Channels › Advanced › Agent status).'} Website chats always go only to Available agents.</p>
 </section>
}
