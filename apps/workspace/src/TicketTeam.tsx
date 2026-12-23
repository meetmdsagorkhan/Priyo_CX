// Round 2.2 — teams as assignees: show the ticket's team and give the ticket to a team.
// Giving it to a team moves it to the team's department; it keeps its owner when that person is a member,
// otherwise goes to the next member in turn (when the team does that) or waits unassigned for the team.
import {useCallback,useEffect,useState} from 'react'
import {Users} from 'lucide-react'
import {api} from './types'

export type Team={id:string;name:string;group_id:number;group_name:string;member_ids:number[];auto_assign:boolean}

/** What the agent is told after giving a ticket to a team. */
export function teamOutcome(team:string,ownerName:string|null,moved:boolean):string{
 const where=moved?' and moved it to the team’s department':''
 return ownerName?`Given to ${team}${where}; assigned to ${ownerName}.`:`Given to ${team}${where}; waiting unassigned for the team.`
}

export default function TicketTeam({ticketId,groupId,canWrite,onChanged,onNotice}:{ticketId:number;groupId:number;canWrite:boolean;onChanged:()=>void;onNotice:(message:string)=>void}){
 const [current,setCurrent]=useState<Team|null|undefined>(undefined)
 const [teams,setTeams]=useState<Team[]|null>(null)
 const [error,setError]=useState('');const [busy,setBusy]=useState(false);const [uncertain,setUncertain]=useState(false)
 const load=useCallback(async(alive:()=>boolean=()=>true)=>{
  try{const r=await api<{team:Team|null}>(`/desk/tickets/${ticketId}/team`);if(alive()){setCurrent(r.team);setError('')}}
  catch(e){if(alive()){setCurrent(null);setError((e as Error).message||'Could not read the team.')}}
 },[ticketId])
 useEffect(()=>{let live=true;setCurrent(undefined);void load(()=>live);return()=>{live=false}},[load,groupId])
 useEffect(()=>{let live=true;api<{items:Team[]}>('/desk/teams').then(r=>{if(live)setTeams(r.items)}).catch(()=>{if(live)setTeams([])});return()=>{live=false}},[])
 async function give(teamId:string|null){
  setBusy(true);setError('');setUncertain(false)
  try{
   const r=await api<{team:{name:string}|null;owner_id:number;moved_department?:boolean}>(`/desk/tickets/${ticketId}/team`,'POST',{team_id:teamId})
   if(r.team){let owner:string|null=null;if(r.owner_id>1){owner=await api<{name:string}>('/people/'+r.owner_id).then(p=>p.name).catch(()=>'Agent #'+r.owner_id)}onNotice(teamOutcome(r.team.name,owner,!!r.moved_department))}
   else onNotice('The ticket no longer has a team.')
   await load();onChanged()
  }catch(e){
   const message=(e as Error).message||''
   if(/network|fetch|timeout|50[234]/i.test(message)){setUncertain(true);setError('We could not confirm the change. Refresh the conversation to see whether the team was set before trying again.')}
   else setError(message||'The team was not changed.')
  }finally{setBusy(false)}
 }
 if(teams!==null&&teams.length===0&&!current)return null
 return<div className="property-owner ticket-team">
  <span>Team</span>
  {current===undefined?<small aria-busy="true">Checking team…</small>:
   <div className="ticket-team-current"><Users size={14} aria-hidden="true"/><strong>{current?current.name:'No team'}</strong>
    {current&&canWrite?<button type="button" className="desk-secondary" disabled={busy||uncertain} onClick={()=>void give(null)}>Remove team</button>:null}</div>}
  {canWrite&&teams&&teams.length>0?<label className="owner-search">Give to a team<select aria-label="Give this ticket to a team" disabled={busy||uncertain} value="" onChange={e=>{if(e.target.value)void give(e.target.value)}}>
   <option value="">{busy?'Saving…':'Choose a team…'}</option>
   {teams.map(t=><option key={t.id} value={t.id} disabled={current?.id===t.id}>{t.name}{t.group_name?` (${t.group_name})`:''}{t.member_ids.length?'':' — no members'}</option>)}
  </select></label>:null}
  {error?<div className="desk-error" role="alert">{error}{uncertain?<button type="button" onClick={()=>{setUncertain(false);setError('');void load();onChanged()}}>Refresh</button>:null}</div>:null}
 </div>
}
