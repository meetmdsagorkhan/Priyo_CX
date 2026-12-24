// UI, UX and performance round (14 Dec 2026): lazy section loading,
// decluttered top bar, command palette, J/K queue navigation, and no
// internal development notes in user-facing copy.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile, readdir} from 'node:fs/promises'
import ts from 'typescript'

const read = name => readFile(new URL(`../src/${name}`, import.meta.url), 'utf8')

async function loadPalette() {
  const src = await read('commandPalette.ts')
  const js = ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}

const MODULES = [
  {key: 'tickets', label: 'Tickets', hint: 'The unified inbox', href: '#tickets'},
  {key: 'contracts', label: 'Contracts', hint: 'Support plans and renewal dates', href: '#contracts'},
  {key: 'setup', label: 'Setup', hint: 'Organisation, people, data and privacy', href: '#setup'},
]
const ADD = [{key: 'ticket', label: 'New ticket', hint: 'Open a ticket for a customer', href: '#tickets/new'}]

test('command palette: every word must match, label matches rank first, empty lists all', async () => {
  const {allCommands, matchCommands} = await loadPalette()
  const all = allCommands(MODULES, ADD)
  assert.equal(all.length, 4)
  assert.deepEqual(all.map(c => c.group), ['Go to', 'Go to', 'Go to', 'Create'])
  assert.equal(matchCommands(all, '').length, 4)
  assert.deepEqual(matchCommands(all, 'new tic').map(c => c.href), ['#tickets/new'])
  assert.deepEqual(matchCommands(all, 'renewal').map(c => c.label), ['Contracts'])
  assert.equal(matchCommands(all, 'tick')[0].label, 'Tickets')
  assert.deepEqual(matchCommands(all, 'zzz'), [])
})

test('command palette: arrow keys wrap, and typing targets are left alone', async () => {
  const {stepIndex, isTypingTarget} = await loadPalette()
  assert.equal(stepIndex(-1, 3, 'ArrowDown'), 0)
  assert.equal(stepIndex(2, 3, 'ArrowDown'), 0)
  assert.equal(stepIndex(0, 3, 'ArrowUp'), 2)
  assert.equal(stepIndex(0, 0, 'ArrowDown'), -1)
  assert.equal(isTypingTarget({tagName: 'INPUT'}), true)
  assert.equal(isTypingTarget({tagName: 'SELECT'}), true)
  assert.equal(isTypingTarget({tagName: 'DIV', isContentEditable: true}), true)
  assert.equal(isTypingTarget({tagName: 'BUTTON'}), false)
  assert.equal(isTypingTarget(null), false)
})

test('J/K queue movement stops at the ends and starts from the top or bottom', async () => {
  const {queueStep} = await loadPalette()
  assert.equal(queueStep([4, 7, 9], null, 'j'), 4)
  assert.equal(queueStep([4, 7, 9], null, 'k'), 9)
  assert.equal(queueStep([4, 7, 9], 4, 'j'), 7)
  assert.equal(queueStep([4, 7, 9], 7, 'k'), 4)
  assert.equal(queueStep([4, 7, 9], 9, 'j'), null)
  assert.equal(queueStep([4, 7, 9], 4, 'k'), null)
  assert.equal(queueStep([], null, 'j'), null)
  assert.equal(queueStep([4, 7], 99, 'j'), 4, 'a selection that left the page restarts from the top')
})

test('palette and shortcuts are wired', async () => {
  const [search, topBar, desk] = await Promise.all([read('GlobalSearch.tsx'), read('TopBar.tsx'), read('TicketDesk.tsx')])
  assert.ok(search.includes('allCommands(LAUNCHER_MODULES,QUICK_ADD_ACTIONS)'), 'palette commands not built from the module list')
  assert.ok(search.includes('onKeyDown={arrowKeys}'), 'palette has no arrow-key movement')
  assert.ok(topBar.includes("(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'"), 'Ctrl/Cmd+K not bound')
  assert.ok(topBar.includes('aria-keyshortcuts="Control+K Meta+K /"'), 'shortcut not announced to assistive tech')
  assert.ok(desk.includes('queueStep(queueIdsRef.current,cur,key)'), 'J/K not wired to the queue')
  assert.ok(desk.includes('isTypingTarget('), 'J/K would fire while typing a reply')
})

test('performance: sections are lazy chunks behind Suspense; the desk is prefetched', async () => {
  const app = await read('App.tsx')
  for (const name of ['TicketDesk', 'Customers', 'Knowledge', 'Reports', 'SetupHome', 'Operations', 'CustomerPortal', 'Marketplace']) {
    assert.ok(!app.includes(`import ${name} from './${name}'`), `${name} is still in the entry bundle`)
  }
  assert.ok(app.includes("const loadTicketDesk=()=>import('./TicketDesk')"))
  assert.ok(app.includes("const Reports=lazy(()=>import('./Reports'))"))
  assert.ok(app.includes('<Suspense fallback={<SectionLoading/>}>'), 'no loading state while a section chunk downloads')
  assert.ok(app.includes('void loadTicketDesk()'), 'ticket desk is not prefetched at sign-in')
  // Component-owned CSS is imported by the shell first so the cascade order did not change with code splitting.
  assert.ok(app.indexOf("import './zoho-inc28.css'") < app.indexOf("import './design-system.css'"))
})

test('top bar: only everyday modules in the bar; the rest stay in More', async () => {
  const [topBar, css] = await Promise.all([read('TopBar.tsx'), read('ui-topnav.css')])
  assert.ok(css.includes('.topnav-link.topnav-secondary{display:none}'))
  assert.ok(topBar.includes('items.filter(item=>!item.secondary)'), 'bar renders primary modules only, so it never shifts')
  for (const key of ['hq', 'feeds', 'contracts', 'social', 'activities', 'marketplace', 'action-items']) {
    assert.match(topBar, new RegExp(`key:'${key}'[^\\n]*secondary:true`), `${key} should be a More-menu module`)
  }
  assert.ok(topBar.indexOf("key:'operations'") < topBar.indexOf("key:'setup'"), 'Setup should come last')
})

test('no build numbers, competitor notes or audit jargon in user-facing copy', async () => {
  const dir = new URL('../src/', import.meta.url)
  const files = (await readdir(dir)).filter(f => /\.(tsx|ts)$/.test(f))
  const banned = /(['">`])[^'"`<>\n]*\b(inc-\d+|Zoho|agreed trim|ahead of|opened in the audit|Named in the audit)\b[^'"`<>\n]*\1/
  const offenders = []
  for (const f of files) {
    // Drop block comments first; developer notes in comments are fine.
    const text = (await readFile(new URL(f, dir), 'utf8')).replace(/\/\*[\s\S]*?\*\//g, m => m.replace(/[^\n]/g, ' '))
    const lines = text.split('\n')
    lines.forEach((line, i) => {
      const code = line.trim()
      if (code.startsWith('//') || code.startsWith('*') || code.startsWith('/*') || code.startsWith('import ')) return
      if (banned.test(line)) offenders.push(`${f}:${i + 1}`)
    })
  }
  assert.deepEqual(offenders, [])
})
