import TicketTeam from './TicketTeam'
import {subscribeLiveDesk} from './liveDesk'
import MentionPicker,{mentionedIds,type Mention} from './MentionPicker'
import SnoozeControl from './SnoozeControl'
import {isTypingTarget,queueStep} from './commandPalette'
import {ticketSource,sourceLabel} from './ticketSources'
import type {TicketSource} from './ticketSources'
import IMHub from './IMHub'
import TicketPresence from './TicketPresence'
import SavedReplies from './SavedReplies'
import CaseLinks from './CaseLinks'
import QuickMacros from './QuickMacros'
import TicketAttributes from './TicketAttributes'
import TimeEntries from './TimeEntries'
import TicketReminders from './TicketReminders'
import {insertDraftText,restoreDraftMode,canChangeDraftMode} from './draftText'
import type {DraftMode} from './draftText'
import {slaStatusMeta,worstSlaStatus} from './adminValidation'
import {countByState,formatWait,oldestWaitingMs,waitLevel} from './chartMath'
import {composerDescribedBy,formatBulkFailures} from './phase8Validation'
import type {BulkFailureRow} from './phase8Validation'
import {useEffect,useLayoutEffect,useMemo,useRef,useState} from 'react'
import {Inbox,ChevronLeft,ChevronRight,ChevronDown,ChevronUp,GripHorizontal,MessageSquare,Search,RefreshCw,Mail,MessageCircle,Phone,Send,LockKeyhole,ExternalLink,PanelRightClose,PanelRightOpen,Check,List,Columns2,ArrowUpRight,Clock,BookOpen,GitBranch,ClipboardCheck,AlertTriangle,Plus,PanelLeft,MoreHorizontal,Sparkles,Forward,Tag,X,Columns3,ArrowUp,ArrowDown,Eye} from 'lucide-react'
import TicketPreview from './TicketPreview'
import TicketHistory from './TicketHistory'
import CustomerOtherTickets from './CustomerOtherTickets'
import {TICKET_COLUMNS,customerWaitingMs,loadTicketColumns,moveTicketColumn,priorityTone,saveTicketColumns,toggleTicketColumn} from './ticketListColumns'
import type {TicketColumnKey} from './ticketListColumns'
import {ApiError,api,dateTime,isTicketConflict} from './types'
import type {TicketConflict} from './types'
import TicketConflictPanel from './TicketConflict'
import OutboundGuardNotice from './OutboundGuardNotice'
import {guardFindings} from './outboundGuard'
import type {GuardResult} from './outboundGuard'
import type {User,Group} from './types'
import type {Ticket,Conversation,Option,Message} from './deskTypes'
import {channelName,initials} from './deskTypes'
import PersonPicker from './PersonPicker'
import Channel from './ChannelIcon'
import InboxNavigation from './InboxNavigation'
import LiveChatPanel from './LiveChatPanel'
import useModalPanel from './useModalPanel'
import AttachmentDownload from './AttachmentDownload'
import EmailDelivery from './EmailDelivery'
import AttachmentPicker,{encodeFile} from './AttachmentPicker'
import TicketDetailTabs from './TicketDetailTabs'
import PanelSplitter,{usePanelWidth} from './PanelSplitter'
import TicketCollaboration from './TicketCollaboration'
import {ScheduledRepliesPanel,ScheduledRepliesView} from './ScheduledReplies'
import {AgentQueueView,TeamQueueView,TagsView,labelColorClass} from './TicketQueues'
import {TicketViewsBar,useTicketViews} from './TicketViews'
import type {CustomView,SavedFilter,ViewFilters} from './TicketViews'
import TicketActions from './TicketActions'
import RichEditor from './RichEditor'
import SlashReplies from './SlashReplies'
import EmojiButton from './EmojiButton'
import {insertAt,applySlash} from './composerExtras'
import {CLASSIFICATIONS,LANGUAGES,TICKET_CHANNELS,countdownLabel,dueBandMatch,emptyTicketFields,groupTicketsByWorkMode,htmlToPlainText,normalizeTags,priorityLabel,stateLabel} from './ticketCore'
import type {DueBand,SortDir,SortKey,TicketFields,WorkMode} from './ticketCore'

/* Tickets core (Zoho rebuild): the list ticket now carries its
 * bridge overlay fields, its unread state and its spam flag, and
 * the detail response carries the same plus the read marker. */
type TicketWithFields=Ticket&{fields?:TicketFields|null;unread?:boolean;spam?:boolean}
type ConversationWithCore=Conversation&{fields?:TicketFields|null;spam?:boolean;read?:boolean}

