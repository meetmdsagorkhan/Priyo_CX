import {useEffect,useState} from 'react'
import {Link2,X} from 'lucide-react'
import {api} from './types'

type CaseLinkItem={id:string;ticket_id:number;number:string|null;title:string|null;state:string|null;relation:'parent'|'child'|'related'|'duplicate';created_at:string}
type LinkList={items:CaseLinkItem[];has_open_children:boolean}

export default function CaseLinks({ticketId,canWrite,onSelectTicket}:{ticketId:number;canWrite:boolean;onSelectTicket:(id:number)=>void}){
 const [data,setData]=useState<LinkList|null>(null),[targetId,setTargetId]=useState(''),[relation,setRelation]=useState<'parent'|'child'|'related'|'duplicate'>('related'),[busy,setBusy]=useState(false),[error,setError]=useState('')
 function load(){setError('');void api<LinkList>('/desk/tickets/'+ticketId+'/links').then(setData).catch(e=>setError((e as Error).message))}
 useEffect(()=>{load()},[ticketId])
 async function addLink(e:React.FormEvent){
  e.preventDefault();const id=Number(targetId);if(!id||busy)return
  setBusy(true);setError('')
  try{await api('/desk/tickets/'+ticketId+'/links','POST',{target_ticket_id:id,relation});setTargetId('');load()}
  catch(err){setError((err as Error).message)}
  finally{setBusy(false)}
 }
 async function removeLink(linkId:string){
  if(busy)return;setBusy(true);setError('')
  try{await api('/desk/tickets/'+ticketId+'/links/'+linkId+'/delete','POST',{});load()}
  catch(err){setError((err as Error).message)}
  finally{setBusy(false)}
 }
 return <section className="desk-ticket-properties" aria-label="Linked cases">
  <h3><Link2 size={13}/> Linked cases</h3>
  {data?.has_open_children&&<p className="composer-channel-note" role="status">This case has open child tickets.</p>}
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {data&&data.items.length>0&&<div className="case-links-list">{data.items.map(item=><div key={item.id} className="case-link-row"><button type="button" className="text-button" onClick={()=>onSelectTicket(item.ticket_id)}>#{item.number||item.ticket_id} · {item.relation} · {item.state||'open'}</button>{canWrite&&<button type="button" className="desk-icon" aria-label={`Unlink ticket ${item.number||item.ticket_id}`} disabled={busy} onClick={()=>void removeLink(item.id)}><X size={13}/></button>}</div>)}</div>}
  {canWrite&&<form className="case-links-form" onSubmit={e=>void addLink(e)}><label>Link ticket ID<input type="number" min={1} placeholder="e.g. 102" value={targetId} disabled={busy} onChange={e=>setTargetId(e.target.value)}/></label><label>Relationship<select value={relation} disabled={busy} onChange={e=>setRelation(e.target.value as CaseLinkItem['relation'])}><option value="related">Related</option><option value="parent">Parent of</option><option value="child">Child of</option><option value="duplicate">Duplicate of</option></select></label><button type="submit" className="desk-secondary" disabled={!targetId||busy}>{busy?'Linking…':'Link case'}</button></form>}
 </section>
}
