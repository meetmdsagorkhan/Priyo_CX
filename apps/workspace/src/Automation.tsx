// Increment 25 — Automation studio: workflow rules, assignment
import {label} from './present'
import {EmptyState,LoadingState} from './States'
// rules, Blueprint, schedules, supervisor rules and the run log.
//
// Priyo's own design: a tabbed studio inside the evergreen
// Operations shell, with a step-by-step rule builder (trigger, then
// conditions, then actions) instead of a copied drag-and-drop board.
// Wording is Priyo's throughout ("When a ticket is created… then
// alert an agent").

import {useCallback,useEffect,useState} from 'react'
import {CalendarClock,GitBranch,Play,Plus,RefreshCw,ShieldAlert,Trash2,UserPlus,Workflow,X} from 'lucide-react'
import {api,dateTime} from './types'
import type {Group,User} from './types'
import PersonPicker from './PersonPicker'
import {isUncertainWriteError} from './adminValidation'
import {
  ACTION_KINDS,ACTION_LABELS,BLUEPRINT_REQUIRED_FIELDS,BLUEPRINT_REQUIRED_LABELS,
  CONDITION_FIELDS,CONDITION_FIELD_LABELS,CONDITION_OPERATORS,CONDITION_OPERATOR_LABELS,
  SCHEDULE_FREQUENCIES,SCHEDULE_FREQUENCY_LABELS,SUPERVISOR_ACTIONS,SUPERVISOR_ACTION_LABELS,
  SUPERVISOR_CONDITIONS,SUPERVISOR_CONDITION_LABELS,TRIGGERS,TRIGGER_LABELS,WEEKDAYS,
  describeActions,describeConditions,describeSchedule,outcomeTone,
  validateAssignmentInput,validateBlueprintInput,validateScheduleInput,
  validateSupervisorInput,validateWorkflowInput,
} from './automationValidation'
import type {ActionInput,ConditionInput} from './automationValidation'
import {priorityLabel} from './ticketCore'

type Option={id:number;name:string}
type WorkflowRule={id:string;group_id:number;name:string;trigger:string;conditions:{field:string;operator:string;value?:string|null}[];actions:{kind:string;agent_id?:number|null;message?:string;title?:string;due_minutes?:number|null;field?:string;value?:number|string|null;macro_id?:string;function_name?:string}[];active:boolean;created_at:string}
type AssignmentRule={id:string;group_id:number;name:string;mode:string;keyword:string;priority_id:number|null;target_owner_id:number|null;fallback_owner_id:number|null;active:boolean;created_at:string}
type Blueprint={id:string;group_id:number;name:string;states:{state_id:number;label:string}[];transitions:{from_state_id:number|null;to_state_id:number;required_fields:string[]}[];active:boolean;created_at:string}
type Schedule={id:string;group_id:number;name:string;function_name:string;frequency:string;time_of_day:string;weekday:number|null;interval_minutes:number|null;window_days:number|null;active:boolean;next_run_at:string|null;last_run_at:string|null;last_status:string|null;created_at:string}
type SupervisorRule={id:string;group_id:number;name:string;condition_kind:string;minutes:number;action_kind:string;notify_agent_id:number|null;priority_id:number|null;fallback_owner_id:number|null;active:boolean;created_at:string}
type RunRow={id:string;group_id:number;ticket_id:number|null;rule_kind:string;rule_id:string;rule_name:string;action:string;outcome:string;retryable:boolean;detail:Record<string,unknown>;created_at:string}
type Overview={counts:Record<string,{total:number;active:number}>;due_schedules:Schedule[];recent_runs:RunRow[]}
type FunctionInfo={name:string;description:string}

type Tab='studio'|'workflows'|'assignment'|'blueprint'|'schedules'|'supervisor'|'log'
const TABS:{key:Tab;label:string}[]=[
  {key:'studio',label:'Studio'},
  {key:'workflows',label:'Workflows'},
  {key:'assignment',label:'Assignment'},
  {key:'blueprint',label:'Process'},
  {key:'schedules',label:'Schedules'},
  {key:'supervisor',label:'Supervisor'},
  {key:'log',label:'Run log'},
]

const emptyAction=():ActionInput=>({kind:'alert_agent',agent_id:null,message:'',title:'',due_minutes:'60',field:'priority_id',value:'',macro_id:'',function_name:''})
const emptyCondition=():ConditionInput=>({field:'status',operator:'equals',value:''})

