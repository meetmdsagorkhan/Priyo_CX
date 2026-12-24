/* Tickets core (Zoho rebuild, increment-16): frontend tests.
 * Pure helpers from ticketCore.ts plus static wiring checks on the
 * new CSS and the edited TSX: no DOM, no network. */
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'
import {inlineDatetime} from './load-module.mjs'

const src = await inlineDatetime(await readFile(new URL('../src/ticketCore.ts', import.meta.url), 'utf8'))
const js = ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
const {
	normalizeTag,
	normalizeTags,
	dueBucket,
	countdownLabel,
	sortTickets,
	groupTicketsByWorkMode,
	timeEntryCost,
	formatMinutes,
	dueBandMatch,
	calendarDay,
	stateLabel,
	priorityLabel,
} = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))

const css = await readFile(new URL('../src/zoho-inc16.css', import.meta.url), 'utf8')
const ticketDesk = await readFile(new URL('../src/TicketDesk.tsx', import.meta.url), 'utf8')
const newTicket = await readFile(new URL('../src/NewTicket.tsx', import.meta.url), 'utf8')
const caseLinks = await readFile(new URL('../src/CaseLinks.tsx', import.meta.url), 'utf8')
const timeEntries = await readFile(new URL('../src/TimeEntries.tsx', import.meta.url), 'utf8')
const ticketActions = await readFile(new URL('../src/TicketActions.tsx', import.meta.url), 'utf8')
const ticketQueues = await readFile(new URL('../src/TicketQueues.tsx', import.meta.url), 'utf8')
const ticketViews = await readFile(new URL('../src/TicketViews.tsx', import.meta.url), 'utf8')
const scheduledReplies = await readFile(new URL('../src/ScheduledReplies.tsx', import.meta.url), 'utf8')

test('tags normalise the same way the bridge does', () => {
	assert.equal(normalizeTag('  Billing  '), 'billing')
	assert.equal(normalizeTag('REFUND  Request'), 'refund request')
	assert.equal(normalizeTag('a,b'), null)
	assert.equal(normalizeTag(''), null)
	assert.equal(normalizeTag('x'.repeat(41)), null)
	assert.deepEqual(normalizeTags(['Billing', 'billing', 'refund']), ['billing', 'refund'])
	assert.equal(normalizeTags(['ok', 'a,b']), null)
	assert.equal(normalizeTags(Array.from({length: 21}, (_, i) => 'tag' + i)), null)
})

test('due buckets split the 1-hour and 6-hour bands', () => {
	const now = new Date('2026-12-05T12:00:00Z')
	assert.equal(dueBucket(null, now), 'no_due_date')
	assert.equal(dueBucket('not-a-date', now), 'no_due_date')
	assert.equal(dueBucket('2026-12-05T11:59:00Z', now), 'overdue')
	assert.equal(dueBucket('2026-12-05T12:30:00Z', now), 'due_within_1h')
	assert.equal(dueBucket('2026-12-05T15:00:00Z', now), 'due_within_6h')
	assert.equal(dueBucket('2026-12-06T12:00:00Z', now), 'due_later')
})

test('countdown labels never invent a date', () => {
	const now = new Date('2026-12-05T12:00:00Z')
	assert.equal(countdownLabel(null, now), 'No due date')
	assert.equal(countdownLabel('2026-12-05T11:00:00Z', now), 'Overdue 1h')
	assert.equal(countdownLabel('2026-12-05T13:15:00Z', now), '1h 15m left')
	assert.equal(countdownLabel('2026-12-05T12:30:00Z', now), '30m left')
})

test('due-date sort puts undated tickets last', () => {
	const tickets = [
		{id: 1, updated_at: '2026-12-05T10:00:00Z', created_at: '2026-12-05T09:00:00Z', fields: {due_date: '2026-12-06T00:00:00Z'}},
		{id: 2, updated_at: '2026-12-05T11:00:00Z', created_at: '2026-12-05T09:00:00Z', fields: {due_date: null}},
		{id: 3, updated_at: '2026-12-05T09:00:00Z', created_at: '2026-12-05T08:00:00Z', fields: {due_date: '2026-12-05T12:00:00Z'}},
	]
	assert.deepEqual(sortTickets(tickets, 'due_date', 'asc').map((t) => t.id), [3, 1, 2])
	assert.deepEqual(sortTickets(tickets, 'updated', 'desc').map((t) => t.id), [2, 1, 3])
})

