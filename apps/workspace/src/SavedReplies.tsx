import {useEffect,useId,useRef,useState} from 'react'
import {LoadingState} from './States'
import {ArrowLeft,ChevronLeft,ChevronRight,Search,TextQuote,BookOpen,X} from 'lucide-react'
import {api} from './types'
import type {DraftMode} from './draftText'
import useModalPanel from './useModalPanel'
type Reply={id:number;name:string;body:string;insertable:boolean;unresolved:string[];restricted?:boolean;visibility?:string}
export default function SavedReplies({ticketId,mode,disabled,onInsert}:{ticketId:number;mode:DraftMode;disabled:boolean;onInsert:(text:string,restricted:boolean)=>void}){
 const [source,setSource]=useState<'replies'|'knowledge'>('replies')
 const label=source==='replies'?'Saved replies':'Knowledge articles';const noun=source==='replies'?'reply':'article'
 const endpoint=`/desk/tickets/${ticketId}/${source==='replies'?'saved-replies':'knowledge-inserts'}`
 const queryMode=source==='knowledge'?`mode=${mode==='note'?'note':'email'}&`:''
 const panelId=useId();const search=useRef<HTMLInputElement>(null);const toggle=useRef<HTMLButtonElement>(null);const knowledgeToggle=useRef<HTMLButtonElement>(null);const panelRef=useRef<HTMLElement>(null)
 const request=useRef(0);const heading=useRef<HTMLHeadingElement>(null)
 const latestInsert=useRef(onInsert);latestInsert.current=onInsert
 const [open,setOpen]=useState(false);const [query,setQuery]=useState('');const [page,setPage]=useState(1);const [previous,setPrevious]=useState<number[]>([])
 const [items,setItems]=useState<{id:number;name:string}[]>([]);const [next,setNext]=useState<number|null>(null)
 const [loading,setLoading]=useState(false);const [busy,setBusy]=useState(false);const [reply,setReply]=useState<Reply|null>(null)
 const [error,setError]=useState('');const [revision,setRevision]=useState(0)
 useModalPanel(panelRef,open,close)
 useEffect(()=>()=>{request.current++},[])
 useEffect(()=>{if(disabled){request.current++;setBusy(false)}},[disabled])
 useEffect(()=>{if(open&&!busy){if(reply)heading.current?.focus();else search.current?.focus()}},[open,reply,busy])
 useEffect(()=>{
  if(!open)return
  let current=true;setLoading(true);setError('');setItems([]);setNext(null)
  const timer=setTimeout(()=>api<{items:{id:number;name:string}[];next_page:number|null}>(`${endpoint}?${queryMode}q=${encodeURIComponent(query)}&page=${page}`)
   .then(data=>{if(current){setItems(data.items);setNext(data.next_page)}}).catch(e=>{if(current)setError(e.message)}).finally(()=>{if(current)setLoading(false)}),200)
  return()=>{current=false;clearTimeout(timer)}
 },[open,query,page,revision,ticketId,source,mode])
 function show(value:'replies'|'knowledge'){if(open&&source===value){close();return}request.current++;setBusy(false);setReply(null);setQuery('');setPage(1);setPrevious([]);setError('');setSource(value);setOpen(true)}
 function close(){request.current++;setOpen(false);setBusy(false);setReply(null);setError('');(source==='knowledge'?knowledgeToggle:toggle).current?.focus()}
 async function select(id:number){
  const current=++request.current;setBusy(true);setError('');setReply(null)
  try{const data=await api<Reply>(`${endpoint}/${id}?${queryMode}`);if(current===request.current)setReply(data)}
  catch(e){if(current===request.current)setError((e as Error).message)}finally{if(current===request.current)setBusy(false)}
 }
 async function insert(){
  if(!reply||disabled||busy||!reply.insertable)return
  const current=++request.current;setBusy(true);setError('')
  try{
   const fresh=await api<Reply>(`${endpoint}/${reply.id}?${queryMode}`)
   if(current!==request.current)return
   if(!fresh.insertable||fresh.body!==reply.body||fresh.restricted!==reply.restricted||fresh.visibility!==reply.visibility){setReply(fresh);setError(`This ${noun} changed. Review the updated text before inserting it.`);return}
   latestInsert.current(fresh.body,fresh.restricted===true);setOpen(false);setReply(null)
  }catch(e){if(current===request.current)setError((e as Error).message)}finally{if(current===request.current)setBusy(false)}
 }
 return<div className="saved-replies" onKeyDown={e=>{if(e.key==='Escape'&&open){e.preventDefault();e.stopPropagation();close()}}}>
  <div className="draft-library-actions"><button type="button" ref={toggle} className="desk-secondary" disabled={disabled} aria-expanded={open&&source==='replies'} aria-controls={panelId} onClick={()=>show('replies')}><TextQuote size={15}/>Saved replies</button><button type="button" ref={knowledgeToggle} className="desk-secondary" disabled={disabled} aria-expanded={open&&source==='knowledge'} aria-controls={panelId} onClick={()=>show('knowledge')}><BookOpen size={15}/>Knowledge</button></div>
  {open&&<section ref={panelRef} id={panelId} role="dialog" aria-modal="true" tabIndex={-1} className="saved-replies-panel" aria-label={label}>
   <header><strong>{label}</strong><button type="button" className="desk-icon" aria-label={'Close '+label.toLowerCase()} title={'Close '+label.toLowerCase()} onClick={close}><X size={16}/></button></header>
   <div className="saved-replies-content">{reply?<><button type="button" className="saved-replies-back" onClick={()=>{request.current++;setBusy(false);setReply(null);setError('');search.current?.focus()}}><ArrowLeft size={14}/>Back to {source==='replies'?'replies':'articles'}</button><h3 ref={heading} tabIndex={-1}>{reply.name}</h3>{reply.visibility&&<p className="library-visibility" data-restricted={reply.restricted?'true':'false'}>{reply.restricted?'Internal knowledge · private notes only':'Public article'}</p>}<p className="saved-reply-preview">{reply.body||'This item has no plain text content.'}</p>{!reply.insertable&&<p className="desk-error" role="status">{reply.unresolved.length?'This reply uses unsupported placeholders. Edit the saved reply to remove them.':'This item is empty or exceeds the draft limit.'}</p>}<button type="button" className="desk-primary" disabled={disabled||busy||!reply.insertable} onClick={()=>void insert()}>{busy?'Checking access…':'Insert into draft'}</button></>:<><label className="desk-search"><Search size={15}/><input ref={search} aria-label={'Search '+label.toLowerCase()} placeholder={source==='replies'?'Search names or keywords…':'Search titles or categories…'} value={query} maxLength={200} onChange={e=>{request.current++;setBusy(false);setQuery(e.target.value);setPage(1);setPrevious([])}}/></label>{loading||busy?<LoadingState label={busy?'Opening…':'Loading…'}/>:items.length?<ul className="saved-reply-list">{items.map(item=><li key={item.id}><button type="button" disabled={disabled} onClick={()=>void select(item.id)}>{item.name}<ChevronRight size={15}/></button></li>)}</ul>:<p>{error?'This library is unavailable.':next?'No matches in these pages. Continue to search more entries.':source==='knowledge'?(mode!=='note'?'No matching public articles. Internal knowledge is available for private notes.':'No matching accessible articles.'):'No matching replies for this department. Administrators manage these in Setup › Helpdesk › Saved replies.'}</p>}<nav aria-label={label+' pages'}><button type="button" className="desk-icon" aria-label={'Previous '+noun+' page'} title={'Previous '+noun+' page'} disabled={loading||page===1||busy} onClick={()=>{setPage(previous[previous.length-1]||1);setPrevious(old=>old.slice(0,-1))}}><ChevronLeft size={16}/></button><span>Page {page}</span><button type="button" className="desk-icon" aria-label={'Next '+noun+' page'} title={'Next '+noun+' page'} disabled={loading||next===null||busy} onClick={()=>{setPrevious(old=>[...old,page]);setPage(next!)}}><ChevronRight size={16}/></button></nav></>}{error&&<div className="desk-error" role="alert">{error}{!reply&&<button type="button" onClick={()=>{request.current++;setBusy(false);setRevision(n=>n+1)}}>Retry library</button>}</div>}</div>
   <footer>{source==='knowledge'&&mode!=='note'?'Public articles only. ':''}Plain text only. Review your draft before sending.</footer>
  </section>}
 </div>
}