export default function Automation({user,groups}:{user:User;groups:Group[]}){
  const writableGroups=groups.filter(g=>g.can_write!==false)
  const canManage=user.manager&&writableGroups.length>0
  const [tab,setTab]=useState<Tab>('studio')
  const [filterGroup,setFilterGroup]=useState<number>(0)
  const [loading,setLoading]=useState(true)
  const [error,setError]=useState('')
  const [notice,setNotice]=useState('')
  const [uncertain,setUncertain]=useState(false)
  const [overview,setOverview]=useState<Overview|null>(null)
  const [workflows,setWorkflows]=useState<WorkflowRule[]>([])
  const [assignments,setAssignments]=useState<AssignmentRule[]>([])
  const [blueprints,setBlueprints]=useState<Blueprint[]>([])
  const [schedules,setSchedules]=useState<Schedule[]>([])
  const [supervisors,setSupervisors]=useState<SupervisorRule[]>([])
  const [runs,setRuns]=useState<RunRow[]>([])
  const [functions,setFunctions]=useState<FunctionInfo[]>([])
  const [priorities,setPriorities]=useState<Option[]>([])
  const [states,setStates]=useState<Option[]>([])
  const [runOutcome,setRunOutcome]=useState('')

  const load=useCallback(async()=>{
    setLoading(true);setError('')
    try{
      const query=filterGroup>0?`?group_id=${filterGroup}`:''
      const [ov,wf,as,bp,sc,sv,lg,fn,opts]=await Promise.all([
        api<Overview>('/desk/automation/overview'+query),
        api<{items:WorkflowRule[]}>('/desk/workflow-rules'+query),
        api<{items:AssignmentRule[]}>('/desk/assignment-rules'+query),
        api<{items:Blueprint[]}>('/desk/blueprints'+query),
        api<{items:Schedule[]}>('/desk/schedules'+query),
        api<{items:SupervisorRule[]}>('/desk/supervisor-rules'+query),
        api<{items:RunRow[]}>('/desk/automation/log'+query+(runOutcome?`${query?'&':'?'}outcome=${runOutcome}`:'')),
        api<{items:FunctionInfo[]}>('/desk/automation/functions'),
        api<{priorities:Option[];states:Option[]}>('/desk/options').catch(()=>({priorities:[],states:[]})),
      ])
      setOverview(ov);setWorkflows(wf.items);setAssignments(as.items);setBlueprints(bp.items)
      setSchedules(sc.items);setSupervisors(sv.items);setRuns(lg.items);setFunctions(fn.items)
      if(opts.priorities.length)setPriorities(opts.priorities)
      if(opts.states.length)setStates(opts.states)
    }catch(e){setError((e as Error).message)}finally{setLoading(false)}
  },[filterGroup,runOutcome])

  useEffect(()=>{void load()},[load])

  const [deleting,setDeleting]=useState('')

  async function remove(kind:string,id:string,name:string){
    if(!canManage||deleting||uncertain)return
    setDeleting(id);setError('');setNotice('')
    try{
      await api(`/desk/${kind}/${id}/delete`,'POST',{})
      setNotice(`Deleted “${name}”.`)
      await load()
    }catch(err){
      if(isUncertainWriteError(err)){setUncertain(true);setError((err as Error).message+' Reload to confirm whether it was removed.')}
      else setError((err as Error).message)
    }finally{setDeleting('')}
  }

  function groupName(id:number){return groups.find(g=>g.id===id)?.name||`Department ${id}`}
  function priorityName(id:number|null){return id===null?'Any priority':priorities.find(p=>p.id===id)?.name||`Priority ${id}`}
  function stateName(id:number){return states.find(s=>s.id===id)?.name||`Status ${id}`}

  return <section className="automation-studio" aria-label="Automation studio">
    <div className="automation-heading">
      <div>
        <h2>Automation studio</h2>
        <p>Rules that act on tickets for you — when something happens, what must be true, and what happens next. Every run is logged with who triggered it and what happened.</p>
      </div>
      <button type="button" className="automation-refresh" onClick={()=>void load()} disabled={loading}><RefreshCw size={15}/>{loading?'Refreshing…':'Refresh'}</button>
    </div>
    {error&&<p className="automation-error" role="alert">{error}</p>}
    {notice&&<p className="automation-notice" role="status">{notice}</p>}
    {!canManage&&<p className="automation-note">You can look at the automations, but only a supervisor can create, change or delete them.</p>}
    <div className="automation-controls">
      <label>Department
        <select value={filterGroup} onChange={e=>setFilterGroup(Number(e.target.value))}>
          <option value={0}>All departments</option>
          {groups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}
        </select>
      </label>
    </div>
    <nav className="automation-tabs" aria-label="Automation sections">
      {TABS.map(t=><button key={t.key} type="button" className={tab===t.key?'selected':''} aria-current={tab===t.key?'page':undefined} onClick={()=>setTab(t.key)}>{t.label}</button>)}
    </nav>
    {loading&&<LoadingState label="Loading automations…"/>}
    {!loading&&tab==='studio'&&<StudioTab overview={overview} onRunDue={async()=>{setError('');try{const r=await api<{ran:number}>('/desk/automation/schedules/run-due','POST',{});setNotice(`${r.ran} due schedule${r.ran===1?'':'s'} ran.`);await load()}catch(e){setError((e as Error).message)}}} canManage={canManage}/>}
    {!loading&&tab==='workflows'&&<WorkflowsTab writableGroups={writableGroups} canManage={canManage} rules={workflows} functions={functions} priorities={priorities} onSaved={load} onRemove={id=>void remove('workflow-rules',id,workflows.find(r=>r.id===id)?.name||'rule')} deleting={deleting} uncertain={uncertain} setUncertain={setUncertain} setNotice={setNotice} groupName={groupName}/>}
    {!loading&&tab==='assignment'&&<AssignmentTab writableGroups={writableGroups} canManage={canManage} rules={assignments} priorities={priorities} onSaved={load} onRemove={id=>void remove('assignment-rules',id,assignments.find(r=>r.id===id)?.name||'rule')} deleting={deleting} uncertain={uncertain} setUncertain={setUncertain} setNotice={setNotice} groupName={groupName} priorityName={priorityName}/>}
    {!loading&&tab==='blueprint'&&<BlueprintTab writableGroups={writableGroups} canManage={canManage} blueprints={blueprints} states={states} onSaved={load} onRemove={id=>void remove('blueprints',id,blueprints.find(b=>b.id===id)?.name||'process')} deleting={deleting} uncertain={uncertain} setUncertain={setUncertain} setNotice={setNotice} groupName={groupName} stateName={stateName}/>}
    {!loading&&tab==='schedules'&&<SchedulesTab writableGroups={writableGroups} canManage={canManage} schedules={schedules} functions={functions} onSaved={load} onRemove={id=>void remove('schedules',id,schedules.find(s=>s.id===id)?.name||'schedule')} deleting={deleting} uncertain={uncertain} setUncertain={setUncertain} setNotice={setNotice} groupName={groupName} onRunNow={async id=>{setError('');try{const r=await api<{outcome:string;detail:Record<string,unknown>}>('/desk/schedules/'+id+'/run-now','POST',{});setNotice(`Schedule ran: ${r.outcome}.`);await load()}catch(e){setError((e as Error).message)}}}/>}
    {!loading&&tab==='supervisor'&&<SupervisorTab writableGroups={writableGroups} canManage={canManage} rules={supervisors} priorities={priorities} onSaved={load} onRemove={id=>void remove('supervisor-rules',id,supervisors.find(r=>r.id===id)?.name||'rule')} deleting={deleting} uncertain={uncertain} setUncertain={setUncertain} setNotice={setNotice} groupName={groupName} priorityName={priorityName}/>}
    {!loading&&tab==='log'&&<LogTab runs={runs} outcome={runOutcome} setOutcome={setRunOutcome} groupName={groupName}/>}
  </section>
}

