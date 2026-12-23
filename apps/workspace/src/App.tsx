// CSS that section components import themselves is imported here first,
// in the order the bundle used before sections were lazy-loaded, so it
// stays in the entry stylesheet and the cascade is unchanged (checked
// byte-for-byte against the previous build).
import './zoho-inc28.css'
import './zoho-inc29.css'
import './zoho-inc21.css'
import './portal.css'
import './widget.css'
import {Suspense,lazy,useEffect,useRef,useState} from 'react'
import {Inbox,Layers,LoaderCircle,LogIn} from 'lucide-react'
import {api,ApiError,setDisplayTimezone} from './types'
import type {User,Group} from './types'
import {legacyChatRedirect} from './ticketSources'
import TopBar from './TopBar'
const LocalSignIn=lazy(()=>import('./LocalSignIn'))
import NoticesView, {rememberNoticesEntry} from './NoticesView'
import {parseOperationHash} from './operationsRouting'
import {initTheme} from './hqTypes'
import './design-system.css'

// Performance: each section is its own chunk, fetched when first opened,
// so agents and portal customers no longer download every admin page up
// front. The ticket desk is prefetched as soon as an agent session starts.
const loadTicketDesk=()=>import('./TicketDesk')
const Operations=lazy(()=>import('./Operations'))
const TicketDesk=lazy(loadTicketDesk)
const Customers=lazy(()=>import('./Customers'))
const Knowledge=lazy(()=>import('./Knowledge'))
const Reports=lazy(()=>import('./Reports'))
const NewTicket=lazy(()=>import('./NewTicket'))
const CustomerPortal=lazy(()=>import('./CustomerPortal'))
const WidgetAdmin=lazy(()=>import('./WidgetAdmin'))
const SlaPoliciesAdmin=lazy(()=>import('./SlaPoliciesAdmin'))
const RoutingRulesAdmin=lazy(()=>import('./RoutingRulesAdmin'))
const MacrosAdmin=lazy(()=>import('./MacrosAdmin'))
const StaffCommunity=lazy(()=>import('./StaffCommunity'))
const HqDashboard=lazy(()=>import('./HqDashboard'))
const TeamFeeds=lazy(()=>import('./TeamFeeds'))
const Contracts=lazy(()=>import('./Contracts'))
const Social=lazy(()=>import('./Social'))
const Activities=lazy(()=>import('./Activities'))
const SetupHome=lazy(()=>import('./SetupHome'))
const Marketplace=lazy(()=>import('./Marketplace'))
const Automation=lazy(()=>import('./Automation'))
function SectionLoading(){return<p className="desk-section-loading" role="status"><LoaderCircle className="spin" size={18} aria-hidden="true"/> Loading…</p>}

