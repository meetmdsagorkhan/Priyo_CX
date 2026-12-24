// Headquarters dashboard (Zoho rebuild, increment 17). Dashboard builder
// over GET /cx/hq/dashboards (+ /data): 10 prebuilt dashboards, KPI cards,
// widgets, scope (Only me / Whole workspace) and customise.
//
// Reuses increment-15's Reports dashboard data and chart kit
// (./charts, ./chartMath) — it does not duplicate them. Widgets that
// have no aggregate yet (today's status/trends, response time, SLA) are
// listed in the gallery as unavailable with the reason, and prebuilt
// dashboards that depend on them cannot be opened. Each widget resolves
// independently: a failed section shows its own error and retry, never
// a blank dashboard. The volume chart is drawn from the real 30-day
// history the analytics endpoint already returns (D9), so a supervisor
// opening the page sees the trend at once instead of an empty chart
// that only records points while the page stays open.
import {useEffect,useRef,useState} from 'react'
import {EmptyState} from './States'
import {ArrowUpRight,ChartNoAxesCombined,ChevronDown,ChevronUp,Copy,LayoutDashboard,Pause,Play,Plus,RefreshCw,Trash2} from 'lucide-react'
import {api,dateTime} from './types'
import type {Group,User} from './types'
import {AreaChart,BarList,CHART_COLORS,DonutChart,LiveStatus,StatCard} from './charts'
import type {LiveState} from './charts'
import {seriesDelta,timeOfDay,trendAppend} from './chartMath'
import type {TrendPoint} from './chartMath'
import type {Catalogue,Dashboard,DashboardData} from './hqTypes'
import {agentDisplayName,dailyVolumeSeries} from './hqTypes'
import type {AnalyticsResponse} from './analyticsHelpers'
import TicketNo from './TicketNo'
import OnboardingChecklist from './OnboardingChecklist'
import {duration,metPercent,todayByHour,todayByStatus} from './hqToday'

const REFRESH_MS=30000
const channelNames:Record<string,string>={email:'Email',whatsapp:'WhatsApp',facebook:'Facebook',messenger:'Messenger',instagram:'Instagram',telegram:'Telegram',sms:'SMS',phone:'Phone',web:'Web',x:'X',chat:'Live chat',api:'API channel',widget:'Support widget',team:'Created by team',other:'Other'}
const channelColors:Record<string,string>={email:CHART_COLORS.primary,whatsapp:CHART_COLORS.success,facebook:CHART_COLORS.email,telegram:CHART_COLORS.info,sms:CHART_COLORS.warning,phone:CHART_COLORS.avatar,web:CHART_COLORS.muted,x:CHART_COLORS.error,chat:CHART_COLORS.success}
const timeCategoryNames:Record<string,string>={investigation:'Investigation',customer_call:'Customer call',escalation:'Escalation',resolution:'Resolution'}
const kpiLabels:Record<string,string>={total:'Total tickets',open:'Open tickets',unassigned:'Unassigned tickets',high_priority:'High-priority tickets',closed:'Closed tickets',happiness:'Satisfied customers'}
const kpiHrefs:Record<string,string>={total:'#tickets?view=all',open:'#tickets?view=open',unassigned:'#tickets?view=unassigned',high_priority:'#tickets?view=high_priority',closed:'#tickets?view=closed',happiness:'#reports'}

