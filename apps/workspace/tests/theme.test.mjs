/* Dark-mode round (Dec 2026): theme plumbing and draggable splitters.
 * Pure helpers from hqTypes.ts / panelWidths.ts, the PanelSplitter
 * component rendered through tiny react/jsx-runtime stubs, plus static
 * wiring checks on the TSX/CSS that consume them: no network, no
 * browser. The DOM/fetch stubs below are installed before the theme
 * module is imported.
 *
 * The model (DARK-SPEC.md §3): the server /hq/preferences `appearance`
 * ('light' | 'dark' | 'auto') is the source of truth; localStorage key
 * `priyo:appearance` caches only the resolved mode for pre-paint; the
 * server wins on reconciliation. The portal, sign-in gates and widget
 * resolve from the visitor's OS, never the agent's preference. */
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {readFileSync, mkdirSync, mkdtempSync, writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {execFileSync} from 'node:child_process'
import ts from 'typescript'

async function transpileToDir(dir, names) {
	for (const name of names) {
		const src = await readFile(new URL(`../src/${name}.ts`, import.meta.url), 'utf8')
		let js = ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
		// Node ESM needs the extension on a relative specifier.
		js = js.replaceAll(`from './types'`, `from './types.mjs'`).replaceAll(`from "./types"`, `from "./types.mjs"`).replaceAll(`from './datetime'`, `from './datetime.mjs'`).replaceAll(`from "./datetime"`, `from "./datetime.mjs"`)
		writeFileSync(join(dir, name + '.mjs'), js)
	}
}

// --- DOM / fetch stubs (installed before the theme module loads) ------
const stored = new Map()
const listeners = new Map()
let addCalls = 0
const mediaQuery = {
	matches: false,
	addEventListener(type, fn) { addCalls++; listeners.set(type, fn) },
	removeEventListener(type) { listeners.delete(type) },
}
function fireOsChange() { listeners.get('change')?.() }
globalThis.localStorage = {
	getItem: (k) => (stored.has(k) ? stored.get(k) : null),
	setItem: (k, v) => stored.set(k, String(v)),
	removeItem: (k) => stored.delete(k),
}
globalThis.document = {documentElement: {dataset: {}}}
globalThis.window = {matchMedia: () => mediaQuery}
globalThis.location = {hash: ''}
const dataset = () => globalThis.document.documentElement.dataset
function resetDataset() { globalThis.document.documentElement.dataset = {} }

// The fake /hq/preferences server. The fetch stub records every call so
// the setter tests can assert exactly what was PUT.
let serverPrefs = {
	appearance: 'light', font_size: 'm',
	notify_approvals: true, notify_incidents: true, notify_reminders: true,
	default_scope: 'workspace',
}
const requests = []
globalThis.fetch = async (url, init = {}) => {
	requests.push({url, method: init.method || 'GET', body: init.body ? JSON.parse(init.body) : undefined})
	return {ok: true, status: 200, json: async () => serverPrefs}
}

const hqDir = mkdtempSync(join(tmpdir(), 'priyo-hqtypes-'))
await transpileToDir(hqDir, ['datetime', 'types', 'hqTypes'])
const {
	DEFAULT_PREFERENCES,
	normalizeAppearance,
	normalizePreferences,
	resolveAppearance,
	THEME_CACHE_KEY,
	readCachedTheme,
	applyCachedTheme,
	applyOsTheme,
	applyPreferences,
	initTheme,
	getAppearance,
	setAppearance,
} = await import(join(hqDir, 'hqTypes.mjs'))

const widthsDir = mkdtempSync(join(tmpdir(), 'priyo-panelwidths-'))
await transpileToDir(widthsDir, ['panelWidths'])
const {clampPanelWidth, readStoredPanelWidth, storePanelWidth, clearStoredPanelWidth} = await import(join(widthsDir, 'panelWidths.mjs'))

// --- theme vocabulary ---------------------------------------------------
test('stored Night and System values migrate to the new vocabulary on read', () => {
	assert.equal(normalizeAppearance('night'), 'dark')
	assert.equal(normalizeAppearance('system'), 'auto')
	assert.equal(normalizeAppearance('dark'), 'dark')
	assert.equal(normalizeAppearance('light'), 'light')
	assert.equal(normalizeAppearance('auto'), 'auto')
	assert.equal(normalizeAppearance('sepia'), 'light')
	assert.equal(normalizeAppearance(undefined), 'light')
})

test('normalizePreferences drops legacy and unknown keys', () => {
	const out = normalizePreferences({appearance: 'night', left_panel_light: true, theme: 'dark', unknown: 1, font_size: 'l'})
	assert.equal(out.appearance, 'dark')
	assert.deepEqual(Object.keys(out).sort(), ['appearance', 'default_scope', 'font_size', 'notify_approvals', 'notify_incidents', 'notify_reminders'])
	assert.equal(out.font_size, 'l')
	assert.ok(!('left_panel_light' in out), 'the deleted panel option never reaches the server')
	assert.ok(!('theme' in out), 'the workstation theme field never reaches the server')
})

test('appearance resolves light, dark and auto from the OS setting', () => {
	assert.equal(resolveAppearance({appearance: 'light'}, true), 'light')
	assert.equal(resolveAppearance({appearance: 'light'}, false), 'light')
	assert.equal(resolveAppearance({appearance: 'dark'}, false), 'dark')
	assert.equal(resolveAppearance({appearance: 'auto'}, true), 'dark')
	assert.equal(resolveAppearance({appearance: 'auto'}, false), 'light')
	assert.equal(resolveAppearance({appearance: 'night'}, false), 'dark', 'a stored Night still reads as dark')
})

test('the default preference is light, with no legacy keys', () => {
	assert.equal(DEFAULT_PREFERENCES.appearance, 'light')
	assert.ok(!('left_panel_light' in DEFAULT_PREFERENCES))
})

test('the pre-paint cache holds only the resolved mode', () => {
	assert.equal(THEME_CACHE_KEY, 'priyo:appearance')
	stored.clear()
	assert.equal(readCachedTheme(), null)
	stored.set(THEME_CACHE_KEY, 'dark')
	assert.equal(readCachedTheme(), 'dark')
	stored.set(THEME_CACHE_KEY, 'night')
	assert.equal(readCachedTheme(), null, 'a legacy value is not a cached mode')
	stored.set(THEME_CACHE_KEY, 'auto')
	assert.equal(readCachedTheme(), null, 'the cache never holds a preference')
})

test('applyCachedTheme applies the cached mode before first paint', () => {
	stored.clear()
	resetDataset()
	assert.equal(applyCachedTheme(), null)
	assert.equal(dataset().theme, undefined)
	stored.set(THEME_CACHE_KEY, 'dark')
	assert.equal(applyCachedTheme(), 'dark')
	assert.equal(dataset().theme, 'dark')
})

test('applyPreferences sets data-theme, clears stale Night datasets and caches the mode', () => {
	stored.clear()
	resetDataset()
	dataset().hqAppearance = 'night'
	dataset().hqLightPanel = 'true'
	mediaQuery.matches = false
	applyPreferences({...DEFAULT_PREFERENCES, appearance: 'dark'})
	assert.equal(dataset().theme, 'dark')
	assert.equal(dataset().hqAppearance, undefined)
	assert.equal(dataset().hqLightPanel, undefined)
	assert.equal(stored.get(THEME_CACHE_KEY), 'dark')
	assert.equal(dataset().hqFont, 'm', 'the font-size scope is untouched')
})

test('Auto live-updates on one OS-change listener, Light does not', () => {
	stored.clear()
	resetDataset()
	// The listener is a module singleton, installed on first use by the
	// earlier applyPreferences call — it is not re-registered per apply,
	// so the map is left alone here and only the call count is checked.
	const callsBefore = addCalls
	assert.ok(listeners.has('change'), 'a matchMedia change listener is installed')
	mediaQuery.matches = false
	applyPreferences({...DEFAULT_PREFERENCES, appearance: 'auto'})
	assert.equal(dataset().theme, 'light')
	assert.equal(addCalls, callsBefore, 'no second listener is installed')
	mediaQuery.matches = true
	fireOsChange()
	assert.equal(dataset().theme, 'dark')
	mediaQuery.matches = false
	fireOsChange()
	assert.equal(dataset().theme, 'light')
	// Re-applying Auto does not install a second listener.
	applyPreferences({...DEFAULT_PREFERENCES, appearance: 'auto'})
	assert.equal(addCalls, callsBefore, 'the single listener is reused, not duplicated')
	// Leaving Auto stops live updates.
	applyPreferences({...DEFAULT_PREFERENCES, appearance: 'light'})
	mediaQuery.matches = true
	fireOsChange()
	assert.equal(dataset().theme, 'light')
})

// --- server-backed getter / setter ---------------------------------------
test('getAppearance lets the server win over the cache', async () => {
	stored.clear()
	resetDataset()
	stored.set(THEME_CACHE_KEY, 'light')
	serverPrefs = {...DEFAULT_PREFERENCES, appearance: 'dark'}
	requests.length = 0
	assert.equal(await getAppearance(), 'dark')
	assert.equal(dataset().theme, 'dark')
	assert.equal(stored.get(THEME_CACHE_KEY), 'dark')
	assert.equal(requests[0].url, '/priyo/cx/hq/preferences')
})

test('getAppearance normalises a stored Night on read', async () => {
	resetDataset()
	serverPrefs = {...DEFAULT_PREFERENCES, appearance: 'night', left_panel_light: true}
	assert.equal(await getAppearance(), 'dark')
	assert.equal(dataset().theme, 'dark')
})

test('setAppearance PUTs only the known keys and applies immediately', async () => {
	stored.clear()
	resetDataset()
	serverPrefs = {...DEFAULT_PREFERENCES, appearance: 'light'}
	requests.length = 0
	assert.equal(await setAppearance('dark'), 'dark')
	const put = requests.find(r => r.method === 'PUT')
	assert.ok(put, 'the new value is saved to the server')
	assert.equal(put.body.appearance, 'dark')
	assert.deepEqual(Object.keys(put.body).sort(), ['appearance', 'default_scope', 'font_size', 'notify_approvals', 'notify_incidents', 'notify_reminders'])
	assert.ok(!('left_panel_light' in put.body))
	assert.equal(dataset().theme, 'dark')
	assert.equal(stored.get(THEME_CACHE_KEY), 'dark')
})

test('setAppearance normalises a legacy value before saving', async () => {
	serverPrefs = {...DEFAULT_PREFERENCES, appearance: 'light'}
	requests.length = 0
	assert.equal(await setAppearance('night'), 'dark')
	assert.equal(requests.find(r => r.method === 'PUT').body.appearance, 'dark')
})

// --- entry-point themes ---------------------------------------------------
test('initTheme resolves the portal from the visitor OS, the console from the cache', () => {
	stored.clear()
	resetDataset()
	mediaQuery.matches = true
	globalThis.location.hash = '#portal'
	assert.equal(initTheme(), 'dark', 'the portal follows the visitor OS')
	globalThis.location.hash = ''
	assert.equal(initTheme(), null, 'no cache means no pre-paint theme')
	stored.set(THEME_CACHE_KEY, 'dark')
	assert.equal(initTheme(), 'dark', 'the console pre-paints from the cache')
	globalThis.location.hash = '#portal?ticket=1'
	mediaQuery.matches = false
	assert.equal(initTheme(), 'light', 'the portal hash form also resolves from the OS')
	globalThis.location.hash = ''
})

test('applyOsTheme never reads the server and live-updates on OS change', () => {
	stored.clear()
	resetDataset()
	requests.length = 0
	mediaQuery.matches = false
	assert.equal(applyOsTheme(), 'light')
	assert.equal(requests.length, 0, 'no server call for a visitor surface')
	mediaQuery.matches = true
	fireOsChange()
	assert.equal(dataset().theme, 'dark')
	mediaQuery.matches = false
	fireOsChange()
	assert.equal(dataset().theme, 'light')
})

// --- panel widths ---------------------------------------------------------
test('panel widths clamp to their bounds and fall back on bad input', () => {
	assert.equal(clampPanelWidth(100, 230, 420, 280), 230)
	assert.equal(clampPanelWidth(500, 230, 420, 280), 420)
	assert.equal(clampPanelWidth(300, 230, 420, 280), 300)
	assert.equal(clampPanelWidth(Number.NaN, 230, 420, 280), 280)
	assert.equal(clampPanelWidth(301.6, 230, 420, 280), 302)
	assert.equal(clampPanelWidth(230, 230, 420, 280), 230)
	assert.equal(clampPanelWidth(420, 230, 420, 280), 420)
})

test('an unstored width is null — the CSS default governs until the first drag', () => {
	stored.clear()
	assert.equal(readStoredPanelWidth('priyo:panel-queue', 230, 420), null)
	storePanelWidth('priyo:panel-queue', 350)
	assert.equal(readStoredPanelWidth('priyo:panel-queue', 230, 420), 350)
	// Out-of-range stored values are clamped, not discarded.
	storePanelWidth('priyo:panel-queue', 999)
	assert.equal(readStoredPanelWidth('priyo:panel-queue', 230, 420), 420)
	storePanelWidth('priyo:panel-queue', 100)
	assert.equal(readStoredPanelWidth('priyo:panel-queue', 230, 420), 230)
	stored.set('priyo:panel-queue', 'not-a-number')
	assert.equal(readStoredPanelWidth('priyo:panel-queue', 230, 420), null)
	// Double-click reset clears the key.
	storePanelWidth('priyo:panel-queue', 350)
	clearStoredPanelWidth('priyo:panel-queue')
	assert.equal(readStoredPanelWidth('priyo:panel-queue', 230, 420), null)
})

// --- PanelSplitter, rendered through react/jsx-runtime stubs -------------
const splitterDir = mkdtempSync(join(tmpdir(), 'priyo-splitter-'))
writeFileSync(join(splitterDir, 'react-stub.mjs'), `export function useState(initial){const value=typeof initial==='function'?initial():initial;return [value,()=>{}]}\nexport function useRef(initial){return {current:initial}}\n`)
writeFileSync(join(splitterDir, 'jsx-runtime-stub.mjs'), `export const jsx=(type,props)=>({type,props});\nexport const jsxs=jsx;\nexport const Fragment=Symbol('Fragment');\n`)
await transpileToDir(splitterDir, ['panelWidths'])
{
	const src = await readFile(new URL('../src/PanelSplitter.tsx', import.meta.url), 'utf8')
	let js = ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX}}).outputText
	js = js.replaceAll(`from 'react/jsx-runtime'`, `from './jsx-runtime-stub.mjs'`).replaceAll(`from "react/jsx-runtime"`, `from "./jsx-runtime-stub.mjs"`)
	js = js.replaceAll(`from 'react'`, `from './react-stub.mjs'`).replaceAll(`from "react"`, `from "./react-stub.mjs"`)
	js = js.replaceAll(`from './panelWidths'`, `from './panelWidths.mjs'`).replaceAll(`from "./panelWidths"`, `from "./panelWidths.mjs"`)
	writeFileSync(join(splitterDir, 'PanelSplitter.mjs'), js)
}
const {default: PanelSplitter} = await import(join(splitterDir, 'PanelSplitter.mjs'))

