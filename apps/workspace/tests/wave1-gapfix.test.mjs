// Wave 1 gap-fix UI guards: one-form creation fields (P0-4), StaffCommunity
// raw internals (D22 remainder), HQ pending order and Widget source label.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'
import {inlineDatetime} from './load-module.mjs'

async function read(relative) { return readFile(new URL(relative, import.meta.url), 'utf8') }
async function loadTs(relative) {
  const src = await inlineDatetime(await read(relative))
  const js = ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}
const newTicket = await read('../src/NewTicket.tsx')
const staff = await read('../src/StaffCommunity.tsx')
const desk = await read('../src/TicketDesk.tsx')
const css = await read('../src/design-system.css')

test('P0-4: New ticket form has Status, Assignee, Department, Priority (Normal default)', () => {
  assert.match(newTicket, /aria-label="Ticket status"/, 'status select present')
  assert.match(newTicket, /states\.map\(s=><option key=\{s\.id\} value=\{s\.id\}>\{stateLabel\(s\.name\)\}<\/option>\)/,
    'status options come from /desk/options selectable states (incl. Pending)')
  assert.match(newTicket, /filter\(s=>s\.selectable\)/, 'only selectable states offered')
  assert.match(newTicket, />Assignee</, 'assignee field present')
  assert.match(newTicket, /<PersonPicker value=\{draft\.owner_id\}/, 'assignee picker wired to draft')
  assert.match(newTicket, /Assign to me/, 'assign-to-me shortcut')
  assert.match(newTicket, /Leave unassigned/, 'assignee can be cleared')
  assert.match(newTicket, />Department<select/, 'department field present')
  assert.match(newTicket, /priority_id:2,state_id:0,owner_id:0/, 'priority defaults to Normal (2), never blank')
  assert.match(newTicket, /<option value=\{2\}>Normal<\/option>/, 'Normal shown before options load')
  // One payload carries every field.
  assert.match(newTicket, /priority_id:draft\.priority_id,state_id:draft\.state_id\|\|undefined,owner_id:draft\.owner_id\|\|undefined/,
    'create payload sends priority + status + assignee together')
  // Field-level errors land on their fields.
  for (const field of ['state_id', 'owner_id', 'priority_id']) {
    assert.ok(newTicket.includes(`fieldErrors.${field}`), `${field} error rendered at the field`)
  }
  assert.match(newTicket, /e\.fieldErrors/, 'API field errors captured')
})

test('P0-4: disabled Create explains itself and the footer sticks', () => {
  assert.match(newTicket, /createBlocker/, 'blocker reason computed')
  assert.match(newTicket, /Choose a customer to create this ticket\./)
  assert.match(newTicket, /Add a subject to create this ticket\./)
  assert.match(newTicket, /title=\{createBlocker\|\|undefined\}/, 'reason on the disabled button')
  assert.match(newTicket, /new-ticket-footer/, 'sticky footer class')
  assert.match(css, /footer\.new-ticket-footer\{position:sticky;bottom:0/, 'footer sticks to the form bottom')
})

test('D22 remainder: StaffCommunity moderation/recycle shows names and human dates', () => {
  for (const banned of [/Member #/, /Target \{report\.target_id\}/, /#\{report\.reporter_id\}/,
      /deleted \{String\(row\.deleted_at/, /String\(row\.title \|\| row\.id\)/,
      /String\(row\.body \|\| row\.id\)/]) {
    assert.doesNotMatch(staff, banned, `raw internal must not render: ${banned}`)
  }
  assert.match(staff, /from '\.\/present'/, 'present.ts layer used')
  assert.match(staff, /personName\(report\.reporter_name/, 'reporter shown by name')
  assert.match(staff, /text\(report\.target_title/, 'reported content shown by title')
  assert.match(staff, /personName\(row\.user_name, 'A member'\)/, 'blocked member shown by name')
  assert.match(staff, /presentDateTime\(row\.deleted_at/, 'deleted time is a human date')
  assert.match(staff, /deleted_by_name/, 'who deleted it is named')
})

test('minors: hqToday orders plain pending in workflow position', async () => {
  const hq = await loadTs('../src/hqToday.ts')
  const now = new Date('2026-12-23T06:00:00Z') // 12:00 Dhaka
  const rows = [
    {state: 'closed', created_at: '2026-12-23T05:00:00Z'},
    {state: 'pending', created_at: '2026-12-23T05:00:00Z'},
    {state: 'open', created_at: '2026-12-23T05:00:00Z'},
    {state: 'pending reminder', created_at: '2026-12-23T05:00:00Z'},
  ]
  assert.deepEqual(hq.todayByStatus(rows, now).map(r => r.label),
    ['Open', 'Pending', 'Pending reminder', 'Closed'])
})

test('minors: Widget is an honest desk source (filter, column, label)', async () => {
  const sources = await loadTs('../src/ticketSources.ts')
  const widget = sources.ticketSources.find(s => s.key === 'widget')
  assert.ok(widget && widget.label === 'Widget', 'Widget channel filter present')
  assert.equal(sources.ticketSource('widget'), 'widget', 'widget deep link sets the filter')
  assert.equal(sources.sourceLabel('widget'), 'Widget')
  const deskTypes = await read('../src/deskTypes.ts')
  assert.match(deskTypes, /\['widget','Widget'\]/, 'source column label is Widget')
  assert.match(desk, /t\.fields\?\.channel==='widget'\?'widget'/,
    'widget source wins over the web article type in the desk list')
  const core = await read('../src/ticketCore.ts')
  assert.match(core, /\{ key: 'widget', label: 'Widget' \}/, 'ticket-fields channel offers Widget')
})
