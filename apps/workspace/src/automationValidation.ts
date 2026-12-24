// Increment 25 — Automation. Pure validators and labels for the
// Automation studio page. Mirrors the bridge validation in
// services/bridge/priyo_bridge/automation.py exactly; the server is
// the authority and re-checks everything.

export const TRIGGERS = ['ticket_created', 'ticket_updated', 'ticket_field_changed', 'sla_breach', 'sla_warning', 'ticket_unassigned'] as const
export type Trigger = (typeof TRIGGERS)[number]
export const TRIGGER_LABELS: Record<Trigger, string> = {
  ticket_created: 'When a ticket is created',
  ticket_updated: 'When a ticket is updated',
  ticket_field_changed: 'When a ticket field changes',
  sla_breach: 'When an SLA clock is breached',
  sla_warning: 'When an SLA clock is about to breach',
  ticket_unassigned: 'When a ticket sits unassigned',
}

export const CONDITION_FIELDS = ['status', 'priority_id', 'owner_id', 'channel', 'subject_contains', 'group_id'] as const
export const CONDITION_FIELD_LABELS: Record<string, string> = {
  status: 'Status',
  priority_id: 'Priority',
  owner_id: 'Owner',
  channel: 'Channel',
  subject_contains: 'Subject contains',
  group_id: 'Department',
}
export const CONDITION_OPERATORS = ['equals', 'not_equals', 'contains', 'is_set', 'is_not_set'] as const
export const CONDITION_OPERATOR_LABELS: Record<string, string> = {
  equals: 'is',
  not_equals: 'is not',
  contains: 'contains',
  is_set: 'is set',
  is_not_set: 'is not set',
}

export const ACTION_KINDS = ['alert_agent', 'create_task', 'set_field', 'apply_macro', 'run_function'] as const
export const ACTION_LABELS: Record<string, string> = {
  alert_agent: 'Alert an agent',
  create_task: 'Create a follow-up task',
  set_field: 'Change a ticket field',
  apply_macro: 'Apply a macro',
  run_function: 'Run a function',
}
export const SET_FIELD_FIELDS = ['state_id', 'priority_id', 'owner_id'] as const
export const SET_FIELD_LABELS: Record<string, string> = {
  state_id: 'Status',
  priority_id: 'Priority',
  owner_id: 'Owner',
}

export const BLUEPRINT_REQUIRED_FIELDS = ['owner_id', 'priority_id', 'note'] as const
export const BLUEPRINT_REQUIRED_LABELS: Record<string, string> = {
  owner_id: 'Owner must be set',
  priority_id: 'Priority must be set',
  note: 'A note must be written',
}

export const SUPERVISOR_CONDITIONS = ['unassigned_for_minutes', 'waiting_for_agent_minutes'] as const
export const SUPERVISOR_CONDITION_LABELS: Record<string, string> = {
  unassigned_for_minutes: 'Ticket unassigned for',
  waiting_for_agent_minutes: 'No agent activity for',
}
export const SUPERVISOR_ACTIONS = ['notify_supervisor', 'escalate_priority', 'reassign_fallback'] as const
export const SUPERVISOR_ACTION_LABELS: Record<string, string> = {
  notify_supervisor: 'Alert a supervisor',
  escalate_priority: 'Raise the priority',
  reassign_fallback: 'Hand to a fallback agent',
}

export const SCHEDULE_FREQUENCIES = ['daily', 'weekly', 'interval_minutes'] as const
export const SCHEDULE_FREQUENCY_LABELS: Record<string, string> = {
  daily: 'Every day',
  weekly: 'Every week',
  interval_minutes: 'Every few minutes',
}
export const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

