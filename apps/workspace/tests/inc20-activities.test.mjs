import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'
import {inlineDatetime} from './load-module.mjs'

async function read(relative) {
  return readFile(new URL(relative, import.meta.url), 'utf8')
}

async function loadTs(relative) {
  const src = await inlineDatetime(await read(relative))
  const js = ts.transpileModule(src, {
    compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022},
  }).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}

const validation = await loadTs('../src/activityValidation.ts')
const {
  formatTimer,
  formatDuration,
  toIsoWithOffset,
  toLocalInput,
  dayLabel,
  dueLabel,
  validateTaskInput,
  validateCallInput,
  validateEventInput,
  validateReminderInput,
  groupEventsByDay,
} = validation

const page = await read('../src/Activities.tsx')
const bridge = await read('../../../services/bridge/priyo_bridge/activities.py')
const css = await read('../src/zoho-inc20.css')

// ------------------------------------------------------------ timer / durations

test('formatTimer renders HH:MM:SS and grows past 24 hours', () => {
  assert.equal(formatTimer(0), '00:00:00')
  assert.equal(formatTimer(90), '00:01:30')
  assert.equal(formatTimer(3661), '01:01:01')
  assert.equal(formatTimer(90061), '25:01:01')
  assert.equal(formatTimer(-5), '00:00:00')
})

test('formatDuration renders short call lengths', () => {
  assert.equal(formatDuration(0), '—')
  assert.equal(formatDuration(45), '45s')
  assert.equal(formatDuration(270), '4m 30s')
})

// ------------------------------------------------------------ datetime helpers

test('toIsoWithOffset converts local input to a UTC ISO instant', () => {
  const iso = toIsoWithOffset('2026-12-10T10:00')
  assert.match(iso, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/)
  assert.equal(toIsoWithOffset(''), null)
  assert.equal(toIsoWithOffset('not a date'), null)
})

test('toLocalInput round-trips a UTC instant into Dhaka local input', () => {
  // 04:00 UTC is 10:00 in Dhaka (+06:00).
  assert.equal(toLocalInput('2026-12-10T04:00:00+00:00'), '2026-12-10T10:00')
  assert.equal(toLocalInput(null), '')
  assert.equal(toLocalInput('garbage'), '')
})

test('dayLabel names the calendar day', () => {
  assert.match(dayLabel('2026-12-10'), /(10 Dec 2026|Dec 10, 2026)/)
  assert.equal(dayLabel('garbage'), 'garbage')
})

test('dueLabel words each due state', () => {
  assert.equal(dueLabel('overdue', '2026-12-01T00:00:00+00:00'), 'Overdue')
  assert.equal(dueLabel('due_today', '2026-12-05T00:00:00+00:00'), 'Due today')
  assert.match(dueLabel('upcoming', '2026-12-20T00:00:00+00:00'), /Due (20 Dec|Dec 20)/)
  assert.equal(dueLabel('none', null), 'No due date')
})

test('groupEventsByDay sorts days ascending', () => {
  const grouped = groupEventsByDay([
    {day: '2026-12-11', title: 'b'}, {day: '2026-12-10', title: 'a'}, {day: '2026-12-10', title: 'a2'},
  ])
  assert.deepEqual(grouped.map(g => g.day), ['2026-12-10', '2026-12-11'])
  assert.equal(grouped[0].events.length, 2)
})

// ------------------------------------------------------------ validation

test('validateTaskInput requires a subject and a reminder time when switched on', () => {
  const base = {subject: 'Call back', description: '', status: 'not_started', priority: 'high', dueAt: '', setReminder: false, reminderAt: ''}
  assert.equal(validateTaskInput(base), null)
  assert.match(validateTaskInput({...base, subject: 'x'}), /at least 3/)
  assert.match(validateTaskInput({...base, setReminder: true, reminderAt: ''}), /reminder time/)
  assert.equal(validateTaskInput({...base, setReminder: true, reminderAt: '2026-12-06T10:00'}), null)
  assert.match(validateTaskInput({...base, dueAt: 'not a date'}), /due date/)
})

test('validateCallInput bounds duration and notes', () => {
  const base = {subject: 'Call', direction: 'inbound', phoneNumber: '', calledAt: '', durationSeconds: 60, outcome: 'connected', notes: ''}
  assert.equal(validateCallInput(base), null)
  assert.match(validateCallInput({...base, durationSeconds: 90000}), /24 hours/)
  assert.match(validateCallInput({...base, durationSeconds: -1}), /24 hours/)
  assert.match(validateCallInput({...base, durationSeconds: 1.5}), /24 hours/)
})

