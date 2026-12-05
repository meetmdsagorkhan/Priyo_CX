// Top bar (Zoho rebuild, increment 17). A slim utility strip mounted at
// the top of the desk stage at push time (see README / PUSH-WIRING.md):
// global search, quick-add, notifications, preferences, app launcher.
//
// It is deliberately NOT a navigation bar. The product rail keeps module
// navigation and the evergreen inbox layout is untouched — this strip
// carries only the utilities that today have no home anywhere: search
// across modules, one-tap creation, the notification panel, display
// preferences and the module directory.
//
// UI fix (D4/D14): the strip is sticky inside the desk stage so a scroll
// of the stage (e.g. InboxNavigation's scrollIntoView on the active
// channel) can never slide it off-screen; hiding it is reversible — the
// "Show top bar" strip stays pinned too, keeps search and notifications
// one tap away, and the hidden/shown choice is persisted in localStorage
// so it survives remounts and navigation. On a phone the lower-priority
// actions collapse behind a More menu instead of running past the
// viewport edge.
import {useEffect,useState} from 'react'
import {Bell,LayoutGrid,MoreHorizontal,Plus,Search,Settings,SlidersHorizontal} from 'lucide-react'
import {api} from './types'
import type {User} from './types'
import GlobalSearch from './GlobalSearch'
import NotificationsCentre from './NotificationsCentre'
import PreferencesPanel from './PreferencesPanel'
import AppLauncher from './AppLauncher'
import {QUICK_ADD_ACTIONS,applyPreferences,DEFAULT_PREFERENCES} from './hqTypes'
import type {HqPreferences} from './hqTypes'

type Panel='search'|'quick'|'bell'|'prefs'|'apps'|'more'|null

export const TOPBAR_HIDDEN_KEY='priyo-cx:topbar-hidden'

function readHiddenPreference():boolean{
 try{return window.localStorage.getItem(TOPBAR_HIDDEN_KEY)==='1'}catch{return false}
}

