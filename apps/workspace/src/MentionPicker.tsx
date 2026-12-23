// @mention a colleague in a private note: inserts "@Name" and remembers who, by id, so the server tells
// exactly that person (and only if they can read the ticket). A name deleted from the note is not told.
import {useEffect,useRef,useState} from 'react'
import {AtSign} from 'lucide-react'
import {api} from './types'

import type {Mention} from './mentions'
export {mentionedIds,type Mention} from './mentions'

export default function MentionPicker({disabled,onPick}:{disabled:boolean;onPick:(m:Mention)=>void}){
 const [open,setOpen]=useState(false);const [query,setQuery]=useState('');const [hits,setHits]=useState<Mention[]>([]);const [error,setError]=useState('');const [loading,setLoading]=useState(false)
 const input=useRef<HTMLInputElement>(null)
 useEffect(()=>{if(open)input.current?.focus()},[open])
 useEffect(()=>{if(!open||query.trim().length<2){setHits([]);return}let cancelled=false;setLoading(true)
  const t=setTimeout(()=>api<Mention[]>('/people?q='+encodeURIComponent(query.trim())).then(rows=>{if(!cancelled){setHits(rows.slice(0,8));setError('')}}).catch(e=>{if(!cancelled)setError((e as Error).message)}).finally(()=>{if(!cancelled)setLoading(false)}),250)
  return()=>{cancelled=true;clearTimeout(t)}},[query,open])
 if(!open)return<button type="button" className="desk-secondary mention-open" disabled={disabled} onClick={()=>setOpen(true)} aria-label="Mention a colleague"><AtSign size={14}/>Mention</button>
 return<div className="mention-picker" role="group" aria-label="Mention a colleague">
  <input ref={input} value={query} placeholder="Type a colleague’s name" aria-label="Colleague name" onChange={e=>setQuery(e.target.value)} onKeyDown={e=>{if(e.key==='Escape'){setOpen(false);setQuery('')}if(e.key==='Enter'&&hits[0]){e.preventDefault();onPick(hits[0]);setOpen(false);setQuery('')}}}/>
  {loading?<small role="status">Searching…</small>:error?<small role="alert">{error}</small>:query.trim().length>=2&&!hits.length?<small>No colleague matches.</small>:null}
  {hits.length>0&&<ul>{hits.map(h=><li key={h.id}><button type="button" onClick={()=>{onPick(h);setOpen(false);setQuery('')}}>{h.name}</button></li>)}</ul>}
  <button type="button" className="desk-secondary" onClick={()=>{setOpen(false);setQuery('')}}>Cancel</button>
 </div>
}