test('handshake work mode is waiting for pick-up, not a Zoho label', () => {
	const tickets = [
		{id: 1, state: 'new', owner_id: 1, priority_id: 2, fields: null},
		{id: 2, state: 'open', owner_id: 7, priority_id: 3, fields: null},
		{id: 3, state: 'open', owner_id: 1, priority_id: 1, fields: null},
	]
	const groups = groupTicketsByWorkMode(tickets, 'handshake')
	assert.deepEqual(groups.map(([label]) => label), ['Waiting for pick-up', 'Already with an agent'])
	assert.deepEqual(groups[0][1].map((t) => t.id), [1, 3])
	const byPriority = groupTicketsByWorkMode(tickets, 'priority')
	assert.deepEqual(byPriority.map(([label]) => label), ['High priority', 'Normal priority', 'Low priority'])
})

test('time-entry cost mirrors the bridge: hourly, fixed, none', () => {
	assert.equal(timeEntryCost({minutes: 60, cost_per_hour: 1000, charge_type: 'hourly'}), 1000)
	assert.equal(timeEntryCost({minutes: 30, cost_per_hour: 1000, charge_type: 'hourly'}), 500)
	assert.equal(timeEntryCost({minutes: 30, cost_per_hour: 500, charge_type: 'fixed'}), 500)
	assert.equal(timeEntryCost({minutes: 30, cost_per_hour: 500, charge_type: 'none'}), 0)
	assert.equal(timeEntryCost({minutes: 30}), 0)
	assert.equal(formatMinutes(75), '1h 15m')
	assert.equal(formatMinutes(60), '1h')
	assert.equal(formatMinutes(15), '15m')
})

test('due bands filter a loaded page without inventing dates', () => {
	// No profile zone given: "today" is the Asia/Dhaka day (product
	// default), never the browser's local day. Fixed UTC instants:
	// 2026-12-05T06:00Z is 12:00 Dhaka on 5 Dec.
	const now = new Date('2026-12-05T06:00:00Z')
	assert.equal(dueBandMatch('2026-12-05T05:00:00Z', 'overdue', now), true)
	assert.equal(dueBandMatch('2026-12-05T07:00:00Z', 'overdue', now), false)
	assert.equal(dueBandMatch('2026-12-05T12:00:00Z', 'due_today', now), true, '18:00 Dhaka')
	assert.equal(dueBandMatch('2026-12-05T17:59:00Z', 'due_today', now), true, '23:59 Dhaka')
	assert.equal(dueBandMatch('2026-12-05T18:00:00Z', 'due_today', now), false, '00:00 Dhaka on 6 Dec')
	assert.equal(dueBandMatch('2026-12-06T12:00:00Z', 'due_today', now), false)
	assert.equal(dueBandMatch('2026-12-07T06:00:00Z', 'due_in_2_days', now), true)
	assert.equal(dueBandMatch('2026-12-08T06:00:00Z', 'due_in_2_days', now), false)
	assert.equal(dueBandMatch(null, 'overdue', now), false)
})

