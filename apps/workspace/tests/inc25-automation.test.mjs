import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

async function read(relative) {
  return readFile(new URL(relative, import.meta.url), 'utf8')
}

async function loadTs(relative) {
  const src = await read(relative)
  const js = ts.transpileModule(src, {
    compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022},
  }).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}

const validation = await loadTs('../src/automationValidation.ts')
const {
  validateWorkflowInput,
  validateAssignmentInput,
  validateBlueprintInput,
  validateScheduleInput,
  validateSupervisorInput,
  describeConditions,
  describeActions,
  describeSchedule,
  outcomeTone,
} = validation

const page = await read('../src/Automation.tsx')
const bridge = await read('../../../services/bridge/priyo_bridge/automation.py')
const css = await read('../src/zoho-inc25.css')

// ------------------------------------------------------------ validators

test('validateWorkflowInput accepts a complete rule and rejects gaps', () => {
  const good = {
    group_id: 1, name: 'High priority watch', trigger: 'ticket_created',
    conditions: [{field: 'priority_id', operator: 'equals', value: '3'}],
    actions: [{kind: 'alert_agent', agent_id: 7, message: 'High priority ticket.', title: '', due_minutes: '60', field: 'priority_id', value: '', macro_id: '', function_name: ''}],
    active: true,
  }
  assert.equal(validateWorkflowInput(good), '')
  assert.match(validateWorkflowInput({...good, trigger: 'nope'}), /when this rule runs/)
  assert.match(validateWorkflowInput({...good, actions: []}), /at least one action/)
  assert.match(validateWorkflowInput({...good, conditions: [{field: 'status', operator: 'equals', value: ''}]}), /needs a value/)
  assert.match(validateWorkflowInput({...good, actions: [{...good.actions[0], kind: 'alert_agent', agent_id: null}]}), /needs an agent/)
  assert.match(validateWorkflowInput({...good, actions: [{...good.actions[0], kind: 'set_field', field: 'title', value: 'x'}]}), /status, priority or owner/)
})

test('validateAssignmentInput enforces direct vs round robin', () => {
  const base = {group_id: 1, name: 'Refunds', mode: 'direct', keyword: 'refund', priority_id: null, target_owner_id: 7, fallback_owner_id: null, active: true}
  assert.equal(validateAssignmentInput(base), '')
  assert.match(validateAssignmentInput({...base, target_owner_id: null}), /target agent/)
  assert.match(validateAssignmentInput({...base, mode: 'round_robin', target_owner_id: 7}), /Round robin chooses/)
  assert.match(validateAssignmentInput({...base, fallback_owner_id: 7}), /must differ/)
})

test('validateBlueprintInput enforces distinct steps and known moves', () => {
  const good = {
    group_id: 1, name: 'Refund process', active: true,
    states: [{state_id: 2, label: 'Open'}, {state_id: 4, label: 'Closed'}],
    transitions: [{from_state_id: 2, to_state_id: 4, required_fields: ['note']}],
  }
  assert.equal(validateBlueprintInput(good), '')
  assert.match(validateBlueprintInput({...good, transitions: [{from_state_id: 2, to_state_id: 9, required_fields: []}]}), /not in this process/)
  assert.match(validateBlueprintInput({...good, states: [{state_id: 2, label: 'A'}, {state_id: 2, label: 'B'}]}), /different status/)
})

test('validateScheduleInput enforces frequency rules and HH:MM', () => {
  const base = {group_id: 1, name: 'Daily digest', function_name: 'automation_log_digest', frequency: 'daily', time_of_day: '09:00', weekday: null, interval_minutes: null, window_days: null, active: true}
  assert.equal(validateScheduleInput(base), '')
  assert.match(validateScheduleInput({...base, frequency: 'weekly'}), /weekday/)
  assert.match(validateScheduleInput({...base, frequency: 'interval_minutes', interval_minutes: 3}), /at least 5 minutes/)
  assert.match(validateScheduleInput({...base, time_of_day: '25:00'}), /HH:MM/)
  assert.match(validateScheduleInput({...base, function_name: ''}), /Choose a function/)
})