function StudioTab({overview,onRunDue,canManage}:{overview:Overview|null;onRunDue:()=>Promise<void>;canManage:boolean}){
  if(!overview)return <EmptyState compact>No automation data yet.</EmptyState>
  const counts=overview.counts
  return <div className="automation-studio-tab">
    <div className="automation-cards" role="list">
      {[
        {icon:<Workflow size={18}/>,label:'Workflow rules',count:counts.workflow_rules},
        {icon:<UserPlus size={18}/>,label:'Assignment rules',count:counts.assignment_rules},
        {icon:<GitBranch size={18}/>,label:'Processes',count:counts.blueprints},
        {icon:<CalendarClock size={18}/>,label:'Schedules',count:counts.schedules},
        {icon:<ShieldAlert size={18}/>,label:'Supervisor rules',count:counts.supervisor_rules},
      ].map(card=><div className="automation-card" role="listitem" key={card.label}>
        {card.icon}<strong>{card.count?.total??0}</strong>
        <span>{card.label}</span>
        <small>{card.count?.active??0} switched on</small>
      </div>)}
    </div>
    <div className="automation-studio-row">
      <div>
        <h3>Due now</h3>
        {overview.due_schedules.length===0?<EmptyState compact>No schedule is due. Schedules run when their time comes — the worker checks them, nobody has to watch.</EmptyState>:
        <ul className="automation-list">{overview.due_schedules.map(s=><li key={s.id}><strong>{s.name}</strong><span>{describeSchedule(s)} · runs {s.function_name}</span></li>)}</ul>}
        {overview.due_schedules.length>0&&canManage&&<button type="button" onClick={()=>void onRunDue()}><Play size={15}/> Run due schedules now</button>}
      </div>
      <div>
        <h3>Latest runs</h3>
        {overview.recent_runs.length===0?<EmptyState compact>Nothing has run yet. Create a rule and it will appear here with its outcome.</EmptyState>:
        <ul className="automation-list">{overview.recent_runs.map(r=><li key={r.id}><strong>{r.rule_name}</strong><span>{label(r.action)} · <span className={'automation-outcome '+outcomeTone(r.outcome)}>{label(r.outcome)}</span> · {dateTime(r.created_at)}</span></li>)}</ul>}
      </div>
    </div>
    <p className="automation-note">Rules run automatically when a ticket is created or updated. Schedules also run on their own — the background worker checks them when their time comes. “Run due schedules now” appears above only when a schedule is already due, for running it immediately instead of waiting for the next check.</p>
  </div>
}

type TabProps={
  writableGroups:Group[];canManage:boolean;onSaved:()=>Promise<void>
  deleting:string;uncertain:boolean;setUncertain:(v:boolean)=>void
  setNotice:(v:string)=>void;groupName:(id:number)=>string
}