// Layout redesign round 2 (Dec 2026): the left vertical product rail is
// gone. TopBar is now the product navigation (brand + labelled module
// links + utilities), so this shell is a single column: top bar, then
// the stage. The ticket-views sidebar keeps its own history out of this
// file — the old rail toggle / three-state cycle (expanded, rail,
// hidden) and its keyboard shortcut were removed with the rail.
// Ticket views are docked and always visible at >=1101px; below that
// they are a drawer opened from the queue header ("Views" button) and
// closed from the drawer's own close button. `menu` below is only that
// narrow drawer state — it never hides the docked sidebar.
function current(){return location.hash==='#widget-admin'?'widget-admin':location.hash.startsWith('#knowledge')?'knowledge':location.hash.startsWith('#reports')?'reports':location.hash.startsWith('#hq')?'hq':location.hash.startsWith('#feeds')?'feeds':location.hash.startsWith('#contracts')?'contracts':location.hash.startsWith('#social')?'social':location.hash.startsWith('#activities')?'activities':location.hash.startsWith('#setup')?'setup':location.hash.startsWith('#marketplace')?'marketplace':(location.hash.startsWith('#operations')||location.hash.startsWith('#community'))?'operations':location.hash.startsWith('#customers')?'customers':'tickets'}
function AgentApp(){
 const [route,setRoute]=useState(location.hash);const section=current();const [user,setUser]=useState<User|null>(null);const [groups,setGroups]=useState<Group[]>([]);const [preview,setPreview]=useState(false);const [localSignIn,setLocalSignIn]=useState(false);const [loading,setLoading]=useState(true);const [error,setError]=useState('');const [menu,setMenu]=useState(false);const [narrow,setNarrow]=useState(()=>matchMedia('(max-width:1100px)').matches);const [notifCount,setNotifCount]=useState(0);const prevHash=useRef(location.hash)
 const opSub=parseOperationHash(route)
 useEffect(()=>{const media=matchMedia('(max-width:1100px)');const changed=()=>{setNarrow(media.matches);setMenu(false)};media.addEventListener('change',changed);return()=>media.removeEventListener('change',changed)},[])
 async function refreshNotifications(){try{const res=await api<{count:number}>('/desk/notifications');setNotifCount(res.count)}catch{}}
 async function connect(){setLoading(true);setError('');try{if(!location.hash.startsWith('#portal'))void loadTicketDesk();const me=await api<User>('/me');setDisplayTimezone(me.timezone);setUser(me);setGroups(await api<Group[]>('/groups'));void refreshNotifications()}catch(e){if(e instanceof ApiError&&e.status===403){try{await api('/portal/me');location.hash='portal';return}catch{}}if(!(e instanceof ApiError&&e.status===401))setError((e as Error).message)}finally{setLoading(false)}}
 useEffect(()=>{const legacy=legacyChatRedirect(location.hash);if(legacy)location.hash=legacy;void api<{preview:boolean;sign_in?:string}>('/status').then(s=>{setPreview(s.preview);setLocalSignIn(s.sign_in==='local')}).catch(e=>setError('The support service did not answer ('+(e as Error).message+'). Reload the page to try again.'));void connect();const change=()=>{const legacy=legacyChatRedirect(location.hash);if(legacy){location.hash=legacy;return}if(location.hash.split('?')[0]==='#notices')rememberNoticesEntry(prevHash.current);prevHash.current=location.hash;setRoute(location.hash);setMenu(false);void refreshNotifications()};const syncCount=(e:Event)=>{const count=(e as CustomEvent<number>).detail;if(typeof count==='number')setNotifCount(count)};window.addEventListener('hashchange',change);window.addEventListener('priyo:notifications-count',syncCount);return()=>{window.removeEventListener('hashchange',change);window.removeEventListener('priyo:notifications-count',syncCount)}},[])
 async function login(){try{await api('/preview/session','POST',{});await connect()}catch(e){setError((e as Error).message)}}
 if(!user&&localSignIn&&!loading)return<Suspense fallback={<SectionLoading/>}><LocalSignIn onSignedIn={connect}/></Suspense>
 if(!user)return<div className="desk-signin"><div className="desk-wordmark"><span>P</span>Priyo <b>Helpdesk</b></div><section><span className="signin-icon"><Inbox size={28}/></span><h1>Your team’s support desk.</h1><p>Every conversation, customer, and next step in one workspace.</p>{loading?<p role="status"><LoaderCircle className="spin" size={18}/>Checking your support session…</p>:preview?<><p className="desk-sample">Local preview · synthetic customers and conversations</p><button onClick={()=>void login()} className="desk-primary"><LogIn size={16}/>Open sample workspace</button></>:<a href="/" className="desk-primary">Sign in to Priyo Helpdesk</a>}{error&&<p className="desk-error" role="alert">{error}</p>}</section></div>
 return<div className={'desk-shell '+(menu?'desk-menu-open':'')}>
  <a className="skip-workspace" href="#workspace-main" onClick={e=>{e.preventDefault();document.getElementById('workspace-main')?.focus()}}>Skip to workspace</a>
  <div className="desk-stage" id="workspace-main" tabIndex={-1}><TopBar user={user} preview={preview} section={section} localSignIn={localSignIn} actionItems={section==='operations'&&opSub.subview==='notifications'} notifCount={notifCount}/><Suspense fallback={<SectionLoading/>}>{route.split('?')[0]==='#notices'?<NoticesView/>:section==='tickets'?route.split('?')[0]==='#tickets/new'?<NewTicket user={user} groups={groups.filter(g=>g.can_write!==false)} preview={preview}/>:<TicketDesk user={user} groups={groups} preview={preview} navigationOpen={narrow&&menu} onToggleNavigation={()=>setMenu(v=>!v)} onCloseNavigation={()=>setMenu(false)}/>:section==='customers'?<Customers user={user} canCreate={groups.some(g=>g.can_write!==false)}/>:section==='knowledge'?<Knowledge user={user} groups={groups}/>:section==='reports'?<Reports preview={preview}/>:section==='hq'?<HqDashboard user={user} groups={groups}/>:section==='feeds'?<TeamFeeds user={user} groups={groups}/>:section==='contracts'?<Contracts user={user} groups={groups}/>:section==='social'?<Social user={user} groups={groups} preview={preview}/>:section==='activities'?<Activities user={user} groups={groups}/>:section==='marketplace'?<Marketplace user={user} preview={preview}/>:section==='setup'?<SetupHome user={user} groups={groups} localCore={localSignIn}/>:section==='widget-admin'?<WidgetAdmin localCore={localSignIn}/>:<div className="desk-operations"><div className="desk-module-heading"><Layers size={18}/><strong>Support operations</strong><span>Tools for the work behind the conversation</span></div><nav className="desk-operation-nav" aria-label="Operations modules">{[['incidents','Incidents'],['approvals','Approvals'],['forms','Forms'],['guides','Guides'],['reviews','Quality reviews'],['shifts','Coverage'],['sla','SLA policies'],['routing','Routing rules'],['macros','Macros'],['automation','Automation'],['community','Community Q&A'],['notifications',notifCount>0?`Action items (${notifCount})`:'Action items']].map(([key,title])=><a className={opSub.subview===key?'selected':''} aria-current={opSub.subview===key?'page':undefined} href={'#operations/'+key} key={key}>{title}</a>)}</nav>{opSub.subview==='sla'?<SlaPoliciesAdmin user={user} groups={groups}/>:opSub.subview==='routing'?<RoutingRulesAdmin user={user} groups={groups}/>:opSub.subview==='macros'?<MacrosAdmin user={user} groups={groups}/>:opSub.subview==='automation'?<Automation user={user} groups={groups}/>:opSub.subview==='community'?<StaffCommunity user={user} groups={groups} initialTopicId={opSub.recordId}/>:<Operations user={user} groups={groups}/>}</div>}</Suspense></div>
 </div>
}

export default function App(){
 const [portal,setPortal]=useState(()=>location.hash.startsWith('#portal'))
 useEffect(()=>{document.title=portal?'Priyo Helpdesk · Your requests':'Priyo Helpdesk · Support desk'},[portal])
 /* Dark-mode round (DARK-SPEC.md §3.7): the portal resolves its theme
    from the visitor's OS, the agent console from the stored preference
    — switching routes switches the theme source. (TopBar reconciles
    the agent side with the server when it mounts.) */
 useEffect(()=>{initTheme()},[portal])
 useEffect(()=>{const changed=()=>setPortal(location.hash.startsWith('#portal'));window.addEventListener('hashchange',changed);return()=>window.removeEventListener('hashchange',changed)},[])
 return portal?<Suspense fallback={<SectionLoading/>}><CustomerPortal/></Suspense>:<AgentApp/>
}
