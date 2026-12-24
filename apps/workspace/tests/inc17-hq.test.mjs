/* Headquarters dashboard, Team Feeds and top bar (Zoho rebuild,
 * increment-17): frontend tests. Pure helpers from hqTypes.ts plus
 * static wiring checks on the new CSS and TSX: no DOM, no network.
 * The HqDashboard chart imports (./charts, ./chartMath) come from
 * increment-15, which lands in the same final push.
 * hqTypes.ts imports the api helper from types.ts, so both files are
 * transpiled into a temp dir and imported as real files (a data: URL
 * import cannot resolve the relative './types' specifier). */
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {mkdtempSync, writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import ts from 'typescript'

async function loadHqTypes() {
	const dir = mkdtempSync(join(tmpdir(), 'priyo-hqtypes-'))
	for (const name of ['datetime', 'types', 'hqTypes']) {
		const src = await readFile(new URL(`../src/${name}.ts`, import.meta.url), 'utf8')
		let js = ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
		// Node ESM needs the extension on a relative specifier; the
		// source './types' would not resolve from the temp dir.
		js = js.replaceAll(`from './types'`, `from './types.mjs'`).replaceAll(`from "./types"`, `from "./types.mjs"`).replaceAll(`from './datetime'`, `from './datetime.mjs'`).replaceAll(`from "./datetime"`, `from "./datetime.mjs"`)
		writeFileSync(join(dir, name + '.mjs'), js)
	}
	return import(join(dir, 'hqTypes.mjs'))
}

const {
	DEFAULT_PREFERENCES,
	resolveAppearance,
	normalizeAppearance,
	normalizePreferences,
	kpiValue,
	happinessRate,
	unreadCount,
	centreTabItems,
	CENTRE_TABS,
	QUICK_ADD_ACTIONS,
	LAUNCHER_MODULES,
	isSectionError,
} = await loadHqTypes()

const css = await readFile(new URL('../src/zoho-inc17.css', import.meta.url), 'utf8')
const tokens = await readFile(new URL('../src/design-tokens.css', import.meta.url), 'utf8')
const topBar = await readFile(new URL('../src/TopBar.tsx', import.meta.url), 'utf8')
const globalSearch = await readFile(new URL('../src/GlobalSearch.tsx', import.meta.url), 'utf8')
const notificationsCentre = await readFile(new URL('../src/NotificationsCentre.tsx', import.meta.url), 'utf8')
const preferencesPanel = await readFile(new URL('../src/PreferencesPanel.tsx', import.meta.url), 'utf8')
const appLauncher = await readFile(new URL('../src/AppLauncher.tsx', import.meta.url), 'utf8')
const hqDashboard = await readFile(new URL('../src/HqDashboard.tsx', import.meta.url), 'utf8')
const teamFeeds = await readFile(new URL('../src/TeamFeeds.tsx', import.meta.url), 'utf8')

test('appearance resolves light, dark and auto from the OS setting', () => {
	assert.equal(resolveAppearance({...DEFAULT_PREFERENCES, appearance: 'light'}, true), 'light')
	assert.equal(resolveAppearance({...DEFAULT_PREFERENCES, appearance: 'dark'}, false), 'dark')
	assert.equal(resolveAppearance({...DEFAULT_PREFERENCES, appearance: 'auto'}, true), 'dark')
	assert.equal(resolveAppearance({...DEFAULT_PREFERENCES, appearance: 'auto'}, false), 'light')
})

test('stored Night and System values migrate to the new vocabulary on read', () => {
	assert.equal(normalizeAppearance('night'), 'dark')
	assert.equal(normalizeAppearance('system'), 'auto')
	assert.equal(normalizeAppearance('dark'), 'dark')
	assert.equal(normalizeAppearance('auto'), 'auto')
	assert.equal(normalizeAppearance('light'), 'light')
	assert.equal(normalizeAppearance('sepia'), 'light')
	assert.equal(normalizeAppearance(undefined), 'light')
	// A legacy 'night' row resolves as dark through the same path.
	assert.equal(resolveAppearance({...DEFAULT_PREFERENCES, appearance: 'night'}, false), 'dark')
})

test('normalizePreferences drops legacy and unknown keys', () => {
	const prefs = normalizePreferences({appearance: 'night', font_size: 'l', left_panel_light: true, notify_incidents: false, stranger: 1})
	assert.deepEqual(prefs, {appearance: 'dark', font_size: 'l', notify_approvals: true, notify_incidents: false, notify_reminders: true, default_scope: 'workspace'})
	assert.ok(!('left_panel_light' in prefs), 'the deleted panel option is not carried')
	assert.equal(DEFAULT_PREFERENCES.appearance, 'light')
	assert.ok(!('left_panel_light' in DEFAULT_PREFERENCES), 'defaults carry no panel option')
})

test('KPI values are null — never zero — where a scope has no number', () => {
	const counts = {total: 40, open: 12, unassigned: 3, high_priority: 2, closed: 28, pending: null}
	assert.deepEqual(kpiValue(counts, 'open', 'workspace'), {value: 12, note: ''})
	assert.deepEqual(kpiValue(counts, 'unassigned', 'mine'), {value: null, note: 'Team number — switch scope to Whole workspace'})
	assert.deepEqual(kpiValue(counts, 'high_priority', 'mine'), {value: null, note: 'Team number — switch scope to Whole workspace'})
	assert.equal(kpiValue(counts, 'total', 'mine').note, 'Tickets assigned to you')
})

test('happiness rate comes only from a real CSAT section', () => {
	assert.equal(happinessRate({satisfied_percent: 87.5}), 87.5)
	assert.equal(happinessRate({error: 'CSAT is unavailable'}), null)
	assert.equal(happinessRate({}), null)
	assert.equal(isSectionError({error: 'no'}), true)
	assert.equal(isSectionError({items: []}), false)
})

test('notification centre tabs filter by kind; email failures are a real feed', () => {
	const items = [
		{id: '1', key: 'approval:1', kind: 'approval', title: 'A', ticket_id: null, href: '#x', updated_at: '2026-12-05T00:00:00Z', read: false},
		{id: '2', key: 'incident:2', kind: 'incident', title: 'B', ticket_id: null, href: '#x', updated_at: '2026-12-05T00:00:00Z', read: true},
		{id: '3', key: 'reminder:3', kind: 'reminder', title: 'C', ticket_id: 101, href: '#x', updated_at: '2026-12-05T00:00:00Z', read: false},
	]
	assert.equal(unreadCount(items), 2)
	assert.equal(centreTabItems(items, 'all').length, 3)
	assert.equal(centreTabItems(items, 'approval').length, 1)
	assert.deepEqual(centreTabItems(items, 'delivery'), [])
	const delivery = CENTRE_TABS.find(t => t.key === 'delivery')
	assert.ok(delivery && !delivery.disabled)  // D41: email_failed notifications feed this tab
	assert.deepEqual(centreTabItems([{...items[0], kind: 'email_failed'}], 'delivery').length, 1)
})

test('quick-add actions are unique shortcuts on screens that exist', () => {
	assert.equal(QUICK_ADD_ACTIONS.length, 6)
	const shortcuts = QUICK_ADD_ACTIONS.map(a => a.shortcut)
	assert.equal(new Set(shortcuts).size, shortcuts.length)
	for (const action of QUICK_ADD_ACTIONS) {
		assert.ok(action.href.startsWith('#'), action.href)
		assert.ok(action.label.length > 0 && action.hint.length > 0)
	}
	assert.deepEqual(QUICK_ADD_ACTIONS.map(a => a.shortcut), ['T', 'K', 'C', 'F', 'D', 'P'])
})

test('app launcher lists only modules that exist, with unique keys', () => {
	const keys = LAUNCHER_MODULES.map(m => m.key)
	assert.equal(new Set(keys).size, keys.length)
	for (const module of LAUNCHER_MODULES) assert.ok(module.href.startsWith('#'), module.href)
	// Consolidation: the push-time wiring added contracts/social (plus
	// activities, setup, marketplace) — they are listed now that their
	// increments have landed.
	assert.ok(LAUNCHER_MODULES.some(m => m.key === 'contracts'), 'contracts is listed after the push-time wiring')
	assert.ok(LAUNCHER_MODULES.some(m => m.key === 'social'), 'social is listed after the push-time wiring')
})

test('zoho-inc17.css uses DESIGN.md tokens only', () => {
	const cssNoComments = css.replace(/\/\*[\s\S]*?\*\//g, '')
	assert.ok(!/#[0-9a-fA-F]{3,8}\b/.test(cssNoComments), 'no hex literals')
	assert.ok(!/\brgb\(|\brgba\(|\bhsl\(/.test(cssNoComments), 'no rgb/hsl literals')
	const used = [...cssNoComments.matchAll(/var\(--([a-z0-9-]+)/g)].map(m => m[1])
	assert.ok(used.length > 0)
	for (const name of new Set(used)) assert.ok(name.startsWith('cx-'), name)
	const defined = new Set([...tokens.matchAll(/--([a-z0-9-]+):/g)].map(m => m[1]))
	for (const name of new Set(used)) assert.ok(defined.has(name), `token --${name} is not in design-tokens.css`)
	assert.ok(css.includes('color-mix('), 'scrims use color-mix over tokens')
	assert.ok(!css.includes('data-hq-appearance'), 'no scoped Night selectors survive')
	assert.ok(!css.includes('data-hq-light-panel'), 'no light-panel selectors survive')
	assert.ok(css.includes('prefers-reduced-motion'), 'reduced motion is respected')
})

test('new TSX files parse and their relative imports resolve', async () => {
	const files = {TopBar: topBar, GlobalSearch: globalSearch, NotificationsCentre: notificationsCentre, PreferencesPanel: preferencesPanel, AppLauncher: appLauncher, HqDashboard: hqDashboard, TeamFeeds: teamFeeds}
	const {readdir} = await import('node:fs/promises')
	const existing = new Set(await readdir(new URL('../src', import.meta.url)))
	for (const [name, text] of Object.entries(files)) {
		const out = ts.transpileModule(text, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX}})
		assert.equal(out.diagnostics?.length || 0, 0, name + ' has TS diagnostics')
		for (const match of text.matchAll(/from '\.\/([A-Za-z0-9_.-]+)'/g)) {
			const target = match[1].endsWith('.ts') || match[1].endsWith('.tsx') ? match[1] : match[1] + '.ts'
			const alt = match[1] + '.tsx'
			assert.ok(existing.has(target) || existing.has(alt) || existing.has(match[1]), `${name} imports missing ./${match[1]}`)
		}
	}
})

test('top bar never types while the user is typing, and Esc closes', () => {
	assert.ok(topBar.includes("tagName==='INPUT'"), 'typing guard checks inputs')
	assert.ok(topBar.includes("tagName==='TEXTAREA'"), 'typing guard checks textareas')
	assert.ok(topBar.includes("e.key==='Escape'"), 'Esc closes panels')
	assert.ok(topBar.includes("e.key==='/'"), '/ focuses global search')
	assert.ok(globalSearch.includes("e.key==='Escape'"), 'palette closes on Esc')
})

test('dashboard and feed screens state their honest limits in the UI', () => {
	assert.ok(hqDashboard.includes('session-only') || hqDashboard.includes('session only'), 'trend is labelled session-only')
	assert.ok(hqDashboard.includes('Not available yet') || hqDashboard.includes('Not built yet'), 'unavailable widgets are labelled')
	assert.ok(teamFeeds.includes('Only staff see this'), 'feed privacy is stated')
	assert.ok(notificationsCentre.includes('Failed or uncertain email sends'), 'delivery tab explains the real feed')
	assert.ok(preferencesPanel.includes('Dark applies to the whole workspace'), 'dark scope is stated')
	assert.ok(!preferencesPanel.includes('Light side panels'), 'the deleted panel option is gone')
	assert.ok(!preferencesPanel.includes('Night darkens'), 'no Night copy survives')
})