function WorkflowForm({writableGroups,canManage,functions,priorities,onSaved,uncertain,setUncertain,setNotice}:{writableGroups:Group[];canManage:boolean;functions:FunctionInfo[];priorities:Option[];onSaved:()=>Promise<void>;uncertain:boolean;setUncertain:(v:boolean)=>void;setNotice:(v:string)=>void}){
  const [showForm,setShowForm]=useState(false)
  const [name,setName]=useState('')
  const [groupId,setGroupId]=useState<number>(writableGroups[0]?.id||0)
  const [trigger,setTrigger]=useState('ticket_created')
  const [conditions,setConditions]=useState<ConditionInput[]>([])
  const [actions,setActions]=useState<ActionInput[]>([emptyAction()])
  const [active,setActive]=useState(true)
  const [formError,setFormError]=useState('')
  const [saving,setSaving]=useState(false)
  useEffect(()=>{if(!groupId&&writableGroups[0])setGroupId(writableGroups[0].id)},[groupId,writableGroups])

  async function submit(e:React.FormEvent){
    e.preventDefault()
    if(!canManage||saving||uncertain)return
    const input={group_id:groupId,name,trigger,conditions,actions,active}
    const validation=validateWorkflowInput(input)
    if(validation){setFormError(validation);return}
    setSaving(true);setFormError('');setNotice('')
    try{
      await api('/desk/workflow-rules','POST',{
        group_id:groupId,name:name.trim(),trigger,active,
        conditions:conditions.map(c=>({field:c.field,operator:c.operator,value:c.value.trim()||null})),
        actions:actions.map(a=>({
          kind:a.kind,
          agent_id:a.kind==='alert_agent'?a.agent_id:null,
          message:a.kind==='alert_agent'?a.message.trim():'',
          title:a.kind==='create_task'?a.title.trim():'',
          due_minutes:a.kind==='create_task'?Number(a.due_minutes)||60:null,
          field:a.kind==='set_field'?a.field:null,
          value:a.kind==='set_field'?(a.field==='owner_id'?Number(a.value)||null:Number(a.value)||null):null,
          macro_id:a.kind==='apply_macro'?a.macro_id.trim():null,
          function_name:a.kind==='run_function'?a.function_name:null,
        })),
      })
      setName('');setTrigger('ticket_created');setConditions([]);setActions([emptyAction()]);setActive(true);setShowForm(false)
      setNotice('Workflow rule created.')
      await onSaved()
    }catch(err){
      if(isUncertainWriteError(err)){setUncertain(true);setFormError((err as Error).message+' Reload saved rules before submitting again.')}
      else setFormError((err as Error).message)
    }finally{setSaving(false)}
  }

  function updateAction(i:number,patch:Partial<ActionInput>){setActions(list=>list.map((a,j)=>j===i?{...a,...patch}:a))}
  function updateCondition(i:number,patch:Partial<ConditionInput>){setConditions(list=>list.map((c,j)=>j===i?{...c,...patch}:c))}

  return <div className="automation-form-block">
    {canManage&&<button type="button" onClick={()=>setShowForm(v=>!v)}><Plus size={15}/>{showForm?'Close the builder':'New workflow rule'}</button>}
    {showForm&&<form className="automation-form" onSubmit={submit}>
      <p className="automation-builder-note">Build it in three steps: <strong>when</strong> it runs, <strong>what must be true</strong>, then <strong>what happens</strong>.</p>
      <label>Rule name<input value={name} onChange={e=>setName(e.target.value)} maxLength={120} placeholder="e.g. High-priority refunds get a supervisor alert" required/></label>
      <label>Department
        <select value={groupId} onChange={e=>setGroupId(Number(e.target.value))}>
          {writableGroups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}
        </select>
      </label>
      <fieldset><legend>1 · When does it run?</legend>
        <label>Trigger
          <select value={trigger} onChange={e=>setTrigger(e.target.value)}>
            {TRIGGERS.map(t=><option key={t} value={t}>{TRIGGER_LABELS[t]}</option>)}
          </select>
        </label>
      </fieldset>
      <fieldset><legend>2 · What must be true? <span>(all of these, or leave empty for always)</span></legend>
        {conditions.map((c,i)=><div className="automation-row" key={i}>
          <select aria-label="Field" value={c.field} onChange={e=>updateCondition(i,{field:e.target.value})}>
            {CONDITION_FIELDS.map(f=><option key={f} value={f}>{CONDITION_FIELD_LABELS[f]}</option>)}
          </select>
          <select aria-label="Comparison" value={c.operator} onChange={e=>updateCondition(i,{operator:e.target.value})}>
            {CONDITION_OPERATORS.map(o=><option key={o} value={o}>{CONDITION_OPERATOR_LABELS[o]}</option>)}
          </select>
          {!['is_set','is_not_set'].includes(c.operator)&&<input aria-label="Value" value={c.value} onChange={e=>updateCondition(i,{value:e.target.value})} placeholder="Value to compare"/>}
          <button type="button" aria-label="Remove condition" title="Remove condition" onClick={()=>setConditions(list=>list.filter((_,j)=>j!==i))}><X size={15}/></button>
        </div>)}
        <button type="button" onClick={()=>setConditions(list=>[...list,emptyCondition()])}><Plus size={15}/> Add a condition</button>
      </fieldset>
      <fieldset><legend>3 · What happens?</legend>
        {actions.map((a,i)=><div className="automation-action" key={i}>
          <div className="automation-row">
            <select aria-label="Action" value={a.kind} onChange={e=>updateAction(i,{kind:e.target.value})}>
              {ACTION_KINDS.map(k=><option key={k} value={k}>{ACTION_LABELS[k]}</option>)}
            </select>
            <button type="button" aria-label="Remove action" title="Remove action" disabled={actions.length<=1} onClick={()=>setActions(list=>list.filter((_,j)=>j!==i))}><X size={15}/></button>
          </div>
          {a.kind==='alert_agent'&&<>
            <label>Agent to alert<PersonPicker value={a.agent_id||0} required={false} onChange={v=>updateAction(i,{agent_id:v||null})}/></label>
            <label>Message<input value={a.message} onChange={e=>updateAction(i,{message:e.target.value})} maxLength={500} placeholder="What should the agent know?"/></label>
          </>}
          {a.kind==='create_task'&&<>
            <label>Task title<input value={a.title} onChange={e=>updateAction(i,{title:e.target.value})} maxLength={120} placeholder="e.g. Check the refund with finance"/></label>
            <label>Due in (minutes)<input type="number" min={5} value={a.due_minutes} onChange={e=>updateAction(i,{due_minutes:e.target.value})}/></label>
          </>}
          {a.kind==='set_field'&&<div className="automation-row">
            <select aria-label="Field to change" value={a.field} onChange={e=>updateAction(i,{field:e.target.value})}>
              <option value="state_id">Status</option><option value="priority_id">Priority</option><option value="owner_id">Owner</option>
            </select>
            {a.field==='priority_id'
              ?<select aria-label="New priority" value={a.value} onChange={e=>updateAction(i,{value:e.target.value})}><option value="">Choose…</option>{priorities.map(p=><option key={p.id} value={p.id}>{priorityLabel(p.name)}</option>)}</select>
              :a.field==='owner_id'
                ?<PersonPicker value={Number(a.value)||0} required={false} onChange={v=>updateAction(i,{value:String(v||'')})}/>
                :<input aria-label="New status id" type="number" min={1} value={a.value} onChange={e=>updateAction(i,{value:e.target.value})} placeholder="Status id"/>}
          </div>}
          {a.kind==='apply_macro'&&<label>Macro id<input value={a.macro_id} onChange={e=>updateAction(i,{macro_id:e.target.value})} placeholder="Paste a macro id from the Macros page"/></label>}
          {a.kind==='run_function'&&<label>Function
            <select value={a.function_name} onChange={e=>updateAction(i,{function_name:e.target.value})}>
              <option value="">Choose…</option>
              {functions.map(f=><option key={f.name} value={f.name}>{f.name} — {f.description}</option>)}
            </select>
          </label>}
        </div>)}
        <button type="button" onClick={()=>setActions(list=>[...list,emptyAction()])}><Plus size={15}/> Add another action</button>
      </fieldset>
      <label className="automation-check"><input type="checkbox" checked={active} onChange={e=>setActive(e.target.checked)}/> Switched on</label>
      {formError&&<p className="automation-error" role="alert">{formError}</p>}
      <div className="automation-form-actions"><button type="submit" disabled={saving}>{saving?'Saving…':'Save workflow rule'}</button></div>
    </form>}
  </div>
}

function WorkflowsTab({writableGroups,canManage,rules,functions,priorities,onSaved,uncertain,setUncertain,setNotice,groupName,onRemove,deleting}:TabProps&{rules:WorkflowRule[];functions:FunctionInfo[];priorities:Option[];onRemove:(id:string)=>void}){
  return <div>
    <WorkflowForm writableGroups={writableGroups} canManage={canManage} functions={functions} priorities={priorities} onSaved={onSaved} uncertain={uncertain} setUncertain={setUncertain} setNotice={setNotice}/>
    {rules.length===0?<EmptyState compact>No workflow rules yet. A rule watches for a moment — a ticket created, a field changed, an SLA breached — and then does the follow-up work for you.</EmptyState>:
    <ul className="automation-list automation-list-rows">{rules.map(r=><li key={r.id}>
      <div><strong>{r.name}</strong><span>{groupName(r.group_id)} · {r.active?'Switched on':'Switched off'}</span></div>
      <p>{TRIGGER_LABELS[r.trigger as keyof typeof TRIGGER_LABELS]||r.trigger} · {describeConditions(r.conditions)}</p>
      <p>{describeActions(r.actions)}</p>
      <span className="automation-meta">Created {dateTime(r.created_at)}</span>
      {canManage&&<button type="button" className="desk-secondary cx-danger-action" disabled={deleting===r.id} onClick={()=>onRemove(r.id)}><Trash2 size={15}/> Delete</button>}
    </li>)}</ul>}
  </div>
}

