// Round 2.4 — a small emoji picker for the composer (a fixed set; no dependency, nothing loaded from outside).
import {useEffect,useId,useRef,useState} from 'react'
import {Smile} from 'lucide-react'
import {findEmoji} from './composerExtras'

export default function EmojiButton({disabled,onPick}:{disabled:boolean;onPick:(emoji:string)=>void}){
 const [open,setOpen]=useState(false);const [search,setSearch]=useState('')
 const panelId=useId();const wrap=useRef<HTMLDivElement>(null);const button=useRef<HTMLButtonElement>(null);const field=useRef<HTMLInputElement>(null)
 useEffect(()=>{if(!open)return;field.current?.focus()
  const outside=(e:MouseEvent)=>{if(wrap.current&&!wrap.current.contains(e.target as Node))setOpen(false)}
  document.addEventListener('mousedown',outside);return()=>document.removeEventListener('mousedown',outside)},[open])
 const shown=findEmoji(search)
 function close(){setOpen(false);setSearch('');button.current?.focus()}
 return<div className="emoji-button" ref={wrap} onKeyDown={e=>{if(e.key==='Escape'&&open){e.preventDefault();e.stopPropagation();close()}}}>
  <button ref={button} type="button" className="desk-icon" disabled={disabled} aria-label="Insert emoji" title="Insert emoji" aria-expanded={open} aria-controls={panelId} onClick={()=>setOpen(v=>!v)}><Smile size={16}/></button>
  {open&&<div id={panelId} className="emoji-panel" role="dialog" aria-label="Emoji">
   <input ref={field} aria-label="Search emoji" placeholder="Search, for example thank you" value={search} onChange={e=>setSearch(e.target.value)}/>
   {shown.length===0?<p role="status">No emoji matches.</p>:<div className="emoji-grid">{shown.map(e=><button key={e.char} type="button" title={e.name} aria-label={e.name} onClick={()=>{onPick(e.char);close()}}>{e.char}</button>)}</div>}
  </div>}
 </div>
}