export type ConditionInput = {field: string; operator: string; value: string}
export type ActionInput = {
  kind: string
  agent_id: number | null
  message: string
  title: string
  due_minutes: string
  field: string
  value: string
  macro_id: string
  function_name: string
}
export type WorkflowInput = {
  group_id: number
  name: string
  trigger: string
  conditions: ConditionInput[]
  actions: ActionInput[]
  active: boolean
}
export type AssignmentInput = {
  group_id: number
  name: string
  mode: string
  keyword: string
  priority_id: number | null
  target_owner_id: number | null
  fallback_owner_id: number | null
  active: boolean
}
export type BlueprintInput = {
  group_id: number
  name: string
  states: {state_id: number; label: string}[]
  transitions: {from_state_id: number | null; to_state_id: number; required_fields: string[]}[]
  active: boolean
}
export type ScheduleInput = {
  group_id: number
  name: string
  function_name: string
  frequency: string
  time_of_day: string
  weekday: number | null
  interval_minutes: number | null
  window_days: number | null
  active: boolean
}
export type SupervisorInput = {
  group_id: number
  name: string
  condition_kind: string
  minutes: number
  action_kind: string
  notify_agent_id: number | null
  priority_id: number | null
  fallback_owner_id: number | null
  active: boolean
}

export function validateWorkflowInput(input: WorkflowInput): string {
  if (!input.name.trim() || input.name.trim().length < 2) return 'Give the rule a name of at least 2 characters.'
  if (!(TRIGGERS as readonly string[]).includes(input.trigger)) return 'Choose when this rule runs.'
  if (!input.actions.length) return 'Add at least one action.'
  for (const condition of input.conditions) {
    if (!(CONDITION_FIELDS as readonly string[]).includes(condition.field)) return 'One condition uses an unknown field.'
    if (!(CONDITION_OPERATORS as readonly string[]).includes(condition.operator)) return 'One condition uses an unknown comparison.'
    if (['equals', 'not_equals', 'contains'].includes(condition.operator) && !condition.value.trim()) return 'A condition needs a value to compare against.'
  }
  for (const action of input.actions) {
    const problem = validateActionInput(action)
    if (problem) return problem
  }
  return ''
}

export function validateActionInput(action: ActionInput): string {
  if (!(ACTION_KINDS as readonly string[]).includes(action.kind)) return 'One action uses an unknown type.'
  if (action.kind === 'alert_agent' && !action.agent_id) return 'An alert needs an agent to notify.'
  if (action.kind === 'alert_agent' && !action.message.trim()) return 'An alert needs a message.'
  if (action.kind === 'create_task' && !action.title.trim()) return 'A task needs a title.'
  if (action.kind === 'set_field' && !(SET_FIELD_FIELDS as readonly string[]).includes(action.field)) return 'A field change can only write status, priority or owner.'
  if (action.kind === 'set_field' && !action.value.trim()) return 'A field change needs a value.'
  if (action.kind === 'apply_macro' && !action.macro_id.trim()) return 'Applying a macro needs a macro id.'
  if (action.kind === 'run_function' && !action.function_name.trim()) return 'Running a function needs a function name.'
  return ''
}

export function validateAssignmentInput(input: AssignmentInput): string {
  if (!input.name.trim() || input.name.trim().length < 2) return 'Give the rule a name of at least 2 characters.'
  if (input.mode === 'direct' && !input.target_owner_id) return 'Direct assignment needs a target agent.'
  if (input.mode === 'round_robin' && input.target_owner_id) return 'Round robin chooses the agent; clear the target agent.'
  if (input.fallback_owner_id && input.fallback_owner_id === input.target_owner_id) return 'The fallback agent must differ from the direct target.'
  return ''
}

export function validateBlueprintInput(input: BlueprintInput): string {
  if (!input.name.trim() || input.name.trim().length < 2) return 'Give the process a name of at least 2 characters.'
  if (!input.states.length) return 'Add at least one step.'
  const ids = new Set(input.states.map(s => s.state_id))
  if (ids.size !== input.states.length) return 'Each step must use a different status.'
  for (const transition of input.transitions) {
    if (!ids.has(transition.to_state_id)) return 'A move points at a step that is not in this process.'
    if (transition.from_state_id !== null && !ids.has(transition.from_state_id)) return 'A move starts from a step that is not in this process.'
    if (transition.from_state_id === transition.to_state_id) return 'A move must go to a different step.'
  }
  return ''
}

