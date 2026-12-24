import {getDisplayTimezone,zonedDateKey} from './datetime'
import {useCallback,useEffect,useRef,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {fileSize} from './chatFiles'
import {AlarmClock,CalendarDays,Check,ChevronLeft,ChevronRight,Clock,Paperclip,Phone,PhoneIncoming,PhoneOutgoing,Play,Plus,Search,Square,Trash2,X} from 'lucide-react'
import {api,dateTime} from './types'
import type {Group,User} from './types'
import {isUncertainWriteError} from './adminValidation'
import {encodeFile} from './AttachmentPicker'
import {CALL_OUTCOMES,TASK_PRIORITIES,TASK_STATUSES,dayLabel,dueLabel,formatDuration,formatTimer,toIsoWithOffset,toLocalInput,validateCallInput,validateEventInput,validateReminderInput,validateTaskInput} from './activityValidation'
import type {CallInput,EventInput,ReminderInput,TaskInput} from './activityValidation'

type LinkedRef={id:number;number:string|null;title:string|null}
type CustomerRef={id:number;name:string|null;email:string|null}
type Task={id:string;kind:string;group_id:number;author_id:number;version:number;subject:string;description:string;status:string;priority:string;due_at:string|null;owner_id:number;owner_name:string|null;ticket_id:number|null;customer_id:number|null;set_reminder:boolean;reminder_at:string|null;reminder_acknowledged_at:string|null;accumulated_seconds:number;timer_started_at:string|null;timer_elapsed_seconds:number;timer_running:boolean;due_status:string;completed_at:string|null;attachments:{filename:string;size:number;'mime-type':string}[];ticket:LinkedRef|null;customer:CustomerRef|null;created_at:string;updated_at:string}
type Call={id:string;kind:string;group_id:number;author_id:number;version:number;subject:string;direction:'inbound'|'outbound';phone_number:string;called_at:string;duration_seconds:number;outcome:string;notes:string;owner_id:number;owner_name:string|null;ticket_id:number|null;customer_id:number|null;ticket:LinkedRef|null;customer:CustomerRef|null;created_at:string}
type PriyoEvent={id:string;kind:string;group_id:number;author_id:number;version:number;title:string;starts_at:string;ends_at:string;timezone:string;location:string;all_day:boolean;description:string;owner_id:number;owner_name:string|null;ticket_id:number|null;customer_id:number|null;day:string;ticket:LinkedRef|null;customer:CustomerRef|null;created_at:string;overlap_warning?:boolean;overlapping_events?:{id:string;title:string|null}[]}
type ReminderItem={id:string;kind:string;author_id:number;group_id:number;state:string;note:string;remind_at:string;ticket_id:number|null;customer_id:number|null;task_id:string|null;completed_at:string|null;created_at:string}
type TaskComment={id:string;author_id:number;author_name:string|null;body:string;created_at:string}
type HistoryEntry={id:string;action:string;actor_id:number;detail:Record<string,unknown>;created_at:string}

type Tab='all'|'tasks'|'calls'|'events'|'reminders'
const TABS:[Tab,string][]=[['all','All'],['tasks','Tasks'],['calls','Calls'],['events','Events'],['reminders','Reminders']]
const TASK_VIEWS=[['all','All tasks'],['mine','Mine'],['overdue','Overdue'],['due_today','Due today'],['upcoming','Upcoming'],['completed','Completed']] as const
type TaskView=typeof TASK_VIEWS[number][0]

function statusLabel(status:string){return TASK_STATUSES.find(s=>s.value===status)?.label??status.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase())}
function priorityLabel(priority:string){return TASK_PRIORITIES.find(p=>p.value===priority)?.label??priority}
function outcomeLabel(outcome:string){return CALL_OUTCOMES.find(o=>o.value===outcome)?.label??outcome}
function actionLabel(action:string){
  const labels:Record<string,string>={'activities.task_created':'Task created','activities.task_updated':'Task updated','activities.task_completed':'Task completed','activities.task_reopened':'Task reopened','activities.timer_started':'Timer started','activities.timer_stopped':'Timer stopped','activities.reminder_acknowledged':'Reminder acknowledged','activities.task_comment_added':'Comment added','activities.task_attachment_added':'Attachment added','activities.task_attachment_removed':'Attachment removed'}
  return labels[action]??action.replace(/^activities\./,'').replace(/_/g,' ')
}

function emptyTaskInput():TaskInput{return{subject:'',description:'',status:'not_started',priority:'high',dueAt:'',setReminder:false,reminderAt:''}}
function emptyCallInput():CallInput{return{subject:'',direction:'inbound',phoneNumber:'',calledAt:'',durationSeconds:0,outcome:'connected',notes:''}}
function emptyEventInput():EventInput{return{title:'',startsAt:'',endsAt:'',location:'',description:''}}