function AssignmentTab({writableGroups,canManage,rules,priorities,onSaved,uncertain,setUncertain,setNotice,groupName,priorityName,onRemove,deleting}:TabProps&{rules:AssignmentRule[];priorities:Option[];onRemove:(id:string)=>void;priorityName:(id:number|null)=>string}){
  const [showForm,setShowForm]=useState(false)
  const [name,setName]=useState('')
  const [groupId,setGroupId]=useState<number>(writableGroups[0]?.id||0)
  const [mode,setMode]=useState<'direct'|'round_robin'>('direct')
  const [keyword,setKeyword]=useState('')
  const [priorityId,setPriorityId]=useState('')
  const [targetOwnerId,setTargetOwnerId]=useState(0)
  const [fallbackOwnerId,setFallbackOwnerId]=useState(0)
  const [active,setActive]=useState(true)
  const [formError,setFormError]=useState('')
  const [saving,setSaving]=useState(false)
  useEffect(()=>{if(!groupId&&writableGroups[0])setGroupId(writableGroups[0].id)},[groupId,writableGroups])

  async function submit(e:React.FormEvent){
    e.preventDefault()
    if(!canManage||saving||uncertain)return
    const input={group_id:groupId,name,mode,keyword,priority_id:priorityId?Number(priorityId):null,target_owner_id:mode==='direct'?(targetOwnerId||null):null,fallback_owner_id:fallbackOwnerId||null,active}
    const validation=validateAssignmentInput(input)
    if(validation){setFormError(validation);return}
    setSaving(true);setFormError('');setNotice('')
    try{
      await api('/desk/assignment-rules','POST',{...input,name:name.trim()})
      setName('');setKeyword('');setPriorityId('');setTargetOwnerId(0);setFallbackOwnerId(0);setMode('direct');setActive(true);setShowForm(false)
      setNotice('Assignment rule created.')
      await onSaved()
    }catch(err){
      if(isUncertainWriteError(err)){setUncertain(true);setFormError((err as Error).message+' Reload saved rules before submitting again.')}
      else setFormError((err as Error).message)
    }finally{setSaving(false)}
  }

  return <div>
    <p className="automation-note">Assignment decides who gets a new ticket. <strong>Direct</strong> always sends it to one agent; <strong>round robin</strong> shares matching tickets one by one across everyone in the department who can take work. If nobody can take it, the ticket stays in the unassigned queue — or goes to your fallback agent.</p>
    {canManage&&<button type="button" onClick={()=>setShowForm(v=>!v)}><Plus size={15}/>{showForm?'Close the form':'New assignment rule'}</button>}
    {showForm&&<form className="automation-form" onSubmit={submit}>
      <label>Rule name<input value={name} onChange={e=>setName(e.target.value)} maxLength={120} placeholder="e.g. Refunds go to the refunds agent" required/></label>
      <label>Department
        <select value={groupId} onChange={e=>setGroupId(Number(e.target.value))}>
          {writableGroups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}
        </select>
      </label>
      <label>How to choose
        <select value={mode} onChange={e=>setMode(e.target.value as 'direct'|'round_robin')}>
          <option value="direct">Direct — one fixed agent</option>
          <option value="round_robin">Round robin — share across the department</option>
        </select>
      </label>
      <label>Match subject containing<input value={keyword} onChange={e=>setKeyword(e.target.value)} maxLength={120} placeholder="Leave empty to match every ticket"/></label>
      <label>Only this priority
        <select value={priorityId} onChange={e=>setPriorityId(e.target.value)}><option value="">Any priority</option>{priorities.map(p=><option key={p.id} value={p.id}>{priorityLabel(p.name)}</option>)}</select>
      </label>
      {mode==='direct'&&<label>Target agent<PersonPicker value={targetOwnerId} required={false} onChange={setTargetOwnerId}/></label>}
      <label>Fallback agent (optional)<PersonPicker value={fallbackOwnerId} required={false} onChange={setFallbackOwnerId}/></label>
      <label className="automation-check"><input type="checkbox" checked={active} onChange={e=>setActive(e.target.checked)}/> Switched on</label>
      {formError&&<p className="automation-error" role="alert">{formError}</p>}
      <div className="automation-form-actions"><button type="submit" disabled={saving}>{saving?'Saving…':'Save assignment rule'}</button></div>
    </form>}
    {rules.length===0?<EmptyState compact>No assignment rules yet. Without one, new tickets wait in the unassigned queue until someone picks them up.</EmptyState>:
    <ul className="automation-list automation-list-rows">{rules.map(r=><li key={r.id}>
      <div><strong>{r.name}</strong><span>{groupName(r.group_id)} · {r.mode==='direct'?'Direct':'Round robin'} · {r.active?'Switched on':'Switched off'}</span></div>
      <p>{r.keyword?`Subject contains “${r.keyword}”`:'Every ticket'} · {priorityName(r.priority_id)}</p>
      <span className="automation-meta">Created {dateTime(r.created_at)}</span>
      {canManage&&<button type="button" className="desk-secondary cx-danger-action" disabled={deleting===r.id} onClick={()=>onRemove(r.id)}><Trash2 size={15}/> Delete</button>}
    </li>)}</ul>}
  </div>
}

