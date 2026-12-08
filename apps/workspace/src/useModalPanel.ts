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
 * panel's ancestors are skipped when they contain (or are) any trigger
 * element that owns the panel, so every owning toggle stays usable
 * while the drawer is open. A drawer can have more than one owner —
 * the views drawer is opened by the queue-header "Views" button and
 * by the product-rail toggle — so the trigger is one ref or a list of
 * refs. Focus is trapped inside the panel plus its triggers (a
 * keyboard user can Tab to the toggle that opened the drawer and
 * close it from there), Escape closes, and focus returns to the
 * trigger that opened the panel (or the previously focused element).
 * In-flow panels must not use this hook at all — no focus trap, no inert.
 */
export default function useModalPanel(
  panel:RefObject<HTMLElement|null>,
  open:boolean,
  onClose:()=>void,
  trigger?:RefObject<HTMLElement|null>|RefObject<HTMLElement|null>[],
){
 const close=useRef(onClose);close.current=onClose
 useEffect(()=>{
  if(!open)return
  const node=panel.current;if(!node)return
  const previous=document.activeElement as HTMLElement|null
  const triggers=(Array.isArray(trigger)?trigger:[trigger]).map(ref=>ref?.current??null).filter((el):el is HTMLElement=>!!el)
  /* The trigger that opened the panel: the one that had focus when it
     opened. Focus returns to it on close; if none had focus, the
     first trigger owns the return. */
  const opener=triggers.find(el=>el===document.activeElement)??triggers[0]??null
  const containsTrigger=(el:Element)=>triggers.some(t=>el===t||el.contains(t))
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
  const focusables=()=>{
   const inside=Array.from(node.querySelectorAll<HTMLElement>('a[href],button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled)')).filter(item=>item.getClientRects().length>0)
   /* Triggers are part of the cycle, ahead of the panel's own items:
      a keyboard user must be able to reach the toggle that opened
      the drawer and close it from there. */
   const liveTriggers=triggers.filter(item=>item.isConnected&&item.getClientRects().length>0)
   return [...liveTriggers,...inside]
  }
  const keys=(e:KeyboardEvent)=>{
   if(e.key==='Escape'){e.preventDefault();close.current();return}
   if(e.key!=='Tab')return
   const items=focusables()
   const first=items[0],last=items.at(-1)
   if(!first){e.preventDefault();node.focus()}
   else if(e.shiftKey&&(document.activeElement===first||document.activeElement===node)){e.preventDefault();last?.focus()}
   else if(!e.shiftKey&&(document.activeElement===last||document.activeElement===node)){e.preventDefault();first.focus()}
  }
  document.addEventListener('keydown',keys)
  return()=>{
   document.removeEventListener('keydown',keys)
   background.forEach((item,i)=>{item.inert=old[i]})
   /* Return focus to the trigger that opened the panel; if it is not
      visible any more (the queue toggle hides at 390px with a ticket
      open), fall back to the first visible trigger, then to whatever
      had focus before the panel opened. */
   const visibleTriggers=triggers.filter(item=>item.isConnected&&item.getClientRects().length>0)
   const target=(opener?.isConnected&&opener.getClientRects().length>0)?opener:visibleTriggers[0]??previous
   if(target?.isConnected)target.focus()
  }
 },[panel,open,trigger])
}
