/* Supervisor UI fix (D9/D10/D11/D20/D22): frontend tests. Pure
 * helpers from hqTypes.ts plus static wiring checks on the reworked
 * TSX and CSS: no DOM, no network. */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import ts from 'typescript'

// hqTypes.ts imports the api helper from types.ts, so both files are
// transpiled into a temp dir and imported as real files (a data: URL
// import cannot resolve the relative './types' specifier).
async function loadHqTypes() {
  const dir = mkdtempSync(join(tmpdir(), 'priyo-hqtypes-'))
  for (const name of ['datetime', 'types', 'hqTypes']) {
    const src = await readFile(new URL(`../src/${name}.ts`, import.meta.url), 'utf8')
    let js = ts.transpileModule(src, {
      compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
    }).outputText
    // Node ESM needs the extension on a relative specifier.
    js = js.replaceAll(`from './types'`, `from './types.mjs'`).replaceAll(`from "./types"`, `from "./types.mjs"`).replaceAll(`from './datetime'`, `from './datetime.mjs'`).replaceAll(`from "./datetime"`, `from "./datetime.mjs"`)
    writeFileSync(join(dir, name + '.mjs'), js)
  }
  return import(join(dir, 'hqTypes.mjs'))
}

const {
  statDeltaText,
  agentDisplayName,
  agentLoadStatus,
  teamLoadRows,
  dailyVolumeSeries,
  splitBuckets,
} = await loadHqTypes()

const charts = await readFile(new URL('../src/charts.tsx', import.meta.url), 'utf8')
const reports = await readFile(new URL('../src/Reports.tsx', import.meta.url), 'utf8')
const hq = await readFile(new URL('../src/HqDashboard.tsx', import.meta.url), 'utf8')
const queues = await readFile(new URL('../src/TicketQueues.tsx', import.meta.url), 'utf8')
const pulse = await readFile(new URL('../src/Pulse.tsx', import.meta.url), 'utf8')
const css = await readFile(new URL('../src/ui-fix-supervisor.css', import.meta.url), 'utf8')

// D22 (redesign spec S4) — the delta line says what it measures: the
// change since this page was opened, in plain language.
test('statDeltaText says "no change since you opened this page" for a zero change', () => {
  assert.equal(statDeltaText(0), 'No change since you opened this page')
  assert.equal(statDeltaText(3), '+3 since you opened this page')
  assert.equal(statDeltaText(-2), '-2 since you opened this page')
  assert.equal(statDeltaText(0).includes('No change'), true)
})

// D11 — agent ids resolve to real names, never a raw "Agent #N".
test('agentDisplayName resolves ids to names, with Unassigned for owner 1', () => {
  assert.equal(agentDisplayName(1, {}), 'Unassigned')
  assert.equal(agentDisplayName(3, { 3: 'Nadia Rahman' }), 'Nadia Rahman')
  assert.equal(agentDisplayName(7, {}), 'Agent (name unavailable)')
  assert.equal(agentDisplayName(7, {}).includes('#'), false)
})

test('agentLoadStatus names the load honestly, including leave and caps', () => {
  assert.equal(agentLoadStatus(0, null, false, false), 'Free')
  assert.equal(agentLoadStatus(2, null, false, false), 'No cap set')
  assert.equal(agentLoadStatus(2, 2, false, false), 'At cap')
  assert.equal(agentLoadStatus(1, 2, false, false), 'No cap set')
  assert.equal(agentLoadStatus(5, 3, false, true), 'Over capacity')
  assert.equal(agentLoadStatus(0, 3, true, false), 'On leave')
})

const NOW = Date.parse('2026-12-05T18:30:00.000Z')
const TICKETS = [
  { owner_id: 3, owner: 'Nadia Rahman', created_at: '2026-12-05T17:46:32.000Z' },
  { owner_id: 1, owner: 'Unassigned', created_at: '2026-12-05T17:41:32.000Z' },
  { owner_id: 3, owner: 'Nadia Rahman', created_at: '2026-12-05T17:36:32.000Z' },
  { owner_id: 7, owner: 'Rafi Ahmed', created_at: '2026-12-05T17:31:32.000Z' },
]

test('teamLoadRows answers who is loaded, with names from the tickets and oldest waiting per agent', () => {
  const rows = teamLoadRows({ 1: 1, 3: 2, 7: 1 }, TICKETS, {}, null, NOW)
  assert.deepEqual(rows.map((r) => r.name), ['Unassigned', 'Nadia Rahman', 'Rafi Ahmed'])
  assert.deepEqual(rows.map((r) => r.open), [1, 2, 1])
  // Nadia's oldest ticket was created 17:36:32, 53m28s before NOW.
  assert.equal(rows[1].oldestWaitingMs, NOW - Date.parse('2026-12-05T17:36:32.000Z'))
  assert.equal(rows[1].status, 'No cap set')
})