function renderSplitter(props) {
	return PanelSplitter({label: 'Resize ticket list', controlsId: 'desk-queue', value: 300, minWidth: 230, maxWidth: 420, panelSide: 'left', onChange: () => {}, onReset: () => {}, ...props})
}
function fakeKey(key, shiftKey = false) {
	return {key, shiftKey, preventDefault() {}}
}

test('the splitter renders a separator with its ARIA contract and three-dot grip', () => {
	const el = renderSplitter({})
	assert.equal(el.type, 'div')
	assert.equal(el.props.role, 'separator')
	assert.equal(el.props['aria-orientation'], 'vertical')
	assert.equal(el.props['aria-label'], 'Resize ticket list')
	assert.equal(el.props['aria-controls'], 'desk-queue')
	assert.equal(el.props['aria-valuenow'], 300)
	assert.equal(el.props['aria-valuemin'], 230)
	assert.equal(el.props['aria-valuemax'], 420)
	assert.equal(el.props.tabIndex, 0)
	assert.equal(el.props.className, 'cx-splitter')
	assert.equal(el.props['data-dragging'], 'false')
	for (const handler of ['onPointerDown', 'onPointerMove', 'onPointerUp', 'onPointerCancel', 'onKeyDown', 'onDoubleClick']) {
		assert.equal(typeof el.props[handler], 'function', handler + ' is wired')
	}
	const dots = el.props.children
	assert.equal(dots.type, 'span')
	assert.equal(dots.props.className, 'cx-splitter-dots')
	assert.equal(dots.props.children.length, 3, 'the grip is three dots')
	for (const dot of dots.props.children) assert.equal(dot.props.className, 'cx-splitter-dot')
})

