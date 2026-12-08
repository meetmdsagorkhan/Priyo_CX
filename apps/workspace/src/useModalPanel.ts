import {useEffect,useRef} from 'react'
import type {RefObject} from 'react'

/* Modal / drawer focus helper (UI redesign, spec §1.5).
 *
 * The old version walked from the drawer node up to <body> and set
 * inert=true on every sibling of every ancestor. The drawer's ancestor
 * chain runs through .ticket-desk / .desk-stage / .desk-shell, so opening
 * the views drawer inerted the whole .desk-rail and the queue section —
 * both toggles that could close it — and only the drawer's own Close
 * button or Escape was left.
 *
 * This version inerts only true background content: siblings of the
 * panel's ancestors are skipped when they contain (or are) the trigger
 * element that owns the panel, so the owning toggle stays usable while
 * the drawer is open. Focus is trapped inside the panel, Escape closes,
 * and focus returns to the trigger (or the previously focused element).
 * In-flow panels must not use this hook at all — no focus trap, no inert.
 */
export default function useModalPanel(
  panel:RefObject<HTMLElement|null>,
  open:boolean,
  onClose:()=>void,
  trigger?:RefObject<HTMLElement|null>,
){
 const close=useRef(onClose);close.current=onClose
 useEffect(()=>{
  if(!open)return
  const node=panel.current;if(!node)return
  const previous=document.activeElement as HTMLElement|null
  const triggerEl=trigger?.current??null
  const containsTrigger=(el:Element)=>!!triggerEl&&(el===triggerEl||el.contains(triggerEl))
  const background:HTMLElement[]=[]
  let branch:HTMLElement=node
  while(branch.parentElement&&branch.parentElement!==document.body){
   for(const sibling of Array.from(branch.parentElement.children)){
    if(sibling!==branch&&sibling instanceof HTMLElement&&!containsTrigger(sibling))background.push(sibling)
   }
   branch=branch.parentElement
  }
  const old=background.map(item=>item.inert)
  background.forEach(item=>{item.inert=true})
  node.focus()
  const keys=(e:KeyboardEvent)=>{
   if(e.key==='Escape'){e.preventDefault();close.current();return}
   if(e.key!=='Tab')return
   const items=Array.from(node.querySelectorAll<HTMLElement>('a[href],button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled)')).filter(item=>item.getClientRects().length>0)
   const first=items[0],last=items.at(-1)
   if(!first){e.preventDefault();node.focus()}
   else if(e.shiftKey&&(document.activeElement===first||document.activeElement===node)){e.preventDefault();last?.focus()}
   else if(!e.shiftKey&&(document.activeElement===last||document.activeElement===node)){e.preventDefault();first.focus()}
  }
  document.addEventListener('keydown',keys)
  return()=>{
   document.removeEventListener('keydown',keys)
   background.forEach((item,i)=>{item.inert=old[i]})
   const target=triggerEl?.isConnected?triggerEl:previous
   if(target?.isConnected)target.focus()
  }
 },[panel,open,trigger])
}