function BlueprintTab({writableGroups,canManage,blueprints,states,onSaved,uncertain,setUncertain,setNotice,groupName,stateName,onRemove,deleting}:TabProps&{blueprints:Blueprint[];states:Option[];onRemove:(id:string)=>void;stateName:(id:number)=>string}){
  const [showForm,setShowForm]=useState(false)
  const [name,setName]=useState('')
  const [groupId,setGroupId]=useState<number>(writableGroups[0]?.id||0)
  const [stateIds,setStateIds]=useState<number[]>([])
  const [transitions,setTransitions]=useState<{from_state_id:number|null;to_state_id:number;required_fields:string[]}[]>([])
  const [active,setActive]=useState(true)
  const [formError,setFormError]=useState('')
  const [saving,setSaving]=useState(false)
  useEffect(()=>{if(!groupId&&writableGroups[0])setGroupId(writableGroups[0].id)},[groupId,writableGroups])

  function toggleRequired(index:number,field:string){
    setTransitions(list=>list.map((t,i)=>i===index?{...t,required_fields:t.required_fields.includes(field)?t.required_fields.filter(f=>f!==field):[...t.required_fields,field]}:t))
  }

  async function submit(e:React.FormEvent){
    e.preventDefault()
    if(!canManage||saving||uncertain)return
    const input={group_id:groupId,name,states:stateIds.map(id=>({state_id:id,label:stateName(id)})),transitions,active}
    const validation=validateBlueprintInput(input)
    if(validation){setFormError(validation);return}
    setSaving(true);setFormError('');setNotice('')
    try{
      await api('/desk/blueprints','POST',{...input,name:name.trim()})
      setName('');setStateIds([]);setTransitions([]);setActive(true);setShowForm(false)
      setNotice('Process created.')
      await onSaved()
    }catch(err){
      if(isUncertainWriteError(err)){setUncertain(true);setFormError((err as Error).message+' Reload saved processes before submitting again.')}
      else setFormError((err as Error).message)
    }finally{setSaving(false)}
  }

  return <div>
    <p className="automation-note">A process is the path an agent follows for a ticket: which steps exist, which moves are allowed, and what must be filled in before each move. A move that is not in the process is refused — and a move with a missing mandatory field is refused before anything is saved.</p>
    {canManage&&<button type="button" onClick={()=>setShowForm(v=>!v)}><Plus size={15}/>{showForm?'Close the builder':'New process'}</button>}
    {showForm&&<form className="automation-form" onSubmit={submit}>
      <label>Process name<input value={name} onChange={e=>setName(e.target.value)} maxLength={120} placeholder="e.g. Refund process" required/></label>
      <label>Department
        <select value={groupId} onChange={e=>setGroupId(Number(e.target.value))}>
          {writableGroups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}
        </select>
      </label>
      <fieldset><legend>Steps in this process</legend>
        {states.map(s=><label key={s.id} className="automation-check"><input type="checkbox" checked={stateIds.includes(s.id)} onChange={e=>setStateIds(list=>e.target.checked?[...list,s.id]:list.filter(id=>id!==s.id))}/>{s.name}</label>)}
        {states.length===0&&<EmptyState compact>No ticket statuses could be read.</EmptyState>}
      </fieldset>
      <fieldset><legend>Allowed moves</legend>
        {transitions.map((t,i)=><div className="automation-transition" key={i}>
          <div className="automation-row">
            <select aria-label="From step" value={t.from_state_id===null?'':t.from_state_id} onChange={e=>setTransitions(list=>list.map((x,j)=>j===i?{...x,from_state_id:e.target.value===''?null:Number(e.target.value)}:x))}>
              <option value="">Any step</option>
              {stateIds.map(id=><option key={id} value={id}>{stateName(id)}</option>)}
            </select>
            <span aria-hidden="true">→</span>
            <select aria-label="To step" value={t.to_state_id} onChange={e=>setTransitions(list=>list.map((x,j)=>j===i?{...x,to_state_id:Number(e.target.value)}:x))}>
              <option value="">Choose…</option>
              {stateIds.map(id=><option key={id} value={id}>{stateName(id)}</option>)}
            </select>
            <button type="button" aria-label="Remove move" title="Remove move" onClick={()=>setTransitions(list=>list.filter((_,j)=>j!==i))}><X size={15}/></button>
          </div>
          <div className="automation-required">
            <span>Must be filled in before this move:</span>
            {BLUEPRINT_REQUIRED_FIELDS.map(f=><label key={f} className="automation-check"><input type="checkbox" checked={t.required_fields.includes(f)} onChange={()=>toggleRequired(i,f)}/>{BLUEPRINT_REQUIRED_LABELS[f]}</label>)}
          </div>
        </div>)}
        <button type="button" disabled={stateIds.length<2} onClick={()=>setTransitions(list=>[...list,{from_state_id:null,to_state_id:stateIds[0]||0,required_fields:[]}])}><Plus size={15}/> Add a move</button>
      </fieldset>
      <label className="automation-check"><input type="checkbox" checked={active} onChange={e=>setActive(e.target.checked)}/> Switched on</label>
      {formError&&<p className="automation-error" role="alert">{formError}</p>}
      <div className="automation-form-actions"><button type="submit" disabled={saving}>{saving?'Saving…':'Save process'}</button></div>
    </form>}
    {blueprints.length===0?<EmptyState compact>No processes yet. Without one, agents move tickets between statuses freely — a process adds the guardrails.</EmptyState>:
    <ul className="automation-list automation-list-rows">{blueprints.map(b=><li key={b.id}>
      <div><strong>{b.name}</strong><span>{groupName(b.group_id)} · {b.active?'Switched on':'Switched off'}</span></div>
      <p>Steps: {b.states.map(s=>s.label).join(' · ')}</p>
      <p>Moves: {b.transitions.length===0?'none':b.transitions.map(t=>`${t.from_state_id===null?'Any':stateName(t.from_state_id)} → ${stateName(t.to_state_id)}${t.required_fields.length?` (needs ${t.required_fields.join(', ')})`:''}`).join('; ')}</p>
      <span className="automation-meta">Created {dateTime(b.created_at)}</span>
      {canManage&&<button type="button" className="desk-secondary cx-danger-action" disabled={deleting===b.id} onClick={()=>onRemove(b.id)}><Trash2 size={15}/> Delete</button>}
    </li>)}</ul>}
  </div>
}