test('splitter keyboard: arrows ±20px, Shift ±100px, Home/End to the bounds', () => {
	const seen = []
	const el = renderSplitter({onChange: (w) => seen.push(w)})
	el.props.onKeyDown(fakeKey('ArrowRight'))
	assert.equal(seen.at(-1), 320)
	el.props.onKeyDown(fakeKey('ArrowRight', true))
	assert.equal(seen.at(-1), 400)
	el.props.onKeyDown(fakeKey('ArrowLeft'))
	assert.equal(seen.at(-1), 280)
	el.props.onKeyDown(fakeKey('ArrowLeft', true))
	assert.equal(seen.at(-1), 200)
	el.props.onKeyDown(fakeKey('Home'))
	assert.equal(seen.at(-1), 230)
	el.props.onKeyDown(fakeKey('End'))
	assert.equal(seen.at(-1), 420)
	// A right-side panel narrows when dragged right.
	const rightSeen = []
	const right = renderSplitter({panelSide: 'right', onChange: (w) => rightSeen.push(w)})
	right.props.onKeyDown(fakeKey('ArrowRight'))
	assert.equal(rightSeen.at(-1), 280)
	right.props.onKeyDown(fakeKey('ArrowLeft'))
	assert.equal(rightSeen.at(-1), 320)
})