test('validateEventInput requires an end after the start', () => {
  const base = {title: 'Visit', startsAt: '2026-12-10T10:00', endsAt: '2026-12-10T11:00', location: '', description: ''}
  assert.equal(validateEventInput(base), null)
  assert.match(validateEventInput({...base, endsAt: '2026-12-10T09:00'}), /end after it starts/)
  assert.match(validateEventInput({...base, startsAt: ''}), /starts/)
})

test('validateReminderInput requires a note and a time', () => {
  assert.equal(validateReminderInput({note: 'Check refund', remindAt: '2026-12-06T10:00'}), null)
  assert.match(validateReminderInput({note: 'x', remindAt: '2026-12-06T10:00'}), /at least 2/)
  assert.match(validateReminderInput({note: 'Check refund', remindAt: ''}), /reminder time/)
})

// ------------------------------------------------------------ static assertions

test('page calls every activities endpoint the bridge exposes', () => {
  for (const path of [
    '/desk/activities/tasks', '/desk/activities/calls', '/desk/activities/events',
    '/desk/activities/reminders', '/desk/activities/reminders/due',
    '/timer/start', '/timer/stop', '/complete', '/reopen', '/comments', '/history',
    '/attachments', '/reminder/acknowledge',
  ]) {
    assert.ok(page.includes(path), `page must call ${path}`)
  }
  for (const route of [
    "@router.get('/activities')", "@router.get('/activities/tasks')",
    "@router.post('/activities/tasks'", "@router.put('/activities/tasks/{task_id}'",
    "@router.post('/activities/tasks/{task_id}/complete'",
    "@router.post('/activities/tasks/{task_id}/timer/start'",
    "@router.post('/activities/tasks/{task_id}/timer/stop'",
    "@router.get('/activities/tasks/{task_id}/comments'",
    "@router.get('/activities/tasks/{task_id}/history'",
    "@router.post('/activities/tasks/{task_id}/attachments'",
    "@router.get('/activities/calls')", "@router.post('/activities/calls'",
    "@router.get('/activities/events')", "@router.post('/activities/events'",
    "@router.get('/activities/reminders/due')", "@router.post('/activities/reminders'",
  ]) {
    assert.ok(bridge.includes(route), `bridge must expose ${route}`)
  }
})

test('bridge uses workspace.timestamp() for every datetime comparison', () => {
  assert.ok(bridge.includes('from .workspace import'), 'bridge must import from workspace')
  assert.ok(bridge.includes('timestamp('), 'bridge must use timestamp()')
  assert.match(bridge, /SQLite drops tzinfo/)
  // No bare naive/aware subtraction of stored instants outside timestamp().
  assert.ok(!bridge.includes('datetime.now(timezone.utc) - '), 'no naive/aware arithmetic on stored values')
})

test('due hook is labelled in-app only, never a live push', () => {
  assert.ok(bridge.includes("'delivery': 'in_app_only'"), 'due hook must declare in-app-only delivery')
  assert.ok(bridge.includes("'push': 'not_configured'"), 'due hook must declare push as not configured')
  assert.ok(page.includes('Reminders appear here when they are due'), 'page must say where reminders appear')
  assert.ok(!bridge.includes('send_push') && !bridge.includes('send_sms'), 'no push/SMS sender in this module')
})

test('page states the call-log and calendar limits honestly', () => {
  assert.ok(page.includes('written log of a call that already happened'), 'page must say calls are logs only')
  assert.ok(page.includes('Events stay inside Priyo Helpdesk'), 'page must say events stay inside Priyo')
})

test('zoho-inc20.css uses design tokens only — no literal colours', () => {
  const literals = css.match(/#[0-9a-fA-F]{3,8}\b|rgba?\(/g)
  assert.equal(literals, null, `literal colours found: ${literals}`)
  assert.ok(css.includes('var(--cx-color-'), 'css must use --cx-color-* tokens')
  for (const cls of ['.cx-activities', '.cx-task-detail', '.cx-activity-form', '.cx-event-day']) {
    assert.ok(css.includes(cls), `css must define ${cls}`)
  }
})