function SchedulesTab({writableGroups,canManage,schedules,functions,onSaved,uncertain,setUncertain,setNotice,groupName,onRemove,deleting,onRunNow}:TabProps&{schedules:Schedule[];functions:FunctionInfo[];onRemove:(id:string)=>void;onRunNow:(id:string)=>Promise<void>}){
  const [showForm,setShowForm]=useState(false)
  const [name,setName]=useState('')
  const [groupId,setGroupId]=useState<number>(writableGroups[0]?.id||0)
  const [functionName,setFunctionName]=useState('')
  const [frequency,setFrequency]=useState('daily')
  const [timeOfDay,setTimeOfDay]=useState('09:00')
  const [weekday,setWeekday]=useState('0')
  const [intervalMinutes,setIntervalMinutes]=useState('60')
  const [windowDays,setWindowDays]=useState('30')
  const [active,setActive]=useState(true)
  const [formError,setFormError]=useState('')
  const [saving,setSaving]=useState(false)
  const [runningId,setRunningId]=useState('')
  useEffect(()=>{if(!groupId&&writableGroups[0])setGroupId(writableGroups[0].id)},[groupId,writableGroups])

  async function submit(e:React.FormEvent){
    e.preventDefault()
    if(!canManage||saving||uncertain)return
    const input={group_id:groupId,name,function_name:functionName,frequency,time_of_day:timeOfDay,weekday:frequency==='weekly'?Number(weekday):null,interval_minutes:frequency==='interval_minutes'?Number(intervalMinutes):null,window_days:functionName==='contract_expiry_check'?Number(windowDays)||30:null,active}
    const validation=validateScheduleInput(input)
    if(validation){setFormError(validation);return}
    setSaving(true);setFormError('');setNotice('')
    try{
      await api('/desk/schedules','POST',{...input,name:name.trim()})
      setName('');setFunctionName('');setFrequency('daily');setTimeOfDay('09:00');setActive(true);setShowForm(false)
      setNotice('Schedule created.')
      await onSaved()
    }catch(err){
      if(isUncertainWriteError(err)){setUncertain(true);setFormError((err as Error).message+' Reload saved schedules before submitting again.')}
      else setFormError((err as Error).message)
    }finally{setSaving(false)}
  }

  return <div>
    <p className="automation-note">Schedules run a check again and again — a daily digest, a weekly check, or a regular sweep. A skipped run is recorded in the log, not retried.</p>
    {canManage&&<button type="button" onClick={()=>setShowForm(v=>!v)}><Plus size={15}/>{showForm?'Close the form':'New schedule'}</button>}
    {showForm&&<form className="automation-form" onSubmit={submit}>
      <label>Schedule name<input value={name} onChange={e=>setName(e.target.value)} maxLength={120} placeholder="e.g. Daily contract expiry check" required/></label>
      <label>Department
        <select value={groupId} onChange={e=>setGroupId(Number(e.target.value))}>
          {writableGroups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}
        </select>
      </label>
      <label>Function to run
        <select value={functionName} onChange={e=>setFunctionName(e.target.value)}>
          <option value="">Choose…</option>
          {functions.map(f=><option key={f.name} value={f.name}>{f.name} — {f.description}</option>)}
        </select>
      </label>
      {functionName==='contract_expiry_check'&&<label>Warn about contracts expiring within (days)<input type="number" min={1} max={180} value={windowDays} onChange={e=>setWindowDays(e.target.value)}/></label>}
      <label>How often
        <select value={frequency} onChange={e=>setFrequency(e.target.value)}>
          {SCHEDULE_FREQUENCIES.map(f=><option key={f} value={f}>{SCHEDULE_FREQUENCY_LABELS[f]}</option>)}
        </select>
      </label>
      {frequency==='weekly'&&<label>Weekday
        <select value={weekday} onChange={e=>setWeekday(e.target.value)}>{WEEKDAYS.map((d,i)=><option key={d} value={i}>{d}</option>)}</select>
      </label>}
      {frequency==='interval_minutes'&&<label>Every (minutes)<input type="number" min={5} value={intervalMinutes} onChange={e=>setIntervalMinutes(e.target.value)}/></label>}
      {frequency!=='interval_minutes'&&<label>Time of day (UTC)<input type="time" value={timeOfDay} onChange={e=>setTimeOfDay(e.target.value)} required/></label>}
      <label className="automation-check"><input type="checkbox" checked={active} onChange={e=>setActive(e.target.checked)}/> Switched on</label>
      {formError&&<p className="automation-error" role="alert">{formError}</p>}
      <div className="automation-form-actions"><button type="submit" disabled={saving}>{saving?'Saving…':'Save schedule'}</button></div>
    </form>}
    {schedules.length===0?<EmptyState compact>No schedules yet. Schedule the contract expiry check and agents are told about expiring contracts automatically.</EmptyState>:
    <ul className="automation-list automation-list-rows">{schedules.map(s=><li key={s.id}>
      <div><strong>{s.name}</strong><span>{groupName(s.group_id)} · {s.active?'Switched on':'Switched off'}</span></div>
      <p>{describeSchedule(s)} · runs {s.function_name}</p>
      <p>Next run: {s.next_run_at?dateTime(s.next_run_at):'—'} · Last run: {s.last_run_at?`${dateTime(s.last_run_at)} (${label(s.last_status,'not run yet').toLowerCase()})`:'never'}</p>
      <span className="automation-meta">Created {dateTime(s.created_at)}</span>
      {canManage&&<span className="automation-row-actions">
        <button type="button" disabled={runningId===s.id} onClick={async()=>{setRunningId(s.id);await onRunNow(s.id);setRunningId('')}}><Play size={15}/> Run now</button>
        <button type="button" className="desk-secondary cx-danger-action" disabled={deleting===s.id} onClick={()=>onRemove(s.id)}><Trash2 size={15}/> Delete</button>
      </span>}
    </li>)}</ul>}
  </div>
}

