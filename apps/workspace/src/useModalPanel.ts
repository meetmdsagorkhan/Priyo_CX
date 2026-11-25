import {useEffect,useRef} from 'react'
import type {RefObject} from 'react'
export default function useModalPanel(panel:RefObject<HTMLElement|null>,open:boolean,onClose:()=>void){
 const close=useRef(onClose);close.current=onClose
 useEffect(()=>{if(!open)return;const node=panel.current;if(!node)return;const previous=document.activeElement as HTMLElement|null
  const background:HTMLElement[]=[];let branch:HTMLElement=node
  while(branch.parentElement&&branch.parentElement!==document.body){for(const sibling of Array.from(branch.parentElement.children)){if(sibling!==branch&&sibling instanceof HTMLElement)background.push(sibling)}branch=branch.parentElement}
  const old=background.map(item=>item.inert);background.forEach(item=>{item.inert=true});node.focus()
  const keys=(e:KeyboardEvent)=>{if(e.key==='Escape'){e.preventDefault();close.current();return}if(e.key!=='Tab')return;const items=Array.from(node.querySelectorAll<HTMLElement>('a[href],button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled)')).filter(item=>item.getClientRects().length>0);const first=items[0],last=items.at(-1);if(!first){e.preventDefault();node.focus()}else if(e.shiftKey&&(document.activeElement===first||document.activeElement===node)){e.preventDefault();last?.focus()}else if(!e.shiftKey&&(document.activeElement===last||document.activeElement===node)){e.preventDefault();first.focus()}}
  document.addEventListener('keydown',keys);return()=>{document.removeEventListener('keydown',keys);background.forEach((item,i)=>{item.inert=old[i]});if(previous?.isConnected)previous.focus()}
 },[panel,open])
}