type View='open'|'pending'|'mine'|'unassigned'|'high_priority'|'closed'|'all'|'agent_queue'|'team_queue'|'tags'|'scheduled_replies'
type SlaWindow={status:string;elapsed_minutes:number;target_minutes:number}
type SlaPolicy={id?:string;name:string;first_response:SlaWindow;update:SlaWindow|null;resolution:SlaWindow}
type SlaState={status:'idle'|'loading'|'ready'|'unconfigured'|'error';policy:SlaPolicy|null;error:string}
const viewNames:Record<View,string>={open:'All open tickets',pending:'Pending tickets',mine:'My open tickets',unassigned:'Unassigned tickets',high_priority:'High-priority tickets',closed:'Closed tickets',all:'All tickets',agent_queue:'Agent queue',team_queue:'Team queue',tags:'Tags',scheduled_replies:'Scheduled replies'}
const isQueueView=(view:View)=>view==='agent_queue'||view==='team_queue'||view==='tags'||view==='scheduled_replies'
// Zoho rebuild consolidation — increment 23: IM channels render the IM hub
// in place of the ticket queue, like LiveChatPanel for live chat.
const IM_CHANNELS:TicketSource[]=['whatsapp','telegram','line','wechat','wecom','messenger','instagram']
const isImChannel=(source?:TicketSource)=>!!source&&IM_CHANNELS.includes(source)
type ContractLink={id:number;name?:string|null;number?:string|null;end_date?:string|null;expiry_status?:string}
function TicketContractsStrip({ticketId}:{ticketId:number}){
 const [items,setItems]=useState<ContractLink[]>([]);const [state,setState]=useState<'loading'|'ready'|'error'>('loading')
 useEffect(()=>{let live=true;setState('loading');void api<{items:ContractLink[]}>(`/desk/tickets/${ticketId}/contracts`).then(d=>{if(live){setItems(d.items);setState('ready')}}).catch(()=>{if(live)setState('error')});return()=>{live=false}},[ticketId])
 if(state==='loading')return<section className="desk-ticket-strip" aria-label="Linked contracts"><h3>Linked contracts</h3><p role="status">Loading contracts…</p></section>
 if(state==='error')return<section className="desk-ticket-strip" aria-label="Linked contracts"><h3>Linked contracts</h3><p className="desk-error" role="alert">Contracts unavailable.</p></section>
 if(!items.length)return null
 return<section className="desk-ticket-strip" aria-label="Linked contracts"><h3>Linked contracts</h3><ul>{items.map(c=><li key={c.id}><a href={'#contracts/'+c.id}>{c.name||c.number||('Contract #'+c.id)}</a>{c.number&&c.name&&<span> · {c.number}</span>}{c.end_date&&<span> · expires {dateTime(c.end_date)}{c.expiry_status&&c.expiry_status!=='active'?` (${c.expiry_status})`:''}</span>}</li>)}</ul></section>
}
type TicketRating={rating:number|null;comment:string;created_at:string|null}
function TicketRatingStrip({ticketId}:{ticketId:number}){
 const [data,setData]=useState<TicketRating|null>(null);const [state,setState]=useState<'loading'|'ready'|'error'>('loading')
 useEffect(()=>{let live=true;setState('loading');void api<TicketRating>(`/desk/tickets/${ticketId}/satisfaction`).then(d=>{if(live){setData(d);setState('ready')}}).catch(()=>{if(live)setState('error')});return()=>{live=false}},[ticketId])
 if(state==='loading')return<section className="desk-ticket-strip" aria-label="Customer rating"><h3>Customer rating</h3><p role="status">Loading rating…</p></section>
 if(state==='error')return<section className="desk-ticket-strip" aria-label="Customer rating"><h3>Customer rating</h3><p className="desk-error" role="alert">Rating unavailable.</p></section>
 if(!data||data.rating===null)return null
 return<section className="desk-ticket-strip cx-ticket-rating" aria-label="Customer rating"><h3>Customer rating</h3><p><strong aria-label={`${data.rating} out of 5`}>{'★'.repeat(data.rating)}<span aria-hidden="true" className="cx-ticket-rating-empty">{'★'.repeat(Math.max(0,5-data.rating))}</span></strong> {data.rating} of 5{data.created_at&&<span> · {dateTime(data.created_at)}</span>}</p>{data.comment?<blockquote>{data.comment}</blockquote>:<p className="cx-ticket-rating-none">No comment.</p>}</section>
}
type ActivityLink={id:number;kind?:string;subject?:string;title?:string;due_at?:string|null}
function TicketActivitiesStrip({ticketId}:{ticketId:number}){
 const [items,setItems]=useState<ActivityLink[]>([]);const [state,setState]=useState<'loading'|'ready'|'error'>('loading')
 useEffect(()=>{let live=true;setState('loading');void api<{items:ActivityLink[]}>(`/desk/activities?ticket_id=${ticketId}`).then(d=>{if(live){setItems(d.items);setState('ready')}}).catch(()=>{if(live)setState('error')});return()=>{live=false}},[ticketId])
 if(state==='loading')return<section className="desk-ticket-strip" aria-label="Linked activities"><h3>Linked activities</h3><p role="status">Loading activities…</p></section>
 if(state==='error')return<section className="desk-ticket-strip" aria-label="Linked activities"><h3>Linked activities</h3><p className="desk-error" role="alert">Activities unavailable.</p></section>
 if(!items.length)return null
 return<section className="desk-ticket-strip" aria-label="Linked activities"><h3>Linked activities</h3><ul>{items.map(a=><li key={a.id}><span>{a.kind||'Activity'}</span>{' · '}{a.subject||a.title||'Untitled'}{a.due_at&&<span> · due {dateTime(a.due_at)}</span>}</li>)}</ul><p><a href="#activities">Open Activities</a></p></section>
}
const isClassicView=(view:View):view is 'open'|'pending'|'mine'|'unassigned'|'high_priority'|'closed'|'all'=>!isQueueView(view)
function routeView(params:URLSearchParams):View{const value=params.get('view');return params.has('ticket')?'all':value&&Object.hasOwn(viewNames,value)?value as View:'open'}
function State({name}:{name:string}){return<span className={'desk-state state-'+name.replaceAll(' ','-')}><span/>{name[0]?.toUpperCase()+name.slice(1)}</span>}
const emailPattern=/^[^\s@]+@[^\s@]+\.[^\s@]+$/
function splitAddresses(value:string){return value.split(',').map(s=>s.trim()).filter(Boolean)}
function escapeHtml(text:string){return text.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')}
function toLocalInputValue(iso:string){const d=new Date(iso);if(Number.isNaN(d.getTime()))return '';const pad=(n:number)=>String(n).padStart(2,'0');return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`}

/** Inspector editor for the bridge ticket-field overlay (due date,
 * classification, product, language, tags, channel). The native
 * PUT cannot store these fields, so they go to the dedicated
 * fields endpoint with the same updated_at precheck. */
function TicketFieldsEditor({ticketId,fields,updatedAt,canWrite,onSaved}:{ticketId:number;fields:TicketFields|null;updatedAt:string;canWrite:boolean;onSaved:()=>void}){
 const initial=fields??emptyTicketFields()
 const [due,setDue]=useState(initial.due_date?toLocalInputValue(initial.due_date):'')
 const [classification,setClassification]=useState(initial.classification??'')
 const [product,setProduct]=useState(initial.product??'')
 const [language,setLanguage]=useState(initial.language??'')
 const [tags,setTags]=useState((initial.tags??[]).join(', '))
 const [channel,setChannel]=useState(initial.channel??'')
 const [busy,setBusy]=useState(false)
 const [error,setError]=useState('')
 const [saved,setSaved]=useState(false)
 async function save(e:React.FormEvent){
  e.preventDefault();if(busy||!canWrite)return
  const parsed=normalizeTags(splitAddresses(tags))
  if(parsed===null){setError('Tags must be at most 20, each at most 40 characters, no commas.');return}
  setBusy(true);setError('');setSaved(false)
  try{
   await api(`/desk/tickets/${ticketId}/fields`,'PUT',{updated_at:updatedAt,due_date:due?new Date(due).toISOString():null,classification:classification||null,product:product.trim()||null,language:language||null,tags:parsed,channel:channel||null})
   setSaved(true);onSaved()
  }catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 if(!canWrite){
  return <section className="desk-ticket-properties inc16-ticket-fields" aria-label="Ticket fields"><h3>Ticket fields</h3><dl className="inc16-field-read"><dt>Due date</dt><dd>{initial.due_date?dateTime(initial.due_date):'Not set'}</dd><dt>Classification</dt><dd>{CLASSIFICATIONS.find(c=>c.key===initial.classification)?.label??'Not set'}</dd><dt>Product</dt><dd>{initial.product??'Not set'}</dd><dt>Language</dt><dd>{LANGUAGES.find(l=>l.key===initial.language)?.label??'Not set'}</dd><dt>Tags</dt><dd>{initial.tags.length?initial.tags.join(', '):'Not set'}</dd><dt>Channel</dt><dd>{TICKET_CHANNELS.find(c=>c.key===initial.channel)?.label??'Not set'}</dd></dl></section>
 }
 return <section className="desk-ticket-properties inc16-ticket-fields" aria-label="Ticket fields"><h3>Ticket fields</h3><form onSubmit={e=>void save(e)}><label>Due date<input type="datetime-local" value={due} disabled={busy} onChange={e=>setDue(e.target.value)}/></label><label>Classification<select value={classification} disabled={busy} onChange={e=>setClassification(e.target.value)}><option value="">Not set</option>{CLASSIFICATIONS.map(c=><option key={c.key} value={c.key}>{c.label}</option>)}</select></label><label>Product<input maxLength={120} value={product} disabled={busy} onChange={e=>setProduct(e.target.value)} placeholder="Product this ticket is about"/></label><label>Language<select value={language} disabled={busy} onChange={e=>setLanguage(e.target.value)}><option value="">Not set</option>{LANGUAGES.map(l=><option key={l.key} value={l.key}>{l.label}</option>)}</select></label><label>Tags (comma separated)<input maxLength={400} value={tags} disabled={busy} onChange={e=>setTags(e.target.value)} placeholder="billing, refund"/></label><label>Creation channel<select value={channel} disabled={busy} onChange={e=>setChannel(e.target.value)}><option value="">Not set</option>{TICKET_CHANNELS.map(c=><option key={c.key} value={c.key}>{c.label}</option>)}</select></label>{error&&<p className="desk-error" role="alert">{error}</p>}{saved&&<p role="status">Ticket fields saved.</p>}<button type="submit" className="desk-secondary" disabled={busy}>{busy?'Saving…':'Save ticket fields'}</button></form></section>
}

function channelReplyHint(reply:Conversation['channel_reply']){
 if(!reply)return ''
 const ends=reply.window_ends?new Date(reply.window_ends):null
 return reply.label+' · the customer sees this'+(ends&&!Number.isNaN(ends.getTime())?' · reply window ends '+ends.toLocaleString():'')+' · text only, up to '+reply.max_text+' characters'
}

export default function TicketDesk({user,groups,preview,navigationOpen,onCloseNavigation,onToggleNavigation}:{user:User;groups:Group[];preview:boolean;navigationOpen:boolean;onCloseNavigation:()=>void;onToggleNavigation:()=>void}){
 const [view,setView]=useState<View>(()=>routeView(new URLSearchParams(location.hash.split('?')[1])));const [group,setGroup]=useState(()=>Number(new URLSearchParams(location.hash.split('?')[1]).get('group'))||0);const [query,setQuery]=useState('');const [search,setSearch]=useState('');const [queueSearchOpen,setQueueSearchOpen]=useState(false);const [tickets,setTickets]=useState<TicketWithFields[]>([]);const [selected,setSelected]=useState<number|null>(()=>{const id=Number(new URLSearchParams(location.hash.split('?')[1]).get('ticket'));return id>0?id:null});const [conversation,setConversation]=useState<ConversationWithCore|null>(null);const [loading,setLoading]=useState(true);const [threadLoading,setThreadLoading]=useState(false);const [error,setError]=useState('');const [threadError,setThreadError]=useState('');const [guard,setGuard]=useState<GuardResult|null>(null);useEffect(()=>setGuard(null),[selected]);const [conflict,setConflict]=useState<TicketConflict|null>(null);const [conflictField,setConflictField]=useState<{field:string;value:number}|null>(null);const [context,setContext]=useState(()=>window.matchMedia('(min-width:1101px)').matches);const [layout,setLayout]=useState<'split'|'list'>('split');const [refresh,setRefresh]=useState(0);const [page,setPage]=useState(1);const [next,setNext]=useState<number|null>(null);const [options,setOptions]=useState<{states:Option[];priorities:Option[]}>({states:[],priorities:[]});const [notice,setNotice]=useState('');const [caseId,setCaseId]=useState(new URLSearchParams(location.hash.split('?')[1]).get('ticket')||'');const [customer,setCustomer]=useState(()=>new URLSearchParams(location.hash.split('?')[1]).get('customer')||'')
 const [source,setSource]=useState(()=>ticketSource(new URLSearchParams(location.hash.split('?')[1]).get('source')))
 const [mode,setMode]=useState<DraftMode>('note');const [drafts,setDrafts]=useState<Record<number,string>>({});const [sending,setSending]=useState(false);const [liveQueue,setLiveQueue]=useState(0);const [liveThread,setLiveThread]=useState(0);const liveSilent=useRef(false);const liveThreadSilent=useRef(false);const [mentions,setMentions]=useState<Mention[]>([]);useEffect(()=>setMentions([]),[selected]);const [uncertain,setUncertain]=useState(false);const [checking,setChecking]=useState(false);const requestId=useRef<string>(crypto.randomUUID());const messages=useRef<HTMLDivElement>(null);const composer=useRef<HTMLTextAreaElement>(null);const activeTicket=useRef(selected);activeTicket.current=selected
 const [refreshingConversation,setRefreshingConversation]=useState(false);const refreshEpoch=useRef(0)
 const [composerOpen,setComposerOpen]=useState(()=>{try{return localStorage.getItem('priyo:composer-open')==='1'}catch{return false}});const [composerHeight,setComposerHeight]=useState<number|null>(()=>{try{const v=Number(localStorage.getItem('priyo:composer-height'));return Number.isFinite(v)&&v>=120?v:null}catch{return null}});const composerBox=useRef<HTMLElement|null>(null);const [tabsOpen,setTabsOpen]=useState(()=>{try{return localStorage.getItem('priyo:tabs-open')==='1'}catch{return false}});const [chatSession,setChatSession]=useState<{id:string;state:string;visitor_id:string}|null>(null);const [chatSessionKnown,setChatSessionKnown]=useState(false);const [chatMessages,setChatMessages]=useState<{id:string;sender:string;body:string;created_at:string}[]>([])
 /* Dark-mode round — draggable panels (DARK-SPEC.md §6–§7). Defaults
    are the current CSS widths (queue 280px, 310 ≥1600px; inspector
    260px, 285 ≥1600px); the spec defaults a double-click reset restores
    are 285px / 270px. No inline width until the first drag: the stored
    value is null until then and the breakpoint CSS governs. Widths
    persist per panel like the composer height. The conversation never
    goes below its 360px DESIGN.md minimum: each splitter's effective
    maximum is capped by the measured columns width (the floor is
    enforced sequentially, queue first, so the joint constraint always
    closes at desktop widths). Applied only at desktop widths: below
    1100px the panels are drawers and the CSS widths govern. */
 const [queueStored,setQueueWidth,resetQueueWidth]=usePanelWidth('priyo:panel-queue',230,420)
 const [inspectorStored,setInspectorWidth,resetInspectorWidth]=usePanelWidth('priyo:panel-inspector',230,420)
 const columnsRef=useRef<HTMLDivElement>(null);const queueRef=useRef<HTMLElement>(null);const inspectorRef=useRef<HTMLElement>(null)
 const [columnsWidth,setColumnsWidth]=useState(0);const [measuredQueue,setMeasuredQueue]=useState(0);const [measuredInspector,setMeasuredInspector]=useState(0)
 useLayoutEffect(()=>{const measure=()=>{const columns=columnsRef.current;if(columns){setColumnsWidth(columns.clientWidth);if(queueRef.current)setMeasuredQueue(queueRef.current.clientWidth);if(inspectorRef.current)setMeasuredInspector(inspectorRef.current.clientWidth)}};measure();const observer=typeof ResizeObserver!=='undefined'?new ResizeObserver(measure):null;if(columnsRef.current&&observer)observer.observe(columnsRef.current);window.addEventListener('resize',measure);return()=>{observer?.disconnect();window.removeEventListener('resize',measure)}},[layout,context,selected,view,source])
 const inspectorOpen=context&&!!conversation
 const splitterCount=inspectorOpen?2:1
 const queueCurrent=queueStored??(measuredQueue||285)
 const inspectorCurrent=inspectorStored??(measuredInspector||270)
 const queueCap=columnsWidth>0?Math.max(230,columnsWidth-(inspectorOpen?inspectorCurrent:0)-360-9*splitterCount):420
 const queueEffective=queueStored===null?queueCurrent:Math.min(queueStored,queueCap)
 const queueMax=Math.max(queueEffective,Math.min(420,queueCap))
 const inspectorCap=columnsWidth>0?Math.max(230,columnsWidth-queueEffective-360-9*splitterCount):420
 const inspectorEffective=inspectorStored===null?inspectorCurrent:Math.min(inspectorStored,inspectorCap)
 const inspectorMax=Math.max(inspectorEffective,Math.min(420,inspectorCap))
 function setSplitterDragging(dragging:boolean){deskRef.current?.classList.toggle('splitter-dragging',dragging)}
 const [bulkIds,setBulkIds]=useState<number[]>([]),[bulkState,setBulkState]=useState(''),[bulkPriority,setBulkPriority]=useState(''),[bulkOwner,setBulkOwner]=useState(''),[bulkBusy,setBulkBusy]=useState(false),[bulkFailures,setBulkFailures]=useState<BulkFailureRow[]>([])
 const [toolsOpen,setToolsOpen]=useState(false);const toolsWrap=useRef<HTMLDivElement>(null);const toolsButton=useRef<HTMLButtonElement>(null)
 useEffect(()=>{if(!toolsOpen)return;const close=(e:MouseEvent)=>{if(toolsWrap.current&&!toolsWrap.current.contains(e.target as Node))setToolsOpen(false)};const keys=(e:KeyboardEvent)=>{if(e.key==='Escape'){e.preventDefault();setToolsOpen(false);toolsButton.current?.focus()}};document.addEventListener('mousedown',close);document.addEventListener('keydown',keys);return()=>{document.removeEventListener('mousedown',close);document.removeEventListener('keydown',keys)}},[toolsOpen])
 function toolsKeyDown(e:React.KeyboardEvent){if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();const items=Array.from(toolsWrap.current?.querySelectorAll<HTMLElement>('a[role="menuitem"]')??[]);if(!items.length)return;const index=items.indexOf(document.activeElement as HTMLElement);const next=e.key==='ArrowDown'?(index+1)%items.length:(index-1+items.length)%items.length;items[next]?.focus()}}
 const [slaState,setSlaState]=useState<SlaState>({status:'idle',policy:null,error:''}),[suggesting,setSuggesting]=useState(false),[autoRouting,setAutoRouting]=useState(false)
 const slaRequest=useRef(0)
 useEffect(()=>{refreshEpoch.current++;setRefreshingConversation(false)},[selected,refresh])
 const [internalDrafts,setInternalDrafts]=useState<Record<number,boolean>>({})
 const [fileDrafts,setFileDrafts]=useState<Record<number,File[]>>({})
 const [compact,setCompact]=useState(()=>window.matchMedia('(max-width:1100px)').matches);const panel=useRef<HTMLElement>(null);const viewsPanel=useRef<HTMLElement>(null);const viewsToggleRef=useRef<HTMLButtonElement>(null);const inspectorToggleRef=useRef<HTMLButtonElement>(null);const deskRef=useRef<HTMLDivElement>(null)
 /* F2 — the open narrow drawer must start below the queue header, so
    the "Views" toggle that opened it stays visible and clickable
    instead of sitting underneath the fixed drawer. The header bottom
    is measured (TopBar height varies by width) and handed to CSS as
    --desk-drawer-top; when the header is hidden (390px with a ticket
    open) the variable is removed and the drawer falls back to its
    full-height top. useLayoutEffect (not useEffect) so the drawer
    never paints one frame at the wrong top. */
 useLayoutEffect(()=>{
  const update=()=>{
   const desk=deskRef.current;if(!desk)return
   const header=desk.querySelector('.inbox-queue-header')
   const rect=header?.getBoundingClientRect()
   if(rect&&rect.height>0)desk.style.setProperty('--desk-drawer-top',`${Math.ceil(rect.bottom)}px`)
   else desk.style.removeProperty('--desk-drawer-top')
  }
  update()
  window.addEventListener('resize',update)
  window.addEventListener('scroll',update,true)
  return()=>{window.removeEventListener('resize',update);window.removeEventListener('scroll',update,true)}
 },[navigationOpen,source,selected])
 useEffect(()=>{const media=window.matchMedia('(max-width:1100px)');const changed=()=>setCompact(media.matches);media.addEventListener('change',changed);return()=>media.removeEventListener('change',changed)},[])
 /* Round 2: when the viewport crosses into compact widths, close the
    customer panel. Without this, compact flips true while context is
    still true, so the panel opens as a fixed modal overlay and its
    useModalPanel inerts the whole workspace behind it — including the
    Views drawer trigger. A deliberate open at narrow widths is
    untouched: this fires only on the breakpoint crossing, and the
    inspector toggle can reopen the panel as a modal. */
 useEffect(()=>{const media=window.matchMedia('(max-width:1100px)');const changed=()=>{if(media.matches)setContext(false)};media.addEventListener('change',changed);return()=>media.removeEventListener('change',changed)},[])
 useModalPanel(panel,compact&&context&&!!conversation,()=>setContext(false),inspectorToggleRef)
 /* Top-nav redesign round 2: there is no rail toggle and no sidebar
    state any more. The views drawer at <=1100px has one owning trigger
    (the queue-header "Views" button, viewsToggleRef); the modal effect
    must never inert it while the drawer is open, and focus must return
    to it when the drawer closes. */
 const viewsTriggers=useMemo(()=>[viewsToggleRef],[viewsToggleRef])
 useModalPanel(viewsPanel,navigationOpen,onCloseNavigation,viewsTriggers)
 // J / K move through the queue as it is shown (grouped or not); ids are refreshed every render.
 const queueIdsRef=useRef<number[]>([])
 // Ticket counts beside the views; refreshed with the list. A failed count shows no number rather than a wrong one.
 useEffect(()=>{let current=true;const args=new URLSearchParams();if(source)args.set('source',source);if(group)args.set('group_id',String(group));api<{counts:Partial<Record<View,number|null>>}>('/desk/tickets/counts?'+args).then(data=>{if(current)setViewCounts(data.counts||{})}).catch(()=>{if(current)setViewCounts({})});return()=>{current=false}},[refresh,source,group])
 useEffect(()=>{const keys=(e:KeyboardEvent)=>{if(e.metaKey||e.ctrlKey||e.altKey||isTypingTarget(e.target as HTMLElement|null)||document.querySelector('.hq-palette'))return;const key=e.key.toLowerCase();if(key!=='j'&&key!=='k')return;e.preventDefault();setSelected(cur=>{const next=queueStep(queueIdsRef.current,cur,key);if(next===null)return cur;requestAnimationFrame(()=>document.querySelector('.ticket-list-item.selected')?.scrollIntoView({block:'nearest'}));return next})};window.addEventListener('keydown',keys);return()=>window.removeEventListener('keydown',keys)},[])
 useEffect(()=>{const keys=(e:KeyboardEvent)=>{if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='i'){const t=e.target as HTMLElement|null;if(t&&(t.tagName==='INPUT'||t.tagName==='TEXTAREA'||t.isContentEditable))return;e.preventDefault();setContext(v=>!v)}};window.addEventListener('keydown',keys);return()=>window.removeEventListener('keydown',keys)},[])
 useEffect(()=>{const timer=setTimeout(()=>{setQuery(search);setPage(1)},300);return()=>clearTimeout(timer)},[search])
 /* Tickets core: custom views / saved filters / sort / work modes. */
 const [sort,setSort]=useState<SortKey>('updated');const [sortDir,setSortDir]=useState<SortDir>('desc');const [workMode,setWorkMode]=useState<WorkMode>('status');const [queueLayout,setQueueLayout]=useState<'classic'|'compact'|'table'>('classic');const [viewCounts,setViewCounts]=useState<Partial<Record<View,number|null>>>({});const [tableColumns,setTableColumns]=useState<TicketColumnKey[]>(()=>loadTicketColumns());const [columnsOpen,setColumnsOpen]=useState(false);const [previewId,setPreviewId]=useState<number|null>(null);const [threadTab,setThreadTab]=useState<'conversation'|'history'>('conversation');const [threadFilter,setThreadFilter]=useState<'all'|'public'|'private'>('all');useEffect(()=>{setThreadTab('conversation');setThreadFilter('all')},[selected]);const chooseThreadTab=(next:'conversation'|'history',focus=false)=>{setThreadTab(next);if(focus)document.getElementById('thread-tab-'+next)?.focus();requestAnimationFrame(()=>{const box=messages.current;if(box)box.scrollTop=next==='history'?0:box.scrollHeight})};const [tagFilter,setTagFilter]=useState(()=>new URLSearchParams(location.hash.split('?')[1]).get('tag')||'');const [teamFilter,setTeamFilter]=useState(()=>new URLSearchParams(location.hash.split('?')[1]).get('team')||'');const [dueBand,setDueBand]=useState<DueBand|null>(null);const [activeViewId,setActiveViewId]=useState<string|null>(null)
 const {views:customViews,savedFilters,refresh:refreshViews}=useTicketViews()
 const [labelStyles,setLabelStyles]=useState<Record<string,{color?:string|null;description?:string}>>({})
 useEffect(()=>{let live=true;api<{items:{tag:string;color?:string|null;description?:string}[]}>('/desk/tags').then(d=>{if(live)setLabelStyles(Object.fromEntries(d.items.filter(i=>i.color||i.description).map(i=>[i.tag,i])))}).catch(()=>{});return()=>{live=false}},[refresh])
 const [bulkTag,setBulkTag]=useState('')
 /* Composer: Cc/Bcc, Reply All, Forward, rich text. */
 const [cc,setCc]=useState('');const [bcc,setBcc]=useState('');const [ccOpen,setCcOpen]=useState(false);const [replyAll,setReplyAll]=useState(false);const [signature,setSignature]=useState<{text:string;default_on:boolean}|null>(null);const [useSignature,setUseSignature]=useState(false);const [quoteCustomer,setQuoteCustomer]=useState(false);useEffect(()=>{let live=true;api<{text:string;default_on:boolean}>('/desk/me/signature').then(s=>{if(live){setSignature(s);setUseSignature(!!s.text&&s.default_on)}}).catch(()=>{if(live)setSignature(null)});return()=>{live=false}},[]);const [forwarding,setForwarding]=useState(false);const [forwardTo,setForwardTo]=useState('');const [rich,setRich]=useState(false);const [richDrafts,setRichDrafts]=useState<Record<number,string>>({})
 useEffect(()=>{const hash=()=>{const params=new URLSearchParams(location.hash.split('?')[1]);setSource(ticketSource(params.get('source')));setCustomer(params.get('customer')||'');setCaseId(params.get('ticket')||'');setView(routeView(params));setGroup(Number(params.get('group'))||0);setTagFilter(params.get('tag')||'');setTeamFilter(params.get('team')||'');setSearch('');setQuery('');setPage(1);setSelected(null);setConversation(null);if(matchMedia('(max-width:1100px)').matches)setContext(false)};window.addEventListener('hashchange',hash);return()=>window.removeEventListener('hashchange',hash)},[])
 useEffect(()=>{void api<typeof options>('/desk/options').then(setOptions).catch(e=>setError(e.message))},[])
 useEffect(()=>{let current=true;if(isQueueView(view)){setTickets([]);setLoading(false);return()=>{current=false}}if(source==='chat'&&!caseId){setTickets([]);setLoading(false);return()=>{current=false}}const silent=liveSilent.current;liveSilent.current=false;if(!silent){setLoading(true);setError('')}const args=new URLSearchParams({view:isClassicView(view)?view:'all',q:caseId?'id:'+caseId:query,page:String(page),sort,sort_dir:sortDir});if(group)args.set('group_id',String(group));if(customer)args.set('customer_id',customer);if(source)args.set('source',source);if(tagFilter)args.set('tag',tagFilter);if(teamFilter)args.set('team',teamFilter)
  api<{items:TicketWithFields[];next_page:number|null}>('/desk/tickets?'+args).then(data=>{if(current){setTickets(data.items);setNext(data.next_page);setSelected(old=>caseId?(data.items.find(t=>t.id===Number(caseId))?.id??null):data.items.some(t=>t.id===old)?old:window.matchMedia('(min-width: 761px)').matches?data.items[0]?.id??null:null)}}).catch(e=>{if(current)setError(e.message)}).finally(()=>{if(current)setLoading(false)});return()=>{current=false}
 },[view,query,group,page,refresh,customer,caseId,source,sort,sortDir,tagFilter,teamFilter,liveQueue])
 async function loadSla(ticketId:number,guard:()=>boolean,preserveExisting=false){
  const req=++slaRequest.current
  setSlaState(old=>({status:'loading',policy:preserveExisting?old.policy:null,error:''}))
  try{
   const res=await api<{policy:SlaPolicy|null}>('/desk/tickets/'+ticketId+'/sla')
   if(guard()&&slaRequest.current===req){
    setSlaState({status:res.policy?'ready':'unconfigured',policy:res.policy,error:''})
   }
  }catch(e){
   if(guard()&&slaRequest.current===req){
    setSlaState(old=>({status:'error',policy:preserveExisting?old.policy:null,error:(e as Error).message}))
   }
  }
 }
 // Live updates (local core): a changed ticket refreshes the queue, and the open conversation if it is that ticket,
 // quietly (no loading state, drafts untouched). Hints are batched for a second so a burst is one re-read.
 useEffect(()=>{let pending:number[]=[];let timer:ReturnType<typeof setTimeout>|null=null
  const flush=()=>{timer=null;const ids=pending;pending=[];liveSilent.current=true;setLiveQueue(n=>n+1);if(activeTicket.current&&ids.includes(activeTicket.current)){liveThreadSilent.current=true;setLiveThread(n=>n+1)}}
  const stop=subscribeLiveDesk({ticket:ids=>{pending.push(...ids);if(!timer)timer=setTimeout(flush,1000)}})
  return()=>{stop();if(timer)clearTimeout(timer)}},[])
 useEffect(()=>{if(!selected){slaRequest.current++;setConversation(null);setSlaState({status:'idle',policy:null,error:''});return}let current=true;const silentThread=liveThreadSilent.current;liveThreadSilent.current=false;if(!silentThread){setThreadLoading(true);setThreadError('');setConversation(null)}
 api<ConversationWithCore>('/desk/tickets/'+selected).then(data=>{if(current){setConversation(data);if(data.read===false)void api('/desk/tickets/'+selected+'/read','POST',{}).catch(()=>{});const savedMode=sessionStorage.getItem(`priyo-draft:${user.id}:${data.ticket.id}:mode`);setMode(restoreDraftMode(savedMode,!!sessionStorage.getItem(`priyo-draft:${user.id}:${data.ticket.id}`),data.can_reply_email,sessionStorage.getItem(`priyo-draft:${user.id}:${data.ticket.id}:internal-knowledge`)==='1',data.can_reply_web,false,!!data.can_reply_channel))}}).catch(e=>{if(current)setThreadError(e.message)}).finally(()=>{if(current)setThreadLoading(false)})
 void loadSla(selected,()=>current&&activeTicket.current===selected,false)
 return()=>{current=false}
 },[selected,refresh,liveThread])
 useEffect(()=>{if(!conversation||conversation.channel!=='chat'){setChatSession(null);setChatSessionKnown(false);setChatMessages([]);return}let live=true;setChatSessionKnown(false);void api<{id:string;state:string;visitor_id:string;messages:{id:string;sender:string;body:string;created_at:string}[]}>(`/chat/tickets/${conversation.ticket.id}/session`).then(d=>{if(!live)return;setChatSession({id:d.id,state:d.state,visitor_id:d.visitor_id});setChatMessages(d.messages??[]);setChatSessionKnown(true);if(d.state!=='closed'&&mode==='note'&&!body&&!internalDraft)chooseMode('chat')}).catch(()=>{if(live){setChatSession(null);setChatMessages([]);setChatSessionKnown(true)}});return()=>{live=false}},[conversation?.ticket?.id])
 useEffect(()=>{if(!chatSession||chatSession.state==='closed')return;const timer=setInterval(()=>{void api<{id:string;state:string;visitor_id:string;messages:{id:string;sender:string;body:string;created_at:string}[]}>(`/chat/sessions/${chatSession.id}`).then(d=>{setChatSession(old=>old?{...old,state:d.state}:old);setChatMessages(d.messages??[])}).catch(()=>{})},15000);return()=>clearInterval(timer)},[chatSession?.id,chatSession?.state])
 const draftKey=(id:number)=>`priyo-draft:${user.id}:${id}`
 const internalDraft=selected?(internalDrafts[selected]??sessionStorage.getItem(draftKey(selected)+':internal-knowledge')==='1'):false
 const files=selected?fileDrafts[selected]??[]:[]
 const body=selected?(drafts[selected]??sessionStorage.getItem(draftKey(selected))??''):''
 const richHtml=selected?(richDrafts[selected]??sessionStorage.getItem(draftKey(selected)+':html')??''):''
 function setRichHtml(value:string){if(!selected)return;setRichDrafts(old=>({...old,[selected]:value}));if(value)sessionStorage.setItem(draftKey(selected)+':html',value);else sessionStorage.removeItem(draftKey(selected)+':html')}
 function setBody(value:string){if(!selected)return;setDrafts(old=>({...old,[selected]:value}));if(value){sessionStorage.setItem(draftKey(selected),value);sessionStorage.setItem(draftKey(selected)+':mode',mode)}else {sessionStorage.removeItem(draftKey(selected));sessionStorage.removeItem(draftKey(selected)+':internal-knowledge');setInternalDrafts(old=>({...old,[selected]:false}))}}
 function clearDraft(id:number){
  setDrafts(old=>({...old,[id]:''}));setFileDrafts(old=>({...old,[id]:[]}));setRichDrafts(old=>({...old,[id]:''}));sessionStorage.removeItem(draftKey(id));sessionStorage.removeItem(draftKey(id)+':html');sessionStorage.removeItem(draftKey(id)+':internal-knowledge');setInternalDrafts(old=>({...old,[id]:false}))
 }
 function updateFiles(files:File[]){
  if(!selected)return
  sessionStorage.setItem(draftKey(selected)+':mode',mode)
  setFileDrafts(old=>({...old,[selected]:files}))
 }
 useEffect(()=>{if(!selected)return;const key=draftKey(selected)+':request';requestId.current=sessionStorage.getItem(key)||crypto.randomUUID();setUncertain(!!sessionStorage.getItem(key))},[selected,user.id])
 /* F4 — the timeline jumps to the newest message when messages are
    appended to the conversation already on screen (a reply sent, a
    live-chat message arriving). Opening a ticket is different: the
    conversation starts at the top so "Ticket opened" and the first
    message header are visible. The old effect scrolled to the bottom
    on every load, which at 390px hid "Ticket opened" under the case
    title (scrollTop 224 for ticket 10430) whenever the thread overflowed
    the short viewport at all. */
 const timelineTicket=useRef<number|null>(null)
 useEffect(()=>{
  if(!messages.current)return
  if(selected===null){timelineTicket.current=null;return}
  if(timelineTicket.current!==selected){timelineTicket.current=selected;messages.current.scrollTop=0;return}
  messages.current.scrollTop=messages.current.scrollHeight
 },[conversation?.messages.length,chatMessages.length,selected])
 useEffect(()=>{if(!notice)return;const timer=setTimeout(()=>setNotice(''),7000);return()=>clearTimeout(timer)},[notice])
 useEffect(()=>{if(!files.length)return;const warn=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue=''};window.addEventListener('beforeunload',warn);return()=>window.removeEventListener('beforeunload',warn)},[files.length])
 function chooseView(value:View){setCaseId('');setBulkFailures([]);setView(value);setPage(1);setSelected(null);setConversation(null);const params=new URLSearchParams({view:value});if(customer)params.set('customer',customer);if(source)params.set('source',source);if(group)params.set('group',String(group));location.hash='tickets?'+params}
 function applyFilters(filters:ViewFilters){
  if(filters.view&&isClassicView(filters.view as View)&&filters.view!==view)chooseView(filters.view as View)
  if(filters.group_id!==undefined&&filters.group_id!==null)setGroup(filters.group_id)
  if(filters.source!==undefined&&filters.source!==null)setSource(ticketSource(filters.source))
  if(filters.tag!==undefined&&filters.tag!==null)setTagFilter(filters.tag)
  if(filters.due!==undefined&&filters.due!==null)setDueBand(filters.due as DueBand)
  setPage(1)
 }
 function applyView(viewDef:CustomView){
  setActiveViewId(viewDef.id);setSort(viewDef.sort);setSortDir(viewDef.sort_dir);setWorkMode(viewDef.work_mode)
  setQueueLayout(viewDef.layout);setLayout(viewDef.layout==='table'?'list':'split')
  applyFilters(viewDef.filters)
 }
 function clearView(){setActiveViewId(null);setSort('updated');setSortDir('desc');setWorkMode('status');setQueueLayout('classic');setLayout('split');setTagFilter('');setDueBand(null);setPage(1)}
 function chooseMode(value:DraftMode){if(sending||uncertain||!canChangeDraftMode(mode,value,!!body,files.length>0,internalDraft))return;setMode(value);if(selected)sessionStorage.setItem(draftKey(selected)+':mode',value);requestId.current=crypto.randomUUID()}
 const visibleTickets=dueBand?tickets.filter(t=>dueBandMatch(t.fields?.due_date,dueBand,new Date(),user.timezone)):tickets
 const groupedTickets=workMode==='status'?null:groupTicketsByWorkMode(visibleTickets,workMode)
 const ccList=splitAddresses(cc);const bccList=splitAddresses(bcc)
 const ccValid=ccList.every(a=>emailPattern.test(a))&&ccList.length<=5
 const bccValid=bccList.every(a=>emailPattern.test(a))&&bccList.length<=5
 const forwardValid=emailPattern.test(forwardTo.trim())
 const effectiveBody=rich&&mode!=='note'?htmlToPlainText(richHtml):body
 function setComposerOpenStored(open:boolean){setComposerOpen(open);try{localStorage.setItem('priyo:composer-open',open?'1':'0')}catch{}}
 function setTabsOpenStored(open:boolean){setTabsOpen(open);try{localStorage.setItem('priyo:tabs-open',open?'1':'0')}catch{}}
 function setComposerHeightStored(height:number|null){setComposerHeight(height);try{if(height===null)localStorage.removeItem('priyo:composer-height');else localStorage.setItem('priyo:composer-height',String(height))}catch{}}
 function startComposerResize(e:React.PointerEvent){if(!composerBox.current)return;e.preventDefault();const box=composerBox.current;const startY=e.clientY;const startHeight=box.getBoundingClientRect().height;const pane=box.parentElement;const maxHeight=pane?Math.floor(pane.getBoundingClientRect().height*0.55):600;const move=(ev:PointerEvent)=>{setComposerHeightStored(Math.max(160,Math.min(maxHeight,startHeight+(startY-ev.clientY))))};const up=()=>{window.removeEventListener('pointermove',move);window.removeEventListener('pointerup',up)};window.addEventListener('pointermove',move);window.addEventListener('pointerup',up)}
 function composerResizeKeys(e:React.KeyboardEvent){if(e.key!=='ArrowUp'&&e.key!=='ArrowDown')return;e.preventDefault();const current=composerBox.current?.getBoundingClientRect().height??300;setComposerHeightStored(Math.max(160,Math.min(600,current+(e.key==='ArrowUp'?20:-20))))}
 function mergedTimeline(){if(!conversation)return [] as Message[];const chat=chatMessages.map((m,i)=>({id:-i-1,created_at:m.created_at,from:m.sender==='visitor'?conversation.customer.name:user.name,to:conversation.customer.email||'',body:m.body,type:'chat',sender:m.sender==='visitor'?'Customer':'Support agent',internal:false,channel:'chat',visibility:'public' as const,delivery:null,attachments:[]} as Message));return [...conversation.messages,...chat].sort((a,b)=>new Date(a.created_at).getTime()-new Date(b.created_at).getTime())}
 async function sendChat(override=false){
  if(!conversation||!chatSession||chatSession.state!=='active'||!body.trim()||sending||uncertain)return
  setSending(true);setThreadError('');setGuard(null)
  try{
   const res=await api<{message:{id:string;sender:string;body:string;created_at:string}}>('/chat/sessions/'+chatSession.id+'/messages','POST',{sender:'agent',body:body.trim(),guard_override:override||undefined})
   clearDraft(conversation.ticket.id);setChatMessages(old=>[...old,res.message]);setNotice(preview?'Sample live-chat reply saved. No message was sent to a real visitor.':'Live-chat reply sent. Delivery to the visitor is not confirmed.')
  }catch(e){const g=guardFindings(e);if(g)setGuard(g);else setThreadError((e as Error).message)}
  finally{setSending(false)}
 }
 async function acceptChat(){
  if(!chatSession||chatSession.state!=='waiting'||sending)return
  setSending(true);setThreadError('')
  try{const updated=await api<{id:string;state:string;visitor_id:string}>(`/chat/sessions/${chatSession.id}/accept`,'POST',{});setChatSession(updated);setNotice('Chat accepted. You can reply to the visitor now.')}
  catch(e){setThreadError((e as Error).message)}
  finally{setSending(false)}
 }
 async function send(override=false){
  if(mode==='chat'){await sendChat(override);return}
  if(!conversation||conversation.ticket.id!==selected||!conversation.can_write||!effectiveBody.trim()||sending||uncertain||(mode!=='note'&&(internalDraft||(mode==='email'?!conversation.can_reply_email:mode==='channel'?!conversation.can_reply_channel:!conversation.can_reply_web))))return
  if((mode==='email'||forwarding)&&(!ccValid||!bccValid))return
  if(forwarding&&!forwardValid)return
  const id=conversation.ticket.id;const number=conversation.ticket.number;const key=draftKey(id)+':request'
  const sendId=requestId.current
  const sendMode:DraftMode|'forward'=forwarding?'forward':mode
  setSending(true);setThreadError('');setGuard(null);sessionStorage.setItem(draftKey(id)+':mode',mode)
  try{
   const attachments=await Promise.all(files.map(encodeFile))
   sessionStorage.setItem(key,sendId)
   const response=await api<{status:string;delivery:string}>('/desk/tickets/'+id+'/messages','POST',{request_id:sendId,mode:sendMode,body:rich&&mode!=='note'?richHtml:body.trim(),content_type:rich&&mode!=='note'?'text/html':'text/plain',cc:sendMode==='email'||sendMode==='forward'?ccList:undefined,bcc:sendMode==='email'||sendMode==='forward'?bccList:undefined,reply_all:sendMode==='email'?replyAll:undefined,signature:(sendMode==='email'||sendMode==='web'||sendMode==='channel')&&useSignature&&!!signature?.text||undefined,quote:sendMode==='email'&&quoteCustomer||undefined,mentions:sendMode==='note'?mentionedIds(body,mentions):undefined,to:sendMode==='forward'?forwardTo.trim():undefined,attachments,guard_override:override||undefined})
   if(response.status!=='posted')throw new Error('The helpdesk did not confirm saving this message.')
   clearDraft(id);setMentions([]);setCc('');setBcc('');setReplyAll(false);setForwarding(false);setForwardTo('');sessionStorage.removeItem(key);if(activeTicket.current===id)requestId.current=crypto.randomUUID();setRefresh(n=>n+1);setNotice(preview?'Sample message saved. No message was sent to a real customer.':sendMode==='forward'?'Forward sent.':mode==='note'?'Private note added.':mode==='web'?'Public web reply saved in the request history.':'Reply queued in the helpdesk. Delivery is not yet confirmed.')
  }catch(e){
   const submitted=!!sessionStorage.getItem(key)
   const rejected=e instanceof ApiError&&[413,422,424].includes(e.status)
   if(rejected)sessionStorage.removeItem(key)
   const g=guardFindings(e)
   if(g){if(activeTicket.current===id)setGuard(g);else setNotice('The message for ticket #'+number+' was not sent: the reply safety check found something to fix.')}
   else if(activeTicket.current===id){
    setUncertain(submitted&&!rejected)
    setThreadError((e as Error).message+(submitted&&!rejected?' Check the conversation before starting another send.':''))
   }else setNotice(submitted&&!rejected?'The send for ticket #'+number+' is unconfirmed. Check that conversation before resending.':'The message for ticket #'+number+' was not saved.')
  }
  finally{setSending(false)}
 }
 async function checkSend(){
  if(!selected||checking)return
  const id=selected;const key=draftKey(id)+':request';const saved=sessionStorage.getItem(key)
  if(!saved)return
  setChecking(true)
  try{const receipt=await api<{status:string;article_id:number|null}>('/desk/tickets/'+id+'/messages/'+saved)
   if(activeTicket.current!==id)return
   if(receipt.status==='posted'){clearDraft(id);sessionStorage.removeItem(key);setUncertain(false);setThreadError('');requestId.current=crypto.randomUUID();setRefresh(n=>n+1);setNotice(preview?'Sample message was saved.':sessionStorage.getItem(draftKey(id)+':mode')==='note'?'Private note added.':sessionStorage.getItem(draftKey(id)+':mode')==='web'?'Public web reply saved in the request history.':'Your reply was saved in the helpdesk. Delivery is not confirmed.')}
   else setThreadError(receipt.status==='rejected'?'The service rejected this send. Review the conversation before starting a new send.':receipt.status==='unknown'?'This send has no confirmed result. Check the conversation before starting a new send.':'This request is still processing or was interrupted. Check the conversation before starting a new send.')
  }catch(e){if(activeTicket.current===id)setThreadError((e as Error).message)}finally{setChecking(false)}
 }
 async function refreshConversation(){
  if(!selected||refreshingConversation||sending||checking)return
  const id=selected;const epoch=++refreshEpoch.current
  setRefreshingConversation(true);setThreadError('')
  const guard=()=>activeTicket.current===id&&refreshEpoch.current===epoch
  void loadSla(id,guard,true)
  try{const current=await api<ConversationWithCore>('/desk/tickets/'+id)
   if(guard())setConversation(current)
  }catch(e){if(guard()){
   if(e instanceof ApiError&&[401,403,404].includes(e.status))setConversation(null)
   setThreadError('Could not refresh this conversation. Displayed status may be out of date. '+(e as Error).message)
  }}finally{if(refreshEpoch.current===epoch)setRefreshingConversation(false)}
 }
 async function snoozeTicket(stateId:number,iso:string){if(!conversation)return;setThreadError('');try{await api('/desk/tickets/'+conversation.ticket.id,'PUT',{updated_at:conversation.ticket.updated_at,state_id:stateId,pending_time:iso});setRefresh(n=>n+1);setNotice('Snoozed. It comes back at the time you chose.')}catch(e){setThreadError((e as Error).message)}}
 async function change(field:string,value:number,updatedAt?:string){if(!conversation)return;setThreadError('');try{await api('/desk/tickets/'+conversation.ticket.id,'PUT',{updated_at:updatedAt??conversation.ticket.updated_at,[field]:value});setConflict(null);setConflictField(null);setRefresh(n=>n+1);setNotice('Ticket updated.')}catch(e){if(e instanceof ApiError&&e.status===409&&isTicketConflict(e.detail)){setConflict(e.detail);setConflictField({field,value});return}setThreadError((e as Error).message)}}  async function retryConflict(){if(!conflict||!conflictField||!conversation)return;try{const current=await api<ConversationWithCore>('/desk/tickets/'+conversation.ticket.id);setConversation(current);await change(conflictField.field,conflictField.value,current.ticket.updated_at)}catch(e){setThreadError((e as Error).message)}}
 async function suggestDraft(){
  if(!ticket||suggesting||sending||uncertain)return
  setSuggesting(true);setThreadError('')
  try{
   const res=await api<{draft:string;note:string;suggestion_id:string|null;label:string;grounded:boolean;grounding_problems:string[];sources:{id:number;title:string}[]}>(`/desk/tickets/${ticket.id}/copilot-suggest`,'POST',{mode})
   if(!res.draft){setNotice(res.note||'No matching approved articles found.');return}
   if(!res.grounded){setThreadError('Copilot suggestion is not grounded in approved sources ('+(res.grounding_problems||[]).join('; ')+'). It was not inserted.');return}
   setBody(body?`${body.trimEnd()}\n\n${res.draft}`:res.draft)
   setNotice(`Model output — review before sending. Grounded in ${res.sources.length} approved source(s).`)
  }catch(e){setThreadError((e as Error).message)}finally{setSuggesting(false)}
 }
 async function autoRoute(){
  if(!ticket||autoRouting)return;setAutoRouting(true);setThreadError('')
  try{const res=await api<{matched:string|null;applied:boolean}>(`/desk/tickets/${ticket.id}/auto-route`,'POST',{});if(res.applied){setRefresh(n=>n+1);setNotice(`Routed by rule: ${res.matched}`)}else setNotice('No routing rule matched this ticket.')}
  catch(e){setThreadError((e as Error).message)}finally{setAutoRouting(false)}
 }
 async function applyBulk(){
  if(!bulkIds.length||bulkBusy)return
  const body:{ticket_ids:number[];state_id?:number;priority_id?:number;owner_id?:number}={ticket_ids:bulkIds.slice(0,25)}
  if(bulkState)body.state_id=Number(bulkState)
  if(bulkPriority)body.priority_id=Number(bulkPriority)
  if(bulkOwner==='me')body.owner_id=user.id
  else if(bulkOwner==='unassign')body.owner_id=1
  if(!body.state_id&&!body.priority_id&&!body.owner_id)return
  setBulkBusy(true);setError('');setBulkFailures([])
  try{const res=await api<{updated:number[];failed:{ticket_id:number;detail:string;code?:string}[]}>('/desk/tickets/bulk','POST',body);const conflicts=res.failed.filter(f=>f.code==='ticket_conflict');if(!res.failed.length){setBulkIds([]);setBulkState('');setBulkPriority('');setBulkOwner('');setBulkFailures([])}else setBulkFailures(formatBulkFailures(res.failed,tickets));setRefresh(n=>n+1);if(conflicts.length)setError(`${conflicts.length} ticket(s) changed while you were working. Refresh the queue before applying again.`);setNotice(res.failed.length?`Updated ${res.updated.length} ticket(s); ${res.failed.length} failed.`:`Updated ${res.updated.length} ticket(s).`)}
  catch(e){setError((e as Error).message)}finally{setBulkBusy(false)}
 }
 async function applyBulkTags(action:'add'|'remove'){
  const tag=bulkTag.trim().toLowerCase()
  if(!bulkIds.length||!tag||bulkBusy)return
  setBulkBusy(true);setError('');setBulkFailures([])
  try{const res=await api<{updated:number[];failed:{ticket_id:number;detail:string;code?:string}[]}>('/desk/tickets/bulk','POST',{ticket_ids:bulkIds.slice(0,25),[action==='add'?'tags_add':'tags_remove']:[tag]});if(!res.failed.length){setBulkIds([]);setBulkTag('');setBulkFailures([])}else setBulkFailures(formatBulkFailures(res.failed,tickets));setRefresh(n=>n+1);setNotice(res.failed.length?`Tag ${action==='add'?'added to':'removed from'} ${res.updated.length} ticket(s); ${res.failed.length} failed.`:`Tag ${action==='add'?'added to':'removed from'} ${res.updated.length} ticket(s).`)}
  catch(e){setError((e as Error).message)}finally{setBulkBusy(false)}
 }
 async function applyBulkSpam(){
  if(!bulkIds.length||bulkBusy)return
  if(!window.confirm(`Mark ${bulkIds.length} ticket(s) as spam? They will be closed.`))return
  setBulkBusy(true);setError('');setBulkFailures([])
  try{const res=await api<{updated:number[];failed:{ticket_id:number;detail:string;code?:string}[]}>('/desk/tickets/bulk','POST',{ticket_ids:bulkIds.slice(0,25),spam:true});if(!res.failed.length){setBulkIds([]);setBulkFailures([])}else setBulkFailures(formatBulkFailures(res.failed,tickets));setRefresh(n=>n+1);setNotice(res.failed.length?`Marked ${res.updated.length} ticket(s) as spam; ${res.failed.length} failed.`:`Marked ${res.updated.length} ticket(s) as spam.`)}
  catch(e){setError((e as Error).message)}finally{setBulkBusy(false)}
 }
 const ticket=conversation?.ticket;
 const closedStateId=options.states.find(s=>s.name.toLowerCase()==='closed')?.id
 const openStateId=options.states.find(s=>s.name.toLowerCase()==='open')?.id
 const ticketClosed=(ticket?.state||'').toLowerCase()==='closed'
 async function resolveTicket(){if(!conversation||!ticket||!closedStateId||sending)return;await change('state_id',closedStateId)}
 async function reopenTicket(){if(!conversation||!ticket||!openStateId||sending)return;await change('state_id',openStateId)}
 const composerError=!!(threadError||uncertain)
 const composerDescribedByValue=composerDescribedBy({hasError:composerError,hasInternalNote:internalDraft,hasChannelNote:!!conversation&&conversation.channel!=='chat'&&!conversation.can_reply_email&&!conversation.can_reply_web&&!conversation.can_reply_channel,hasWebNote:mode==='web'&&!!conversation&&!conversation.can_reply_web,hasPrivateDraftNote:mode==='note'&&!!body&&!internalDraft})
 queueIdsRef.current=groupedTickets?groupedTickets.flatMap(([,items])=>items.map(t=>t.id)):visibleTickets.map(t=>t.id)
 const now=Date.now()
 function ticketCard(t:TicketWithFields){
  const channel=t.create_article_type||t.fields?.channel||''
  const tone=priorityTone(t.priority)
  const waiting=customerWaitingMs(t,now)
  const unassigned=t.owner_id===1||!t.owner||t.owner==='-'
  const checked=bulkIds.includes(t.id)
  return <div key={t.id} className={'ticket-card-row'+(checked?' is-checked':'')}>
   <input type="checkbox" className="ticket-card-check" aria-label={`Select ticket #${t.number}`} checked={checked} onChange={e=>toggleBulk(t.id,e.target.checked)}/>
   <button className={'ticket-list-item '+(selected===t.id?'selected':'')+(t.unread?' inc16-unread':'')+(queueLayout==='compact'?' inc16-compact-item':'')} onClick={()=>setSelected(t.id)} aria-current={selected===t.id?'true':undefined}><span className={'ticket-avatar color-'+t.customer_id%5}>{initials(t.customer||'Customer')}</span><span className="ticket-item-copy"><span className="ticket-item-meta"><strong>{t.unread&&<span className="inc16-unread-dot" role="img" aria-label="Unread ticket" title="Unread ticket"/>}{t.customer||'Customer'}</strong><time dateTime={t.updated_at} title={'Updated '+dateTime(t.updated_at)}>{new Intl.DateTimeFormat(undefined,{hour:'numeric',minute:'2-digit',timeZone:user.timezone}).format(new Date(t.updated_at))}</time></span><span className="ticket-item-title" title={t.title}>{t.title}</span><span className="ticket-item-bottom">{channel&&<span className="ticket-card-channel" title={channelName(channel)}><Channel type={channel} size={12}/><span className="sr-only">{channelName(channel)}</span></span>}<span>#{t.number}</span><State name={t.state||'open'}/>{tone!=='normal'&&<span className={'ticket-priority-label tone-'+tone}>{priorityLabel(t.priority||'')}</span>}{t.spam&&<span title="Marked as spam">Spam</span>}<span className={'ticket-card-owner'+(unassigned?' is-unassigned':'')} title={unassigned?'No owner yet':'Owner: '+t.owner}>{unassigned?'Unassigned':t.owner}</span></span>{(t.fields?.due_date||waiting!==null||(t.fields?.tags??[]).length>0)&&<span className="inc16-card-chips">{waiting!==null&&<span className={'ticket-waiting tone-'+waitLevel(waiting)} title="Time since the customer's last message without a reply">Waiting {formatWait(waiting)}</span>}{t.fields?.due_date&&<span className={'inc16-due-chip '+(new Date(t.fields.due_date)<new Date()?'overdue':'')}>{countdownLabel(t.fields.due_date)}</span>}{(t.fields?.tags??[]).slice(0,2).map(tag=><span key={tag} className={'inc16-tag-chip'+labelColorClass(labelStyles[tag]?.color)} title={labelStyles[tag]?.description||undefined}>{tag}</span>)}</span>}</span></button>
  </div>
 }
 function openTicket(id:number){location.hash='tickets?ticket='+id}
 /* Merge / Split / Link live in the inspector's Linked cases section:
    the ticket More menu opens the inspector there and moves focus to
    the section heading, so the actions are one click away. */
 function openLinkedCases(){setContext(true);window.setTimeout(()=>{const el=document.getElementById('linked-cases');el?.scrollIntoView({block:'nearest'});(el?.querySelector('h3') as HTMLElement|null)?.focus()},60)}
 /* Top-nav redesign round 2: the ticket-views sidebar is docked and
    always visible at desktop widths — no rail/hidden states, no toggle
    cycle. At <=1100px it is a drawer (navigationOpen) opened from the
    queue header and closed from its own close button. */
 const bulkControls=(narrow:boolean)=><>{bulkIds.length>0&&<div className="desk-bulk-bar" role="region" aria-label="Bulk ticket actions"><strong>{bulkIds.length} selected</strong><select aria-label="Bulk status" value={bulkState} disabled={bulkBusy} onChange={e=>setBulkState(e.target.value)}><option value="">Status…</option>{options.states.map(s=><option key={s.id} value={s.id}>{stateLabel(s.name)}</option>)}</select><select aria-label="Bulk priority" value={bulkPriority} disabled={bulkBusy} onChange={e=>setBulkPriority(e.target.value)}><option value="">Priority…</option>{options.priorities.map(p=><option key={p.id} value={p.id}>{priorityLabel(p.name)}</option>)}</select><select aria-label="Bulk owner" value={bulkOwner} disabled={bulkBusy} onChange={e=>setBulkOwner(e.target.value)}><option value="">Owner…</option><option value="me">Assign to me</option><option value="unassign">Unassign</option></select><button type="button" className="desk-primary" disabled={bulkBusy||(!bulkState&&!bulkPriority&&!bulkOwner)} onClick={()=>void applyBulk()}>{bulkBusy?'Applying…':'Apply'}</button>{(()=>{const more=<span className="inc16-card-chips"><Tag size={13}/><input aria-label="Bulk tag" maxLength={40} placeholder="tag" value={bulkTag} disabled={bulkBusy} onChange={e=>setBulkTag(e.target.value)}/><button type="button" className="desk-secondary" disabled={bulkBusy||!bulkTag.trim()} onClick={()=>void applyBulkTags('add')}>Add tag</button><button type="button" className="desk-secondary" disabled={bulkBusy||!bulkTag.trim()} onClick={()=>void applyBulkTags('remove')}>Remove tag</button><button type="button" className="desk-secondary" disabled={bulkBusy} onClick={()=>void applyBulkSpam()}>Mark spam</button></span>;return narrow?<details className="desk-bulk-more"><summary>More actions</summary>{more}</details>:more})()}<button type="button" className="desk-secondary" disabled={bulkBusy} onClick={()=>{setBulkIds([]);setBulkFailures([])}}>Clear</button></div>}{bulkFailures.length>0&&<div className="desk-bulk-failures" role="alert"><strong>{bulkFailures.length} ticket{bulkFailures.length===1?'':'s'} could not be updated.</strong> The selection is kept — refresh the queue, then apply again.<ul>{bulkFailures.map(f=><li key={f.ticket_id}>Ticket {f.ticket_number!==null?'#'+f.ticket_number:'ID '+f.ticket_id} — {f.reason}</li>)}</ul></div>}</>
 function toggleBulk(id:number,on:boolean){setBulkIds(old=>on?(old.length<25&&!old.includes(id)?[...old,id]:old):old.filter(x=>x!==id))}
 function chooseColumns(next:TicketColumnKey[]){setTableColumns(next);saveTicketColumns(next)}
 function sortByColumn(key:'created'|'updated'|'due_date'|'waiting'){if(sort===key)setSortDir(sortDir==='asc'?'desc':'asc');else{setSort(key);setSortDir(key==='due_date'?'asc':'desc')}setPage(1)}
 function tableCell(t:TicketWithFields,key:TicketColumnKey){
  const channel=t.create_article_type||t.fields?.channel||''
  switch(key){
   case 'customer':return t.customer||'—'
   case 'status':return <State name={t.state||'open'}/>
   case 'owner':return t.owner_id===1||!t.owner||t.owner==='-'?<span className="ticket-cell-muted">Unassigned</span>:t.owner
   case 'priority':return <span className={'ticket-priority-label tone-'+priorityTone(t.priority)}>{priorityLabel(t.priority||'')}</span>
   case 'channel':return channel?<span className="ticket-channel-cell"><Channel type={channel}/>{channelName(channel)}</span>:'—'
   case 'due':return t.fields?.due_date?<span className={'inc16-due-chip '+(new Date(t.fields.due_date)<new Date()?'overdue':'')}>{countdownLabel(t.fields.due_date)}</span>:'—'
   case 'waiting':{const ms=customerWaitingMs(t,now);return ms===null?'—':<span className={'ticket-waiting tone-'+waitLevel(ms)}>{formatWait(ms)}</span>}
   case 'created':return dateTime(t.created_at)
   case 'updated':return dateTime(t.updated_at)
   case 'tags':return (t.fields?.tags??[]).length?<span className="inc16-card-chips">{(t.fields?.tags??[]).slice(0,3).map(tag=><span key={tag} className={'inc16-tag-chip'+labelColorClass(labelStyles[tag]?.color)}>{tag}</span>)}</span>:'—'
   case 'group':return t.group||'—'
  }
 }
 return<div className={'ticket-desk '+(selected?'ticket-is-open':'')} ref={deskRef}>
  <InboxNavigation user={user} groups={groups} view={view} group={group} channel={source} counts={viewCounts} open={navigationOpen} onClose={onCloseNavigation} onView={v=>chooseView(v)} panelRef={viewsPanel} mode="expanded" hiddenPane={false} onGroup={id=>{setGroup(id);setPage(1);setSelected(null);setConversation(null);onCloseNavigation()}}/>
  {previewId!==null&&<TicketPreview ticketId={previewId} onClose={()=>setPreviewId(null)} onOpen={id=>{setPreviewId(null);setSelected(id);setLayout('split');setQueueLayout('classic')}}/>}
  <main className={'desk-main '+(layout==='list'?'inbox-table-mode':'')}>
   {source==='chat'&&!caseId?<LiveChatPanel user={user} groups={groups} preview={preview} heading={sourceLabel('chat')+' · '+viewNames[view]} onToggleNavigation={onToggleNavigation} viewsToggleRef={viewsToggleRef} navigationOpen={navigationOpen}/>:isImChannel(source)&&!caseId?<IMHub user={user} preview={preview}/>:isQueueView(view)?<div className="desk-ticket-columns">{view==='agent_queue'?<AgentQueueView agentId={user.id}/>:view==='team_queue'?<TeamQueueView groups={groups}/>:view==='tags'?<TagsView onSelectTicket={openTicket}/>:<ScheduledRepliesView onSelectTicket={openTicket}/>}</div>:<div ref={columnsRef} className={'desk-ticket-columns '+(layout==='list'?'table-layout ':'')+(context?'':'context-hidden')}>
    <section ref={queueRef} id="desk-queue" className="desk-ticket-list" aria-label="Ticket queue" style={!compact&&layout==='split'&&queueStored!==null?{width:queueEffective,flex:'none'}:undefined}>
     <header className="inbox-queue-header"><div><button ref={viewsToggleRef} type="button" className="desk-icon inbox-views-open" aria-label="Open ticket views" aria-controls="ticket-views" aria-expanded={navigationOpen} onClick={onToggleNavigation}><PanelLeft size={17}/><span className="inbox-views-open-label">Views</span></button><h1 title={source?sourceLabel(source)+' · '+viewNames[view]:viewNames[view]}>{source?sourceLabel(source)+' · '+viewNames[view]:viewNames[view]}</h1></div><a href="#tickets/new" className="desk-icon inbox-new-ticket" aria-label="New ticket" title="New ticket"><Plus size={18}/></a></header>
     <div className="inbox-queue-controls"><div className="inbox-queue-tabs" aria-label="Queue views">{([['open','Open'],['pending','Pending'],['closed','Closed']] as const).map(([key,label])=><button key={key} className={view===key?'active':''} aria-pressed={view===key} onClick={()=>chooseView(key)}>{label}</button>)}</div>{customer&&<button className="customer-filter" onClick={()=>{setCustomer('');location.hash='tickets'}}>Customer #{customer} ×</button>}</div>
     <TicketViewsBar views={customViews} activeViewId={activeViewId} onApplyView={applyView} onClearView={clearView} sort={sort} sortDir={sortDir} onSort={(s,d)=>{setSort(s);setSortDir(d);setPage(1)}} workMode={workMode} onWorkMode={setWorkMode} layout={queueLayout} onLayout={l=>{setQueueLayout(l);setLayout(l==='table'?'list':'split')}} savedFilters={savedFilters} onApplyFilter={(f:SavedFilter)=>applyFilters(f.filters)} onRefreshViews={refreshViews} searchControl={queueSearchOpen?<label className="desk-search queue-search-field"><Search size={15}/><input aria-label="Search conversations in this view" placeholder="Search conversations…" value={search} autoFocus onChange={e=>{setCaseId('');setSearch(e.target.value)}} onKeyDown={e=>{if(e.key==='Escape'){setQueueSearchOpen(false)}}}/><button type="button" className="desk-icon queue-search-close" aria-label="Close queue search" onClick={()=>{setQueueSearchOpen(false);setSearch('');setCaseId('')}}><X size={14}/></button></label>:<button type="button" className="desk-icon queue-search-trigger" aria-label="Search conversations in this view" title="Search conversations in this view" aria-expanded={false} onClick={()=>setQueueSearchOpen(true)}><Search size={15}/></button>}/>
     {caseId&&<div className="inbox-queue-controls" role="status"><span>Showing only ticket #{tickets.find(t=>t.id===Number(caseId))?.number??caseId}</span><button className="desk-secondary" onClick={()=>{setCaseId('');setPage(1)}}>Show all tickets</button></div>}
     {(tagFilter||dueBand||teamFilter)&&<div className="inbox-queue-controls" role="status"><span>{teamFilter?(teamFilter==='mine'?"My teams' tickets":'One team'):''}{teamFilter&&(tagFilter||dueBand)?' · ':''}{tagFilter?`Tag: ${tagFilter}`:''}{tagFilter&&dueBand?' · ':''}{dueBand?`Due: ${dueBand.replaceAll('_',' ')} (filtered on this page)`:''}</span><button className="desk-secondary" onClick={()=>{setTagFilter('');setDueBand(null);setPage(1);if(teamFilter){setTeamFilter('');location.hash='tickets?view='+view}}}>Clear filter</button></div>}
     {error&&<div className="desk-error" role="alert">{error}<button onClick={()=>setRefresh(n=>n+1)}>Try again</button></div>}
<div className="ticket-list-heading"><span title={(sort==='waiting'?'Longest waiting':sort==='due_date'?'Due date':sort==='created'?'Recently created':'Recently updated')+' · '+visibleTickets.length+' on this page'}>{sort==='waiting'?'Longest waiting':sort==='due_date'?'Due date':sort==='created'?'Recently created':'Recently updated'} · {visibleTickets.length} on this page</span><div className="queue-display-actions">{layout==='list'&&<div className="ticket-columns-menu" onKeyDown={e=>{if(e.key==='Escape'&&columnsOpen){e.stopPropagation();setColumnsOpen(false)}}}><button type="button" className="desk-icon" aria-label="Choose table columns" aria-expanded={columnsOpen} aria-controls="ticket-columns-panel" onClick={()=>setColumnsOpen(o=>!o)}><Columns3 size={14}/></button>{columnsOpen&&<div id="ticket-columns-panel" className="ticket-columns-panel" role="group" aria-label="Table columns"><strong>Columns</strong><p>Subject is always shown. Your choice is kept in this browser.</p><ul>{TICKET_COLUMNS.map(col=>{const on=tableColumns.includes(col.key);const i=tableColumns.indexOf(col.key);return <li key={col.key}><label><input type="checkbox" checked={on} disabled={on&&tableColumns.length===1} onChange={()=>chooseColumns(toggleTicketColumn(tableColumns,col.key))}/>{col.label}</label>{on&&<span><button type="button" className="desk-icon" aria-label={`Move ${col.label} earlier`} disabled={i===0} onClick={()=>chooseColumns(moveTicketColumn(tableColumns,col.key,-1))}><ArrowUp size={12}/></button><button type="button" className="desk-icon" aria-label={`Move ${col.label} later`} disabled={i===tableColumns.length-1} onClick={()=>chooseColumns(moveTicketColumn(tableColumns,col.key,1))}><ArrowDown size={12}/></button></span>}</li>})}</ul><button type="button" className="desk-secondary" onClick={()=>setColumnsOpen(false)}>Done</button></div>}</div>}<button className="desk-icon" aria-label="Refresh tickets" disabled={loading} onClick={()=>setRefresh(n=>n+1)}><RefreshCw size={13}/></button><button className="desk-icon" aria-label={layout==='list'?'Conversation layout':'Table layout'} onClick={()=>{setBulkIds([]);const nextLayout=layout==='list'?'split':'list';setLayout(nextLayout);setQueueLayout(nextLayout==='list'?'table':'classic')}}>{layout==='list'?<Columns2 size={14}/>:<List size={14}/>}</button></div></div>{loading?<div className="desk-loading" role="status">{[1,2,3,4,5].map(n=><div className="ticket-skeleton" key={n}><span/><i/><i/></div>)}<span className="sr-only">Loading tickets</span></div>:!tickets.length?<div className="desk-empty"><Inbox size={28}/><h2>No tickets in this view</h2><p>Try a different view or search.</p></div>:layout==='list'?<>{bulkControls(false)}<table className="desk-ticket-table"><thead><tr><th className="ticket-col-select"><input type="checkbox" aria-label="Select all visible tickets" checked={visibleTickets.length>0&&visibleTickets.slice(0,25).every(t=>bulkIds.includes(t.id))} onChange={e=>setBulkIds(e.target.checked?visibleTickets.slice(0,25).map(t=>t.id):[])}/></th><th>Subject</th>{tableColumns.map(key=>{const col=TICKET_COLUMNS.find(c=>c.key===key)!;const active=!!col.sort&&sort===col.sort;return <th key={key} aria-sort={active?(sortDir==="asc"?"ascending":"descending"):undefined}>{col.sort?<button type="button" className={"ticket-col-sort"+(active?" active":"")} onClick={()=>sortByColumn(col.sort!)} title={"Sort by "+col.label.toLowerCase()}>{col.label}{active&&(sortDir==="asc"?<ArrowUp size={12} aria-hidden="true"/>:<ArrowDown size={12} aria-hidden="true"/>)}</button>:col.label}</th>})}</tr></thead><tbody>{visibleTickets.map(t=><tr className={(selected===t.id?"selected ":"")+(t.unread?"inc16-unread":"")+(bulkIds.includes(t.id)?" is-checked":"")} key={t.id}><td className="ticket-col-select"><input type="checkbox" aria-label={`Select ticket #${t.number}`} checked={bulkIds.includes(t.id)} onChange={e=>toggleBulk(t.id,e.target.checked)}/></td><td className="ticket-col-subject"><button onClick={()=>{setSelected(t.id);setLayout("split")}}><small>#{t.number}</small>{t.unread&&<span className="inc16-unread-dot" role="img" aria-label="Unread ticket"/>}{t.title}</button><button type="button" className="desk-icon ticket-row-preview" aria-label={`Preview ticket #${t.number}`} title="Quick preview" onClick={()=>setPreviewId(t.id)}><Eye size={14}/></button></td>{tableColumns.map(key=><td key={key}>{tableCell(t,key)}</td>)}</tr>)}</tbody></table></>:<div className={'ticket-card-list'+(bulkIds.length?' has-selection':'')}>{bulkControls(true)}{groupedTickets?groupedTickets.map(([label,items])=><div key={label}><div className="inc16-workmode-group">{label} ({items.length})</div>{items.map(ticketCard)}</div>):visibleTickets.map(ticketCard)}</div>}<footer className="desk-pagination"><span>{tickets.length?`${(page-1)*30+1}–${(page-1)*30+tickets.length}`:'Page '+page}{next?'':' · last page'}</span><div><button aria-label="Previous ticket page" disabled={page===1||loading} onClick={()=>setPage(n=>n-1)}><ChevronLeft size={15}/></button><button aria-label="Next ticket page" disabled={!next||loading} onClick={()=>setPage(next!)}><ChevronRight size={15}/></button></div></footer>
    {/* Queue health lives here now, as one slim sticky strip at the foot
       of the queue — it no longer competes with the tabs and controls
       at the top. The sample-workspace note moved in with it. */}
    {(tickets.length>0||preview)&&(()=>{const oldestMs=tickets.length>0?oldestWaitingMs(tickets,Date.now()):null;const level=waitLevel(oldestMs);return <div className="queue-health queue-status-strip" aria-label="Queue health on this page">{tickets.length>0&&<><span><strong>{tickets.length}</strong> on this page</span><span><strong>{tickets.filter(t=>t.owner_id===1).length}</strong> unassigned</span><span><strong>{tickets.filter(t=>t.priority_id===3).length}</strong> high priority</span><span>Oldest waiting <strong>{formatWait(oldestMs??-1)}</strong></span>{level!=='ok'&&<span className={'queue-health-wait queue-health-wait-'+level} title={level==='critical'?'Needs attention — longest wait over 45 minutes':'Longest wait needs attention'}>{level==='critical'?'Wait over 45 min':'Long wait'}</span>}{(()=>{const byState=countByState(tickets);const entries=Object.entries(byState);if(entries.length<2)return null;return <span className="queue-health-states" role="img" aria-label={'States on this page: '+entries.map(([state,count])=>state+' '+count).join(', ')+(level!=='ok'?'. Longest wait '+formatWait(oldestMs??-1)+' — needs attention':'')}>{entries.map(([state,count])=><i key={state} className={'queue-health-state-'+((state==='open'||state==='new')&&level!=='ok'?'wait-'+level:state)} style={{width:((count/tickets.length)*100)+'%'}} title={state+' · '+count}/>)}</span>})()}</>}{preview&&<span className="queue-status-sample">Sample workspace · synthetic data</span>}</div>})()}
    </section>
    {layout==='split'&&!compact&&<PanelSplitter label="Resize ticket list" controlsId="desk-queue" value={queueEffective} minWidth={230} maxWidth={queueMax} panelSide="left" onChange={setQueueWidth} onReset={resetQueueWidth} onDraggingChange={setSplitterDragging}/>}
    {layout==='split'&&<><section className="desk-conversation" aria-label="Customer conversation">{threadLoading?<div className="desk-empty" role="status">Loading the conversation…</div>:!conversation?<div className="desk-empty"><MessageCircle size={32}/><h2>{threadError?'Could not open this conversation':'Select a ticket'}</h2><p>{threadError||'The conversation and customer context will appear here.'}</p></div>:<><header className="conversation-heading">
      <div className="conversation-person"><button className="desk-icon conversation-back" aria-label="Back to ticket queue" onClick={()=>setSelected(null)}><ChevronLeft size={18}/></button><span className={'thread-person-avatar color-'+conversation.customer.id%5}>{initials(conversation.customer.name)}</span><div><strong>{conversation.customer.name}</strong><span><Channel type={conversation.channel}/>{channelName(conversation.channel)}<span className="thread-ticket-number">#{ticket!.number}</span>{preview&&<span className="conversation-sample">Sample</span>}</span></div></div>
      <div className="conversation-head-actions">{(()=>{const i=visibleTickets.findIndex(t=>t.id===ticket!.id);if(i<0||visibleTickets.length<2)return null;const prev=visibleTickets[i-1],next=visibleTickets[i+1];return <div className="thread-stepper" role="group" aria-label="Move through the ticket list" title={`Ticket ${i+1} of ${visibleTickets.length} on this page of the list`}><button type="button" className="desk-icon" disabled={!prev} aria-label={prev?`Previous ticket in the list: #${prev.number}`:"No previous ticket on this page"} onClick={()=>prev&&setSelected(prev.id)}><ChevronUp size={16}/></button><span className="thread-stepper-pos" aria-hidden="true">{i+1}/{visibleTickets.length}</span><button type="button" className="desk-icon" disabled={!next} aria-label={next?`Next ticket in the list: #${next.number}`:"No next ticket on this page"} onClick={()=>next&&setSelected(next.id)}><ChevronDown size={16}/></button></div>})()}{!preview&&<a className="desk-icon" href={'#tickets?ticket='+ticket!.id} target="_blank" rel="noopener" title="Open this ticket in a new tab (a link you can share with colleagues)" aria-label="Open this ticket in a new tab"><ExternalLink size={16}/></a>}<button className="desk-icon" aria-label="Refresh conversation" aria-busy={refreshingConversation} title={refreshingConversation?'Refreshing conversation…':'Refresh conversation'} aria-disabled={threadLoading||refreshingConversation||sending||checking} disabled={threadLoading||sending||checking} onClick={()=>void refreshConversation()}><RefreshCw size={16}/></button><TicketActions ticketId={ticket!.id} ticketNumber={ticket!.number} canWrite={conversation.can_write} isManager={user.manager} isSpam={conversation.spam??false} onRefresh={()=>setRefresh(n=>n+1)} onNotice={setNotice} onSelectTicket={id=>setSelected(id)} isClosed={ticketClosed} onCloseTicket={()=>void resolveTicket()} onReopenTicket={()=>void reopenTicket()} onOpenLinkedCases={openLinkedCases}/><div className="thread-tools" ref={toolsWrap}><button ref={toolsButton} type="button" aria-label="Case tools" aria-haspopup="menu" aria-expanded={toolsOpen} onClick={()=>setToolsOpen(v=>!v)}><MoreHorizontal size={19}/></button>{toolsOpen&&<nav role="menu" aria-label="Case tools" onKeyDown={toolsKeyDown}><a role="menuitem" href={'#operations/approvals?ticket='+ticket!.id+'&group='+ticket!.group_id}>Approvals</a><a role="menuitem" href={'#operations/guides?ticket='+ticket!.id+'&group='+ticket!.group_id}>Guided assistance</a><a role="menuitem" href={'#operations/reviews?ticket='+ticket!.id+'&group='+ticket!.group_id}>Quality review</a></nav>}</div><button ref={inspectorToggleRef} type="button" className="desk-icon" onClick={()=>setContext(v=>!v)} aria-label={context?'Hide customer details (⌘I)':'Show customer details (⌘I)'} title={context?'Hide customer details (⌘I)':'Show customer details (⌘I)'}>{context?<PanelRightClose size={18}/>:<PanelRightOpen size={18}/>}</button></div>
     </header><div className="conversation-case-title"><h2 title={ticket!.title}>{ticket!.title}</h2><div className="case-title-pills"><State name={ticket!.state||'open'}/>{slaState.policy&&(()=>{const worst=worstSlaStatus(slaState.policy.first_response.status,slaState.policy.update?.status??'',slaState.policy.resolution.status);const meta=slaStatusMeta(worst);return<span className={meta.badgeClass} title={`SLA policy: ${slaState.policy.name}`}>SLA · {meta.label}</span>})()}{conversation.spam&&<span className="desk-state state-closed" title="Marked as spam">Spam</span>}{conversation.can_write&&closedStateId&&(ticketClosed?<button type="button" className="desk-secondary" disabled={sending||!openStateId} onClick={()=>void reopenTicket()}>Reopen</button>:<button type="button" className="desk-primary" disabled={sending} onClick={()=>void resolveTicket()}>Resolve</button>)}</div></div>
     <TicketPresence ticketId={ticket!.id} agentId={user.id}/>{(()=>{const all=mergedTimeline();const isPrivate=(m:(typeof all)[number])=>m.visibility==='private'||!!m.internal;const privateCount=all.filter(isPrivate).length;const shown=threadFilter==='all'?all:all.filter(m=>(threadFilter==='private')===isPrivate(m));const tabKeys=(e:React.KeyboardEvent)=>{if(e.key==='ArrowRight'||e.key==='ArrowLeft'||e.key==='Home'||e.key==='End'){e.preventDefault();chooseThreadTab(e.key==='Home'?'conversation':e.key==='End'?'history':threadTab==='conversation'?'history':'conversation',true)}};return <><div className="thread-bar"><div role="tablist" aria-label="Ticket sections" className="thread-tabs"><button type="button" role="tab" id="thread-tab-conversation" aria-selected={threadTab==='conversation'} aria-controls="thread-panel" tabIndex={threadTab==='conversation'?0:-1} onClick={()=>chooseThreadTab('conversation')} onKeyDown={tabKeys}>Conversation<span className="thread-count">{all.length}</span></button><button type="button" role="tab" id="thread-tab-history" aria-selected={threadTab==='history'} aria-controls="thread-panel" tabIndex={threadTab==='history'?0:-1} onClick={()=>chooseThreadTab('history')} onKeyDown={tabKeys}>History</button></div>{threadTab==='conversation'&&all.length>0&&<div role="group" aria-label="Show messages" className="thread-filter">{([['all','All',all.length],['public','Replies',all.length-privateCount],['private','Private notes',privateCount]] as const).map(([key,label,count])=><button type="button" key={key} aria-pressed={threadFilter===key} className={threadFilter===key?'active':''} onClick={()=>setThreadFilter(key)}>{label}<span className="thread-count">{count}</span></button>)}</div>}</div><div className="conversation-timeline" ref={messages} id="thread-panel" role="tabpanel" aria-labelledby={'thread-tab-'+threadTab}>{threadTab==='history'?<TicketHistory ticketId={ticket!.id} refresh={refresh}/>:<><div className="conversation-created"><Clock size={12}/>Ticket opened {dateTime(ticket!.created_at)}</div>{shown.length===0&&<p className="thread-filter-empty">{threadFilter==='private'?'No private notes on this ticket.':'No replies on this ticket.'}</p>}{shown.map(m=><article key={m.id} className={'desk-message '+((m.visibility==='private'||m.internal)?'private-message':m.sender==='Customer'?'customer-message':'agent-message')}><div className="message-avatar">{(m.visibility==='private'||m.internal)?<LockKeyhole size={14}/>:initials(m.from||m.sender)}</div><div className="message-main"><header><strong>{m.from||m.sender}</strong>{(m.visibility==='private'||m.internal)?<span className="private-label"><LockKeyhole size={11}/>Private note</span>:<span className="message-role">{m.sender==='Customer'?'Customer':'Support agent'}</span>}{(m.visibility==='private'||m.internal)?null:<span className="message-channel"><Channel type={m.channel||m.type}/>{channelName(m.channel||m.type)}</span>}<time>{dateTime(m.created_at)}</time></header><p>{m.body}</p>{m.attachments.length>0&&<div className="message-attachments">{m.attachments.map(a=><AttachmentDownload key={a.id} url={'/priyo/cx/desk/tickets/'+ticket!.id+'/articles/'+m.id+'/attachments/'+a.id} filename={a.filename}/>)}</div>}<EmailDelivery delivery={m.delivery} preview={preview} onCheckStatus={()=>void refreshConversation()}/></div></article>)}</>}</div></>})()}
     {conflict&&<TicketConflictPanel conflict={conflict} ticket={conversation?.ticket??null} onRefresh={()=>{setConflict(null);setConflictField(null);void refreshConversation()}} onRetry={()=>void retryConflict()} onDismiss={()=>{setConflict(null);setConflictField(null)}}/>}<section ref={composerBox} className={'desk-composer '+(mode==='note'?'composer-note':'')+(composerOpen?'':' composer-collapsed')} aria-label="Conversation composer" style={composerOpen&&composerHeight?{height:composerHeight}:undefined}>{composerOpen?<div className="composer-resize" role="separator" aria-orientation="horizontal" aria-label="Drag to resize the composer" tabIndex={0} onPointerDown={startComposerResize} onKeyDown={composerResizeKeys}><GripHorizontal size={14}/></div>:<div className="composer-collapsed-bar"><span className="composer-collapsed-mode">{mode==='chat'?<MessageSquare size={14}/>:mode==='note'?<LockKeyhole size={14}/>:mode==='web'||mode==='channel'?<MessageCircle size={14}/>:<Mail size={14}/>} {mode==='chat'?'Live chat reply':mode==='note'?'Private note':mode==='web'?'Public web reply':mode==='channel'?(conversation.channel_reply?.label||'Messenger')+' reply':'Email reply'}</span><input aria-label={mode==='chat'?'Live chat reply':mode==='note'?'Private note':'Reply to customer'} disabled={!conversation.can_write||sending||uncertain||(mode==='chat'&&chatSession?.state!=='active')} placeholder={mode==='chat'?(chatSession?.state==='waiting'?(compact?'Accept the chat…':'Accept the chat to reply…'):(compact?'Reply…':'Reply to the visitor…')):mode==='note'?(compact?'Add a note…':'Add a private note…'):(compact?'Write a reply…':'Write a reply to the customer…')} value={body} onChange={e=>setBody(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();void send()}}}/><button type="button" className="desk-primary" disabled={!body.trim()||!conversation.can_write||sending||uncertain||(mode==='chat'&&chatSession?.state!=='active')} onClick={()=>void send()}>{sending?'Saving…':'Send'}</button><button type="button" className="desk-icon" aria-label="Expand composer" aria-expanded={false} onClick={()=>setComposerOpenStored(true)}><ChevronUp size={16}/></button></div>}{composerOpen&&<><div className="composer-type"><div role="group" aria-label="Message visibility">{(conversation.channel!=='web'||mode==='email')&&<button className={mode==='email'&&!forwarding?'active':''} aria-pressed={mode==='email'&&!forwarding} disabled={!conversation.can_reply_email||sending||uncertain||!canChangeDraftMode(mode,'email',!!body,files.length>0,internalDraft)} onClick={()=>{setForwarding(false);chooseMode('email')}}><Mail size={14}/>Email reply</button>}{(conversation.channel==='web'||mode==='web')&&<button className={mode==='web'&&!forwarding?'active':''} aria-pressed={mode==='web'&&!forwarding} disabled={!conversation.can_reply_web||sending||uncertain||!canChangeDraftMode(mode,'web',!!body,files.length>0,internalDraft)} onClick={()=>{setForwarding(false);chooseMode('web')}}><MessageCircle size={14}/>Web reply</button>}{conversation.channel==='chat'&&chatSession&&<button className={mode==='chat'?'active':''} aria-pressed={mode==='chat'} disabled={sending||uncertain||chatSession.state==='closed'||!canChangeDraftMode(mode,'chat',!!body,files.length>0,internalDraft)} onClick={()=>{setForwarding(false);chooseMode('chat')}}><MessageSquare size={14}/>Live chat</button>}{conversation.channel_reply&&<button className={mode==='channel'&&!forwarding?'active':''} aria-pressed={mode==='channel'&&!forwarding} disabled={!conversation.can_reply_channel||sending||uncertain||files.length>0||!canChangeDraftMode(mode,'channel',!!body,files.length>0,internalDraft)} title={conversation.channel_reply.problem||undefined} onClick={()=>{setForwarding(false);chooseMode('channel')}}><MessageCircle size={14}/>{conversation.channel_reply.label} reply</button>}<button className={mode==='note'?'active':''} aria-pressed={mode==='note'} disabled={sending||uncertain||files.length>0} onClick={()=>{setForwarding(false);chooseMode('note')}}><LockKeyhole size={14}/>Private note</button><button className={forwarding?'active':''} aria-pressed={forwarding} disabled={!conversation.can_reply_email||sending||uncertain||mode==='note'} onClick={()=>setForwarding(v=>!v)} title="Forward this conversation to another address"><Forward size={14}/>Forward</button></div><small>{forwarding?'Forwarding to another address':mode==='chat'?'Live chat · the visitor sees this immediately':mode==='note'?'Visible only to your team':mode==='web'?'Public · customer request history':mode==='channel'?channelReplyHint(conversation.channel_reply):conversation.customer.email}</small><button type="button" className="desk-icon composer-collapse" aria-label="Collapse composer" aria-expanded={true} onClick={()=>setComposerOpenStored(false)}><ChevronDown size={16}/></button></div>{mode==='chat'&&chatSession&&chatSession.state==='waiting'&&<p className="composer-channel-note" role="status">This visitor is waiting for an agent. <button type="button" className="desk-secondary" disabled={sending} onClick={()=>void acceptChat()}>Accept this chat</button></p>}{mode==='chat'&&chatSession&&chatSession.state==='closed'&&<p className="composer-channel-note" role="status">This chat has ended. The visitor is no longer connected — use a private note or email instead.</p>}{mode==='chat'&&!chatSession&&chatSessionKnown&&<p className="composer-channel-note" role="status">No live chat session is linked to this ticket. The visitor may have left — use a private note or email instead.</p>}{forwarding&&<div className="inc16-forward-to"><label>Forward to<input type="email" maxLength={200} value={forwardTo} disabled={sending||uncertain} onChange={e=>setForwardTo(e.target.value)} placeholder="colleague@example.com" aria-label="Forward to"/></label></div>}{(mode==='email'||forwarding)&&<><button type="button" className="desk-secondary cc-toggle" aria-expanded={ccOpen||!!cc.trim()||!!bcc.trim()} onClick={()=>setCcOpen(v=>!v)}>Cc/Bcc</button><div className={'inc16-composer-cc'+(ccOpen||cc.trim()||bcc.trim()?' cc-open':'')}><label>Cc<input type="text" maxLength={1000} value={cc} disabled={sending||uncertain} onChange={e=>setCc(e.target.value)} placeholder="cc@example.com" aria-label="Cc"/></label><label>Bcc<input type="text" maxLength={1000} value={bcc} disabled={sending||uncertain} onChange={e=>setBcc(e.target.value)} placeholder="bcc@example.com" aria-label="Bcc"/></label>{mode==='email'&&<label className="inc16-check"><input type="checkbox" checked={replyAll} disabled={sending||uncertain} onChange={e=>setReplyAll(e.target.checked)}/> Reply all</label>}{(!ccValid||!bccValid)&&<p className="desk-error" role="alert">Cc and Bcc must each be a single valid email address, at most 5.</p>}<p className="composer-channel-note">Up to 5 addresses each, comma separated.</p></div></>}{conversation.channel!=='chat'&&!conversation.can_reply_email&&!conversation.can_reply_web&&!conversation.can_reply_channel&&<p className="composer-channel-note" id="composer-channel-note">{conversation.channel_reply?.problem||(conversation.channel==='email'?'Email reply is unavailable: this department has no sending email address yet (Setup › Channels), or your account cannot reply on this ticket. Private notes still work.':'You cannot reply to the customer from this ticket yet: set up a sending email address for this department in Setup › Channels. Private notes still work.')}</p>}{mode==='note'&&!!body&&!internalDraft&&<p className="composer-channel-note" role="status" id="composer-private-note">Clear this private draft before switching to a customer reply.</p>}{mode==='web'&&!conversation.can_reply_web&&<p className="composer-channel-note" role="status" id="composer-web-note">Web reply is unavailable for this conversation. Your draft remains saved.</p>}{internalDraft&&<p className="composer-channel-note" role="status" id="composer-internal-note">Contains internal knowledge. Clear this draft before switching to a customer reply.</p>}<SavedReplies key={ticket!.id+':'+mode} ticketId={ticket!.id} mode={mode} disabled={!conversation.can_write||sending||uncertain} onInsert={(text,restricted)=>{if(restricted&&mode!=='note')throw new Error('Internal knowledge can only be inserted into a private note.');if(activeTicket.current!==ticket!.id||sending||uncertain)throw new Error('Reopen the current draft before inserting this reply.');if(rich&&mode!=='note'){setRichHtml(richHtml+`<p>${escapeHtml(text)}</p>`);return}const input=composer.current;const next=insertDraftText(body,text,input?.selectionStart??body.length,input?.selectionEnd??body.length);setBody(next.body);if(restricted){sessionStorage.setItem(draftKey(ticket!.id)+':internal-knowledge','1');setInternalDrafts(old=>({...old,[ticket!.id]:true}))}requestAnimationFrame(()=>{input?.focus();input?.setSelectionRange(next.cursor,next.cursor)})}}/>
     {mode!=='note'&&mode!=='chat'&&rich?<RichEditor label={mode==='web'?'Public web reply':'Reply to customer'} value={richHtml} onChange={setRichHtml} disabled={!conversation.can_write||sending||uncertain} placeholder={mode==='web'?'Write a public reply…':'Write a reply to the customer…'}/>:<textarea ref={composer} id="composer-body" disabled={!conversation.can_write||sending||uncertain||(mode==='chat'&&chatSession?.state!=='active')} aria-label={mode==='chat'?'Live chat reply':mode==='note'?'Private note':'Reply to customer'} aria-invalid={composerError} aria-describedby={composerDescribedByValue||undefined} placeholder={mode==='chat'?'Reply to the visitor…':mode==='note'?'Add context for your team. The customer won’t see this.':'Write a reply to the customer…'} value={body} onChange={e=>setBody(e.target.value)} onKeyDown={e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){e.preventDefault();void send()}}}/>}{!(mode!=='note'&&mode!=='chat'&&rich)&&<SlashReplies key={'slash:'+ticket!.id} ticketId={ticket!.id} textarea={composer} isNote={mode==='note'} disabled={!conversation.can_write||sending||uncertain} onApply={(text,start,end,restricted)=>{if(activeTicket.current!==ticket!.id)return;const next=applySlash(body,start,end,text);setBody(next.body);if(restricted){sessionStorage.setItem(draftKey(ticket!.id)+':internal-knowledge','1');setInternalDrafts(old=>({...old,[ticket!.id]:true}))}requestAnimationFrame(()=>{composer.current?.focus();composer.current?.setSelectionRange(next.cursor,next.cursor)})}}/>}<div className="composer-extras">{!(mode!=='note'&&mode!=='chat'&&rich)&&<EmojiButton disabled={!conversation.can_write||sending||uncertain} onPick={emoji=>{const input=composer.current;const next=insertAt(body,input?.selectionStart??body.length,input?.selectionEnd??body.length,emoji);setBody(next.body);requestAnimationFrame(()=>{input?.focus();input?.setSelectionRange(next.cursor,next.cursor)})}}/>}{(mode==='email'||mode==='web'||mode==='channel')&&!forwarding&&<label className="inc16-check" title={signature?.text?'Your signature is added below the reply when it is sent.':'Add a signature in Setup › Personal.'}><input type="checkbox" checked={useSignature&&!!signature?.text} disabled={!signature?.text||sending||uncertain} onChange={e=>setUseSignature(e.target.checked)}/> Add my signature{signature&&!signature.text?' (none yet)':''}</label>}{mode==='email'&&!forwarding&&<label className="inc16-check" title="The customer's last message is quoted below your reply."><input type="checkbox" checked={quoteCustomer} disabled={sending||uncertain} onChange={e=>setQuoteCustomer(e.target.checked)}/> Quote the customer's last message</label>}{!(mode!=='note'&&mode!=='chat'&&rich)&&<span className="composer-extras-hint">Type / for saved replies</span>}</div>{mode==='note'&&conversation.can_write&&<MentionPicker disabled={sending||uncertain} onPick={m=>{setMentions(old=>[...old.filter(x=>x.id!==m.id),m]);const text=body&&!body.endsWith(' ')&&!body.endsWith('\n')?body+' ':body;setBody(text+'@'+m.name+' ');composer.current?.focus()}}/>}
     {mode!=='note'&&mode!=='chat'&&<div className="inc16-subtab-actions"><button type="button" className="desk-secondary" disabled={!conversation.can_write||sending||uncertain} onClick={()=>{if(rich&&richHtml){setBody(htmlToPlainText(richHtml))}if(!rich&&body.trim()&&!richHtml){setRichHtml(`<p>${escapeHtml(body.trim())}</p>`)}setRich(v=>!v)}}>{rich?'Plain text':'Rich text'}</button></div>}
     {conversation.attachment_uploads&&conversation.can_write&&<AttachmentPicker files={files} disabled={sending||uncertain||mode==='channel'} onChange={updateFiles} onError={setThreadError}/>}<footer><span>{forwarding?<Forward size={12}/>:mode==='chat'?<MessageSquare size={12}/>:mode==='note'?<LockKeyhole size={12}/>:mode==='web'||mode==='channel'?<MessageCircle size={12}/>:<Mail size={12}/>} {forwarding?'Forward':mode==='chat'?'Live chat reply':mode==='note'?'Internal only':mode==='web'?'Public web reply':mode==='channel'?(conversation.channel_reply?.label||'Messenger')+' reply':'Email reply'}<span className="composer-shortcut">⌘ Enter to send</span></span><div className="queue-display-actions"><button type="button" className="desk-secondary" disabled={!conversation.can_write||sending||uncertain||suggesting} onClick={()=>void suggestDraft()}><Sparkles size={13}/> <span className="composer-btn-label">{suggesting?'Drafting…':'Suggest draft'}</span></button><button className="desk-primary" disabled={!effectiveBody.trim()||!conversation.can_write||sending||uncertain||(forwarding&&!forwardValid)||((mode==='email'||forwarding)&&(!ccValid||!bccValid))||(mode!=='note'&&(internalDraft||(mode==='chat'?chatSession?.state!=='active':mode==='email'?!conversation.can_reply_email:mode==='channel'?!conversation.can_reply_channel:!conversation.can_reply_web)))} onClick={()=>void send()}>{mode==='note'?<LockKeyhole size={14}/>:<Send size={14}/>} {sending?'Saving…':forwarding?'Forward':mode==='note'?'Add private note':mode==='chat'?'Send live-chat reply':mode==='web'?'Save public reply':mode==='channel'?'Send on '+(conversation.channel_reply?.label||'messenger'):'Send reply'}</button></div></footer>{guard&&<OutboundGuardNotice result={guard} sending={sending} onEdit={()=>{setGuard(null);document.getElementById('composer-body')?.focus()}} onOverride={()=>void send(true)}/>}{(threadError||uncertain)&&<div className="desk-error" role="alert" id="composer-error">{threadError||'A previous send has no confirmed result in this browser. Check the timeline before starting another send.'}{uncertain&&<><button disabled={checking} onClick={()=>void checkSend()}>{checking?'Checking…':'Check saved send result'}</button><button disabled={checking} onClick={()=>{setUncertain(false);requestId.current=crypto.randomUUID();if(selected)sessionStorage.removeItem(draftKey(selected)+':request');setThreadError('')}}>I checked the timeline — start a new send</button></>}</div>}</>}</section>
     <TicketDetailTabs ticketId={ticket!.id} canWrite={conversation.can_write} onSaved={msg=>{setRefresh(n=>n+1);setNotice(msg)}} open={tabsOpen} onToggle={setTabsOpenStored}/>
    </>}</section>{context&&conversation&&!compact&&<PanelSplitter label="Resize details panel" controlsId="desk-inspector" value={inspectorEffective} minWidth={230} maxWidth={inspectorMax} panelSide="right" onChange={setInspectorWidth} onReset={resetInspectorWidth} onDraggingChange={setSplitterDragging}/>}{context&&conversation&&<aside ref={el=>{panel.current=el;inspectorRef.current=el}} id="desk-inspector" tabIndex={-1} role={compact?'dialog':undefined} aria-modal={compact?true:undefined} className="desk-customer-panel" aria-label="Customer and ticket details" style={!compact&&inspectorStored!==null?{width:inspectorEffective,flex:'none'}:undefined}><div className="context-tabs"><strong>Customer profile</strong><button className="desk-icon" aria-label="Close customer details" onClick={()=>setContext(false)}><PanelRightClose size={16}/></button></div><section className="customer-profile"><div className="profile-cover" aria-hidden="true"/><span className={'profile-avatar color-'+conversation.customer.id%5}>{initials(conversation.customer.name)}</span><h3>{conversation.customer.name}</h3><p>Customer · Priyo System</p><div className="profile-quick-actions">{conversation.can_write&&<button className="profile-note-action" disabled={sending||uncertain||files.length>0} onClick={()=>{chooseMode('note');composer.current?.focus()}}><LockKeyhole size={15}/>Note</button>}<a className="customer-history-link" onClick={()=>{setContext(false);setSelected(null);setConversation(null)}} href={'#tickets?customer='+conversation.customer.id+'&view=all'}>View support history<ArrowUpRight size={13}/></a></div></section><section className="desk-ticket-properties"><h3>Conversation details</h3><label>Status<select aria-label="Ticket status" disabled={!conversation.can_write} value={ticket!.state_id} onChange={e=>void change('state_id',Number(e.target.value))}>{options.states.filter(s=>!s.name.startsWith('pending')||s.id===ticket!.state_id).map(s=><option value={s.id} key={s.id}>{stateLabel(s.name)}</option>)}</select></label><SnoozeControl states={options.states} stateId={ticket!.state_id} pendingTime={ticket!.pending_time} canWrite={conversation.can_write} busy={sending} onSnooze={snoozeTicket} onWake={async()=>{if(openStateId)await change('state_id',openStateId)}}/><label>Priority<select aria-label="Ticket priority" disabled={!conversation.can_write} value={ticket!.priority_id} onChange={e=>void change('priority_id',Number(e.target.value))}>{options.priorities.map(s=><option value={s.id} key={s.id}>{priorityLabel(s.name)}</option>)}</select></label><label>Department<select aria-label="Ticket department" disabled={!conversation.can_write} value={ticket!.group_id} onChange={e=>void change('group_id',Number(e.target.value))}>{groups.map(g=><option key={g.id} value={g.id} disabled={g.can_write===false}>{g.name}</option>)}</select></label><div className="property-owner"><span>Ticket owner</span><strong>{ticket!.owner_id===1?'Unassigned':ticket!.owner||'Agent #'+ticket!.owner_id}</strong>{conversation.can_write&&<div className="owner-actions"><button type="button" className="desk-primary" onClick={()=>void change('owner_id',user.id)} disabled={ticket!.owner_id===user.id} title={ticket!.owner_id===user.id?'Already assigned to you':'Assign this ticket to yourself'}>{ticket!.owner_id===user.id?'Assigned to you':'Assign to me'}</button><button type="button" className="desk-secondary" onClick={()=>void change('owner_id',1)} disabled={ticket!.owner_id===1}>Unassign</button><button type="button" className="desk-secondary" disabled={autoRouting} onClick={()=>void autoRoute()}>{autoRouting?'Routing…':'Auto-route'}</button></div>}</div><TicketTeam key={ticket!.id} ticketId={ticket!.id} groupId={ticket!.group_id} canWrite={conversation.can_write} onChanged={()=>setRefresh(n=>n+1)} onNotice={setNotice}/>{slaState.status==='loading'&&!slaState.policy?<div className="property-owner" aria-busy="true"><span>SLA</span><small>Checking SLA policy…</small></div>:slaState.status==='error'&&!slaState.policy?<div className="desk-error" role="alert">SLA status unavailable: {slaState.error}<button type="button" onClick={()=>ticket&&void loadSla(ticket.id,()=>activeTicket.current===ticket.id,false)}>Retry SLA check</button></div>:slaState.status==='unconfigured'?<div className="property-owner"><span>SLA</span><small>No SLA policy for this ticket. <a href="#operations/sla">View SLA policies</a></small></div>:slaState.policy&&(()=>{const p=slaState.policy!;const fr=slaStatusMeta(p.first_response.status);const res=slaStatusMeta(p.resolution.status);return<div className="property-owner"><span>SLA · {p.name}</span><div className="sla-row"><span className={fr.badgeClass}>First response: {fr.label}</span><small>{p.first_response.elapsed_minutes} / {p.first_response.target_minutes}m</small></div>{p.update&&(()=>{const up=slaStatusMeta(p.update!.status);return<div className="sla-row"><span className={up.badgeClass}>Update: {up.label}</span><small>{p.update!.elapsed_minutes} / {p.update!.target_minutes}m</small></div>})()}<div className="sla-row"><span className={res.badgeClass}>Resolution: {res.label}</span><small>{p.resolution.elapsed_minutes} / {p.resolution.target_minutes}m</small></div>{slaState.status==='error'&&<div className="desk-error" role="alert">{slaState.error}<button type="button" onClick={()=>ticket&&void loadSla(ticket.id,()=>activeTicket.current===ticket.id,true)}>Retry</button></div>}</div>})()}{conversation.can_write&&<details className="owner-reassign"><summary>Change assignee</summary><label className="owner-search">Assign another agent<PersonPicker value={0} required={false} onChange={id=>{if(id)void change('owner_id',id)}}/></label></details>}</section><TicketFieldsEditor key={ticket!.id} ticketId={ticket!.id} fields={conversation.fields??null} updatedAt={ticket!.updated_at} canWrite={conversation.can_write} onSaved={()=>setRefresh(n=>n+1)}/><TicketAttributes key={'attr'+ticket!.id} ticketId={ticket!.id} canWrite={conversation.can_write} refresh={refresh}/><TicketRatingStrip ticketId={ticket!.id}/><TicketContractsStrip ticketId={ticket!.id}/><TicketActivitiesStrip ticketId={ticket!.id}/><section className="customer-contact-details"><h3>Contact details</h3>{conversation.customer.email&&<a href={'mailto:'+conversation.customer.email}><Mail size={13}/>{conversation.customer.email}</a>}{conversation.customer.phone&&<span><Phone size={13}/>{conversation.customer.phone}</span>}</section><CustomerOtherTickets customerId={conversation.customer.id} ticketId={ticket!.id} refresh={refresh} onOpen={id=>setSelected(id)}/><CaseLinks ticketId={ticket!.id} canWrite={conversation.can_write} onSelectTicket={id=>setSelected(id)} articles={conversation.messages.map(m=>({id:m.id,label:`${m.from||m.sender} · ${dateTime(m.created_at)} — ${m.body.slice(0,60)}${m.body.length>60?'…':''}`}))}/><QuickMacros key={`${user.id}:${ticket!.id}`} actorId={user.id} ticketId={ticket!.id} groupId={ticket!.group_id} canWrite={conversation.can_write} states={options.states} priorities={options.priorities} onApplied={msg=>{setRefresh(n=>n+1);setNotice(msg)}}/><TimeEntries ticketId={ticket!.id} canWrite={conversation.can_write}/><TicketReminders ticketId={ticket!.id} canWrite={conversation.can_write}/><TicketCollaboration ticketId={ticket!.id} canWrite={conversation.can_write} userId={user.id}/><ScheduledRepliesPanel ticketId={ticket!.id} canWrite={conversation.can_write} isManager={user.manager}/><section className="desk-related-tools"><h3>Connected work</h3><a href={'#operations/approvals?ticket='+ticket!.id+'&group='+ticket!.group_id}><Check size={15}/><span>Approvals</span><ChevronRight size={13}/></a><a href={'#operations/incidents?ticket='+ticket!.id+'&group='+ticket!.group_id}><AlertTriangle size={15}/><span>Related incidents<small>Coordinate affected cases</small></span><ChevronRight size={13}/></a><a href={'#operations/guides?ticket='+ticket!.id+'&group='+ticket!.group_id}><GitBranch size={15}/><span>Guided assistance<small>Follow an approved process</small></span><ChevronRight size={13}/></a><a href={'#operations/reviews?ticket='+ticket!.id+'&group='+ticket!.group_id}><ClipboardCheck size={15}/><span>Quality review<small>Review the conversation</small></span><ChevronRight size={13}/></a>{<a href="#knowledge"><BookOpen size={15}/><span>Knowledge base</span><ExternalLink size={13}/></a>}</section><footer>Last updated {dateTime(ticket!.updated_at)}</footer></aside>}</>}
   </div>}
  </main>{notice&&<div className="desk-toast" role="status"><Check size={16}/>{notice}</div>}
 </div>
}