function SupervisorTab({writableGroups,canManage,rules,priorities,onSaved,uncertain,setUncertain,setNotice,groupName,priorityName,onRemove,deleting}:TabProps&{rules:SupervisorRule[];priorities:Option[];onRemove:(id:string)=>void;priorityName:(id:number|null)=>string}){
  const [showForm,setShowForm]=useState(false)
  const [name,setName]=useState('')
  const [groupId,setGroupId]=useState<number>(writableGroups[0]?.id||0)
  const [conditionKind,setConditionKind]=useState('unassigned_for_minutes')
  const [minutes,setMinutes]=useState('60')
  const [actionKind,setActionKind]=useState('notify_supervisor')
  const [notifyAgentId,setNotifyAgentId]=useState(0)
  const [priorityId,setPriorityId]=useState('')
  const [fallbackOwnerId,setFallbackOwnerId]=useState(0)
  const [active,setActive]=useState(true)
  const [formError,setFormError]=useState('')
  const [saving,setSaving]=useState(false)
  useEffect(()=>{if(!groupId&&writableGroups[0])setGroupId(writableGroups[0].id)},[groupId,writableGroups])

  async function submit(e:React.FormEvent){
    e.preventDefault()
    if(!canManage||saving||uncertain)return
    const input={group_id:groupId,name,condition_kind:conditionKind,minutes:Number(minutes)||0,action_kind:actionKind,notify_agent_id:actionKind==='notify_supervisor'?(notifyAgentId||null):null,priority_id:actionKind==='escalate_priority'?(priorityId?Number(priorityId):null):null,fallback_owner_id:actionKind==='reassign_fallback'?(fallbackOwnerId||null):null,active}
    const validation=validateSupervisorInput(input)
    if(validation){setFormError(validation);return}
    setSaving(true);setFormError('');setNotice('')
    try{
      await api('/desk/supervisor-rules','POST',{...input,name:name.trim()})
      setName('');setMinutes('60');setNotifyAgentId(0);setPriorityId('');setFallbackOwnerId(0);setActive(true);setShowForm(false)
      setNotice('Supervisor rule created.')
      await onSaved()
    }catch(err){
      if(isUncertainWriteError(err)){setUncertain(true);setFormError((err as Error).message+' Reload saved rules before submitting again.')}
      else setFormError((err as Error).message)
    }finally{setSaving(false)}
  }

  return <div>
    <p className="automation-note">Supervisor rules watch for tickets that are quietly going wrong — unassigned too long, or waiting too long for an agent — and raise them before a customer has to chase. SLA breaches are watched by workflow rules instead, so one path owns them.</p>
    {canManage&&<button type="button" onClick={()=>setShowForm(v=>!v)}><Plus size={15}/>{showForm?'Close the form':'New supervisor rule'}</button>}
    {showForm&&<form className="automation-form" onSubmit={submit}>
      <label>Rule name<input value={name} onChange={e=>setName(e.target.value)} maxLength={120} placeholder="e.g. Unassigned for an hour" required/></label>
      <label>Department
        <select value={groupId} onChange={e=>setGroupId(Number(e.target.value))}>
          {writableGroups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}
        </select>
      </label>
      <label>Watch for
        <select value={conditionKind} onChange={e=>setConditionKind(e.target.value)}>
          {SUPERVISOR_CONDITIONS.map(k=><option key={k} value={k}>{SUPERVISOR_CONDITION_LABELS[k]}</option>)}
        </select>
      </label>
      <label>Minutes<input type="number" min={1} value={minutes} onChange={e=>setMinutes(e.target.value)}/></label>
      <label>Then
        <select value={actionKind} onChange={e=>setActionKind(e.target.value)}>
          {SUPERVISOR_ACTIONS.map(k=><option key={k} value={k}>{SUPERVISOR_ACTION_LABELS[k]}</option>)}
        </select>
      </label>
      {actionKind==='notify_supervisor'&&<label>Supervisor to alert<PersonPicker value={notifyAgentId} required={false} supervisors onChange={setNotifyAgentId}/></label>}
      {actionKind==='escalate_priority'&&<label>Raise priority to
        <select value={priorityId} onChange={e=>setPriorityId(e.target.value)}><option value="">Choose…</option>{priorities.map(p=><option key={p.id} value={p.id}>{priorityLabel(p.name)}</option>)}</select>
      </label>}
      {actionKind==='reassign_fallback'&&<label>Fallback agent<PersonPicker value={fallbackOwnerId} required={false} onChange={setFallbackOwnerId}/></label>}
      <label className="automation-check"><input type="checkbox" checked={active} onChange={e=>setActive(e.target.checked)}/> Switched on</label>
      {formError&&<p className="automation-error" role="alert">{formError}</p>}
      <div className="automation-form-actions"><button type="submit" disabled={saving}>{saving?'Saving…':'Save supervisor rule'}</button></div>
    </form>}
    {rules.length===0?<EmptyState compact>No supervisor rules yet. The unassigned queue is only watched when someone opens it — these rules watch it for you.</EmptyState>:
    <ul className="automation-list automation-list-rows">{rules.map(r=><li key={r.id}>
      <div><strong>{r.name}</strong><span>{groupName(r.group_id)} · {r.active?'Switched on':'Switched off'}</span></div>
      <p>{SUPERVISOR_CONDITION_LABELS[r.condition_kind]} {r.minutes} minutes → {SUPERVISOR_ACTION_LABELS[r.action_kind]}{r.action_kind==='escalate_priority'?` (${priorityName(r.priority_id)})`:''}</p>
      <span className="automation-meta">Created {dateTime(r.created_at)}</span>
      {canManage&&<button type="button" className="desk-secondary cx-danger-action" disabled={deleting===r.id} onClick={()=>onRemove(r.id)}><Trash2 size={15}/> Delete</button>}
    </li>)}</ul>}
  </div>
}

function LogTab({runs,outcome,setOutcome,groupName}:{runs:RunRow[];outcome:string;setOutcome:(v:string)=>void;groupName:(id:number)=>string}){
  return <div>
    <p className="automation-note">Every automation execution, with who triggered it and what happened. A run marked <strong>uncertain</strong> means its write may or may not have landed — it is never retried automatically; a supervisor re-runs it by hand.</p>
    <div className="automation-controls">
      <label>Outcome
        <select value={outcome} onChange={e=>setOutcome(e.target.value)}>
          <option value="">All outcomes</option>
          <option value="completed">Completed</option>
          <option value="failed">Failed</option>
          <option value="uncertain">Uncertain</option>
          <option value="skipped">Skipped</option>
        </select>
      </label>
    </div>
    {runs.length===0?<EmptyState compact>No runs recorded yet.</EmptyState>:
    <table className="automation-log-table">
      <thead><tr><th>When</th><th>Rule</th><th>Action</th><th>Ticket</th><th>Outcome</th><th>Department</th></tr></thead>
      <tbody>{runs.map(r=><tr key={r.id}>
        <td>{dateTime(r.created_at)}</td>
        <td>{r.rule_name} <small>({r.rule_kind})</small></td>
        <td>{r.action}</td>
        <td>{r.ticket_id?`#${r.ticket_id}`:'—'}</td>
        <td><span className={'automation-outcome '+outcomeTone(r.outcome)}>{r.outcome}</span>{r.retryable?' · retryable':''}</td>
        <td>{groupName(r.group_id)}</td>
      </tr>)}</tbody>
    </table>}
  </div>
}
