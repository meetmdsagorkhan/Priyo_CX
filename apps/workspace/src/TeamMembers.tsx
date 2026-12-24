// Round 2.2 — a team's members and whether tickets given to the team go to its members in turn.
// Saved with the team (PUT /desk/setup/people/teams/{id}); the server only gives tickets to members
// who can own tickets in the team's department.
import {useEffect,useState} from 'react'
import {X} from 'lucide-react'
import {api} from './types'
import PersonPicker from './PersonPicker'
import {Toggle} from './SetupShared'

type Team={id:string;data?:Record<string,unknown>}

export function teamPayload(team:Team,groupId:number,change:{member_ids?:number[];auto_assign?:boolean}){
 const d=team.data||{}
 return {group_id:groupId,name:String(d.name??''),description:String(d.description??''),
  sources:Array.isArray(d.sources)?d.sources:[],member_ids:change.member_ids??(Array.isArray(d.member_ids)?d.member_ids:[]),
  auto_assign:change.auto_assign??Boolean(d.auto_assign)}
}

export default function TeamMembers({team,groupId,canManage,onSaved,onError}:{team:Team;groupId:number;canManage:boolean;onSaved:(message:string)=>void;onError:(message:string)=>void}){
 const members=(Array.isArray(team.data?.member_ids)?team.data!.member_ids:[]) as number[]
 const autoAssign=Boolean(team.data?.auto_assign)
 const [names,setNames]=useState<Record<number,string>>({})
 const [busy,setBusy]=useState(false)
 const [picking,setPicking]=useState(0)
 useEffect(()=>{let live=true;for(const id of members)if(!names[id])api<{id:number;name:string}>('/people/'+id).then(p=>{if(live)setNames(n=>({...n,[id]:p.name}))}).catch(()=>{if(live)setNames(n=>({...n,[id]:'Team member'}))});return()=>{live=false}},[members.join(',')])// eslint-disable-line react-hooks/exhaustive-deps
 async function save(change:{member_ids?:number[];auto_assign?:boolean},message:string){
  setBusy(true)
  try{await api(`/desk/setup/people/teams/${team.id}`,'PUT',teamPayload(team,groupId,change));onSaved(message)}
  catch(e){onError((e as Error).message||'The team was not saved.')}
  finally{setBusy(false);setPicking(0)}
 }
 const name=String(team.data?.name??'team')
 return<div className="cx-team-members" aria-busy={busy}>
  {members.length===0?<span className="cx-setup-hint">No members yet.</span>:members.map(id=><span key={id} className="cx-team-member">{names[id]||'…'}
   {canManage?<button type="button" disabled={busy} aria-label={`Remove ${names[id]||'agent'} from ${name}`} onClick={()=>void save({member_ids:members.filter(m=>m!==id)},`${names[id]||'Agent'} removed from ${name}.`)}><X size={12}/></button>:null}</span>)}
  {canManage?<span className="cx-team-add"><PersonPicker key={members.length} value={0} required={false} onChange={id=>{if(id&&!members.includes(id)&&id!==picking){setPicking(id);void save({member_ids:[...members,id]},`Member added to ${name}.`)}}}/></span>:null}
  <Toggle checked={autoAssign} disabled={!canManage||busy} onChange={v=>void save({auto_assign:v},v?`Tickets given to ${name} now go to its members in turn.`:`Tickets given to ${name} wait unassigned for the team.`)} label="Give tickets to members in turn"/>
 </div>
}