export default function HqDashboard({user,groups}:{user:User;groups:Group[]}){
 const [catalogue,setCatalogue]=useState<Catalogue|null>(null);const [dashboards,setDashboards]=useState<Dashboard[]>([]);const [selectedId,setSelectedId]=useState('prebuilt:overview');const [scope,setScope]=useState<'mine'|'workspace'>('workspace');const [data,setData]=useState<DashboardData|null>(null);const [loading,setLoading]=useState(false);const [error,setError]=useState('');const [liveState,setLiveState]=useState<LiveState>('live');const [lastGood,setLastGood]=useState<string|null>(null);const [paused,setPaused]=useState(false);const [trend,setTrend]=useState<TrendPoint[]>([]);const [customising,setCustomising]=useState(false);const [groupId,setGroupId]=useState(0);const [newName,setNewName]=useState('');const [showNew,setShowNew]=useState(false);const [confirmDelete,setConfirmDelete]=useState(false);const [busy,setBusy]=useState(false)
 // Real 30-day history for the volume chart (D9): fetched once per
 // page open, not on the 30-second poll — a multi-day history does
 // not change every half minute.
 const [history,setHistory]=useState<AnalyticsResponse|null>(null);const [historyError,setHistoryError]=useState('')
 const newNameRef=useRef<HTMLInputElement>(null)
 // D28: the Add menu links here as #hq?new=1 — open the create form
 // directly (and focus its name field), on load and on hashchange.
 useEffect(()=>{const open=()=>{if(window.location.hash.includes('?new=1')){setNewName('');setShowNew(true);requestAnimationFrame(()=>newNameRef.current?.focus())}};open();window.addEventListener('hashchange',open);return()=>window.removeEventListener('hashchange',open)},[])
 const selected=dashboards.find(d=>d.id===selectedId)||null
 async function loadList(){try{const res=await api<{catalogue:Catalogue;dashboards:Dashboard[]}>('/hq/dashboards');setCatalogue(res.catalogue);setDashboards(res.dashboards)}catch(e){setError((e as Error).message)}}
 async function loadData(isPoll=false){if(isPoll)setLiveState('updating');setLoading(true);setError('');try{const query=`/hq/dashboards/${encodeURIComponent(selectedId)}/data?scope=${scope}`+(groupId?`&group_id=${groupId}`:'');const res=await api<DashboardData>(query);setData(res);setLastGood(res.as_of);if(res.counts&&!('error' in res.counts))setTrend(old=>trendAppend(old,{at:Date.now(),values:Object.fromEntries(Object.entries(res.counts as Record<string,number|null>).map(([k,v])=>[k,v??0]))}));setLiveState('live')}catch(e){setError((e as Error).message);setLiveState(old=>old==='live'||old==='updating'?'stale':old)}finally{setLoading(false)}}
 async function loadHistory(){try{setHistory(await api<AnalyticsResponse>('/desk/reports/analytics?days=30&include_rows=true'));setHistoryError('')}catch(e){setHistoryError(e instanceof Error?e.message:'Could not load daily history.');setHistory(null)}}
 const loadRef=useRef(loadData);loadRef.current=loadData
 useEffect(()=>{void api<{default_scope:'mine'|'workspace'}>('/hq/preferences').then(p=>setScope(p.default_scope||'workspace')).catch(()=>{});void loadList();void loadHistory()},[])
 useEffect(()=>{if(selectedId)void loadData()},[selectedId,scope,groupId])
 useEffect(()=>{if(paused)return;const timer=setInterval(()=>{if(!document.hidden)void loadRef.current(true)},REFRESH_MS);const onVisible=()=>{if(!document.hidden)void loadRef.current(true)};document.addEventListener('visibilitychange',onVisible);return()=>{clearInterval(timer);document.removeEventListener('visibilitychange',onVisible)}},[paused])
 async function createDashboard(copyFrom?:string){if(!newName.trim())return;setBusy(true);try{const created=await api<Dashboard>('/hq/dashboards','POST',{name:newName.trim(),scope,copy_from:copyFrom||''});await loadList();setSelectedId(created.id);setNewName('');setShowNew(false);setCustomising(true)}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 async function addComponent(type:'kpi'|'widget',component:string){if(!selected)return;setBusy(true);try{const res=await api<{dashboard:Dashboard}>('/hq/dashboards/'+encodeURIComponent(selected.id)+'/components','POST',{type,component});setDashboards(list=>list.map(d=>d.id===selected.id?res.dashboard:d));await loadData()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 async function removeComponent(componentId:string){if(!selected)return;setBusy(true);try{const res=await api<{dashboard:Dashboard}>('/hq/dashboards/'+encodeURIComponent(selected.id)+'/components/'+encodeURIComponent(componentId)+'/delete','POST',{});setDashboards(list=>list.map(d=>d.id===selected.id?res.dashboard:d));await loadData()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 async function moveComponent(componentId:string,direction:'up'|'down'){if(!selected)return;setBusy(true);try{const res=await api<{dashboard:Dashboard}>('/hq/dashboards/'+encodeURIComponent(selected.id)+'/components/'+encodeURIComponent(componentId)+'/move','POST',{direction});setDashboards(list=>list.map(d=>d.id===selected.id?res.dashboard:d))}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 async function deleteDashboard(){if(!selected)return;setBusy(true);try{await api('/hq/dashboards/'+encodeURIComponent(selected.id)+'/delete','POST',{});setConfirmDelete(false);setCustomising(false);await loadList();setSelectedId('prebuilt:overview')}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 const spark=(key:string)=>trend.map(point=>point.values[key]??0)
 const counts=data&&data.counts&&!('error' in data.counts)?data.counts as Record<string,number|null>:null
 const isError=(value:unknown)=>typeof value==='object'&&value!==null&&typeof (value as {error?:unknown}).error==='string'
 return <section className="desk-reports hq-dashboard"><header><div><h1>{selected?selected.name:'Dashboards'}</h1><p>{selected?selected.description||'A dashboard for the whole team.':'Pick a dashboard to see the team at a glance.'}</p></div><div className="queue-display-actions"><button className="desk-secondary" disabled={loading} onClick={()=>{void loadData();void loadHistory()}}><RefreshCw size={15} className={loading?'spin':''}/>Refresh</button><button className="desk-secondary" onClick={()=>setPaused(v=>!v)} aria-pressed={paused}>{paused?<Play size={15}/>:<Pause size={15}/>}{paused?'Resume live updates':'Pause live updates'}</button></div></header>
  <OnboardingChecklist/>
  <div className="hq-dashboard-bar">
   <label>Dashboard<select aria-label="Dashboard" value={selectedId} onChange={e=>{setSelectedId(e.target.value);setCustomising(false);setConfirmDelete(false)}}>{dashboards.map(d=><option key={d.id} value={d.id} disabled={d.available===false}>{d.name}{d.read_only?'':' · yours'}</option>)}</select></label>
   <label>Scope<select aria-label="Dashboard scope" value={scope} onChange={e=>setScope(e.target.value as 'mine'|'workspace')}><option value="workspace">Whole workspace</option><option value="mine">Only me</option></select></label>
   {selected?.slug==='agent_load'&&<label>Department<select aria-label="Department for agent load" value={groupId} onChange={e=>setGroupId(Number(e.target.value))}><option value={0}>All departments</option>{groups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}</select></label>}
   {selected&&!selected.read_only&&<button className="desk-secondary" onClick={()=>setCustomising(v=>!v)} aria-pressed={customising}>{customising?'Done customising':'Customise dashboard'}</button>}
   {selected?.read_only&&selected.available!==false&&<button className="desk-secondary" onClick={()=>{setNewName(selected.name+' copy');setShowNew(true)}}><Copy size={15}/>Use this dashboard</button>}
   {selected&&!selected.read_only&&customising&&<button className="desk-secondary hq-danger" disabled={busy} onClick={()=>confirmDelete?void deleteDashboard():setConfirmDelete(true)}><Trash2 size={15}/>{confirmDelete?'Confirm delete':'Delete dashboard'}</button>}
   <button className="desk-secondary" onClick={()=>{setNewName('');setShowNew(v=>!v)}}><Plus size={15}/>New dashboard</button>
  </div>
  {showNew&&<div className="hq-new-dashboard"><label>Dashboard name<input ref={newNameRef} maxLength={80} value={newName} placeholder="e.g. Morning triage" onChange={e=>setNewName(e.target.value)}/></label><button className="desk-primary" disabled={busy||!newName.trim()} onClick={()=>void createDashboard(selected?.read_only?selected.id:undefined)}>{selected?.read_only?'Copy dashboard':'Create dashboard'}</button>{selected?.read_only&&<span className="hq-pref-hint">Copies “{selected.name}” with its components, so you can change it.</span>}</div>}
  {selected?.available===false&&<div className="report-unavailable" role="status"><strong>{selected.name} — Not available yet</strong><p>{selected.needs}</p></div>}
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {customising&&selected&&!selected.read_only&&catalogue&&<div className="hq-gallery" aria-label="Add a component"><h2>Add a component</h2>
   <h3>KPI cards</h3><div className="hq-gallery-grid">{catalogue.kpi_cards.map(card=>{const added=selected.components.some(c=>c.type==='kpi'&&c.component===card.slug);return <div key={card.slug} className="hq-gallery-card"><strong>{card.name}</strong><span>{card.hint}</span>{card.available?<button className="desk-secondary" disabled={busy||added} onClick={()=>void addComponent('kpi',card.slug)}>{added?'Added':'Add to dashboard'}</button>:<span className="hq-unavailable">{card.needs}</span>}</div>})}</div>
   <h3>Widgets</h3><div className="hq-gallery-grid">{catalogue.widgets.map(widget=>{const added=selected.components.some(c=>c.type==='widget'&&c.component===widget.slug);return <div key={widget.slug} className="hq-gallery-card"><strong>{widget.name}</strong><span>{widget.hint}</span>{widget.available?<button className="desk-secondary" disabled={busy||added} onClick={()=>void addComponent('widget',widget.slug)}>{added?'Added':'Add to dashboard'}</button>:<span className="hq-unavailable">{widget.needs}</span>}</div>})}</div>
  </div>}
  {!data?<EmptyState><ChartNoAxesCombined size={30}/>{loading?'Reading dashboard data…':'Dashboard data is unavailable. Try refreshing.'}</EmptyState>:<>
   <div className="report-scope">{scope==='mine'?`Your queue, ${user.name}`:'Tickets visible to your account'}<LiveStatus state={liveState} updatedAt={lastGood} error={error||undefined}/></div>
   {data.counts&&isError(data.counts)&&<div className="report-unavailable" role="status"><strong>Ticket counts — Unavailable</strong><p>{(data.counts as {error:string}).error}</p><button type="button" className="desk-secondary" disabled={loading} onClick={()=>void loadData()}>Retry</button></div>}
   {selected&&<div className="hq-components">
    {selected.components.filter(c=>c.type==='kpi').length>0&&<div className="stat-grid" aria-label="Dashboard headline metrics">{selected.components.filter(c=>c.type==='kpi').map(c=>{
      if(c.component==='happiness'){const rate=data.csat&&!isError(data.csat)?(data.csat as Record<string,unknown>).satisfied_percent:null;return <div key={c.id} className="hq-kpi"><StatCard label="Satisfied customers" value={typeof rate==='number'?rate:0} suffix="%" empty={typeof rate==='number'?undefined:'—'} delta={0} spark={[]} href="#reports"/>{typeof rate!=='number'&&<span className="hq-kpi-note">No ratings yet</span>}{customising&&<ComponentControls onRemove={()=>void removeComponent(c.id)} onMove={dir=>void moveComponent(c.id,dir)}/>}</div>}
      const value=counts?counts[c.component]??null:null
      if(value===null)return <div key={c.id} className="hq-kpi hq-kpi-empty"><strong>{kpiLabels[c.component]||c.component}</strong><span className="hq-kpi-dash">—</span><span className="hq-kpi-note">{scope==='mine'?'Team number — switch scope to Whole workspace':'Unavailable'}</span>{customising&&<ComponentControls onRemove={()=>void removeComponent(c.id)} onMove={dir=>void moveComponent(c.id,dir)}/>}</div>
      return <div key={c.id} className="hq-kpi"><StatCard label={kpiLabels[c.component]||c.component} value={value} delta={seriesDelta(trend,c.component)} spark={spark(c.component)} href={kpiHrefs[c.component]}/>{customising&&<ComponentControls onRemove={()=>void removeComponent(c.id)} onMove={dir=>void moveComponent(c.id,dir)}/>}</div>
    })}</div>}
    {selected.components.filter(c=>c.type==='widget').map(c=><WidgetBlock key={c.id} component={c} data={data} history={history} historyError={historyError} lastGood={lastGood} channelNames={channelNames} channelColors={channelColors} loading={loading} onRetry={()=>void loadData()} customising={customising} onRemove={()=>void removeComponent(c.id)} onMove={dir=>void moveComponent(c.id,dir)}/>)}
   </div>}
   <p className="report-explanation">Counts include only tickets your account can see. The volume chart shows tickets created and closed each day for the last 30 days. Headline cards compare each count with when you opened this page; their sparklines and change lines are session-only, recorded while this page is open.</p>
  </>}
 </section>
}

function ComponentControls({onRemove,onMove}:{onRemove:()=>void;onMove:(direction:'up'|'down')=>void}){
 return <span className="hq-component-controls"><button type="button" className="desk-icon" aria-label="Move component up" title="Move component up" onClick={()=>onMove('up')}><ChevronUp size={15}/></button><button type="button" className="desk-icon" aria-label="Move component down" title="Move component down" onClick={()=>onMove('down')}><ChevronDown size={15}/></button><button type="button" className="desk-icon" aria-label="Remove component" title="Remove component" onClick={onRemove}><Trash2 size={15}/></button></span>
}

function WidgetBlock({component,data,history,historyError,lastGood,channelNames,channelColors,loading,onRetry,customising,onRemove,onMove}:{component:{id:string;component:string};data:DashboardData;history:AnalyticsResponse|null;historyError:string;lastGood:string|null;channelNames:Record<string,string>;channelColors:Record<string,string>;loading:boolean;onRetry:()=>void;customising:boolean;onRemove:()=>void;onMove:(direction:'up'|'down')=>void}){
 const isError=(value:unknown)=>typeof value==='object'&&value!==null&&typeof (value as {error?:unknown}).error==='string'
 const controls=customising?<ComponentControls onRemove={onRemove} onMove={onMove}/>:null
 // Real agent names for the quality-recognition list (D11), resolved
 // the same way the rest of the workspace does it (GET /people/:id).
 const [agentNames,setAgentNames]=useState<Record<number,string>>({});const namesFetched=useRef(new Set<number>())
 useEffect(()=>{if(isError(data.leaderboard))return;const board=data.leaderboard as {agents:{agent_id:number}[]};if(!Array.isArray(board.agents))return;let cancelled=false;for(const a of board.agents){if(namesFetched.current.has(a.agent_id))continue;namesFetched.current.add(a.agent_id);void api<{name:string}>('/people/'+a.agent_id).then(p=>{if(!cancelled)setAgentNames(old=>({...old,[a.agent_id]:p.name}))}).catch(()=>{})}return()=>{cancelled=true}},[data.leaderboard])
 if(component.component==='channels'){
  if(isError(data.channels))return <WidgetError title="Workload by channel" error={(data.channels as {error:string}).error} loading={loading} onRetry={onRetry}>{controls}</WidgetError>
  const channels=(data.channels as {channels:Record<string,number>}).channels
  return <div className="hq-widget"><DonutChart title="Open workload by channel" totalLabel="open or pending tickets" segments={Object.entries(channels).map(([key,count])=>({label:channelNames[key]||key,value:count,color:channelColors[key]||CHART_COLORS.muted}))}/><p className="chart-note">Tickets not closed or merged (new, open and pending), by creation channel.</p>{controls}</div>
 }
 if(component.component==='trend'){
  // D9: drawn from the real 30-day history, so the chart has points
  // the moment the page opens. Without daily history it is honestly
  // a right-now snapshot of the queue — never an empty live chart.
  const volume=history?dailyVolumeSeries(history.daily):null
  if(history&&volume&&history.tickets_considered>0)return <div className="hq-widget"><AreaChart title="Ticket volume — last 30 days" series={[{name:'Created',color:CHART_COLORS.primary,values:volume.created},{name:'Closed',color:CHART_COLORS.muted,values:volume.closed}]} labels={volume.labels}/>{controls}</div>
  if(history||historyError){const counts=!isError(data.counts)?data.counts as Record<string,number|null>:{open:0,unassigned:0,high_priority:0,closed:0};return <div className="hq-widget"><BarList title="Queue right now" subtitle={lastGood?`As of ${timeOfDay(lastGood)}`:'As of just now'} rows={[{label:'Open',value:counts.open??0,color:CHART_COLORS.primary},{label:'Unassigned',value:counts.unassigned??0,color:CHART_COLORS.warning},{label:'High priority',value:counts.high_priority??0,color:CHART_COLORS.error},{label:'Closed',value:counts.closed??0,color:CHART_COLORS.muted}]} footnote={history&&history.tickets_considered===0?'No tickets were created in the last 30 days, so there is no daily history to draw.':historyError?`Daily history is unavailable: ${historyError}`:'No daily history is available, so the queue is shown as it stands now.'}/>{controls}</div>}
  return <div className="hq-widget"><div className="chart-card" role="status"><p>Reading the last 30 days…</p></div>{controls}</div>
 }
 if(component.component==='csat'){
  if(isError(data.csat))return <WidgetError title="Customer satisfaction (CSAT)" error={(data.csat as {error:string}).error} loading={loading} onRetry={onRetry}>{controls}</WidgetError>
  const csat=data.csat as {total_responses:number;average_rating:number|null;satisfied_percent:number|null;distribution:Record<string,number>;recent:{ticket_id:number;rating:number;comment:string;created_at:string}[]}
  return <div className="hq-widget"><BarList title="Customer satisfaction (CSAT)" subtitle={csat.average_rating!==null?`Avg ${csat.average_rating} / 5 · ${csat.satisfied_percent}% satisfied · ${csat.total_responses} responses`:`${csat.total_responses} responses · No ratings yet`} rows={[5,4,3,2,1].map(star=>({label:`${star} star${star===1?'':'s'}`,value:csat.distribution[String(star)]??0,color:star>=4?CHART_COLORS.success:star===3?CHART_COLORS.warning:CHART_COLORS.error}))} footnote="Satisfaction responses in accessible departments."/>
  {csat.recent.filter(r=>r.comment).length>0&&<div className="report-table"><div className="report-table-heading"><strong>Recent satisfaction comments</strong><span>{csat.total_responses} responses</span><span>Latest first</span></div>{csat.recent.filter(r=>r.comment).slice(0,5).map(r=><div className="report-row" key={r.ticket_id}><a href={'#tickets?ticket='+r.ticket_id}>#<TicketNo id={r.ticket_id}/> · {r.rating}/5<ArrowUpRight size={14}/></a><span>{r.comment}</span><time>{dateTime(r.created_at)}</time></div>)}</div>}{controls}</div>
 }
 if(component.component==='time'){
  if(isError(data.time))return <WidgetError title="Time & effort" error={(data.time as {error:string}).error} loading={loading} onRetry={onRetry}>{controls}</WidgetError>
  const time=data.time as {total_minutes:number;billable_minutes:number;by_category:Record<string,number>}
  return <div className="hq-widget"><BarList title="Time & effort" subtitle={`${time.total_minutes.toLocaleString()} min total · ${time.billable_minutes.toLocaleString()} min billable`} rows={[{label:'Total logged time',value:time.total_minutes,color:CHART_COLORS.primary},{label:'Billable time',value:time.billable_minutes,color:CHART_COLORS.success},...Object.entries(time.by_category).map(([cat,mins])=>({label:timeCategoryNames[cat]||cat,value:mins,color:CHART_COLORS.info}))]} footnote="Minutes logged in accessible departments."/>{controls}</div>
 }
 if(component.component==='leaderboard'){
  if(isError(data.leaderboard))return <WidgetError title="Quality recognition" error={(data.leaderboard as {error:string}).error} loading={loading} onRetry={onRetry}>{controls}</WidgetError>
  const board=data.leaderboard as {agents:{agent_id:number;xp:number;level:number;qa_average:number|null;qa_count:number;guided_resolutions:number;badges:string[]}[];policy:string}
  if(board.agents.length===0)return <div className="hq-widget"><EmptyState><LayoutDashboard size={28}/><h2>No quality data yet</h2><p>Quality reviews have not been recorded for this team.</p></EmptyState>{controls}</div>
  return <div className="hq-widget"><BarList title="Quality recognition" subtitle="Agent XP and level, with QA averages where reviews exist" rows={board.agents.slice(0,10).map(a=>({id:`agent-${a.agent_id}`,label:`${agentDisplayName(a.agent_id,agentNames)}${a.badges.length?` · ${a.badges.join(', ')}`:''}`,value:a.xp,detail:`${a.xp} XP · Lv ${a.level} · ${a.qa_average!==null?`QA ${a.qa_average}% (${a.qa_count})`:`${a.guided_resolutions} guided`}`,color:CHART_COLORS.primary}))} footnote={board.policy}/>{controls}</div>
 }
 if(component.component==='knowledge'){
  if(isError(data.knowledge))return <WidgetError title="Knowledge base" error={(data.knowledge as {error:string}).error} loading={loading} onRetry={onRetry}>{controls}</WidgetError>
  const kb=data.knowledge as {drafts_by_status:Record<string,number>;published:number;categories:{label:string;value:number}[]}
  const draftRows=Object.entries(kb.drafts_by_status).map(([status,count])=>({label:status.replaceAll('_',' '),value:count,color:status==='published'?CHART_COLORS.success:status==='approved'?CHART_COLORS.info:CHART_COLORS.warning}))
  return <div className="hq-widget"><BarList title="Knowledge base" subtitle={`${kb.published} published articles`} rows={draftRows.length?draftRows:[{label:'No drafts',value:0,color:CHART_COLORS.muted}]} footnote="Drafts by status in accessible departments."/>
  {kb.categories.length>0&&<BarList title="Top article categories" rows={kb.categories.map(c=>({label:c.label,value:c.value,color:CHART_COLORS.primary}))} footnote="Published articles, top 6 categories."/>}{controls}</div>
 }
 if(['today_status','today_trends','sla','response'].includes(component.component)){
  const titles:Record<string,string>={today_status:"Today's tickets by status",today_trends:"Today's tickets by hour",sla:'SLA performance — last 30 days',response:'Response and resolution times — last 30 days'}
  const title=titles[component.component]
  if(historyError)return <WidgetError title={title} error={historyError} loading={loading} onRetry={onRetry}>{controls}</WidgetError>
  if(!history)return <div className="hq-widget"><div className="chart-card" role="status"><p>Reading the last 30 days…</p></div>{controls}</div>
  const now=new Date()
  const capped=history.sample_capped?'Drawn from the first 1,000 tickets in the window.':undefined
  if(component.component==='today_status'){
   const rows=todayByStatus(history.rows,now)
   const colors:Record<string,string>={new:CHART_COLORS.info,open:CHART_COLORS.primary,closed:CHART_COLORS.success,'pending reminder':CHART_COLORS.warning,'pending close':CHART_COLORS.warning}
   const total=rows.reduce((n,r)=>n+r.value,0)
   return <div className="hq-widget"><BarList title={title} subtitle={total?`${total} ${total===1?'ticket':'tickets'} created today, by current status`:'No tickets created today yet'} rows={rows.length?rows.map(r=>({id:r.key,label:r.label,value:r.value,color:colors[r.key]||CHART_COLORS.muted})):[{label:'Created today',value:0,color:CHART_COLORS.muted}]} footnote={capped}/>{controls}</div>
  }
  if(component.component==='today_trends'){
   const hourly=todayByHour(history.rows,now)
   if(hourly.values.length<2){const n=hourly.values[0]??0;return <div className="hq-widget"><BarList title={title} subtitle="The hourly chart starts after the first hour of the day" rows={[{label:'Created so far today',value:n,color:CHART_COLORS.primary}]}/>{controls}</div>}
   return <div className="hq-widget"><AreaChart title={title} series={[{name:'Created',color:CHART_COLORS.primary,values:hourly.values}]} labels={hourly.labels}/>{controls}</div>
  }
  if(component.component==='sla'){
   const fr=history.sla.first_response||{},res=history.sla.resolution||{}
   if(!history.sla.policies)return <div className="hq-widget"><EmptyState><LayoutDashboard size={28}/><h2>No SLA policy yet</h2><p>Add one in Operations › SLA policies; met and breached targets appear here.</p><a className="desk-secondary" href="#operations/sla">SLA policies</a></EmptyState>{controls}</div>
   const frPct=metPercent(fr),resPct=metPercent(res)
   return <div className="hq-widget"><BarList title={title} subtitle={`First response ${frPct===null?'—':frPct+'% met'} · Resolution ${resPct===null?'—':resPct+'% met'}`} rows={[
    {id:'fr-met',label:'First response met',value:fr.met||0,color:CHART_COLORS.success},
    {id:'fr-breached',label:'First response breached',value:fr.breached||0,color:CHART_COLORS.error},
    {id:'fr-waiting',label:'Waiting for first response',value:fr.waiting||0,color:CHART_COLORS.warning},
    {id:'res-met',label:'Resolution met',value:res.met||0,color:CHART_COLORS.success},
    {id:'res-breached',label:'Resolution breached',value:res.breached||0,color:CHART_COLORS.error},
    {id:'res-within',label:'Resolution still within target',value:res.within||0,color:CHART_COLORS.info},
   ]} footnote={capped}/>{controls}</div>
  }
  const r=history.response.minutes,z=history.resolution.minutes
  return <div className="hq-widget"><BarList title={title} subtitle={`${history.response.recorded} first ${history.response.recorded===1?'response':'responses'} · ${history.resolution.recorded} ${history.resolution.recorded===1?'resolution':'resolutions'} recorded`} rows={[
   {id:'fr-median',label:'First response, median',value:Math.round(r.median??0),detail:duration(r.median),color:CHART_COLORS.primary},
   {id:'fr-p90',label:'First response, 90% within',value:Math.round(r.p90??0),detail:duration(r.p90),color:CHART_COLORS.info},
   {id:'res-median',label:'Resolution, median',value:Math.round(z.median??0),detail:duration(z.median),color:CHART_COLORS.success},
   {id:'res-p90',label:'Resolution, 90% within',value:Math.round(z.p90??0),detail:duration(z.p90),color:CHART_COLORS.warning},
  ]} footnote={capped??'Calendar time from creation. Bars compare minutes.'}/>{controls}</div>
 }
 return <div className="hq-widget"><EmptyState><LayoutDashboard size={28}/><h2>Unknown widget</h2><p>This component is not recognised: {component.component}.</p></EmptyState>{controls}</div>
}

function WidgetError({title,error,loading,onRetry,children}:{title:string;error:string;loading:boolean;onRetry:()=>void;children?:React.ReactNode}){
 return <div className="report-unavailable" role="status"><strong>{title} — Unavailable</strong><p>{error}</p><button type="button" className="desk-secondary" disabled={loading} onClick={onRetry}>Retry</button>{children}</div>
}