export default function Activities({user,groups}:{user:User;groups:Group[]}){
 const writableGroups=groups.filter(g=>g.can_write)
 const [tab,setTab]=useState<Tab>('all')
 const [taskView,setTaskView]=useState<TaskView>('all')
 const [query,setQuery]=useState('')
 const [tasks,setTasks]=useState<Task[]>([])
 const [calls,setCalls]=useState<Call[]>([])
 const [events,setEvents]=useState<PriyoEvent[]>([])
 const [eventDays,setEventDays]=useState<{day:string;events:PriyoEvent[]}[]>([])
 const [reminders,setReminders]=useState<ReminderItem[]>([])
 const [dueCount,setDueCount]=useState(0)
 const [month,setMonth]=useState(()=>zonedDateKey(new Date()).slice(0,7))
 const [loading,setLoading]=useState(true)
 const [error,setError]=useState('')
 const [notice,setNotice]=useState('')
 const [selectedTask,setSelectedTask]=useState<Task|null>(null)
 const [comments,setComments]=useState<TaskComment[]>([])
 const [history,setHistory]=useState<HistoryEntry[]>([])
 const [commentBody,setCommentBody]=useState('')
 const [busy,setBusy]=useState(false)
 const [taskForm,setTaskForm]=useState<TaskInput|null>(null)
 const [editingTaskId,setEditingTaskId]=useState<string|null>(null)
 const [callForm,setCallForm]=useState<CallInput|null>(null)
 const [editingCallId,setEditingCallId]=useState<string|null>(null)
 const [eventForm,setEventForm]=useState<EventInput|null>(null)
 const [editingEventId,setEditingEventId]=useState<string|null>(null)
 const [reminderForm,setReminderForm]=useState<ReminderInput|null>(null)
 const [files,setFiles]=useState<File[]>([])
 const [fileError,setFileError]=useState('')
 const [nowTick,setNowTick]=useState(Date.now())
 const selectedTaskRef=useRef<Task|null>(null)
 selectedTaskRef.current=selectedTask

 const load=useCallback(async()=>{
  setLoading(true);setError('')
  try{
   const [taskRes,callRes,eventRes,reminderRes,dueRes]=await Promise.all([
    api<{items:Task[];total:number}>(`/desk/activities/tasks?view=${taskView}&q=${encodeURIComponent(query)}&limit=50`),
    api<{items:Call[];total:number}>(`/desk/activities/calls?q=${encodeURIComponent(query)}&limit=50`),
    api<{items:PriyoEvent[];total:number;days:{day:string;events:PriyoEvent[]}[]}>(`/desk/activities/events?month=${month}&q=${encodeURIComponent(query)}&limit=50`),
    api<{items:ReminderItem[];total:number}>('/desk/activities/reminders?limit=50'),
    api<{items:unknown[];count:number;delivery:string;push:string}>('/desk/activities/reminders/due'),
   ])
   setTasks(taskRes.items);setCalls(callRes.items);setEvents(eventRes.items);setEventDays(eventRes.days)
   setReminders(reminderRes.items);setDueCount(dueRes.count)
  }catch(e){setError((e as Error).message)}
  finally{setLoading(false)}
 },[taskView,query,month])

 useEffect(()=>{void load()},[load])

 // Tick the open task's running timer once a second; paused when the
 // timer is not running so the page stays still.
 useEffect(()=>{
  if(!selectedTask?.timer_running)return
  const timer=setInterval(()=>setNowTick(Date.now()),1000)
  return()=>clearInterval(timer)
 },[selectedTask?.timer_running])

 async function openTask(task:Task){
  setSelectedTask(task)
  try{
   const [commentRes,historyRes]=await Promise.all([
    api<{items:TaskComment[]}>(`/desk/activities/tasks/${task.id}/comments`),
    api<{items:HistoryEntry[]}>(`/desk/activities/tasks/${task.id}/history`),
   ])
   setComments(commentRes.items);setHistory(historyRes.items)
  }catch(e){setError((e as Error).message)}
 }

 function liveElapsed(task:Task){
  if(!task.timer_running||!task.timer_started_at)return task.timer_elapsed_seconds
  const started=new Date(task.timer_started_at).getTime()
  return task.timer_elapsed_seconds+Math.max(0,Math.floor((nowTick-started)/1000))
 }

 async function run<T>(promise:Promise<T>,onDone:(result:T)=>void){
  setBusy(true);setError('');setNotice('')
  try{onDone(await promise)}
  catch(e){
   if(isUncertainWriteError(e))setError('The result is uncertain — reload the list before trying again. Nothing was retried automatically.')
   else setError((e as Error).message)
  }
  finally{setBusy(false)}
 }

 function refreshTask(updated:Task){
  setTasks(list=>list.map(t=>t.id===updated.id?updated:t))
  if(selectedTaskRef.current?.id===updated.id)setSelectedTask(updated)
 }

 async function submitTask(){
  if(!taskForm)return
  const problem=validateTaskInput(taskForm)
  if(problem){setError(problem);return}
  const group=writableGroups[0]
  if(!group){setError('No writable department is available for a new task.');return}
  const body={
   group_id:group.id,subject:taskForm.subject.trim(),description:taskForm.description,
   status:taskForm.status,priority:taskForm.priority,
   due_at:taskForm.dueAt?toIsoWithOffset(taskForm.dueAt):null,
   set_reminder:taskForm.setReminder,
   reminder_at:taskForm.setReminder&&taskForm.reminderAt?toIsoWithOffset(taskForm.reminderAt):null,
  }
  if(editingTaskId){
   const current=tasks.find(t=>t.id===editingTaskId)
   if(!current)return
   await run(api<Task>(`/desk/activities/tasks/${editingTaskId}`,'PUT',{...body,version:current.version}),updated=>{
    refreshTask(updated);setTaskForm(null);setEditingTaskId(null);setNotice('Task updated.')
   })
  }else{
   await run(api<Task>('/desk/activities/tasks','POST',body),created=>{
    setTasks(list=>[created,...list]);setTaskForm(null);setNotice('Task created.')
   })
  }
 }

 async function submitCall(){
  if(!callForm)return
  const problem=validateCallInput(callForm)
  if(problem){setError(problem);return}
  const group=writableGroups[0]
  if(!group){setError('No writable department is available for a new call log.');return}
  const body={
   group_id:group.id,subject:callForm.subject.trim(),direction:callForm.direction,
   phone_number:callForm.phoneNumber.trim(),
   called_at:callForm.calledAt?toIsoWithOffset(callForm.calledAt):null,
   duration_seconds:callForm.durationSeconds,outcome:callForm.outcome,notes:callForm.notes,
  }
  if(editingCallId){
   const current=calls.find(c=>c.id===editingCallId)
   if(!current)return
   await run(api<Call>(`/desk/activities/calls/${editingCallId}`,'PUT',{...body,version:current.version}),updated=>{
    setCalls(list=>list.map(c=>c.id===updated.id?updated:c));setCallForm(null);setEditingCallId(null);setNotice('Call log updated.')
   })
  }else{
   await run(api<Call>('/desk/activities/calls','POST',body),created=>{
    setCalls(list=>[created,...list]);setCallForm(null);setNotice('Call logged.')
   })
  }
 }

 async function submitEvent(){
  if(!eventForm)return
  const problem=validateEventInput(eventForm)
  if(problem){setError(problem);return}
  const group=writableGroups[0]
  if(!group){setError('No writable department is available for a new event.');return}
  const body={
   group_id:group.id,title:eventForm.title.trim(),
   starts_at:toIsoWithOffset(eventForm.startsAt),ends_at:toIsoWithOffset(eventForm.endsAt),
   timezone:getDisplayTimezone(),location:eventForm.location.trim(),description:eventForm.description,
  }
  if(editingEventId){
   const current=events.find(e=>e.id===editingEventId)
   if(!current)return
   await run(api<PriyoEvent>(`/desk/activities/events/${editingEventId}`,'PUT',{...body,version:current.version}),updated=>{
    setEvents(list=>list.map(e=>e.id===updated.id?updated:e));setEventForm(null);setEditingEventId(null)
    setNotice(updated.overlap_warning?'Event updated — it overlaps another event of yours.':'Event updated.')
    void load()
   })
  }else{
   await run(api<PriyoEvent>('/desk/activities/events','POST',body),created=>{
    setEvents(list=>[created,...list]);setEventForm(null)
    setNotice(created.overlap_warning?'Event created — it overlaps another event of yours.':'Event created.')
    void load()
   })
  }
 }

 async function submitReminder(){
  if(!reminderForm)return
  const problem=validateReminderInput(reminderForm)
  if(problem){setError(problem);return}
  const group=writableGroups[0]
  if(!group){setError('No writable department is available for a new reminder.');return}
  await run(api<ReminderItem>('/desk/activities/reminders','POST',{
   group_id:group.id,note:reminderForm.note.trim(),remind_at:toIsoWithOffset(reminderForm.remindAt),
  }),created=>{
   setReminders(list=>[created,...list]);setReminderForm(null);setNotice('Reminder set. It shows here when it comes due — no push or message is sent.')
  })
 }

 async function addComment(){
  if(!selectedTask||commentBody.trim().length<1)return
  await run(api<TaskComment>(`/desk/activities/tasks/${selectedTask.id}/comments`,'POST',{body:commentBody.trim()}),comment=>{
   setComments(list=>[...list,comment]);setCommentBody('');setNotice('Comment added.')
  })
 }

 async function uploadFiles(){
  if(!selectedTask||!files.length)return
  setBusy(true);setError('');setFileError('')
  try{
   for(const file of files){
    const encoded=await encodeFile(file)
    await api(`/desk/activities/tasks/${selectedTask.id}/attachments`,'POST',encoded)
   }
   setFiles([])
   const updated=await api<Task>(`/desk/activities/tasks/${selectedTask.id}`)
   refreshTask(updated);setNotice('Attachment added.')
  }catch(e){
   if(isUncertainWriteError(e))setError('The upload result is uncertain — reload the task before trying again.')
   else setError((e as Error).message)
  }
  finally{setBusy(false)}
 }

 function shiftMonth(delta:number){
  const [year,mon]=month.split('-').map(Number)
  const next=new Date(year,mon-1+delta,1)
  setMonth(`${next.getFullYear()}-${String(next.getMonth()+1).padStart(2,'0')}`)
 }

 const allItems=[
  ...tasks.map(t=>({sort:t.created_at,kind:'Task' as const,item:t})),
  ...calls.map(c=>({sort:c.created_at,kind:'Call' as const,item:c})),
  ...events.map(e=>({sort:e.created_at,kind:'Event' as const,item:e})),
 ].sort((a,b)=>b.sort.localeCompare(a.sort))
 const dueReminders=reminders.filter(r=>r.state==='due')
 const upcomingReminders=reminders.filter(r=>r.state==='upcoming')

 return<section className="desk-customers cx-activities" aria-label="Activities">
  <header className="cx-activities-head cx-sticky-head">
   <div>
    <h1>Activities</h1>
    <p>Calls, tasks and events — the follow-up work behind tickets and customers.</p>
   </div>
   <div className="cx-activities-actions">
    <button type="button" className="desk-secondary" disabled={busy||!writableGroups.length} onClick={()=>{setCallForm(emptyCallInput());setEditingCallId(null);setTab('calls')}}><Phone size={15}/> Log a call</button>
    <button type="button" className="desk-secondary" disabled={busy||!writableGroups.length} onClick={()=>{setEventForm(emptyEventInput());setEditingEventId(null);setTab('events')}}><CalendarDays size={15}/> Plan an event</button>
    <button type="button" className="desk-primary" disabled={busy||!writableGroups.length} onClick={()=>{setTaskForm(emptyTaskInput());setEditingTaskId(null);setTab('tasks')}}><Plus size={15}/> New task</button>
   </div>
  </header>
  {dueCount>0&&<p className="cx-activities-due" role="status"><AlarmClock size={15}/> {dueCount} reminder{dueCount===1?'':'s'} due now — <button type="button" className="cx-link-button" onClick={()=>setTab('reminders')}>see reminders</button>. Reminders appear here when they are due.</p>}
  {notice&&<p className="library-visibility" role="status">{notice}</p>}
  {error&&<p className="desk-error" role="alert">{error}</p>}

  <div className="cx-tabs" role="tablist" aria-label="Activity kinds">
   {TABS.map(([value,label])=><button key={value} type="button" role="tab" aria-selected={tab===value} className={tab===value?'cx-tab-active':''} onClick={()=>setTab(value)}>{label}{value==='reminders'&&dueCount>0?` (${dueCount})`:''}</button>)}
  </div>

  <div className="cx-activities-toolbar">
   <label className="cx-activities-search"><Search size={15}/><input aria-label="Search activities" placeholder="Search activities…" value={query} onChange={e=>setQuery(e.target.value)}/></label>
   {(tab==='tasks'||tab==='all')&&<label>View <select aria-label="Task view" value={taskView} onChange={e=>setTaskView(e.target.value as TaskView)}>{TASK_VIEWS.map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>}
   {tab==='events'&&<div className="cx-month-nav"><button type="button" className="desk-icon" aria-label="Previous month" title="Previous month" onClick={()=>shiftMonth(-1)}><ChevronLeft size={16}/></button><strong>{new Intl.DateTimeFormat('en-GB',{timeZone:'UTC',month:'long',year:'numeric'}).format(new Date(month+'-01T00:00:00Z'))}</strong><button type="button" className="desk-icon" aria-label="Next month" title="Next month" onClick={()=>shiftMonth(1)}><ChevronRight size={16}/></button></div>}
  </div>

  {loading?<LoadingState label="Loading activities…"/>:<>
  {tab==='all'&&(
   allItems.length===0
    ?<EmptyState><Clock size={28}/><h2>No activities yet</h2><p>Tasks, calls and events linked to tickets and customers. Use “New task”, “Log a call” or “Plan an event” above to add the first one.</p></EmptyState>
    :<><p className="cx-list-count" role="status">{allItems.length} {allItems.length===1?'activity':'activities'}</p><ul className="cx-activity-list">{allItems.map(({kind,item})=>{
      if(kind==='Task'){const t=item as Task;return<li key={t.id}><button type="button" className="cx-activity-row" onClick={()=>{setTab('tasks');void openTask(t)}}><Clock size={15}/><span><strong>{t.subject}</strong><small>Task · {statusLabel(t.status)} · {priorityLabel(t.priority)} · {dueLabel(t.due_status,t.due_at)}</small></span><span className="cx-activity-time">{formatTimer(t.timer_elapsed_seconds)}</span></button></li>}
      if(kind==='Call'){const c=item as Call;return<li key={c.id}><span className="cx-activity-row"><Phone size={15}/><span><strong>{c.subject}</strong><small>{c.direction==='inbound'?'Incoming':'Outgoing'} call · {outcomeLabel(c.outcome)} · {formatDuration(c.duration_seconds)}</small></span><span className="cx-activity-time">{dateTime(c.called_at)}</span></span></li>}
      const e=item as PriyoEvent;return<li key={e.id}><span className="cx-activity-row"><CalendarDays size={15}/><span><strong>{e.title}</strong><small>Event · {dateTime(e.starts_at)}{e.location?` · ${e.location}`:''}</small></span><span className="cx-activity-time">{dayLabel(e.day)}</span></span></li>
     })}</ul></>
  )}

  {tab==='tasks'&&(<div className="cx-activities-split">
   <div>
    {tasks.length===0?<EmptyState compact>No tasks match this view.</EmptyState>
    :<ul className="cx-activity-list">{tasks.map(t=><li key={t.id}><button type="button" className={`cx-activity-row${selectedTask?.id===t.id?' cx-selected':''}`} onClick={()=>void openTask(t)}><Clock size={15}/><span><strong>{t.subject}</strong><small>{statusLabel(t.status)} · {priorityLabel(t.priority)} · {dueLabel(t.due_status,t.due_at)}{t.ticket?` · Ticket #${t.ticket.number??t.ticket.id}`:''}{t.customer?` · ${t.customer.name??'Customer'}`:''}</small></span><span className="cx-activity-time">{formatTimer(liveElapsed(t))}</span></button></li>)}</ul>}
   </div>
   {selectedTask&&<aside className="cx-task-detail" aria-label="Task detail">
    <div className="cx-task-detail-head">
     <div><h2>{selectedTask.subject}</h2><p>{statusLabel(selectedTask.status)} · {priorityLabel(selectedTask.priority)} · {dueLabel(selectedTask.due_status,selectedTask.due_at)}</p></div>
     <button type="button" className="desk-icon" aria-label="Close task detail" title="Close task detail" onClick={()=>setSelectedTask(null)}><X size={16}/></button>
    </div>
    <p className="cx-task-timer"><Clock size={16}/> <strong>{formatTimer(liveElapsed(selectedTask))}</strong> {selectedTask.timer_running?'running':'stopped'}</p>
    <div className="cx-task-actions">
     {selectedTask.status!=='completed'&&<button type="button" className="desk-primary" disabled={busy} onClick={()=>run(api<Task>(`/desk/activities/tasks/${selectedTask.id}/complete`,'POST',{}),refreshTask)}><Check size={15}/> Mark as complete</button>}
     {selectedTask.status==='completed'&&<button type="button" className="desk-secondary" disabled={busy} onClick={()=>run(api<Task>(`/desk/activities/tasks/${selectedTask.id}/reopen`,'POST',{}),refreshTask)}>Reopen task</button>}
     {selectedTask.timer_running
      ?<button type="button" className="desk-secondary" disabled={busy} onClick={()=>run(api<Task>(`/desk/activities/tasks/${selectedTask.id}/timer/stop`,'POST',{}),refreshTask)}><Square size={15}/> Stop timer</button>
      :<button type="button" className="desk-secondary" disabled={busy||selectedTask.status==='completed'||selectedTask.status==='cancelled'} onClick={()=>run(api<Task>(`/desk/activities/tasks/${selectedTask.id}/timer/start`,'POST',{}),refreshTask)}><Play size={15}/> Start timer</button>}
     <button type="button" className="desk-secondary" disabled={busy} onClick={()=>{setTaskForm({subject:selectedTask.subject,description:selectedTask.description,status:selectedTask.status as TaskInput['status'],priority:selectedTask.priority as TaskInput['priority'],dueAt:toLocalInput(selectedTask.due_at),setReminder:selectedTask.set_reminder,reminderAt:toLocalInput(selectedTask.reminder_at)});setEditingTaskId(selectedTask.id)}}>Edit task</button>
    </div>
    {selectedTask.description&&<p className="cx-task-description">{selectedTask.description}</p>}
    <dl className="cx-task-properties">
     <div><dt>Owner</dt><dd>{selectedTask.owner_name??'Name unavailable'}</dd></div>
     <div><dt>Due</dt><dd>{selectedTask.due_at?dateTime(selectedTask.due_at):'No due date'}</dd></div>
     <div><dt>Reminder</dt><dd>{selectedTask.reminder_at?`${dateTime(selectedTask.reminder_at)}${selectedTask.reminder_acknowledged_at?' · acknowledged':''}`:'No reminder set'}</dd></div>
     {selectedTask.ticket&&<div><dt>Ticket</dt><dd><a href={`#tickets?ticket=${selectedTask.ticket.id}`}>{selectedTask.ticket.number?`#${selectedTask.ticket.number}`:`Ticket #${selectedTask.ticket.id}`}{selectedTask.ticket.title?` — ${selectedTask.ticket.title}`:''}</a></dd></div>}
     {selectedTask.customer&&<div><dt>Customer</dt><dd>{selectedTask.customer.name??'Customer'}</dd></div>}
     <div><dt>Last changed</dt><dd>{dateTime(selectedTask.updated_at)}</dd></div>
    </dl>
    {selectedTask.set_reminder&&selectedTask.reminder_at&&!selectedTask.reminder_acknowledged_at&&<p><button type="button" className="desk-secondary" disabled={busy} onClick={()=>run(api<Task>(`/desk/activities/tasks/${selectedTask.id}/reminder/acknowledge`,'POST',{}),refreshTask)}>Acknowledge reminder</button></p>}
    <section aria-label="Task attachments">
     <h3>Attachments</h3>
     {selectedTask.attachments.length===0?<EmptyState compact>No files attached yet.</EmptyState>
     :<ul className="cx-attachment-list">{selectedTask.attachments.map(a=><li key={a.filename}><a href={`/priyo/cx/desk/activities/tasks/${selectedTask.id}/attachments/${encodeURIComponent(a.filename)}`}>{a.filename}</a><span>{fileSize(a.size)}</span><button type="button" className="desk-icon" aria-label={'Remove '+a.filename} title={'Remove '+a.filename} disabled={busy} onClick={()=>run(api<{removed:string}>(`/desk/activities/tasks/${selectedTask.id}/attachments/${encodeURIComponent(a.filename)}/delete`,'POST',{}),async()=>{const updated=await api<Task>(`/desk/activities/tasks/${selectedTask.id}`);refreshTask(updated)})}><Trash2 size={14}/></button></li>)}</ul>}
     <div className="cx-attachment-picker">
      <label><Paperclip size={14}/> Attach files<input type="file" aria-label="Attach files to task" accept=".pdf,.png,.jpg,.jpeg,.txt" multiple disabled={busy} onChange={e=>{setFiles(Array.from(e.target.files??[]));e.target.value=''}}/></label>
      {files.length>0&&<><ul>{files.map(f=><li key={f.name}>{f.name}</li>)}</ul><button type="button" className="desk-secondary" disabled={busy} onClick={()=>void uploadFiles()}>Upload {files.length} file{files.length===1?'':'s'}</button></>}
      {fileError&&<p className="desk-error" role="alert">{fileError}</p>}
      <small>Up to 3 files, PDF / PNG / JPEG / text, scanned before they are kept.</small>
     </div>
    </section>
    <section aria-label="Task comments">
     <h3>Comments</h3>
     {comments.length===0?<EmptyState compact>No comments yet.</EmptyState>
     :<ul className="cx-comment-list">{comments.map(c=><li key={c.id}><strong>{c.author_name??'Team member'}</strong><span>{dateTime(c.created_at)}</span><p>{c.body}</p></li>)}</ul>}
     {selectedTask.status!=='completed'&&selectedTask.status!=='cancelled'&&<div className="cx-comment-form">
      <label htmlFor="cx-task-comment">Add a comment</label>
      <textarea id="cx-task-comment" rows={3} value={commentBody} onChange={e=>setCommentBody(e.target.value)} maxLength={2000}/>
      <button type="button" className="desk-secondary" disabled={busy||commentBody.trim().length<1} onClick={()=>void addComment()}>Add comment</button>
     </div>}
    </section>
    <section aria-label="Task history">
     <h3>History</h3>
     {history.length===0?<EmptyState compact>No history recorded yet.</EmptyState>
     :<ul className="cx-history-list">{history.map(h=><li key={h.id}><strong>{actionLabel(h.action)}</strong><span>{dateTime(h.created_at)} · by a team member</span></li>)}</ul>}
    </section>
   </aside>}
  </div>)}

  {taskForm&&<form className="cx-activity-form" aria-label={editingTaskId?'Edit task':'New task'} onSubmit={e=>{e.preventDefault();void submitTask()}}>
   <h2>{editingTaskId?'Edit task':'New task'}</h2>
   <label>Subject<input value={taskForm.subject} onChange={e=>setTaskForm({...taskForm,subject:e.target.value})} maxLength={240} required/></label>
   <label>Description<textarea rows={4} value={taskForm.description} onChange={e=>setTaskForm({...taskForm,description:e.target.value})} maxLength={8000}/></label>
   <div className="cx-form-row">
    <label>Status<select value={taskForm.status} onChange={e=>setTaskForm({...taskForm,status:e.target.value as TaskInput['status']})}>{TASK_STATUSES.map(s=><option key={s.value} value={s.value}>{s.label}</option>)}</select></label>
    <label>Priority<select value={taskForm.priority} onChange={e=>setTaskForm({...taskForm,priority:e.target.value as TaskInput['priority']})}>{TASK_PRIORITIES.map(p=><option key={p.value} value={p.value}>{p.label}</option>)}</select></label>
   </div>
   <label>Due date and time ({getDisplayTimezone()})<input type="datetime-local" lang="en-GB" value={taskForm.dueAt} onChange={e=>setTaskForm({...taskForm,dueAt:e.target.value})}/></label>
   <label className="cx-check-row"><input type="checkbox" checked={taskForm.setReminder} onChange={e=>setTaskForm({...taskForm,setReminder:e.target.checked})}/> Set a reminder</label>
   {taskForm.setReminder&&<label>Remind me at<input type="datetime-local" lang="en-GB" value={taskForm.reminderAt} onChange={e=>setTaskForm({...taskForm,reminderAt:e.target.value})} required/></label>}
   <div className="cx-form-actions"><button type="submit" className="desk-primary" disabled={busy}>{busy?'Saving…':editingTaskId?'Save changes':'Create task'}</button><button type="button" className="desk-secondary" onClick={()=>{setTaskForm(null);setEditingTaskId(null)}}>Cancel</button></div>
  </form>}

  {tab==='calls'&&(<>
   {calls.length===0?<EmptyState compact>No calls logged yet.</EmptyState>
   :<ul className="cx-activity-list">{calls.map(c=><li key={c.id}><span className="cx-activity-row">{c.direction==='inbound'?<PhoneIncoming size={15}/>:<PhoneOutgoing size={15}/>}<span><strong>{c.subject}</strong><small>{c.direction==='inbound'?'Incoming':'Outgoing'} · {outcomeLabel(c.outcome)} · {formatDuration(c.duration_seconds)}{c.phone_number?` · ${c.phone_number}`:''}{c.ticket?` · Ticket #${c.ticket.number??c.ticket.id}`:''}</small></span><span className="cx-activity-time">{dateTime(c.called_at)}</span><button type="button" className="desk-secondary" disabled={busy} onClick={()=>{setCallForm({subject:c.subject,direction:c.direction,phoneNumber:c.phone_number,calledAt:toLocalInput(c.called_at),durationSeconds:c.duration_seconds,outcome:c.outcome as CallInput['outcome'],notes:c.notes});setEditingCallId(c.id)}}>Edit</button></span></li>)}</ul>}
  </>)}

  {callForm&&<form className="cx-activity-form" aria-label={editingCallId?'Edit call log':'Log a call'} onSubmit={e=>{e.preventDefault();void submitCall()}}>
   <h2>{editingCallId?'Edit call log':'Log a call'}</h2>
   <label>Subject<input value={callForm.subject} onChange={e=>setCallForm({...callForm,subject:e.target.value})} maxLength={240} required/></label>
   <div className="cx-form-row">
    <label>Direction<select value={callForm.direction} onChange={e=>setCallForm({...callForm,direction:e.target.value as CallInput['direction']})}><option value="inbound">Incoming</option><option value="outbound">Outgoing</option></select></label>
    <label>Outcome<select value={callForm.outcome} onChange={e=>setCallForm({...callForm,outcome:e.target.value as CallInput['outcome']})}>{CALL_OUTCOMES.map(o=><option key={o.value} value={o.value}>{o.label}</option>)}</select></label>
   </div>
   <div className="cx-form-row">
    <label>Phone number<input value={callForm.phoneNumber} onChange={e=>setCallForm({...callForm,phoneNumber:e.target.value})} maxLength={40} placeholder="+880 …"/></label>
    <label>Called at ({getDisplayTimezone()})<input type="datetime-local" lang="en-GB" value={callForm.calledAt} onChange={e=>setCallForm({...callForm,calledAt:e.target.value})}/></label>
   </div>
   <label>Duration (seconds)<input type="number" min={0} max={86400} value={callForm.durationSeconds} onChange={e=>setCallForm({...callForm,durationSeconds:Number(e.target.value)})}/></label>
   <label>Notes<textarea rows={4} value={callForm.notes} onChange={e=>setCallForm({...callForm,notes:e.target.value})} maxLength={8000}/></label>
   <p className="cx-form-note">This is a written log of a call that already happened.</p>
   <div className="cx-form-actions"><button type="submit" className="desk-primary" disabled={busy}>{busy?'Saving…':editingCallId?'Save changes':'Log call'}</button><button type="button" className="desk-secondary" onClick={()=>{setCallForm(null);setEditingCallId(null)}}>Cancel</button></div>
  </form>}

  {tab==='events'&&(<>
   {eventDays.length===0?<EmptyState compact>No events in {new Intl.DateTimeFormat('en-GB',{timeZone:'UTC',month:'long',year:'numeric'}).format(new Date(month+'-01T00:00:00Z'))}.</EmptyState>
   :eventDays.map(({day,events:dayEvents})=><section key={day} className="cx-event-day" aria-label={dayLabel(day)}>
     <h2>{dayLabel(day)}</h2>
     <ul className="cx-activity-list">{dayEvents.map(e=><li key={e.id}><span className="cx-activity-row"><CalendarDays size={15}/><span><strong>{e.title}</strong><small>{dateTime(e.starts_at)} – {dateTime(e.ends_at)}{e.location?` · ${e.location}`:''}{e.ticket?` · Ticket #${e.ticket.number??e.ticket.id}`:''}</small></span><button type="button" className="desk-secondary" disabled={busy} onClick={()=>{setEventForm({title:e.title,startsAt:toLocalInput(e.starts_at),endsAt:toLocalInput(e.ends_at),location:e.location,description:e.description});setEditingEventId(e.id)}}>Edit</button></span></li>)}</ul>
    </section>)}
  </>)}

  {eventForm&&<form className="cx-activity-form" aria-label={editingEventId?'Edit event':'New event'} onSubmit={e=>{e.preventDefault();void submitEvent()}}>
   <h2>{editingEventId?'Edit event':'Plan an event'}</h2>
   <label>Title<input value={eventForm.title} onChange={e=>setEventForm({...eventForm,title:e.target.value})} maxLength={240} required/></label>
   <div className="cx-form-row">
    <label>Starts ({getDisplayTimezone()})<input type="datetime-local" lang="en-GB" value={eventForm.startsAt} onChange={e=>setEventForm({...eventForm,startsAt:e.target.value})} required/></label>
    <label>Ends ({getDisplayTimezone()})<input type="datetime-local" lang="en-GB" value={eventForm.endsAt} onChange={e=>setEventForm({...eventForm,endsAt:e.target.value})} required/></label>
   </div>
   <label>Location<input value={eventForm.location} onChange={e=>setEventForm({...eventForm,location:e.target.value})} maxLength={240} placeholder="Office, phone call, customer site…"/></label>
   <label>Description<textarea rows={4} value={eventForm.description} onChange={e=>setEventForm({...eventForm,description:e.target.value})} maxLength={8000}/></label>
   <p className="cx-form-note">Times are in {getDisplayTimezone()}, as labelled above. Events stay inside Priyo Helpdesk.</p>
   <div className="cx-form-actions"><button type="submit" className="desk-primary" disabled={busy}>{busy?'Saving…':editingEventId?'Save changes':'Create event'}</button><button type="button" className="desk-secondary" onClick={()=>{setEventForm(null);setEditingEventId(null)}}>Cancel</button></div>
  </form>}

  {tab==='reminders'&&(<>
   <p className="cx-form-note">Reminders appear here when they come due.</p>
   {dueReminders.length>0&&<section aria-label="Due reminders"><h2>Due now</h2><ul className="cx-activity-list">{dueReminders.map(r=><li key={r.id}><span className="cx-activity-row"><AlarmClock size={15}/><span><strong>{r.note}</strong><small>Due {dateTime(r.remind_at)}</small></span>{r.kind==='reminder'
     ?<button type="button" className="desk-secondary" disabled={busy} onClick={()=>run(api<{completed_at:string}>(`/desk/activities/reminders/${r.id}/complete`,'POST',{}),()=>void load())}>Mark done</button>
     :<button type="button" className="desk-secondary" disabled={busy} onClick={()=>run(api<Task>(`/desk/activities/tasks/${r.task_id}/reminder/acknowledge`,'POST',{}),()=>void load())}>Acknowledge</button>}</span></li>)}</ul></section>}
   {upcomingReminders.length>0&&<section aria-label="Upcoming reminders"><h2>Upcoming</h2><ul className="cx-activity-list">{upcomingReminders.map(r=><li key={r.id}><span className="cx-activity-row"><AlarmClock size={15}/><span><strong>{r.note}</strong><small>Due {dateTime(r.remind_at)}</small></span></span></li>)}</ul></section>}
   {reminders.length===0&&<EmptyState compact>No reminders yet.</EmptyState>}
   <button type="button" className="desk-secondary" disabled={busy||!writableGroups.length} onClick={()=>setReminderForm({note:'',remindAt:''})}><Plus size={15}/> New reminder</button>
   {reminderForm&&<form className="cx-activity-form" aria-label="New reminder" onSubmit={e=>{e.preventDefault();void submitReminder()}}>
    <h2>New reminder</h2>
    <label>Note<textarea rows={3} value={reminderForm.note} onChange={e=>setReminderForm({...reminderForm,note:e.target.value})} maxLength={500} required/></label>
    <label>Remind me at<input type="datetime-local" lang="en-GB" value={reminderForm.remindAt} onChange={e=>setReminderForm({...reminderForm,remindAt:e.target.value})} required/></label>
    <div className="cx-form-actions"><button type="submit" className="desk-primary" disabled={busy}>{busy?'Saving…':'Set a reminder'}</button><button type="button" className="desk-secondary" onClick={()=>setReminderForm(null)}>Cancel</button></div>
   </form>}
  </>)}
  </>}
  <p className="cx-activities-foot">Signed in as {user.name}. Activities are kept per department; only departments you can read are listed.</p>
 </section>
}