test('validateSupervisorInput enforces action parameters', () => {
  const base = {group_id: 1, name: 'Unassigned', condition_kind: 'unassigned_for_minutes', minutes: 60, action_kind: 'notify_supervisor', notify_agent_id: 7, priority_id: null, fallback_owner_id: null, active: true}
  assert.equal(validateSupervisorInput(base), '')
  assert.match(validateSupervisorInput({...base, action_kind: 'notify_supervisor', notify_agent_id: null}), /needs an agent/)
  assert.match(validateSupervisorInput({...base, action_kind: 'escalate_priority', priority_id: null}), /needs a priority/)
  assert.match(validateSupervisorInput({...base, minutes: 0}), /at least 1/)
})

// ------------------------------------------------------------ describers

test('describers render rules in Priyo wording', () => {
  assert.equal(describeConditions([]), 'Always')
  assert.equal(describeConditions([{field: 'priority_id', operator: 'equals', value: '3'}]), 'Priority is 3')
  assert.match(describeActions([{kind: 'alert_agent', message: 'Watch this.'}]), /Alert: Watch this\./)
  assert.match(describeActions([{kind: 'set_field', field: 'priority_id', value: 3}]), /Set Priority to 3/)
  assert.equal(describeSchedule({frequency: 'daily', time_of_day: '09:00'}), 'Daily at 09:00 UTC')
  assert.equal(describeSchedule({frequency: 'weekly', weekday: 0, time_of_day: '08:00'}), 'Weekly on Monday at 08:00 UTC')
  assert.equal(describeSchedule({frequency: 'interval_minutes', interval_minutes: 30}), 'Every 30 minutes')
  assert.equal(outcomeTone('completed'), 'success')
  assert.equal(outcomeTone('uncertain'), 'warning')
  assert.equal(outcomeTone('failed'), 'error')
})

// ------------------------------------------------------------ static checks

test('Automation page calls every automation endpoint and no other module', () => {
  for (const path of [
    '/desk/automation/overview',
    '/desk/automation/functions',
    '/desk/automation/log',
    '/desk/workflow-rules',
    '/desk/assignment-rules',
    '/desk/blueprints',
    '/desk/schedules',
    '/desk/schedules/',
    '/desk/automation/schedules/run-due',
    '/desk/supervisor-rules',
  ]) assert.ok(page.includes(path), path)
  assert.ok(page.includes('Run due schedules now'))
  assert.ok(page.includes('Round robin'))
  assert.ok(page.includes('Must be filled in before this move'))
  // No Zoho wording or canvas copy: the builder is Priyo's own
  // three-step form, not a copied workflow canvas.
  assert.ok(!page.toLowerCase().includes('zoho'))
  assert.ok(!page.toLowerCase().includes('canvas'))
})

test('bridge exposes the inc-28 hook interface the README documents', () => {
  for (const name of [
    'def dispatch_event',
    'def apply_assignment',
    'def run_schedule',
    'def compute_next_run',
    'def validate_blueprint_transition',
    'def evaluate_supervisor_rule',
    'def register_function',
    "'contract_expiry_check'",
    "'automation_log_digest'",
    "'/automation/events'",
    "'/automation/schedules/run-due'",
    "'/tickets/{id}/assign'",
    "'/tickets/{id}/blueprint-transition'",
    'retryable',
    'idempotency_key',
  ]) assert.ok(bridge.includes(name), name)
  // No background thread or loop in this module: the worker calls
  // the hooks; nothing here runs on its own.
  assert.ok(!bridge.includes('threading'))
  assert.ok(!bridge.includes('while True'))
  // Datetime safety: every comparison goes through aware UTC.
  assert.ok(bridge.includes('def _parse_utc'))
  assert.ok(bridge.includes('workspace.timestamp'))
})

test('zoho-inc25.css uses design tokens only', () => {
  const literals = css.match(/#[0-9a-fA-F]{3,8}\b/g) || []
  assert.deepEqual(literals, [])
  assert.ok(css.includes('var(--cx-color-'))
  assert.ok(!css.includes('!important') || css.includes('transition:none!important'))
})