export function validateScheduleInput(input: ScheduleInput): string {
  if (!input.name.trim() || input.name.trim().length < 2) return 'Give the schedule a name of at least 2 characters.'
  if (!input.function_name.trim()) return 'Choose a function to run.'
  if (!(SCHEDULE_FREQUENCIES as readonly string[]).includes(input.frequency)) return 'Choose how often this runs.'
  if (input.frequency === 'weekly' && input.weekday === null) return 'A weekly schedule needs a weekday.'
  if (input.frequency === 'interval_minutes' && (input.interval_minutes === null || input.interval_minutes < 5)) return 'An interval schedule needs at least 5 minutes between runs.'
  if (!/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(input.time_of_day)) return 'Time of day must be HH:MM (24-hour, UTC).'
  return ''
}

export function validateSupervisorInput(input: SupervisorInput): string {
  if (!input.name.trim() || input.name.trim().length < 2) return 'Give the rule a name of at least 2 characters.'
  if (!(SUPERVISOR_CONDITIONS as readonly string[]).includes(input.condition_kind)) return 'Choose what the supervisor watches for.'
  if (!input.minutes || input.minutes < 1) return 'Minutes must be at least 1.'
  if (input.action_kind === 'notify_supervisor' && !input.notify_agent_id) return 'Alerting a supervisor needs an agent to notify.'
  if (input.action_kind === 'escalate_priority' && !input.priority_id) return 'Raising the priority needs a priority to set.'
  if (input.action_kind === 'reassign_fallback' && !input.fallback_owner_id) return 'Handing to a fallback needs a fallback agent.'
  return ''
}

export function describeConditions(conditions: {field: string; operator: string; value?: string | null}[]): string {
  if (!conditions.length) return 'Always'
  return conditions.map(c => {
    const field = CONDITION_FIELD_LABELS[c.field] || c.field
    const operator = CONDITION_OPERATOR_LABELS[c.operator] || c.operator
    if (c.operator === 'is_set' || c.operator === 'is_not_set') return `${field} ${operator}`
    return `${field} ${operator} ${c.value ?? ''}`
  }).join(' and ')
}

export function describeActions(actions: {kind: string; message?: string; title?: string; field?: string; value?: number | string | null; function_name?: string}[]): string {
  return actions.map(a => {
    if (a.kind === 'alert_agent') return `Alert: ${a.message || ''}`
    if (a.kind === 'create_task') return `Task: ${a.title || ''}`
    if (a.kind === 'set_field') return `Set ${SET_FIELD_LABELS[a.field || ''] || a.field} to ${a.value ?? ''}`
    if (a.kind === 'run_function') return `Run ${a.function_name || ''}`
    return ACTION_LABELS[a.kind] || a.kind
  }).join(' · ')
}

export function describeSchedule(schedule: {frequency: string; time_of_day?: string; weekday?: number | null; interval_minutes?: number | null}): string {
  if (schedule.frequency === 'interval_minutes') return `Every ${schedule.interval_minutes ?? ''} minutes`
  if (schedule.frequency === 'weekly') return `Weekly on ${WEEKDAYS[schedule.weekday ?? 0]} at ${schedule.time_of_day || '09:00'} UTC`
  return `Daily at ${schedule.time_of_day || '09:00'} UTC`
}

export function outcomeTone(outcome: string): 'success' | 'warning' | 'error' | 'info' {
  if (outcome === 'completed') return 'success'
  if (outcome === 'uncertain') return 'warning'
  if (outcome === 'failed') return 'error'
  return 'info'
}