test('due today follows the agent profile timezone, not the browser', () => {
	// Fixed UTC instants, so the answer must be identical on any machine.
	// 2026-12-05 12:00Z is 18:00 on 5 Dec in Asia/Dhaka (UTC+6).
	const now = new Date('2026-12-05T12:00:00Z')
	const dhaka = 'Asia/Dhaka'
	assert.equal(dueBandMatch('2026-12-05T17:59:00Z', 'due_today', now, dhaka), true, '23:59 Dhaka is still today')
	assert.equal(dueBandMatch('2026-12-05T18:00:00Z', 'due_today', now, dhaka), false, '00:00 Dhaka on 6 Dec is tomorrow')
	// The same moment in a profile set to UTC is still 5 Dec.
	assert.equal(dueBandMatch('2026-12-05T18:00:00Z', 'due_today', now, 'UTC'), true)
	// Los Angeles (UTC-8): now is 04:00 on 5 Dec; 08:30Z on 6 Dec is 00:30 on 6 Dec there.
	assert.equal(dueBandMatch('2026-12-06T07:59:00Z', 'due_today', now, 'America/Los_Angeles'), true)
	assert.equal(dueBandMatch('2026-12-06T08:30:00Z', 'due_today', now, 'America/Los_Angeles'), false)
	// Other bands are durations and do not depend on the zone.
	assert.equal(dueBandMatch('2026-12-05T11:00:00Z', 'overdue', now, dhaka), true)
	assert.equal(dueBandMatch('2026-12-07T12:00:00Z', 'due_in_2_days', now, dhaka), true)
	assert.equal(calendarDay(new Date('2026-12-05T18:00:00Z'), dhaka), '2026-12-06')
	assert.equal(calendarDay(new Date('2026-12-05T18:00:00Z'), 'UTC'), '2026-12-05')
})

test('an unknown profile timezone falls back to the Dhaka day instead of throwing', () => {
	const now = new Date('2026-12-05T06:00:00Z') // 12:00 Dhaka, 5 Dec
	assert.equal(dueBandMatch('2026-12-05T17:59:00Z', 'due_today', now, 'Not/AZone'), true, '23:59 Dhaka')
	assert.equal(calendarDay(now, 'Not/AZone'), '2026-12-05')
	assert.equal(calendarDay(now, 'Not/AZone'), calendarDay(now))
})

test('the desk passes the signed-in agent profile timezone to the due filter', async () => {
	const desk = await readFile(new URL('../src/TicketDesk.tsx', import.meta.url), 'utf8')
	assert.ok(desk.includes('dueBandMatch(t.fields?.due_date,dueBand,new Date(),user.timezone)'))
})

