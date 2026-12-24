import {useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Trash2,RotateCcw} from 'lucide-react'
import {api} from './types'

export type RecycleItem={id:string;item_type:'article'|'category';title:string|null;native_answer_id:number|null;native_translation_id:number|null;category_record_id:string|null;draft_id:string|null;previous_visibility:string|null;deleted_by:number|null;deleted_at:string|null}

// Recycle bin (increment 21): deleted articles and categories wait
// here — restore puts them back, delete permanently removes them.
// Restoring an article re-publishes it natively to the visibility it
// had before it was recycled.
export default function KbRecycleBin(){
 const [items,setItems]=useState<RecycleItem[]>([])
 const [error,setError]=useState('');const [loading,setLoading]=useState(true);const [busyId,setBusyId]=useState('')
 const [confirmEmpty,setConfirmEmpty]=useState(false)
 function load(){
  setLoading(true);setError('')
  void api<{items:RecycleItem[]}>('/desk/knowledge/recycle').then(d=>setItems(d.items)).catch(e=>setError((e as Error).message)).finally(()=>setLoading(false))
 }
 useEffect(load,[])
 async function act(id:string,action:'restore'|'purge'){
  setBusyId(id);setError('')
  try{await api(`/desk/knowledge/recycle/${id}/${action}`,'POST',{});load()}
  catch(err){setError((err as Error).message)}finally{setBusyId('')}
 }
 async function empty(){
  setBusyId('empty');setError('')
  try{await api('/desk/knowledge/recycle/empty','POST',{});setConfirmEmpty(false);load()}
  catch(err){setError((err as Error).message)}finally{setBusyId('')}
 }
 if(loading)return <LoadingState>Loading recycle bin…</LoadingState>
 return <div className="kb21-section">
  <div className="kb21-section-head"><div><h2>Recycle bin</h2><p>Deleted articles and categories can be restored from here, or deleted permanently.</p></div>
  {items.length>0&&(!confirmEmpty
   ?<button className="desk-secondary" onClick={()=>setConfirmEmpty(true)}><Trash2 size={15}/>Empty recycle bin</button>
   :<span className="kb21-row"><button className="desk-secondary cx-danger-action" disabled={busyId==='empty'} onClick={()=>void empty()}>Delete all permanently</button><button className="desk-secondary" onClick={()=>setConfirmEmpty(false)}>Keep everything</button></span>)}
  </div>
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {!items.length?<EmptyState><Trash2 size={28}/><h2>Recycle bin is empty</h2><p>Deleted articles and categories will wait here until you restore or permanently delete them.</p></EmptyState>
  :<div className="knowledge-list kb21-cards">{items.map(item=><div key={item.id} className="new-customer-intake">
   <strong>{item.title||'(Untitled)'}</strong>
   <p>{item.item_type==='article'?'Article':'Category'}{item.previous_visibility?` · was ${item.previous_visibility}`:''}</p>
   {item.deleted_at&&<p>Deleted {item.deleted_at.slice(0,10)}</p>}
   <div className="kb21-row">
    <button className="desk-primary" disabled={busyId===item.id} onClick={()=>void act(item.id,'restore')}><RotateCcw size={14}/>Restore</button>
    <button className="desk-secondary cx-danger-action" disabled={busyId===item.id} onClick={()=>{if(window.confirm('Delete this permanently? This cannot be undone.'))void act(item.id,'purge')}}>Delete permanently</button>
   </div>
  </div>)}</div>}
 </div>
}