test('splitter pointer drag uses pointer capture and clamps at the bounds', () => {
	const seen = []
	const target = {
		captured: null, released: null,
		setPointerCapture(id) { this.captured = id },
		hasPointerCapture() { return this.captured !== null },
		releasePointerCapture(id) { this.released = id },
	}
	const el = renderSplitter({onChange: (w) => seen.push(w)})
	el.props.onPointerDown({preventDefault() {}, clientX: 100, pointerId: 7, currentTarget: target})
	assert.equal(target.captured, 7, 'the handle captures the pointer')
	el.props.onPointerMove({clientX: 140, currentTarget: target})
	assert.equal(seen.at(-1), 340)
	el.props.onPointerMove({clientX: 1000, currentTarget: target})
	assert.equal(seen.at(-1), 420, 'the drag clamps at max')
	el.props.onPointerUp({pointerId: 7, currentTarget: target})
	assert.equal(target.released, 7, 'the capture is released on pointer up')
})

test('splitter double-click resets via onReset', () => {
	let resets = 0
	const el = renderSplitter({onReset: () => { resets++ }})
	el.props.onDoubleClick()
	assert.equal(resets, 1)
})

test('the splitter carries no breakpoint of its own — the parent gates rendering', async () => {
	const splitter = await readFile(new URL('../src/PanelSplitter.tsx', import.meta.url), 'utf8')
	assert.ok(!splitter.includes('matchMedia'), 'no media query in the component')
	assert.ok(!splitter.includes('1101') && !splitter.includes('1100'), 'no breakpoint constant in the component')
	assert.match(splitter, /readStoredPanelWidth\(storageKey, minWidth, maxWidth\)/)
	assert.match(splitter, /clearStoredPanelWidth\(storageKey\)/)
	assert.match(splitter, /storePanelWidth\(storageKey, clamped\)/)
})

