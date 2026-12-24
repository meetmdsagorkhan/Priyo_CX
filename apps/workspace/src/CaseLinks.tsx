import {useEffect,useState} from 'react'
import {Link2,X,GitMerge,Scissors} from 'lucide-react'
import {api} from './types'
import {ticketByNumber} from './ticketNumber'

type CaseLinkItem={id:string;ticket_id:number;number:string|null;title:string|null;state:string|null;relation:'parent'|'child'|'related'|'duplicate';created_at:string}
type LinkList={items:CaseLinkItem[];has_open_children:boolean}
type ArticleOption={id:number;label:string}

// Staff see ticket numbers (#10002), not internal ids: find the ticket they typed among the tickets they can see.

export default function CaseLinks({ticketId,canWrite,onSelectTicket,articles=[]}:{ticketId:number;canWrite:boolean;onSelectTicket:(id:number)=>void;articles?:ArticleOption[]}){
 const [data,setData]=useState<LinkList|null>(null),[targetId,setTargetId]=useState(''),[relation,setRelation]=useState<'parent'|'child'|'related'|'duplicate'>('related'),[busy,setBusy]=useState(false),[error,setError]=useState('')
 const [mergeTarget,setMergeTarget]=useState(''),[mergeConfirm,setMergeConfirm]=useState(false),[mergeNote,setMergeNote]=useState('')
 const [splitIds,setSplitIds]=useState<number[]>([]),[splitTitle,setSplitTitle]=useState(''),[splitNote,setSplitNote]=useState('')
 function load(){setError('');void api<LinkList>('/desk/tickets/'+ticketId+'/links').then(setData).catch(e=>setError((e as Error).message))}
 useEffect(()=>{load()},[ticketId])
 useEffect(()=>{setSplitIds([]);setSplitTitle('');setSplitNote('');setMergeTarget('');setMergeConfirm(false);setMergeNote('')},[ticketId])
 async function addLink(e:React.FormEvent){
  e.preventDefault();const typed=targetId.trim().replace(/^#/,'');if(!typed||busy)return
  setBusy(true);setError('')
  try{const found=await ticketByNumber(typed);if(found.id===ticketId)throw new Error('A ticket cannot be linked to itself.');await api('/desk/tickets/'+ticketId+'/links','POST',{target_ticket_id:found.id,relation});setTargetId('');load()}
  catch(err){setError((err as Error).message)}
  finally{setBusy(false)}
 }
 async function removeLink(linkId:string){
  if(busy)return;setBusy(true);setError('')
  try{await api('/desk/tickets/'+ticketId+'/links/'+linkId+'/delete','POST',{});load()}
  catch(err){setError((err as Error).message)}
  finally{setBusy(false)}
 }
 async function merge(){
  const typed=mergeTarget.trim().replace(/^#/,'');if(!typed||busy)return
  setBusy(true);setError('');setMergeNote('')
  try{
   const found=await ticketByNumber(typed);const target=found.number
   if(found.id===ticketId)throw new Error('A ticket cannot be merged into itself.')
   const res=await api<{merged_state?:string;duplicate?:boolean;messages_carried?:number}>(`/desk/tickets/${ticketId}/merge`,'POST',{request_id:crypto.randomUUID(),target_ticket_id:found.id})
   setMergeNote(res.duplicate?`Ticket #${target} was already merged into this ticket.`:`Ticket #${target} was merged into this ticket. Its ${res.messages_carried??0} conversation ${(res.messages_carried??0)===1?'entry was':'entries were'} carried over with the original authors and times, and ticket #${target} now redirects here.`)
   setMergeTarget('');setMergeConfirm(false);load()
  }catch(err){setError((err as Error).message)}
  finally{setBusy(false)}
 }
 async function split(){
  if(!splitIds.length||busy)return
  setBusy(true);setError('');setSplitNote('')
  try{
   const res=await api<{new_ticket_id:number;new_number?:string;duplicate?:boolean}>(`/desk/tickets/${ticketId}/split`,'POST',{request_id:crypto.randomUUID(),article_ids:splitIds,title:splitTitle.trim()||undefined})
   setSplitNote(res.duplicate?`This split was already created as ticket #${res.new_number??res.new_ticket_id}.`:`Split created as ticket #${res.new_number??res.new_ticket_id}. The original entries stay on this ticket; the new ticket references them.`)
   setSplitIds([]);setSplitTitle('')
   if(res.new_ticket_id)onSelectTicket(res.new_ticket_id)
   load()
  }catch(err){setError((err as Error).message)}
  finally{setBusy(false)}
 }
 return <section className="desk-ticket-properties" id="linked-cases" aria-label="Linked cases">
  <h3 tabIndex={-1}><Link2 size={13}/> Linked cases</h3>
  {data?.has_open_children&&<p className="composer-channel-note" role="status">This case has open child tickets.</p>}
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {data&&data.items.length>0&&<div className="case-links-list">{data.items.map(item=><div key={item.id} className="case-link-row"><button type="button" className="text-button" onClick={()=>onSelectTicket(item.ticket_id)}>#{item.number||item.ticket_id} · {item.relation} · {item.state||'open'}</button>{canWrite&&<button type="button" className="desk-icon" aria-label={`Unlink ticket ${item.number||item.ticket_id}`} title={`Unlink ticket ${item.number||item.ticket_id}`} disabled={busy} onClick={()=>void removeLink(item.id)}><X size={13}/></button>}</div>)}</div>}
  {canWrite&&<form className="case-links-form" onSubmit={e=>void addLink(e)}><label>Ticket number to link<input inputMode="numeric" placeholder="e.g. 10002" value={targetId} disabled={busy} onChange={e=>setTargetId(e.target.value)}/></label><label>Relationship<select value={relation} disabled={busy} onChange={e=>setRelation(e.target.value as CaseLinkItem['relation'])}><option value="related">Related</option><option value="parent">Parent of</option><option value="child">Child of</option><option value="duplicate">Duplicate of</option></select></label><button type="submit" className="desk-secondary" disabled={!targetId||busy}>{busy?'Linking…':'Link case'}</button></form>}
  {canWrite&&<div className="inc16-merge-split">
   <h4><GitMerge size={13}/> Merge into this ticket</h4>
   <p>Merging keeps this ticket and carries the other ticket's whole conversation over here, with its original authors and times. The other ticket is marked merged, linked as a duplicate, and redirects here; it leaves the All queue.</p>
   {mergeNote&&<p role="status">{mergeNote}</p>}
   <form className="case-links-form" onSubmit={e=>{e.preventDefault();if(mergeConfirm)void merge();else setMergeConfirm(true)}}>
    <label>Ticket number to merge<input inputMode="numeric" placeholder="e.g. 10002" value={mergeTarget} disabled={busy} onChange={e=>{setMergeTarget(e.target.value);setMergeConfirm(false)}}/></label>
    {mergeConfirm?<><p role="alert">Merge ticket #{mergeTarget} into this ticket? This cannot be undone.</p><button type="submit" className="desk-primary" disabled={busy}>{busy?'Merging…':'Yes, merge'}</button><button type="button" className="desk-secondary" disabled={busy} onClick={()=>setMergeConfirm(false)}>Cancel</button></>:<button type="submit" className="desk-secondary" disabled={!mergeTarget||busy}>Merge…</button>}
   </form>
  </div>}
  {canWrite&&articles.length>0&&<div className="inc16-merge-split">
   <h4><Scissors size={13}/> Split ticket</h4>
   <p>Choose conversation entries to move into a new ticket. The original entries stay here; the new ticket references them and copies this ticket’s classification, product, language, tags and channel (but not its due date).</p>
   {splitNote&&<p role="status">{splitNote}</p>}
   <div className="case-links-list">{articles.map(a=><label key={a.id} className="inc16-check"><input type="checkbox" checked={splitIds.includes(a.id)} disabled={busy} onChange={e=>setSplitIds(old=>e.target.checked?[...old,a.id]:old.filter(x=>x!==a.id))}/> {a.label}</label>)}</div>
   <form className="case-links-form" onSubmit={e=>{e.preventDefault();void split()}}>
    <label>New ticket title (optional)<input maxLength={200} value={splitTitle} disabled={busy} onChange={e=>setSplitTitle(e.target.value)} placeholder="Defaults to “Split from #…”"/></label>
    <button type="submit" className="desk-secondary" disabled={!splitIds.length||busy}>{busy?'Splitting…':`Split ${splitIds.length} entr${splitIds.length===1?'y':'ies'} into a new ticket`}</button>
   </form>
  </div>}
 </section>
}
