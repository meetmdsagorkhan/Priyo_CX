import {useEffect,useRef,useState} from 'react'
import {Bell,Inbox,Users,BookOpen,Layers,ChartNoAxesCombined,Settings,LayoutTemplate,PanelLeftClose,PanelLeftOpen,LoaderCircle,LifeBuoy,LogIn,LayoutDashboard,MessagesSquare,FileText,Share2,ClipboardList,Store} from 'lucide-react'
import {api,ApiError,setDisplayTimezone} from './types'
import type {User,Group} from './types'
import Operations from './Operations'
import TicketDesk from './TicketDesk'
import {legacyChatRedirect} from './ticketSources'
import Customers from './Customers'
import Knowledge from './Knowledge'
import Reports from './Reports'
import NewTicket from './NewTicket'
import CustomerPortal from './CustomerPortal'
import WidgetAdmin from './WidgetAdmin'
import SlaPoliciesAdmin from './SlaPoliciesAdmin'
import RoutingRulesAdmin from './RoutingRulesAdmin'
import MacrosAdmin from './MacrosAdmin'
import StaffCommunity from './StaffCommunity'
import TopBar from './TopBar'
import NoticesView, {rememberNoticesEntry} from './NoticesView'
import HqDashboard from './HqDashboard'
import TeamFeeds from './TeamFeeds'
import Contracts from './Contracts'
import Social from './Social'
import Activities from './Activities'
import SetupHome from './SetupHome'
import Marketplace from './Marketplace'
import Automation from './Automation'
import {parseOperationHash} from './operationsRouting'
import './design-system.css'
export type SidebarState='expanded'|'rail'|'hidden'
export const SIDEBAR_STATE_KEY='priyo-cx:sidebar-state:'
function sidebarDefault():SidebarState{
 try{
  if(window.matchMedia('(max-width:767px)').matches)return 'hidden'
  if(window.matchMedia('(max-width:1279px)').matches)return 'rail'
 }catch{}
 return 'expanded'
}
function readSidebarState(userId:number):SidebarState{
 try{
  const v=window.localStorage.getItem(SIDEBAR_STATE_KEY+userId)
  if(v==='expanded'||v==='rail'||v==='hidden')return v
 }catch{}
 return sidebarDefault()
}
function current(){return location.hash==='#widget-admin'?'widget-admin':location.hash.startsWith('#knowledge')?'knowledge':location.hash.startsWith('#reports')?'reports':location.hash.startsWith('#hq')?'hq':location.hash.startsWith('#feeds')?'feeds':location.hash.startsWith('#contracts')?'contracts':location.hash.startsWith('#social')?'social':location.hash.startsWith('#activities')?'activities':location.hash.startsWith('#setup')?'setup':location.hash.startsWith('#marketplace')?'marketplace':(location.hash.startsWith('#operations')||location.hash.startsWith('#community'))?'operations':location.hash.startsWith('#customers')?'customers':'tickets'}
function AgentApp(){
 const [route,setRoute]=useState(location.hash);const [deskVisit,setDeskVisit]=useState(0);const section=current();const [user,setUser]=useState<User|null>(null);const [groups,setGroups]=useState<Group[]>([]);const [preview,setPreview]=useState(false);const [loading,setLoading]=useState(true);const [error,setError]=useState('');const [menu,setMenu]=useState(false);const [sidebar,setSidebar]=useState<SidebarState>('expanded');const [sidebarReady,setSidebarReady]=useState(false);const [narrow,setNarrow]=useState(()=>matchMedia('(max-width:1100px)').matches);const [notifCount,setNotifCount]=useState(0);const prevHash=useRef(location.hash);const railToggleRef=useRef<HTMLButtonElement>(null)
 const opSub=parseOperationHash(route)
 useEffect(()=>{if(user){setSidebar(readSidebarState(user.id));setSidebarReady(true)}},[user])
 useEffect(()=>{const media=matchMedia('(max-width:1100px)');const changed=()=>{setNarrow(media.matches);setMenu(false)};media.addEventListener('change',changed);return()=>media.removeEventListener('change',changed)},[])
 function persistSidebar(next:SidebarState){setSidebar(next);if(user){try{window.localStorage.setItem(SIDEBAR_STATE_KEY+user.id,next)}catch{}}}
 function cycleSidebar(){persistSidebar(sidebar==='expanded'?'rail':sidebar==='rail'?'hidden':'expanded')}
 // Ctrl/Cmd+[ toggles Expanded <-> Icon rail only; it never hides the
 // pane, so the shortcut can never strand the user with no restore path.
 useEffect(()=>{const onKey=(e:KeyboardEvent)=>{if(!(e.metaKey||e.ctrlKey)||e.key!=='[')return;const t=e.target as HTMLElement|null;if(t&&(t.tagName==='INPUT'||t.tagName==='TEXTAREA'||t.isContentEditable))return;if(section!=='tickets')return;e.preventDefault();persistSidebar(sidebar==='expanded'?'rail':sidebar==='rail'?'expanded':'rail')};window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey)},[sidebar,section,user])
 async function refreshNotifications(){try{const res=await api<{count:number}>('/desk/notifications');setNotifCount(res.count)}catch{}}
 async function connect(){setLoading(true);setError('');try{const me=await api<User>('/me');setDisplayTimezone(me.timezone);setUser(me);setGroups(await api<Group[]>('/groups'));void refreshNotifications()}catch(e){if(e instanceof ApiError&&e.status===403){try{await api('/portal/me');location.hash='portal';return}catch{}}if(!(e instanceof ApiError&&e.status===401))setError((e as Error).message)}finally{setLoading(false)}}
 useEffect(()=>{const legacy=legacyChatRedirect(location.hash);if(legacy)location.hash=legacy;void api<{preview:boolean}>('/status').then(s=>setPreview(s.preview));void connect();const change=()=>{const legacy=legacyChatRedirect(location.hash);if(legacy){location.hash=legacy;return}if(location.hash.split('?')[0]==='#notices')rememberNoticesEntry(prevHash.current);prevHash.current=location.hash;setRoute(location.hash);setMenu(false);void refreshNotifications()};const syncCount=(e:Event)=>{const count=(e as CustomEvent<number>).detail;if(typeof count==='number')setNotifCount(count)};window.addEventListener('hashchange',change);window.addEventListener('priyo:notifications-count',syncCount);return()=>{window.removeEventListener('hashchange',change);window.removeEventListener('priyo:notifications-count',syncCount)}},[])
 async function login(){try{await api('/preview/session','POST',{});await connect()}catch(e){setError((e as Error).message)}}
 if(!user)return<div className="desk-signin"><div className="desk-wordmark"><span>P</span>Priyo <b>CX</b></div><section><span className="signin-icon"><Inbox size={28}/></span><h1>Your team’s support desk.</h1><p>Every conversation, customer, and next step in one workspace.</p>{loading?<p role="status"><LoaderCircle className="spin" size={18}/>Checking your support session…</p>:preview?<><p className="desk-sample">Local preview · synthetic customers and conversations</p><button onClick={()=>void login()} className="desk-primary"><LogIn size={16}/>Open sample workspace</button></>:<a href="/" className="desk-primary">Sign in to Priyo CX</a>}{error&&<p className="desk-error" role="alert">{error}</p>}</section></div>
 return<div className={'desk-shell '+(menu?'desk-menu-open':'')+' desk-sidebar-'+sidebar}>

  <a className="skip-workspace" href="#workspace-main" onClick={e=>{e.preventDefault();document.getElementById('workspace-main')?.focus()}}>Skip to workspace</a><nav className="desk-rail" aria-label="Product navigation"><a className="rail-brand" href="#tickets" aria-label="Priyo CX home">P<span/></a>{section==='tickets'&&route.split('?')[0]!=='#tickets/new'&&<button ref={railToggleRef} className="rail-sidebar-toggle" onClick={()=>{if(narrow)setMenu(v=>!v);else cycleSidebar()}} aria-label={narrow?(menu?'Hide ticket views':'Show ticket views'):sidebar==='expanded'?'Collapse ticket views':sidebar==='rail'?'Hide ticket views':'Show ticket views'} title={narrow?'Ticket views':sidebar==='expanded'?'Collapse ticket views (Ctrl/⌘+[)':sidebar==='rail'?'Hide ticket views (Ctrl/⌘+[)':'Show ticket views (Ctrl/⌘+[)'} aria-controls="ticket-views" aria-expanded={narrow?menu:sidebar==='expanded'}>{sidebar==='expanded'&&!narrow?<PanelLeftClose size={19}/>:<PanelLeftOpen size={19}/>}</button>}<a onClick={()=>setDeskVisit(n=>n+1)} className={section==='tickets'?'active':''} aria-current={section==='tickets'?'page':undefined} href="#tickets" title="Tickets" aria-label="Tickets"><Inbox size={20}/><span className="rail-tooltip">Tickets</span></a><a className={section==='customers'?'active':''} aria-current={section==='customers'?'page':undefined} href="#customers" title="Customers" aria-label="Customers"><Users size={20}/><span className="rail-tooltip">Customers</span></a><a className={section==='knowledge'?'active':''} aria-current={section==='knowledge'?'page':undefined} href="#knowledge" title="Knowledge" aria-label="Knowledge"><BookOpen size={20}/><span className="rail-tooltip">Knowledge</span></a><a className={section==='reports'?'active':''} aria-current={section==='reports'?'page':undefined} href="#reports" title="Reports" aria-label="Reports"><ChartNoAxesCombined size={20}/><span className="rail-tooltip">Reports</span></a><a className={section==='hq'?'active':''} aria-current={section==='hq'?'page':undefined} href="#hq" title="Headquarters" aria-label="Headquarters"><LayoutDashboard size={20}/><span className="rail-tooltip">Headquarters</span></a><a className={section==='feeds'?'active':''} aria-current={section==='feeds'?'page':undefined} href="#feeds" title="Team Feeds" aria-label="Team Feeds"><MessagesSquare size={20}/><span className="rail-tooltip">Team Feeds</span></a><a className={section==='contracts'?'active':''} aria-current={section==='contracts'?'page':undefined} href="#contracts" title="Contracts" aria-label="Contracts"><FileText size={20}/><span className="rail-tooltip">Contracts</span></a><a className={section==='social'?'active':''} aria-current={section==='social'?'page':undefined} href="#social" title="Social" aria-label="Social"><Share2 size={20}/><span className="rail-tooltip">Social</span></a><a className={section==='activities'?'active':''} aria-current={section==='activities'?'page':undefined} href="#activities" title="Activities" aria-label="Activities"><ClipboardList size={20}/><span className="rail-tooltip">Activities</span></a><a className={section==='marketplace'?'active':''} aria-current={section==='marketplace'?'page':undefined} href="#marketplace" title="Marketplace" aria-label="Marketplace"><Store size={20}/><span className="rail-tooltip">Marketplace</span></a><a className={section==='setup'?'active':''} aria-current={section==='setup'?'page':undefined} href="#setup" title="Setup" aria-label="Setup"><Settings size={20}/><span className="rail-tooltip">Setup</span></a><a className={section==='operations'&&opSub.subview!=='notifications'?'active':''} aria-current={section==='operations'&&opSub.subview!=='notifications'?'page':undefined} href="#operations/incidents" title="Operations" aria-label="Operations"><Layers size={20}/><span className="rail-tooltip">Operations</span></a><a className={section==='operations'&&opSub.subview==='notifications'?'active':''} aria-current={section==='operations'&&opSub.subview==='notifications'?'page':undefined} href="#operations/notifications" title={notifCount>0?`Action items (${notifCount})`:'Action items'} aria-label={notifCount>0?`Action items (${notifCount} awaiting)`:'Action items'}><Bell size={20}/><span className="rail-tooltip">Action items{notifCount>0?` (${notifCount})`:''}</span></a><div className="rail-bottom">{user.manager&&<a href="#widget-admin" className={section==='widget-admin'?'active':''} aria-current={section==='widget-admin'?'page':undefined} title="Support widget" aria-label="Support widget"><LayoutTemplate size={19}/></a>}<span className="rail-user" title={user.name} aria-label={user.name}>{user.name.split(' ').map(n=>n[0]).slice(0,2).join('')}</span>{!preview&&<a href="/#manage" title="Administration" aria-label="Administration"><Settings size={19}/></a>}<a href="#notices" title="Source and notices" aria-label="Source and notices"><LifeBuoy size={19}/></a></div></nav>
  <div className="desk-stage" id="workspace-main" tabIndex={-1}><TopBar user={user} preview={preview}/>{route.split('?')[0]==='#notices'?<NoticesView/>:section==='tickets'?route.split('?')[0]==='#tickets/new'?<NewTicket user={user} groups={groups.filter(g=>g.can_write!==false)} preview={preview}/>:<TicketDesk key={deskVisit} user={user} groups={groups} preview={preview} navigationOpen={narrow&&menu} onToggleNavigation={()=>setMenu(v=>!v)} onCloseNavigation={()=>setMenu(false)} sidebarState={sidebarReady?sidebar:sidebarDefault()} railToggleRef={railToggleRef}/>:section==='customers'?<Customers user={user} canCreate={groups.some(g=>g.can_write!==false)}/>:section==='knowledge'?<Knowledge user={user} groups={groups}/>:section==='reports'?<Reports preview={preview}/>:section==='hq'?<HqDashboard user={user} groups={groups}/>:section==='feeds'?<TeamFeeds user={user} groups={groups}/>:section==='contracts'?<Contracts user={user} groups={groups}/>:section==='social'?<Social user={user} groups={groups} preview={preview}/>:section==='activities'?<Activities user={user} groups={groups}/>:section==='marketplace'?<Marketplace user={user} preview={preview}/>:section==='setup'?<SetupHome user={user} groups={groups}/>:section==='widget-admin'?<WidgetAdmin/>:<div className="desk-operations"><div className="desk-module-heading"><Layers size={18}/><strong>Support operations</strong><span>Tools for the work behind the conversation</span></div><nav className="desk-operation-nav" aria-label="Operations modules">{[['incidents','Incidents'],['approvals','Approvals'],['forms','Forms'],['guides','Guides'],['reviews','Quality reviews'],['shifts','Coverage'],['sla','SLA policies'],['routing','Routing rules'],['macros','Macros'],['automation','Automation'],['community','Community Q&A'],['notifications',notifCount>0?`Action items (${notifCount})`:'Action items']].map(([key,title])=><a className={opSub.subview===key?'selected':''} aria-current={opSub.subview===key?'page':undefined} href={'#operations/'+key} key={key}>{title}</a>)}</nav>{opSub.subview==='sla'?<SlaPoliciesAdmin user={user} groups={groups}/>:opSub.subview==='routing'?<RoutingRulesAdmin user={user} groups={groups}/>:opSub.subview==='macros'?<MacrosAdmin user={user} groups={groups}/>:opSub.subview==='automation'?<Automation user={user} groups={groups}/>:opSub.subview==='community'?<StaffCommunity user={user} groups={groups} initialTopicId={opSub.recordId}/>:<Operations user={user} groups={groups}/>}</div>}</div>
 </div>
}

export default function App(){
 const [portal,setPortal]=useState(()=>location.hash.startsWith('#portal'))
 useEffect(()=>{document.title=portal?'Priyo CX · Your requests':'Priyo CX · Support desk'},[portal])
 useEffect(()=>{const changed=()=>setPortal(location.hash.startsWith('#portal'));window.addEventListener('hashchange',changed);return()=>window.removeEventListener('hashchange',changed)},[])
 return portal?<CustomerPortal/>:<AgentApp/>
}
