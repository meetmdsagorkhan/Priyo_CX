import {getDisplayTimezone} from './datetime'
import ChannelIcon from './ChannelIcon'
import {ticketSources} from './ticketSources'
import type {TicketSource} from './ticketSources'
import type {Ref} from 'react'
import {useEffect,useState} from 'react'
import TicketRecycleBin from './TicketRecycleBin'
import {Inbox,UserRound,Users,UsersRound,Archive,List,AlertTriangle,Clock,X,UserCheck,Tags,CalendarClock,Trash2} from 'lucide-react'
import type {User,Group} from './types'
export type TicketView='open'|'pending'|'mine'|'unassigned'|'high_priority'|'closed'|'all'|'agent_queue'|'team_queue'|'tags'|'scheduled_replies'
const views=[
 {key:'open',hint:'New and open tickets — pending tickets are counted separately under Pending',name:'All open tickets',icon:Inbox},
 {key:'pending',hint:'Waiting on the customer or snoozed until a set time',name:'Pending tickets',icon:Clock},
 {key:'mine',hint:'Your new, open and pending tickets',name:'My open tickets',icon:UserRound},
 {key:'unassigned',hint:'New and open tickets with no owner — pending tickets are not counted here',name:'Unassigned',icon:Users},
 {key:'high_priority',hint:'New and open high/urgent tickets — pending tickets are not counted here',name:'High priority',icon:AlertTriangle},
 {key:'closed',name:'Closed tickets',icon:Archive},
 {key:'all',hint:'Every live ticket, including pending and closed (merged and recycled excluded)',name:'All tickets',icon:List},
 {key:'agent_queue',name:'Agent queue',icon:UserCheck},
 {key:'team_queue',name:'Team queue',icon:Users},
 {key:'tags',name:'Tags',icon:Tags},
 {key:'scheduled_replies',name:'Scheduled replies',icon:CalendarClock},
] as const
// Ticket count beside a view; nothing when the count is unknown, so a missing number is never shown as zero.
function ViewCount({count}:{count?:number|null}){
 if(typeof count!=='number')return null
 return <span className="inbox-view-count"><span aria-hidden="true">{count>999?'999+':count}</span><span className="sr-only">, {count} ticket{count===1?'':'s'}</span></span>
}
export default function InboxNavigation({user,groups,view,group=0,channel,open,onClose,onView,onGroup,panelRef,mode='expanded',hiddenPane=false,counts,onTicketRestored}:{
 user:User;groups:Group[];view?:TicketView;group?:number;channel?:TicketSource;open:boolean;
 onClose:()=>void;onView?:(view:TicketView)=>void;onGroup?:(group:number)=>void;panelRef:Ref<HTMLElement>;
 // UI redesign, spec §1: 'expanded' | 'rail' (64px icons + tooltips) | 'hidden'.
 // Rail keeps every destination, badge and aria-current; hidden removes the
 // pane from layout and tab order (CSS + inert, applied by the caller).
 mode?:'expanded'|'rail'|'hidden';hiddenPane?:boolean;counts?:Partial<Record<TicketView,number|null>>;onTicketRestored?:(id:number)=>void
}){
 // Increment 11 — the folder nav scrolls at desktop heights, so the selected
 // channel (e.g. Live chat, near the bottom of the Channels list) could sit
 // below the fold with nothing showing it is active. Keep it in view.
 useEffect(()=>{document.querySelector('#ticket-views .inbox-folder-link.active')?.scrollIntoView({block:'nearest'})},[channel])
 const [recycleOpen,setRecycleOpen]=useState(false)
 return <aside id="ticket-views" ref={panelRef} tabIndex={-1} role={open?'dialog':undefined} aria-modal={open?true:undefined} inert={hiddenPane||undefined} className={'desk-views'+(mode==='rail'?' desk-views-rail':mode==='hidden'?' desk-views-hidden':'')} aria-label="Inbox navigation">
  <button className="desk-icon desk-views-close" aria-label="Close ticket views" title="Close ticket views" onClick={onClose}><X size={17}/></button>
  <div className="desk-workspace-name"><span className="workspace-square">P</span><div><strong>Priyo Support</strong><small>Agent workspace</small></div></div>
  <div className="views-heading"><strong>Ticket views</strong></div>
  <nav aria-label="Ticket views"><a className="inbox-folder-link" title="Open tickets given to teams I am in" href="#tickets?view=open&team=mine" onClick={onClose}><UsersRound size={16}/><span>My teams' tickets</span></a>{views.map(({key,name,icon:Icon,...rest})=>{const hint='hint' in rest?rest.hint:name;return onView?<button key={key} className={view===key?'active':''} title={hint} onClick={()=>{onView(key);onClose()}} aria-pressed={view===key}><Icon size={16}/><span>{name}</span><ViewCount count={counts?.[key]}/></button>:<a key={key} className="inbox-folder-link" title={hint} href={'#tickets?view='+key}><Icon size={16}/><span>{name}</span><ViewCount count={counts?.[key]}/></a>})}</nav><p className="channel-filter-hint">All open, Unassigned and High priority count new + open only; Pending is separate. My open includes your pending tickets.</p>
  <section className="inbox-channel-group" aria-label="Channels">
   <div className="views-heading"><strong>Channels</strong></div>
   <nav aria-label="Channels"><a className={'inbox-folder-link '+(!channel?'active':'')} href="#tickets?view=all" title="All ticket sources" onClick={onClose} aria-current={!channel?'page':undefined}><Inbox size={16}/>All ticket sources</a>{ticketSources.map(source=>'available' in source&&source.available===false?<span key={source.key} className="inbox-folder-link channel-unavailable" aria-disabled="true" title={source.label+' — Not available yet'}><ChannelIcon type={source.type} size={16}/>{source.label}<small>Not available yet</small></span>:<a key={source.key} className={'inbox-folder-link '+(channel===source.key?'active':'')} href={'#tickets?view=all&source='+source.key} title={source.label} onClick={onClose} aria-current={channel===source.key?'page':undefined}><ChannelIcon type={source.type} size={16}/>{source.label}</a>)}</nav><p className="channel-filter-hint">Ticket creation channel. Connections are configured separately.</p>
  </section>
  <div className="views-heading"><strong>Departments</strong></div>
  {onGroup?<><button className={'department-filter '+(!group?'active':'')} onClick={()=>onGroup(0)} title="All departments"><span className="department-dot all"/>All departments</button>{groups.map(g=><button key={g.id} className={'department-filter '+(group===g.id?'active':'')} onClick={()=>onGroup(g.id)} title={g.name}><span className="department-dot"/>{g.name}</button>)}</>:<><a className="inbox-folder-link" href="#tickets" title="All departments"><span className="department-dot all"/>All departments</a>{groups.map(g=><a className="inbox-folder-link" href={'#tickets?group='+g.id} key={g.id} title={g.name}><span className="department-dot"/>{g.name}</a>)}</>}
  <div className="views-recycle"><button type="button" className="department-filter" aria-expanded={recycleOpen} onClick={()=>setRecycleOpen(v=>!v)}><Trash2 size={15}/>Ticket recycle bin</button>{recycleOpen&&<div className="views-recycle-bin"><TicketRecycleBin onRestored={onTicketRestored}/></div>}</div>
  <div className="views-footer"><span>{user.name}<small>{getDisplayTimezone()}</small></span></div>
 </aside>
}
