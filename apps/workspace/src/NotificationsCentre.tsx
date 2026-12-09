// Notifications centre (Zoho rebuild, increment 17). A bell panel over
// the existing staff-notifications projection (approvals, incidents, due
// reminders), with per-item and mark-all-as-read state from
// GET/POST /cx/hq/notifications/*.
//
// Two counts exist on purpose and are not the same: the rail "Action
// items" bell counts pending work (a read approval is still pending);
// this panel's badge counts unread items. The delivery-failures tab has
// no feed in the bridge yet, so it is disabled with the reason instead
// of showing an empty list that would look like "no failures".
import {useEffect,useState} from 'react'
import {Bell,CheckCheck,LoaderCircle} from 'lucide-react'
import {api,dateTime} from './types'
import type {CentreItem} from './hqTypes'
import {CENTRE_TABS,centreTabItems,unreadCount} from './hqTypes'
import type {CentreTab} from './hqTypes'

type CentreResponse={items:CentreItem[];count:number;unread_count:number}

export default function NotificationsCentre({open,onClose,onCount}:{open:boolean;onClose:()=>void;onCount:(count:number)=>void}){
 const [items,setItems]=useState<CentreItem[]>([]);const [tab,setTab]=useState<CentreTab>('all');const [loading,setLoading]=useState(false);const [error,setError]=useState('');const [busy,setBusy]=useState(false)
 async function load(){setLoading(true);setError('');try{const data=await api<CentreResponse>('/hq/notifications/centre');setItems(data.items);onCount(data.unread_count)}catch(e){setError((e as Error).message)}finally{setLoading(false)}}
 useEffect(()=>{if(open)void load()},[open])
 useEffect(()=>{const onKey=(e:KeyboardEvent)=>{if(e.key==='Escape')onClose()};if(open)window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey)},[open,onClose])
 async function mark(itemId:string|null,all:boolean){setBusy(true);try{await api('/hq/notifications/read','POST',all?{mark_all:true}:{item_id:itemId});await load()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 if(!open)return null
 const visible=centreTabItems(items,tab);const unread=unreadCount(items)
 return <div className="hq-panel-pop" role="dialog" aria-label="Notifications">
  <header><div><strong><Bell size={16}/> Notifications</strong><span>{unread} unread · {items.length} pending</span></div><button type="button" className="desk-secondary" disabled={busy||unread===0} onClick={()=>void mark(null,true)}><CheckCheck size={15}/>Mark all as read</button></header>
  <nav className="hq-tabs" aria-label="Notification kinds">{CENTRE_TABS.map(t=>t.disabled?<span key={t.key} className="hq-tab disabled" title={t.disabled}>{t.label}</span>:<button key={t.key} type="button" className={tab===t.key?'selected':''} aria-pressed={tab===t.key} onClick={()=>setTab(t.key)}>{t.label}</button>)}</nav>
  {tab==='delivery'&&<p className="hq-panel-note">No delivery-failure feed exists yet — failed sends are shown on each ticket's timeline, not here.</p>}
  {loading?<p className="desk-empty" role="status"><LoaderCircle size={18} className="spin"/>Loading notifications…</p>:error?<p className="desk-error" role="alert">{error}</p>:visible.length===0?<div className="desk-empty"><Bell size={28}/><h2>Nothing here</h2><p>{tab==='all'?'No pending approvals, incidents or due follow-ups.':'No items in this kind.'}</p></div>:<ul className="hq-notif-list">{visible.map(item=><li key={item.key} className={item.read?'read':''}><a href={item.href} onClick={onClose}><strong>{item.title}</strong><span>{item.kind==='approval'?'Approval needed':item.kind==='incident'?'Incident coordination':'Follow-up reminder'}</span><time>{dateTime(item.updated_at)}</time></a>{!item.read&&<button type="button" className="desk-icon" aria-label="Mark as read" disabled={busy} onClick={()=>void mark(item.key,false)}><CheckCheck size={15}/></button>}</li>)}</ul>}
  <footer><a href="#operations/notifications">Open Action items</a><span>Read state is per agent.</span></footer>
 </div>
}