test('new tickets-core CSS uses approved tokens only, no colour literals', () => {
	const hex = css.match(/#[0-9a-fA-F]{3,8}\b/g)
	assert.equal(hex, null, 'hex colour literals in zoho-inc16.css: ' + JSON.stringify(hex))
	const rgb = css.match(/\brgba?\s*\(/g)
	assert.equal(rgb, null, 'rgb() colour literals in zoho-inc16.css')
	const vars = [...css.matchAll(/var\(\s*(--[a-z0-9-]+)/g)].map((m) => m[1])
	assert.ok(vars.length > 0, 'expected var(--cx-*) tokens in the CSS')
	assert.ok(vars.every((v) => v.startsWith('--cx-')), 'non --cx-* token used: ' + JSON.stringify(vars.filter((v) => !v.startsWith('--cx-'))))
})

test('TicketDesk wires the new endpoints and panels', () => {
	for (const piece of [
		"'/desk/tickets/bulk'",
		'/desk/tickets/${ticketId}/fields',
		"'/desk/tickets/'+selected+'/read'",
		'TicketDetailTabs', 'TicketCollaboration', 'ScheduledRepliesPanel',
		'AgentQueueView', 'TeamQueueView', 'TagsView', 'ScheduledRepliesView',
		'TicketViewsBar', 'TicketActions', 'RichEditor',
		'agent_queue', 'team_queue', 'scheduled_replies',
		"content_type:rich&&mode!=='note'?'text/html':'text/plain'",
		'countdownLabel', 'tags_add', 'tags_remove', 'spam:true',
		'I checked the timeline',
	]) {
		assert.ok(ticketDesk.includes(piece), 'TicketDesk is missing: ' + piece)
	}
	for (const piece of ['/desk/views', '/desk/saved-filters']) {
		assert.ok(ticketViews.includes(piece), 'TicketViews is missing: ' + piece)
	}
	assert.ok(ticketDesk.includes("'/desk/tickets/'+selected+'/read'"), 'opening a ticket should mark it read')
})

test('new-ticket form sends the overlay fields', () => {
	for (const field of ['due_date', 'classification', 'product', 'language', 'tags', 'channel']) {
		assert.ok(newTicket.includes(field), 'NewTicket is missing field: ' + field)
	}
	assert.ok(newTicket.includes('normalizeTags'), 'NewTicket should validate tags before sending')
})

test('merge and split forms call the bridge endpoints', () => {
	assert.ok(caseLinks.includes("`/desk/tickets/${ticketId}/merge`"), 'CaseLinks is missing the merge call')
	assert.ok(caseLinks.includes("`/desk/tickets/${ticketId}/split`"), 'CaseLinks is missing the split call')
	assert.ok(caseLinks.includes('article_ids'), 'split must send the selected article ids')
	assert.ok(caseLinks.includes('cannot be undone'), 'merge must confirm before acting')
})

test('time entries expose cost, billable filter and totals', () => {
	for (const piece of ['total_cost', 'billable_cost', 'currency', 'charge_type', 'cost_per_hour', 'entry_date', "params.set('billable'", 'total_time']) {
		assert.ok(timeEntries.includes(piece), 'TimeEntries is missing: ' + piece)
	}
})

test('ticket actions menu covers follow, unread, spam, delete, clone, feedback', () => {
	for (const piece of ['unfollow', 'unread', 'unspam', 'clone', 'feedback', 'Delete ticket', 'Mark as spam']) {
		assert.ok(ticketActions.includes(piece), 'TicketActions is missing: ' + piece)
	}
	assert.ok(ticketActions.includes('No delivery provider is configured'), 'feedback must not claim delivery')
})

test('queue views say teams are departments and scheduled sending is off by default', () => {
	assert.ok(ticketQueues.includes('Each department is shown as a team'), 'TeamQueue must say departments are shown as teams')
	assert.ok(!ticketQueues.includes('no separate Teams entity'), 'internal entity copy must not reach staff')
	assert.ok(ticketQueues.includes('/desk/queues/agent'), 'AgentQueue must call the bridge queue endpoint')
	assert.ok(ticketQueues.includes('/desk/queues/tags'), 'TagsView must call the bridge tags endpoint')
	assert.ok(scheduledReplies.includes('Scheduled sending is off by default'), 'scheduled replies must say sending is off')
	assert.ok(scheduledReplies.includes('dispatch'), 'scheduled replies must surface the dispatch state')
	assert.ok(ticketViews.includes('filtered on this page') || ticketViews.includes('due band') || ticketDesk.includes('filtered on this page'), 'due-band filtering must be labelled page-local')
})

test('redesign: native state/priority names render as Priyo labels, never raw', () => {
	assert.equal(stateLabel('open'), 'Open')
	assert.equal(stateLabel('pending'), 'Pending')
	assert.equal(priorityLabel('2 normal'), 'Normal')
	assert.equal(priorityLabel('3 high'), 'High')
	assert.equal(priorityLabel('1 low'), 'Low')
	assert.ok(ticketDesk.includes('stateLabel(s.name)'), 'inspector state options must use stateLabel')
	assert.ok(ticketDesk.includes('priorityLabel(s.name)'), 'inspector priority options must use priorityLabel')
	assert.ok(newTicket.includes('priorityLabel(p.name)'), 'new-ticket priority options must use priorityLabel')
})

test('redesign: ticket More menu surfaces Merge, Split and Link', () => {
	for (const piece of ['Merge tickets', 'Split ticket', 'Link a ticket', 'onOpenLinkedCases']) {
		assert.ok(ticketActions.includes(piece), 'TicketActions is missing: ' + piece)
	}
	assert.ok(ticketDesk.includes('onOpenLinkedCases={openLinkedCases}'), 'TicketDesk must wire the linked-cases opener')
	assert.ok(caseLinks.includes('id="linked-cases"'), 'CaseLinks must carry the linked-cases anchor')
	assert.ok(ticketDesk.includes('No SLA policy for this ticket'), 'unconfigured SLA must use the Priyo copy')
	assert.ok(ticketDesk.includes("View SLA policies"), 'unconfigured SLA must link to SLA policies')
	assert.ok(ticketDesk.includes("'Not set'"), 'empty ticket fields must read Not set, never a bare dash')
})
