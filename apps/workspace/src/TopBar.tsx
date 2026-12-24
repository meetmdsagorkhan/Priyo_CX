// Top navigation (layout redesign round 2, Dec 2026). The left vertical
// product rail is gone: this bar is now the product navigation — Priyo
// brand at the left, every module as an icon + text label, then a compact
// global-search trigger, Add, notifications, the module grid and the
// single account entry (the avatar).
//
// - Labels: every module shows its name next to its icon at desktop
//   widths. At <=1280px the secondary modules collapse to icons (still
//   labelled for assistive tech, still in the "More" menu with labels);
//   at <=1100px every module is icon-only in a horizontally scrollable
//   nav, so the bar never clips or overlaps — it scrolls instead.
// - Search is a compact trigger (icon + "Search" + /), not a wide bar;
//   "/" still opens the search palette, which keeps its own behaviour.
// - Settings vs profile: the old Preferences gear (SlidersHorizontal)
//   and the user chip both opened the same prefs panel. The gear is
//   removed; the avatar is the ONE account/preferences entry — its menu
//   holds Preferences, Setup, Administration, Support widget (managers)
//   and Source and notices.
// - The top bar can no longer be hidden: it carries all navigation, so
//   hiding it would strand the user with no way to move between modules.
//   The old hidden-strip branch and its persistence key are deleted.
import AgentStatusMenu from './AgentStatusMenu'
import BrowserNotifier from './BrowserNotifier'
import {subscribeLiveDesk} from './liveDesk'
import {useEffect,useState} from 'react'
import {Bell,BookOpen,ChartNoAxesCombined,ChevronDown,ClipboardList,FileText,Inbox,LayoutDashboard,LayoutGrid,MessagesSquare,Plus,Search,Settings,Share2,Store,Users,Layers} from 'lucide-react'
import {api} from './types'
import type {User} from './types'
import GlobalSearch from './GlobalSearch'
import NotificationsCentre from './NotificationsCentre'
import PreferencesPanel from './PreferencesPanel'
import AppLauncher from './AppLauncher'
import {QUICK_ADD_ACTIONS,getAppearance} from './hqTypes'
import {initials,shortcutLabel} from './deskTypes'

type Panel='search'|'quick'|'bell'|'prefs'|'apps'|'account'|'navmore'|null

type NavItem={key:string;label:string;href:string;icon:React.ReactNode;secondary?:boolean;badge?:number;preview?:boolean}

// Fixed bar (D24): primary modules are always in the bar in the same
// order; secondary modules never insert into the bar — they live,
// labelled, in the one "More" menu at every width, so visiting a module
// never shifts or clips the others. Preview modules are labelled in
// that menu (D21).
const NAV_ITEMS:(notifCount:number)=>NavItem[]=(notifCount)=>[
 {key:'tickets',label:'Tickets',href:'#tickets',icon:<Inbox size={17}/>},
 {key:'customers',label:'Customers',href:'#customers',icon:<Users size={17}/>},
 {key:'knowledge',label:'Knowledge',href:'#knowledge',icon:<BookOpen size={17}/>},
 {key:'reports',label:'Reports',href:'#reports',icon:<ChartNoAxesCombined size={17}/>},
 {key:'hq',label:'Headquarters',href:'#hq',icon:<LayoutDashboard size={17}/>,secondary:true},
 {key:'feeds',label:'Team Feeds',href:'#feeds',icon:<MessagesSquare size={17}/>,secondary:true},
 {key:'contracts',label:'Contracts',href:'#contracts',icon:<FileText size={17}/>,secondary:true},
 {key:'social',label:'Social',href:'#social',icon:<Share2 size={17}/>,secondary:true,preview:true},
 {key:'activities',label:'Activities',href:'#activities',icon:<ClipboardList size={17}/>,secondary:true},
 {key:'marketplace',label:'Marketplace',href:'#marketplace',icon:<Store size={17}/>,secondary:true,preview:true},
 {key:'operations',label:'Operations',href:'#operations/incidents',icon:<Layers size={17}/>},
 {key:'setup',label:'Setup',href:'#setup',icon:<Settings size={17}/>},
 {key:'action-items',label:'Action items',href:'#operations/notifications',icon:<Bell size={17}/>,secondary:true,badge:notifCount>0?notifCount:undefined},
]

const ADMIN_SHORTCUTS=[
 {label:'Team & access',hint:'Agents, teams, roles, profiles',href:'#setup/people/agents'},
 {label:'SLA policies',hint:'First-response and resolution targets',href:'#operations/sla'},
 {label:'Routing rules',hint:'Keyword, skill and capacity routing',href:'#operations/routing'},
 {label:'Macros',hint:'One-click ticket actions',href:'#operations/macros'},
 {label:'Automation',hint:'Workflows, assignment and schedules',href:'#operations/automation'},
]