// --- static wiring --------------------------------------------------------
async function readSource(relativePath) {
	return readFile(new URL(relativePath, import.meta.url), 'utf8')
}
const mainTsx = await readSource('../src/main.tsx')
const widgetEntry = await readSource('../src/widget-entry.tsx')
const appTsx = await readSource('../src/App.tsx')
const topBar = await readSource('../src/TopBar.tsx')
const preferencesPanel = await readSource('../src/PreferencesPanel.tsx')
const setupPersonal = await readSource('../src/SetupPersonal.tsx')
const ticketDesk = await readSource('../src/TicketDesk.tsx')
const knowledge = await readSource('../src/Knowledge.tsx')
const operations = await readSource('../src/Operations.tsx')
const portal = await readSource('../src/CustomerPortal.tsx')
const designSystem = await readSource('../src/design-system.css')
const designTokens = await readSource('../src/design-tokens.css')

test('both app entries resolve the theme before first paint, from the right source', () => {
	assert.match(mainTsx, /import \{initTheme\} from '\.\/hqTypes'/)
	assert.match(mainTsx, /initTheme\(\)/)
	assert.match(widgetEntry, /import \{applyOsTheme\} from '\.\/hqTypes'/)
	assert.match(widgetEntry, /applyOsTheme\(\)/, 'the widget follows the visitor OS, never the agent preference')
	assert.match(appTsx, /useEffect\(\(\)=>\{initTheme\(\)\},\[portal\]\)/, 'switching console/portal re-resolves the theme source')
	assert.match(topBar, /void getAppearance\(\)\.catch\(\(\)=>\{\}\)/, 'the server wins on reconciliation at boot')
	assert.ok(!mainTsx.includes("from './theme'"), 'the checkpoint-1 theme module is gone')
})

