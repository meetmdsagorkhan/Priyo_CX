// Round 2.4 — type "/" in the ticket composer to pick a saved reply without leaving the keyboard.
// Same library and the same checks as the Saved replies panel: the reply is fetched again before it is
// inserted, replies with unresolved placeholders are refused, and internal knowledge only goes into notes.
import {useEffect,useId,useRef,useState} from 'react'
import {TextQuote} from 'lucide-react'
import {api} from './types'
import {slashQuery} from './composerExtras'

type Item={id:number;name:string}
type Reply={id:number;name:string;body:string;insertable:boolean;unresolved:string[];restricted?:boolean}

export default function SlashReplies({ticketId,textarea,isNote,disabled,onApply}:{ticketId:number;textarea:React.RefObject<HTMLTextAreaElement|null>;isNote:boolean;disabled:boolean;onApply:(text:string,start:number,end:number,restricted:boolean)=>void}){
 const listId=useId()
 const [slash,setSlash]=useState<{start:number;query:string;cursor:number}|null>(null)
 const [items,setItems]=useState<Item[]>([]);const [active,setActive]=useState(0)
 const [loading,setLoading]=useState(false);const [message,setMessage]=useState('')
 const dismissedAt=useRef<number|null>(null)
 const state=useRef({slash,items,active});state.current={slash,items,active}
 // Follow the caret: open when "/word" is being typed, close otherwise.
 useEffect(()=>{
  const el=textarea.current;if(!el)return
  const read=()=>{const cursor=el.selectionStart??el.value.length;const found=slashQuery(el.value,cursor)
   if(found&&dismissedAt.current===found.start){setSlash(null);return}
   if(!found)dismissedAt.current=null
   setSlash(found?{...found,cursor}:null)}
  let timer=0
  const blur=()=>{timer=window.setTimeout(()=>setSlash(null),150)}
  el.addEventListener('input',read);el.addEventListener('click',read);el.addEventListener('keyup',read);el.addEventListener('blur',blur)
  return()=>{clearTimeout(timer);el.removeEventListener('input',read);el.removeEventListener('click',read);el.removeEventListener('keyup',read);el.removeEventListener('blur',blur)}
 },[textarea])
 useEffect(()=>{
  if(!slash||disabled){setItems([]);return}
  let live=true;setLoading(true);setMessage('')
  const timer=setTimeout(()=>api<{items:Item[]}>(`/desk/tickets/${ticketId}/saved-replies?q=${encodeURIComponent(slash.query)}&page=1`)
   .then(r=>{if(live){setItems(r.items.slice(0,8));setActive(0)}}).catch(e=>{if(live){setItems([]);setMessage((e as Error).message||'Saved replies are unavailable.')}}).finally(()=>{if(live)setLoading(false)}),150)
  return()=>{live=false;clearTimeout(timer)}
 },[slash?.query,slash?.start,ticketId,disabled])// eslint-disable-line react-hooks/exhaustive-deps
 async function choose(item:Item){
  const current=state.current.slash;if(!current)return
  setMessage('Checking…')
  try{
   const reply=await api<Reply>(`/desk/tickets/${ticketId}/saved-replies/${item.id}`)
   if(!reply.insertable){setMessage(reply.unresolved.length?'This reply uses placeholders the desk cannot fill. Open Saved replies to read it.':'This reply is empty or too long.');return}
   if(reply.restricted&&!isNote){setMessage('This reply contains internal knowledge: use it in a private note.');return}
   onApply(reply.body,current.start,current.cursor,reply.restricted===true);setSlash(null);setMessage('')
  }catch(e){setMessage((e as Error).message||'Could not open this reply.')}
 }
 // Keyboard while the list is open: arrows choose, Enter or Tab inserts, Escape closes.
 useEffect(()=>{
  const el=textarea.current;if(!el)return
  const key=(e:KeyboardEvent)=>{
   const {slash:open,items:list,active:index}=state.current
   if(!open||list.length===0)return
   if(e.key==='ArrowDown'){e.preventDefault();setActive((index+1)%list.length)}
   else if(e.key==='ArrowUp'){e.preventDefault();setActive((index-1+list.length)%list.length)}
   else if((e.key==='Enter'&&!e.ctrlKey&&!e.metaKey)||e.key==='Tab'){e.preventDefault();e.stopPropagation();void choose(list[index])}
   else if(e.key==='Escape'){e.preventDefault();e.stopPropagation();dismissedAt.current=open.start;setSlash(null)}
  }
  el.addEventListener('keydown',key,true);return()=>el.removeEventListener('keydown',key,true)
 })
 useEffect(()=>{
  const el=textarea.current;if(!el)return
  const open=!!slash&&items.length>0
  el.setAttribute('aria-expanded',String(open))
  if(open){el.setAttribute('aria-controls',listId);el.setAttribute('aria-activedescendant',`${listId}-${active}`)}
  else{el.removeAttribute('aria-controls');el.removeAttribute('aria-activedescendant')}
 },[slash,items,active,listId,textarea])
 if(!slash||disabled)return null
 return<div className="slash-replies" role="presentation">
  <p className="slash-replies-head"><TextQuote size={13} aria-hidden="true"/> Saved replies{slash.query?` matching “${slash.query}”`:''} <span>↑↓ choose · Enter insert · Esc close</span></p>
  {loading&&items.length===0?<p role="status">Searching…</p>:items.length===0?<p role="status">{message||'No saved reply matches. Keep typing, or press Esc.'}</p>:
   <ul id={listId} role="listbox" aria-label="Saved replies">{items.map((item,i)=><li key={item.id} id={`${listId}-${i}`} role="option" aria-selected={i===active} className={i===active?'active':''} onMouseDown={e=>{e.preventDefault();void choose(item)}}>{item.name}</li>)}</ul>}
  {message&&items.length>0?<p className="slash-replies-message" role="status">{message}</p>:null}
 </div>
}
