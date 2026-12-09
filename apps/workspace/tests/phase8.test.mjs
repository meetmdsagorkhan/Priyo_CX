import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile, access} from 'node:fs/promises'
import {constants} from 'node:fs'
import ts from 'typescript'

const src = await readFile(new URL('../src/phase8Validation.ts', import.meta.url), 'utf8')
const js = ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
const {
	bulkFailureReason,
	formatBulkFailures,
	reportSectionState,
	composerDescribedBy,
} = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))

const css = await readFile(new URL('../src/design-system.css', import.meta.url), 'utf8')
const appTsx = await readFile(new URL('../src/App.tsx', import.meta.url), 'utf8')
const widgetEntry = await readFile(new URL('../src/widget-entry.tsx', import.meta.url), 'utf8')

test('bulk failure reason uses the server detail and never invents one', () => {
	assert.equal(
		bulkFailureReason({ticket_id: 7, code: 'ticket_conflict', detail: 'This ticket changed while you were working. Refresh before saving your changes.'}),
		'This ticket changed while you were working. Refresh before saving your changes.',
	)
	assert.match(bulkFailureReason({ticket_id: 7, code: 'ticket_conflict'}), /changed while you were working/)
	assert.match(bulkFailureReason({ticket_id: 7, code: 'approval_required'}), /approved approval/)
	assert.equal(bulkFailureReason({ticket_id: 7, detail: 'Choose an active agent with full access to the ticket department.'}), 'Choose an active agent with full access to the ticket department.')
	assert.equal(bulkFailureReason({ticket_id: 7}), 'The ticket could not be updated.')
})

test('bulk failures list every failed ticket with its number and reason, in queue order', () => {
	const rows = formatBulkFailures(
		[
			{ticket_id: 3, code: 'approval_required', detail: 'This transition requires an approved approval.'},
			{ticket_id: 1, code: 'ticket_conflict', detail: 'This ticket changed while you were working. Refresh before saving your changes.'},
			{ticket_id: 99, detail: 'The ticket could not be updated.'},
		],
		[{id: 1, number: '101'}, {id: 2, number: '102'}, {id: 3, number: '103'}],
	)
	assert.deepEqual(rows.map((r) => r.ticket_number), ['101', '103', null])
	assert.equal(rows[0].code, 'ticket_conflict')
	assert.match(rows[1].reason, /approved approval/)
	assert.equal(rows[2].ticket_number, null)
})

test('report sections report unavailable instead of degrading silently', () => {
	assert.equal(reportSectionState(true, ''), 'ready')
	assert.equal(reportSectionState(false, 'CSAT service returned 503.'), 'unavailable')
	assert.equal(reportSectionState(false, ''), 'loading')
})

test('composer aria-describedby lists the error first, then the mode note', () => {
	assert.equal(
		composerDescribedBy({hasError: true, hasInternalNote: true, hasChannelNote: false, hasWebNote: false, hasPrivateDraftNote: false}),
		'composer-error composer-internal-note',
	)
	assert.equal(
		composerDescribedBy({hasError: false, hasInternalNote: false, hasChannelNote: true, hasWebNote: false, hasPrivateDraftNote: false}),
		'composer-channel-note',
	)
	assert.equal(
		composerDescribedBy({hasError: false, hasInternalNote: false, hasChannelNote: false, hasWebNote: true, hasPrivateDraftNote: false}),
		'composer-web-note',
	)
	assert.equal(
		composerDescribedBy({hasError: false, hasInternalNote: false, hasChannelNote: false, hasWebNote: false, hasPrivateDraftNote: true}),
		'composer-private-note',
	)
	assert.equal(
		composerDescribedBy({hasError: false, hasInternalNote: false, hasChannelNote: false, hasWebNote: false, hasPrivateDraftNote: false}),
		'',
	)
})

test('legacy desk.css is deleted and no entry imports it', async () => {
	await assert.rejects(access(new URL('../src/desk.css', import.meta.url), constants.F_OK))
	assert.doesNotMatch(appTsx, /desk\.css/)
	assert.doesNotMatch(widgetEntry, /desk\.css/)
})

test('design-system.css carries no legacy blue hex values', () => {
	for (const hex of ['#2465d1', '#2e6ed5', '#3978e2', '#253650', '#3d577d', '#3d75c9', '#3774c8', '#3568b2', '#2c6bd3', '#2867ca', '#3b64a1', '#3e72ba']) {
		assert.doesNotMatch(css, new RegExp(hex.replace('#', '#'), 'i'), `legacy blue ${hex} still in design-system.css`)
	}
})

test('design-system.css owns the mechanics desk.css used to own', () => {
	for (const selector of [
		'.ticket-desk{display:flex',
		'.desk-empty{margin:auto',
		'.sr-only{position:absolute',
		'.desk-bulk-failures{',
		'.report-unavailable{',
		'.desk-operations .sidebar,.desk-operations .topbar{display:none}',
		'.new-customer-intake{margin:20px 0',
		'.desk-search{display:flex',
		'.desk-icon{display:inline-grid',
		'.desk-toast{position:fixed',
		'.knowledge-columns{display:flex',
		'.live-chat-session{display:flex',
	]) {
		assert.ok(css.includes(selector), `missing ported rule: ${selector}`)
	}
	// No navy/blue override survives on the Operations shell.
	assert.doesNotMatch(css, /\.desk-operations>\.app-shell\{[^}]*#253650/)
	assert.doesNotMatch(css, /\.desk-operations>\.app-shell\{[^}]*--nav:#253650/)
})

test('workflow-critical metadata has a 12px floor', () => {
	for (const selector of [
		'.ticket-item-meta time',
		'.ticket-list-heading',
		'.desk-pagination',
		'.desk-composer>footer>span',
		'.desk-ticket-properties>label',
		'.customer-profile>p',
		'.conversation-created',
		'.composer-channel-note',
		'.knowledge-meta',
		'.knowledge-date',
		'.report-table-heading',
		'.customer-table th',
		'.desk-ticket-table th',
		'.desk-customer-panel>footer',
		'.thread-ticket-number',
		'.owner-actions button',
	]) {
		const pattern = new RegExp(selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '[^\\{]*\\{[^}]*font-size:\\s*12px')
		assert.match(css, pattern, `${selector} has no 12px rule`)
	}
})

test('phone queue/conversation replacement survives without desk.css', () => {
	assert.ok(css.includes('.desk-conversation{display:none}'), 'phone hides the conversation until a ticket opens')
	assert.ok(css.includes('.ticket-is-open .desk-conversation{display:flex}'), 'phone shows the conversation for the open ticket')
	assert.ok(css.includes('.ticket-is-open .desk-ticket-list{display:none}'), 'phone hides the queue while a ticket is open')
	assert.ok(css.includes('@media(max-width:360px)'), '320px tightening rules exist')
})
