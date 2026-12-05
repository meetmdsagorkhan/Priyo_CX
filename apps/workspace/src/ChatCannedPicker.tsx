import {useEffect,useRef,useState} from 'react'
import {MessageSquare} from 'lucide-react'
import {api} from './types'
import type {CannedReply} from './chatOps'
import {pickCanned, slashQuery, insertCannedReply} from './chatOps'
import './zoho-inc29.css'

// Canned replies inside the chat composer (increment 29). Typing "/"
// opens the picker; arrow keys move, Enter inserts the reply, Esc
// closes it. The reply text is inserted into the draft — sending
// stays the operator's explicit action, exactly as in Zoho.
export default function ChatCannedPicker({draft, onInsert}: {draft:string; onInsert:(next:string)=>void}){
 const query=slashQuery(draft)
 const [replies,setReplies]=useState<CannedReply[]>([])
 const [active,setActive]=useState(0)
 const listRef=useRef<HTMLUListElement>(null)
 useEffect(()=>{
  if(query===null)return
  let current=true
  void api<{items:CannedReply[]}>(`/cx/chat/canned-replies?q=${encodeURIComponent(query)}`).then(data=>{if(current){setReplies(pickCanned(data.items,query));setActive(0)}}).catch(()=>{if(current)setReplies([])})
  return()=>{current=false}
 },[query]) // eslint-disable-line react-hooks/exhaustive-deps
 useEffect(()=>{function onKey(e:KeyboardEvent){
  if(query===null||!replies.length)return
  if(e.key==='ArrowDown'){e.preventDefault();setActive(a=>(a+1)%replies.length)}
  else if(e.key==='ArrowUp'){e.preventDefault();setActive(a=>(a-1+replies.length)%replies.length)}
  else if(e.key==='Enter'){e.preventDefault();onInsert(insertCannedReply(draft,replies[active].body))}
  else if(e.key==='Escape'){onInsert(draft.replace(/(?:^|\s)\/[^\s]*$/,''))}
 }
 document.addEventListener('keydown',onKey);return()=>document.removeEventListener('keydown',onKey)},[query,replies,active,draft,onInsert])
 if(query===null||!replies.length)return null
 return <div className="kb29-canned" role="listbox" aria-label="Canned replies">
  <p><MessageSquare size={13}/> Canned replies — “/” to search</p>
  <ul ref={listRef}>
   {replies.map((reply,i)=><li key={reply.id} role="option" aria-selected={i===active} className={i===active?'selected':''}>
    <button type="button" onMouseDown={e=>{e.preventDefault();onInsert(insertCannedReply(draft,reply.body))}} onMouseEnter={()=>setActive(i)}>
     <strong>{reply.title}</strong><span>{reply.body}</span>
    </button></li>)}
  </ul>
 </div>
}
