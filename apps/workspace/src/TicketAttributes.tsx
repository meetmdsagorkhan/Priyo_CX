// Round 2.6 — the ticket's custom attributes in the details panel: read, edit, save; required ones still empty are named.
import {useEffect,useState} from 'react'
import {LoadingState} from './States'
import {ListChecks} from 'lucide-react'
import {api,ApiError} from './types'
import AttributeInput,{attributeText} from './AttributeInput'
import type {Attribute} from './AttributeInput'

type Loaded={items:Attribute[];missing_required:string[]}

/** Only the values that differ from what is stored (so a save never rewrites untouched fields). */
export function changedValues(items:Attribute[],draft:Record<string,unknown>):Record<string,unknown>{
 const out:Record<string,unknown>={}
 for(const a of items){if(!(a.id in draft))continue;const before=JSON.stringify(a.value??null),after=JSON.stringify(draft[a.id]??null);if(before!==after)out[a.id]=draft[a.id]??null}
 return out
}

export default function TicketAttributes({ticketId,canWrite,refresh}:{ticketId:number;canWrite:boolean;refresh?:number}){
 const [data,setData]=useState<Loaded|null>(null);const [loadError,setLoadError]=useState('')
 const [editing,setEditing]=useState(false);const [draft,setDraft]=useState<Record<string,unknown>>({})
 const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [uncertain,setUncertain]=useState(false);const [notice,setNotice]=useState('')
 async function load(alive:()=>boolean=()=>true){
  try{const r=await api<Loaded>(`/desk/tickets/${ticketId}/attributes`);if(alive()){setData(r);setLoadError('')}}
  catch(e){if(alive())setLoadError((e as Error).message||'Could not load the attributes.')}
 }
 useEffect(()=>{let live=true;setData(null);setEditing(false);void load(()=>live);return()=>{live=false}},[ticketId]) // eslint-disable-line react-hooks/exhaustive-deps
 // After a macro or another change: reload, unless the agent is in the middle of editing.
 useEffect(()=>{if(refresh&&!editing){let live=true;void load(()=>live);return()=>{live=false}}},[refresh]) // eslint-disable-line react-hooks/exhaustive-deps
 if(loadError)return<section className="desk-ticket-properties ticket-attributes"><h3><ListChecks size={13}/> Custom attributes</h3><p className="desk-error" role="alert">{loadError} <button type="button" onClick={()=>void load()}>Retry</button></p></section>
 if(!data)return<section className="desk-ticket-properties ticket-attributes" aria-busy="true"><h3><ListChecks size={13}/> Custom attributes</h3><LoadingState compact label="Loading…"/></section>
 if(!data.items.length)return null
 const changes=changedValues(data.items,draft)
 async function save(){
  if(!Object.keys(changes).length){setEditing(false);return}
  setBusy(true);setError('');setNotice('')
  try{const r=await api<Loaded>(`/desk/tickets/${ticketId}/attributes`,'PUT',{values:changes});setData(r);setEditing(false);setNotice('Attributes saved.')}
  catch(e){const unsure=!(e instanceof ApiError)||e.status>=500;setUncertain(unsure);setError((e as Error).message+(unsure?' The save was not confirmed: reload to see what is stored.':''))}
  finally{setBusy(false)}
 }
 return<section className="desk-ticket-properties ticket-attributes" aria-label="Custom attributes">
  <h3><ListChecks size={13}/> Custom attributes</h3>
  {data.missing_required.length?<p className="attr-missing" role="status">Still needed: {data.missing_required.join(', ')}</p>:null}
  {editing?<form onSubmit={e=>{e.preventDefault();void save()}}>
   {data.items.map(a=><AttributeInput key={a.id} attribute={a} disabled={busy} value={a.id in draft?draft[a.id]:a.value} onChange={v=>setDraft(d=>({...d,[a.id]:v}))}/>)}
   {error?<p className="desk-error" role="alert">{error}</p>:null}
   <div className="owner-actions"><button type="submit" className="desk-primary" disabled={busy||uncertain||!Object.keys(changes).length}>{busy?'Saving…':'Save attributes'}</button><button type="button" className="desk-secondary" disabled={busy} onClick={()=>{setEditing(false);setError('');setUncertain(false)}}>Cancel</button>
    {uncertain?<button type="button" className="desk-secondary" onClick={()=>{setUncertain(false);setError('');setEditing(false);void load()}}>Reload</button>:null}</div>
  </form>:<>
   <dl className="attr-list">{data.items.map(a=><div key={a.id}><dt>{a.label}</dt><dd>{attributeText(a,a.value)||<span className="muted">—</span>}</dd></div>)}</dl>
   {notice?<p className="composer-channel-note" role="status">{notice}</p>:null}
   {canWrite&&data.items.some(a=>a.editable)?<button type="button" className="desk-secondary" onClick={()=>{setDraft({});setNotice('');setEditing(true)}}>Edit attributes</button>:null}
  </>}
 </section>
}
