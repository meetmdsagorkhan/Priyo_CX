// Round 2.8 — browser pop-ups for new bell notifications while Priyo is open but not in front.
// Learns about new items from the live connection (liveDesk) and a slow fallback poll; shows nothing until the
// agent allowed notifications in Setup › Personal › Notifications. Each pop-up carries the notification id as its
// tag, so two open tabs show it once.
import {useEffect,useRef} from 'react'
import {api} from './types'
import {subscribeLiveDesk} from './liveDesk'
import {PREFS_PATH,browserPermission,popUps,wantedKinds} from './notificationPrefs'
import type {BellItem,PrefsResponse} from './notificationPrefs'

const FALLBACK_MS=120000

export default function BrowserNotifier(){
 const seen=useRef<Set<string>|null>(null)
 useEffect(()=>{
  let stopped=false;let wanted=new Set<string>()
  const loadPrefs=()=>api<PrefsResponse>(PREFS_PATH).then(r=>{wanted=wantedKinds(r.kinds)}).catch(()=>{})
  async function check(){
   if(stopped||browserPermission()!=='granted')return
   let items:BellItem[]
   try{items=(await api<{items:BellItem[]}>('/desk/notifications')).items||[]}catch{return}
   if(stopped)return
   if(seen.current===null){seen.current=new Set(items.map(i=>i.id));return} // what was there before this tab opened is not news
   const inFront=!document.hidden&&document.hasFocus()
   for(const item of popUps(items,seen.current,wanted,inFront)){
    try{const n=new Notification(item.title,{body:'Priyo Helpdesk',tag:item.id});n.onclick=()=>{window.focus();window.location.hash=item.href;n.close()}}catch{/* blocked by the browser */}
   }
   for(const item of items)seen.current.add(item.id)
  }
  void loadPrefs().then(check)
  const stopLive=subscribeLiveDesk({notification:()=>void check()})
  const timer=window.setInterval(()=>void check(),FALLBACK_MS)
  const onPrefs=()=>void loadPrefs()
  window.addEventListener('priyo:notification-prefs',onPrefs)
  return()=>{stopped=true;stopLive();clearInterval(timer);window.removeEventListener('priyo:notification-prefs',onPrefs)}
 },[])
 return null
}