test('teamLoadRows merges capacity profiles and falls back to a readable label for unknown owners', () => {
  const rows = teamLoadRows(
    { 3: 2, 9: 1 },
    TICKETS.filter((t) => t.owner_id === 3),
    {},
    [{ agent_id: 3, open_tickets: 2, max_open_tickets: 2, overloaded: false, on_leave: false, available_for_routing: false }],
    NOW,
  )
  assert.equal(rows.find((r) => r.agentId === 3)?.status, 'At cap')
  assert.equal(rows.find((r) => r.agentId === 3)?.cap, 2)
  assert.equal(rows.find((r) => r.agentId === 9)?.name, 'Agent (name unavailable)')
  assert.equal(rows.find((r) => r.agentId === 9)?.oldestWaitingMs, null)
})

// D9 — the volume chart is seeded from the real daily history.
test('dailyVolumeSeries maps the analytics daily rows to chart series', () => {
  assert.equal(dailyVolumeSeries([]), null)
  const series = dailyVolumeSeries([
    { date: '2026-12-04', created: 0, closed: 0 },
    { date: '2026-12-05', created: 6, closed: 0 },
  ])
  assert.deepEqual(series?.labels, ['2026-12-04', '2026-12-05'])
  assert.deepEqual(series?.created, [0, 6])
  assert.deepEqual(series?.closed, [0, 0])
})

// D11 — empty due-date buckets collapse instead of rendering five
// boxes that mostly say "Nothing here".
test('splitBuckets keeps non-empty buckets in order and lists the empty ones', () => {
  const { shown, empty } = splitBuckets({
    overdue: [],
    due_within_1h: [],
    due_within_6h: [],
    due_later: [],
    no_due_date: [{ id: 1 }],
  })
  assert.deepEqual(shown, ['no_due_date'])
  assert.deepEqual(empty, ['overdue', 'due_within_1h', 'due_within_6h', 'due_later'])
})

test('D22: no supervisor screen still renders the old truncated "No change since opened" as a card line', () => {
  // The old truncated wording is quoted in code comments that explain the change;
  // what matters is that no rendered delta line still says it.
  assert.equal(charts.includes("'No change since opened'"), false)
  for (const [name, text] of [['reports', reports], ['hq', hq]]) {
    assert.equal(text.includes('No change since opened'), false, name)
  }
  assert.equal(charts.includes('No change since you opened this page'), true)
})

test('D9: HQ and Reports draw the trend from 30-day history, never an empty live chart', () => {
  for (const [name, text] of [['reports', reports], ['hq', hq]]) {
    assert.equal(text.includes('Queue trend — live'), false, name)
    assert.equal(text.includes('Collecting live points'), false, name)
    assert.equal(text.includes('Ticket volume — last 30 days'), true, name)
    assert.equal(text.includes('dailyVolumeSeries'), true, name)
    assert.equal(text.includes('Queue right now'), true, name)
  }
})

test('D10: Reports queue-health row uses the same StatCard shape as the headline row', () => {
  assert.equal(reports.includes('aria-label="Queue health now"'), true)
  assert.equal(reports.includes('label="Overdue"'), true)
  assert.equal(reports.includes('label="Due today"'), true)
  assert.equal(reports.includes('label="On hold"'), true)
  assert.equal(reports.includes('label="Unassigned due within the hour"'), true)
  assert.equal(reports.includes('Counted at'), true)
  assert.equal(reports.includes('href="#tickets?view=pending"'), true)
  assert.equal(reports.includes('className="analytics-kpis"'), false)
})

test('D11: the team queue leads with per-agent load and collapses empty buckets', () => {
  assert.equal(queues.includes('Who is carrying the queue'), true)
  assert.equal(queues.includes('What is stuck'), true)
  assert.equal(queues.includes('teamLoadRows'), true)
  assert.equal(queues.includes('hideEmpty'), true)
  assert.equal(queues.includes('Open by agent:'), false)
  assert.equal(queues.includes('Agent #${agent}'), false)
})

test('D11: no supervisor screen renders a raw "Agent #" label', () => {
  for (const [name, text] of [['reports', reports], ['hq', hq], ['queues', queues], ['pulse', pulse]]) {
    assert.equal(text.includes('Agent #${'), false, name)
  }
  assert.equal(reports.includes('agentDisplayName'), true)
  assert.equal(hq.includes('agentDisplayName'), true)
  assert.equal(pulse.includes('agentDisplayName'), true)
})

test('D20: the donut CSS fills the card and uses approved tokens only', () => {
  assert.equal(css.includes('.chart-donut-wrap'), true)
  assert.equal(css.includes('grid-template-columns: auto minmax(0, 1fr)'), true)
  assert.equal(css.includes('repeat(auto-fill, minmax(170px, 1fr))'), true)
  const hex = css.match(/#[0-9a-fA-F]{3,8}\b/g)
  assert.equal(hex, null)
  for (const token of [...css.matchAll(/var\((--[a-z0-9-]+)/g)].map((m) => m[1])) {
    assert.ok(token.startsWith('--cx-'), token)
  }
})