test('both preference surfaces drive the one shared appearance value', () => {
	assert.match(preferencesPanel, /Dark applies to the whole workspace, including tickets, chat and the portal\./)
	assert.ok(!preferencesPanel.includes('Light side panels'), 'the deleted panel option is gone')
	assert.ok(!preferencesPanel.includes('Night darkens'), 'no Night copy survives')
	assert.match(setupPersonal, /import \{getAppearance,setAppearance\} from '\.\/hqTypes'/)
	assert.match(setupPersonal, /Applies immediately across the workspace\. You can also change it in Preferences\./)
	// A2-C-2: only the five editable fields are picked on load and sent on
	// save; server-owned agent_id / legacy theme are never sent back.
	assert.match(setupPersonal, /Pick only the editable fields/, 'workstation load picks editable fields only')
	assert.ok(!setupPersonal.includes('...r}'), 'no spread of the server record into state')
	assert.match(setupPersonal, /useState\(\{default_queue:/, 'workstation state holds only editable fields (no theme/agent_id)')
	assert.match(setupPersonal, /'PUT', \{group_id: groupId, default_queue: workstation\.default_queue/, 'save payload is the explicit editable field list')
	assert.match(setupPersonal, /<option value="auto">Auto<\/option>/, 'System is renamed Auto in both places')
})

test('TicketDesk wires one splitter per panel with persisted widths', () => {
	assert.match(ticketDesk, /usePanelWidth\('priyo:panel-queue',230,420\)/)
	assert.match(ticketDesk, /usePanelWidth\('priyo:panel-inspector',230,420\)/)
	assert.match(ticketDesk, /<PanelSplitter label="Resize ticket list" controlsId="desk-queue"/)
	assert.match(ticketDesk, /<PanelSplitter label="Resize details panel" controlsId="desk-inspector"/)
	assert.match(ticketDesk, /panelSide="left"/)
	assert.match(ticketDesk, /panelSide="right"/)
	assert.match(ticketDesk, /id="desk-queue"/)
	assert.match(ticketDesk, /id="desk-inspector"/)
	assert.match(ticketDesk, /layout==='split'&&!compact&&<PanelSplitter/, 'splitters render only where the panels are docked')
	assert.match(ticketDesk, /queueStored!==null\?\{width:queueEffective,flex:'none'\}/, 'no inline width until the first drag')
	assert.match(ticketDesk, /inspectorStored!==null\?\{width:inspectorEffective,flex:'none'\}/)
	assert.match(ticketDesk, /360/, 'the conversation floor is 360px')
	// The composer dock resize is untouched.
	assert.match(ticketDesk, /startComposerResize/)
	assert.match(ticketDesk, /composerResizeKeys/)
	assert.match(ticketDesk, /priyo:composer-height/)
})

test('Knowledge wires its list|reader splitter at the desktop gate', () => {
	assert.match(knowledge, /usePanelWidth\('priyo:panel-knowledge',260,520\)/)
	assert.match(knowledge, /<PanelSplitter label="Resize article list" controlsId="kb-list"/)
	assert.match(knowledge, /matchMedia\('\(min-width:1101px\)'\)/)
	assert.match(knowledge, /480/, 'the reader floor is 480px')
})

test('Operations wires its inspector splitter at the 901px gate', () => {
	assert.match(operations, /usePanelWidth\('priyo:panel-ops-inspector',300,560\)/)
	assert.match(operations, /<PanelSplitter label="Resize record details" controlsId="ops-inspector"/)
	assert.match(operations, /matchMedia\('\(min-width:901px\)'\)/)
	assert.match(operations, /480/, 'the record queue floor is 480px')
})

test('the portal wires its request-list splitter into the grid', () => {
	assert.match(portal, /usePanelWidth\('priyo:panel-portal',240,480\)/)
	assert.match(portal, /<PanelSplitter label="Resize request list" controlsId="portal-queue"/)
	assert.match(portal, /gridTemplateColumns:portalEffective\+'px 9px minmax\(0,1fr\)'/)
	assert.match(portal, /matchMedia\('\(min-width:1101px\)'\)/)
})

test('the splitter handle styling follows the spec, with no CSS breakpoint hide', () => {
	assert.match(designSystem, /\.cx-splitter\{[^}]*width:9px/)
	assert.match(designSystem, /\.cx-splitter::after\{[^}]*width:1px;background:var\(--cx-divider\)/)
	assert.match(designSystem, /color-mix\(in srgb,var\(--cx-color-primary\) 40%,transparent\)/, 'hover is a 3px primary band at 40%')
	assert.match(designSystem, /\.cx-splitter:focus-visible\{outline:2px solid var\(--cx-focus\);outline-offset:2px\}/)
	assert.match(designSystem, /\.splitter-dragging\{cursor:col-resize;user-select:none\}/)
	assert.ok(!designSystem.includes('@media(max-width:1100px){.cx-splitter{display:none}}'), 'the CSS hide is gone — parents gate rendering')
})

test('the generated tokens carry the dark remap under html[data-theme="dark"]', () => {
	assert.match(designTokens, /html\[data-theme="dark"\] \{/)
	assert.match(designTokens, /--cx-color-surface:#132a1e;/)
	assert.match(designTokens, /--cx-color-canvas:#0c1d14;/)
	assert.match(designTokens, /--cx-color-primary:#5cc394;/)
})

// --- token generator ------------------------------------------------------
test('token generator emits the dark block from DESIGN.md colors_dark:', () => {
	const dir = mkdtempSync(join(tmpdir(), 'priyo-darkgen-'))
	mkdirSync(join(dir, 'apps/workspace/src'), {recursive: true})
	const design = readFileSync(new URL('../../../DESIGN.md', import.meta.url), 'utf8')
	writeFileSync(join(dir, 'DESIGN.md'), design)
	const script = new URL('../../../scripts/design-tokens.mjs', import.meta.url).pathname
	execFileSync(process.execPath, [script, '--write'], {env: {...process.env, PRIYO_DESIGN_ROOT: dir}, stdio: 'pipe'})
	const emitted = readFileSync(join(dir, 'apps/workspace/src/design-tokens.css'), 'utf8')
	assert.match(emitted, /html\[data-theme="dark"\] \{/)
	assert.match(emitted, / --cx-color-surface:#132a1e;/)
	assert.match(emitted, / --cx-color-ink:#e9f4ec;/)
	execFileSync(process.execPath, [script, '--check'], {env: {...process.env, PRIYO_DESIGN_ROOT: dir}, stdio: 'pipe'})
	// A dark key with no light token fails loudly instead of emitting.
	const bad = mkdtempSync(join(tmpdir(), 'priyo-darkgen-bad-'))
	mkdirSync(join(bad, 'apps/workspace/src'), {recursive: true})
	const [head, dark] = design.split('colors_dark:')
	assert.ok(dark, 'DESIGN.md carries a colors_dark: section')
	const badDark = dark.replace('  rail: "#04160e"', '  nope: "#111111"')
	writeFileSync(join(bad, 'DESIGN.md'), head + 'colors_dark:' + badDark)
	assert.throws(() => execFileSync(process.execPath, [script, '--check'], {env: {...process.env, PRIYO_DESIGN_ROOT: bad}, stdio: 'pipe'}), /no light token: nope/)
})