function isActive(item:NavItem,section:string,actionItems:boolean){
 if(item.key==='action-items')return actionItems
 if(item.key==='operations')return section==='operations'&&!actionItems
 return section===item.key
}

export default function TopBar({user,preview,localSignIn=false,section,actionItems,notifCount}:{user:User;preview:boolean;localSignIn?:boolean;section:string;actionItems:boolean;notifCount:number}){
 const [panel,setPanel]=useState<Panel>(null);const [unread,setUnread]=useState(0)
 /* Dark-mode round (DARK-SPEC.md §3.5): the server preference is the
    source of truth; loading it applies the real theme and reconciles
    (overwrites) the first-paint cache. The OS-change listener is owned
    by the theme module and installed by applyPreferences. */
 useEffect(()=>{void getAppearance().catch(()=>{})},[])
 useEffect(()=>{let cancelled=false;async function count(){try{const data=await api<{unread_count:number}>('/hq/notifications/centre');if(!cancelled)setUnread(data.unread_count)}catch{}}void count();const timer=setInterval(()=>void count(),60000);const onHash=()=>void count();window.addEventListener('hashchange',onHash);const stopLive=subscribeLiveDesk({notification:()=>void count()});return()=>{cancelled=true;clearInterval(timer);stopLive();window.removeEventListener('hashchange',onHash)}},[])
 useEffect(()=>{
  const onKey=(e:KeyboardEvent)=>{
   const target=e.target as HTMLElement|null
   const typing=target&&(target.tagName==='INPUT'||target.tagName==='TEXTAREA'||target.isContentEditable)
   if(e.key==='Escape'){setPanel(null);return}
   // Ctrl+K / Cmd+K opens the command palette from anywhere, even while typing.
   if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();setPanel(p=>p==='search'?null:'search');return}
   if(typing)return
   if(e.key==='/'){e.preventDefault();setPanel('search');return}
   if(panel==='quick'){
    const action=QUICK_ADD_ACTIONS.find(a=>a.shortcut.toLowerCase()===e.key.toLowerCase())
    if(action){e.preventDefault();setPanel(null);location.hash=action.href}
   }
  }
  window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey)
 },[panel])
 // Any panel closes when the screen changes (back button, a link elsewhere, a shortcut); the small menus also close on a
 // click outside them (the dialogs have their own close buttons).
 useEffect(()=>{
  const onHash=()=>setPanel(null)
  const onPointer=(e:PointerEvent)=>{const target=e.target as HTMLElement|null;if(target&&!target.closest('.hq-menu-wrap,.hq-menu,[role=dialog]'))setPanel(p=>p==='quick'||p==='account'||p==='navmore'?null:p)}
  window.addEventListener('hashchange',onHash);document.addEventListener('pointerdown',onPointer)
  return()=>{window.removeEventListener('hashchange',onHash);document.removeEventListener('pointerdown',onPointer)}
 },[])
 const toggle=(next:Panel)=>setPanel(current=>current===next?null:next)
 const items=NAV_ITEMS(notifCount)
 const secondary=items.filter(i=>i.secondary)
 const panels=<>
  {panel==='search'&&<GlobalSearch open onClose={()=>setPanel(null)}/>}
  {panel==='bell'&&<NotificationsCentre open onClose={()=>setPanel(null)} onCount={setUnread}/>}
  {panel==='prefs'&&<PreferencesPanel open onClose={()=>setPanel(null)} user={user} localSignIn={localSignIn}/>}
  {panel==='apps'&&<AppLauncher open onClose={()=>setPanel(null)} user={user} preview={preview} localSignIn={localSignIn}/>}
 </>
 return <>
  <div className="hq-topbar" role="navigation" aria-label="Product navigation and workspace utilities">
   <a className="topnav-brand" href="#tickets" aria-label="Priyo Helpdesk home" title="Priyo Helpdesk home"><span className="topnav-brand-mark" aria-hidden="true">P</span><span className="topnav-brand-text">Priyo <b>Helpdesk</b></span></a>
   <nav className="topnav-nav" aria-label="Modules">
    {items.filter(item=>!item.secondary).map(item=><a key={item.key} href={item.href} className={'topnav-link'+(item.secondary?' topnav-secondary':'')+(isActive(item,section,actionItems)?' active':'')} aria-current={isActive(item,section,actionItems)?'page':undefined} aria-label={item.badge?`${item.label} (${item.badge} awaiting)`:item.label} title={item.label}>{item.icon}<span>{item.label}</span>{item.badge!==undefined&&<span className="topnav-badge" aria-hidden="true">{item.badge>99?'99+':item.badge}</span>}</a>)}
   </nav>
   <div className="hq-menu-wrap topnav-more-nav"><button type="button" className={'desk-secondary topnav-more-button'+(secondary.some(item=>isActive(item,section,actionItems))?' active':'')} onClick={()=>toggle('navmore')} aria-expanded={panel==='navmore'} aria-haspopup="menu" aria-label="More modules and admin shortcuts"><span>More</span><ChevronDown size={14}/></button>
    {panel==='navmore'&&<div className="hq-menu" role="menu" aria-label="More modules and admin shortcuts">
     <div className="topnav-more-links" role="group" aria-label="More modules">{secondary.map(item=><a key={item.key} role="menuitem" href={item.href} aria-current={isActive(item,section,actionItems)?'page':undefined} onClick={()=>setPanel(null)}>{item.icon}<span><strong>{item.label}{item.preview?<span className="cx-preview-badge">Preview — not live</span>:null}</strong><small>{item.badge?`${item.badge} awaiting`:item.preview?'Not connected to a live service yet':''}</small></span></a>)}</div>
     <div className="topnav-menu-section" role="group" aria-label="All modules"><button type="button" role="menuitem" onClick={()=>setPanel('apps')}>All Priyo Helpdesk modules</button></div>
     <div className="topnav-menu-section" role="group" aria-label="Admin shortcuts"><strong>Admin shortcuts</strong>{ADMIN_SHORTCUTS.map(link=><a key={link.href} role="menuitem" href={link.href} onClick={()=>setPanel(null)}><span><strong>{link.label}</strong><small>{link.hint}</small></span></a>)}</div>
    </div>}
   </div>
   <button type="button" className="hq-search-trigger" onClick={()=>toggle('search')} aria-label="Search everything" aria-keyshortcuts="Control+K Meta+K /" title={`Search and commands (${shortcutLabel('K')})`}><Search size={16}/><span>Search</span><kbd>{shortcutLabel('K')}</kbd></button>
   <div className="hq-topbar-actions">
    <div className="hq-menu-wrap hq-topbar-add"><button type="button" className="desk-primary" onClick={()=>toggle('quick')} aria-expanded={panel==='quick'} aria-haspopup="menu" aria-label="Add"><Plus size={16}/><span className="hq-add-label">Add</span></button>
     {panel==='quick'&&<div className="hq-menu" role="menu" aria-label="Quick add">{QUICK_ADD_ACTIONS.map(action=><a key={action.key} role="menuitem" href={action.href} onClick={()=>setPanel(null)}><span><strong>{action.label}</strong><small>{action.hint}</small></span><kbd>{action.shortcut}</kbd></a>)}</div>}
    </div>
    <button type="button" className="hq-icon-button" onClick={()=>toggle('bell')} aria-label={unread>0?`Notifications (${unread} unread)`:'Notifications'} title="Notifications" aria-expanded={panel==='bell'}><Bell size={18}/>{unread>0&&<span className="hq-badge">{unread>99?'99+':unread}</span>}</button>
    <button type="button" className="hq-icon-button hq-topbar-apps" onClick={()=>toggle('apps')} aria-label="All Priyo Helpdesk modules" title="All Priyo Helpdesk modules" aria-expanded={panel==='apps'}><LayoutGrid size={18}/></button>
    {localSignIn&&!preview?<><AgentStatusMenu/><BrowserNotifier/></>:null}
    <div className="hq-menu-wrap"><button type="button" className="hq-user-chip" onClick={()=>toggle('account')} aria-label="Account and preferences" aria-expanded={panel==='account'} aria-haspopup="menu" title={user.name}>{initials(user.name)}</button>
     {panel==='account'&&<div className="hq-menu hq-account-menu" role="menu" aria-label="Account and preferences">
      <div className="hq-menu-head"><strong>{user.name}</strong><span>{user.manager?'Supervisor':'Agent'}</span></div>
      <button type="button" role="menuitem" onClick={()=>setPanel('prefs')}>Preferences</button>
      <a role="menuitem" href="#setup" onClick={()=>setPanel(null)}>Setup</a>
      {!preview&&!localSignIn&&<a role="menuitem" href="/#manage" onClick={()=>setPanel(null)}>Administration</a>}
      {user.manager&&<a role="menuitem" href="#widget-admin" onClick={()=>setPanel(null)}>Support widget</a>}
      <a role="menuitem" href="#notices" onClick={()=>setPanel(null)}>Source and notices</a>
      {localSignIn&&<button type="button" role="menuitem" className="hq-menu-signout" onClick={()=>{setPanel(null);void api('/auth/logout','POST',{}).catch(()=>undefined).finally(()=>location.reload())}}>Sign out</button>}
     </div>}
    </div>
   </div>
  </div>
  {panels}
 </>
}