export default function TopBar({user,preview}:{user:User;preview:boolean}){
 const [panel,setPanel]=useState<Panel>(null);const [unread,setUnread]=useState(0);const [hidden,setHiddenState]=useState<boolean>(readHiddenPreference)
 const setHidden=(next:boolean)=>{try{window.localStorage.setItem(TOPBAR_HIDDEN_KEY,next?'1':'0')}catch{}setHiddenState(next)}
 const showTopBar=()=>{setHidden(false)}
 const hideTopBar=()=>{setPanel(null);setHidden(true)}
 useEffect(()=>{void api<HqPreferences>('/hq/preferences').then(data=>applyPreferences({...DEFAULT_PREFERENCES,...data})).catch(()=>{})},[])
 useEffect(()=>{let cancelled=false;async function count(){try{const data=await api<{unread_count:number}>('/hq/notifications/centre');if(!cancelled)setUnread(data.unread_count)}catch{}}void count();const timer=setInterval(()=>void count(),60000);const onHash=()=>void count();window.addEventListener('hashchange',onHash);return()=>{cancelled=true;clearInterval(timer);window.removeEventListener('hashchange',onHash)}},[])
 useEffect(()=>{
  const onKey=(e:KeyboardEvent)=>{
   const target=e.target as HTMLElement|null
   const typing=target&&(target.tagName==='INPUT'||target.tagName==='TEXTAREA'||target.isContentEditable)
   if(e.key==='Escape'){setPanel(null);return}
   if(typing)return
   if(e.key==='/'){e.preventDefault();setPanel('search');return}
   if(panel==='quick'){
    const action=QUICK_ADD_ACTIONS.find(a=>a.shortcut.toLowerCase()===e.key.toLowerCase())
    if(action){e.preventDefault();setPanel(null);location.hash=action.href}
   }
  }
  window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey)
 },[panel])
 const toggle=(next:Panel)=>setPanel(current=>current===next?null:next)
 const panels=<>
  {panel==='search'&&<GlobalSearch open onClose={()=>setPanel(null)}/>}
  {panel==='bell'&&<NotificationsCentre open onClose={()=>setPanel(null)} onCount={setUnread}/>}
  {panel==='prefs'&&<PreferencesPanel open onClose={()=>setPanel(null)} user={user}/>}
  {panel==='apps'&&<AppLauncher open onClose={()=>setPanel(null)} user={user} preview={preview}/>}
 </>
 if(hidden)return <>
  <div className="hq-topbar-hidden" role="region" aria-label="Top bar hidden">
   <button type="button" className="desk-secondary" onClick={showTopBar}>Show top bar</button>
   <span className="hq-topbar-hidden-note">Search and notifications stay here while the bar is hidden.</span>
   <div className="hq-topbar-actions">
    <button type="button" className="hq-icon-button" onClick={()=>toggle('search')} aria-label="Search everything" aria-expanded={panel==='search'}><Search size={16}/></button>
    <button type="button" className="hq-icon-button" onClick={()=>toggle('bell')} aria-label={unread>0?`Notifications (${unread} unread)`:'Notifications'} aria-expanded={panel==='bell'}><Bell size={18}/>{unread>0&&<span className="hq-badge">{unread>99?'99+':unread}</span>}</button>
   </div>
  </div>
  {panels}
 </>
 return <>
  <div className="hq-topbar" role="region" aria-label="Workspace utilities">
  <button type="button" className="hq-search-trigger" onClick={()=>toggle('search')} aria-label="Search everything"><Search size={16}/><span>Search tickets, customers, articles…</span><kbd>/</kbd></button>
  <div className="hq-topbar-actions">
   <div className="hq-menu-wrap hq-topbar-add"><button type="button" className="desk-primary" onClick={()=>toggle('quick')} aria-expanded={panel==='quick'} aria-haspopup="menu"><Plus size={16}/>Add</button>
    {panel==='quick'&&<div className="hq-menu" role="menu" aria-label="Quick add">{QUICK_ADD_ACTIONS.map(action=><a key={action.key} role="menuitem" href={action.href} onClick={()=>setPanel(null)}><span><strong>{action.label}</strong><small>{action.hint}</small></span><kbd>{action.shortcut}</kbd></a>)}</div>}
   </div>
   <button type="button" className="hq-icon-button" onClick={()=>toggle('bell')} aria-label={unread>0?`Notifications (${unread} unread)`:'Notifications'} aria-expanded={panel==='bell'}><Bell size={18}/>{unread>0&&<span className="hq-badge">{unread>99?'99+':unread}</span>}</button>
   <button type="button" className="hq-icon-button hq-topbar-prefs" onClick={()=>toggle('prefs')} aria-label="Preferences" aria-expanded={panel==='prefs'}><SlidersHorizontal size={18}/></button>
   <button type="button" className="hq-icon-button hq-topbar-apps" onClick={()=>toggle('apps')} aria-label="All Priyo CX modules" aria-expanded={panel==='apps'}><LayoutGrid size={18}/></button>
   <button type="button" className="hq-user-chip" onClick={()=>toggle('prefs')} aria-label="Your preferences" title={user.name}>{user.name.split(' ').map(n=>n[0]).slice(0,2).join('')}</button>
   <div className="hq-menu-wrap"><button type="button" className="hq-icon-button hq-topbar-more" onClick={()=>toggle('more')} aria-label="More top bar actions" aria-expanded={panel==='more'} aria-haspopup="menu"><MoreHorizontal size={18}/></button>
    {panel==='more'&&<div className="hq-menu" role="menu" aria-label="More top bar actions"><button type="button" role="menuitem" onClick={()=>{setPanel(null);toggle('prefs')}}>Preferences</button><button type="button" role="menuitem" onClick={()=>{setPanel(null);toggle('apps')}}>All Priyo CX modules</button><button type="button" role="menuitem" onClick={hideTopBar}>Hide top bar</button></div>}
   </div>
   <button type="button" className="hq-hide" onClick={hideTopBar} aria-label="Hide top bar"><Settings size={14}/></button>
  </div>
  </div>
  {panels}
 </>
}
