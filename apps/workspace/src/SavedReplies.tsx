import {useEffect,useId,useRef,useState} from 'react'
import {ArrowLeft,ChevronLeft,ChevronRight,Search,TextQuote,X} from 'lucide-react'
import {api} from './types'
type Reply={id:number;name:string;body:string;insertable:boolean;unresolved:string[]}
export default function SavedReplies({ticketId,disabled,onInsert}:{ticketId:number;disabled:boolean;onInsert:(text:string)=>void}){
 const panelId=useId();const search=useRef<HTMLInputElement>(null);const toggle=useRef<HTMLButtonElement>(null)
 const request=useRef(0);const heading=useRef<HTMLHeadingElement>(null)
 const latestInsert=useRef(onInsert);latestInsert.current=onInsert
 const [open,setOpen]=useState(false);const [query,setQuery]=useState('');const [page,setPage]=useState(1);const [previous,setPrevious]=useState<number[]>([])
 const [items,setItems]=useState<{id:number;name:string}[]>([]);const [next,setNext]=useState<number|null>(null)
 const [loading,setLoading]=useState(false);const [busy,setBusy]=useState(false);const [reply,setReply]=useState<Reply|null>(null)
 const [error,setError]=useState('');const [revision,setRevision]=useState(0)
 useEffect(()=>()=>{request.current++},[])
 useEffect(()=>{if(disabled){request.current++;setBusy(false)}},[disabled])
 useEffect(()=>{if(open&&!busy){if(reply)heading.current?.focus();else search.current?.focus()}},[open,reply,busy])
 useEffect(()=>{
  if(!open)return
  let current=true;setLoading(true);setError('');setItems([]);setNext(null)
  const timer=setTimeout(()=>api<{items:{id:number;name:string}[];next_page:number|null}>(`/desk/tickets/${ticketId}/saved-replies?q=${encodeURIComponent(query)}&page=${page}`)
   .then(data=>{if(current){setItems(data.items);setNext(data.next_page)}}).catch(e=>{if(current)setError(e.message)}).finally(()=>{if(current)setLoading(false)}),200)
  return()=>{current=false;clearTimeout(timer)}
 },[open,query,page,revision,ticketId])
 function close(){request.current++;setOpen(false);setBusy(false);setReply(null);setError('');toggle.current?.focus()}
 async function select(id:number){
  const current=++request.current;setBusy(true);setError('');setReply(null)
  try{const data=await api<Reply>(`/desk/tickets/${ticketId}/saved-replies/${id}`);if(current===request.current)setReply(data)}
  catch(e){if(current===request.current)setError((e as Error).message)}finally{if(current===request.current)setBusy(false)}
 }
 async function insert(){
  if(!reply||disabled||busy||!reply.insertable)return
  const current=++request.current;setBusy(true);setError('')
  try{
   const fresh=await api<Reply>(`/desk/tickets/${ticketId}/saved-replies/${reply.id}`)
   if(current!==request.current)return
   if(!fresh.insertable||fresh.body!==reply.body){setReply(fresh);setError('This saved reply changed. Review the updated text before inserting it.');return}
   latestInsert.current(fresh.body);setOpen(false);setReply(null)
  }catch(e){if(current===request.current)setError((e as Error).message)}finally{if(current===request.current)setBusy(false)}
 }
 return<div className="saved-replies" onKeyDown={e=>{if(e.key==='Escape'&&open){e.preventDefault();e.stopPropagation();close()}}}>
  <button type="button" ref={toggle} className="desk-secondary" disabled={disabled} aria-expanded={open} aria-controls={panelId} onClick={()=>open?close():setOpen(true)}><TextQuote size={15}/>Saved replies</button>
  {open&&<section id={panelId} className="saved-replies-panel" aria-label="Saved replies">
   <header><strong>Saved replies</strong><button type="button" className="desk-icon" aria-label="Close saved replies" onClick={close}><X size={16}/></button></header>
   <div className="saved-replies-content">{reply?<><button type="button" className="saved-replies-back" onClick={()=>{request.current++;setBusy(false);setReply(null);setError('');search.current?.focus()}}><ArrowLeft size={14}/>Back to replies</button><h3 ref={heading} tabIndex={-1}>{reply.name}</h3><p className="saved-reply-preview">{reply.body||'This reply has no plain text content.'}</p>{!reply.insertable&&<p className="desk-error" role="status">{reply.unresolved.length?'This reply uses unsupported placeholders. Use the native composer to resolve them.':'This reply is empty or exceeds the draft limit.'}</p>}<button type="button" className="desk-primary" disabled={disabled||busy||!reply.insertable} onClick={()=>void insert()}>{busy?'Checking reply…':'Insert into draft'}</button></>:<><label className="desk-search"><Search size={15}/><input ref={search} aria-label="Search saved replies" placeholder="Search names or keywords…" value={query} maxLength={200} onChange={e=>{request.current++;setBusy(false);setQuery(e.target.value);setPage(1);setPrevious([])}}/></label>{loading||busy?<p role="status">{busy?'Opening reply…':'Loading replies…'}</p>:items.length?<ul className="saved-reply-list">{items.map(item=><li key={item.id}><button type="button" disabled={disabled} onClick={()=>void select(item.id)}>{item.name}<ChevronRight size={15}/></button></li>)}</ul>:<p>{error?'Replies are unavailable.':next?'No matches in these pages. Continue to search more native replies.':'No matching replies for this department. Administrators manage these in native Text modules.'}</p>}<nav aria-label="Saved reply pages"><button type="button" className="desk-icon" aria-label="Previous saved reply page" disabled={loading||page===1||busy} onClick={()=>{setPage(previous[previous.length-1]||1);setPrevious(old=>old.slice(0,-1))}}><ChevronLeft size={16}/></button><span>Page {page}</span><button type="button" className="desk-icon" aria-label="Next saved reply page" disabled={loading||next===null||busy} onClick={()=>{setPrevious(old=>[...old,page]);setPage(next!)}}><ChevronRight size={16}/></button></nav></>}{error&&<div className="desk-error" role="alert">{error}{!reply&&<button type="button" onClick={()=>{request.current++;setBusy(false);setRevision(n=>n+1)}}>Retry replies</button>}</div>}</div>
   <footer>Plain text only. Review your draft before sending.</footer>
  </section>}
 </div>
}
