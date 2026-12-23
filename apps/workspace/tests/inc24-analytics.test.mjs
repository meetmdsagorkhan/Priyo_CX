// Increment 24 — node tests for the Reports / analytics helpers and
// catalogues. Pure functions and data only; nothing here calls the
// bridge. The chat catalogue assertions cover the supplement work:
// the live-chat widget, its endpoint and the visitor rating prompt.

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import ts from 'typescript'

const source = await readFile(new URL('../src/analyticsHelpers.ts', import.meta.url), 'utf8')
const js = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText
const helpers = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
const {
  formatMinutes, percentile, minutesSummary, responseBucket, lastDays,
  csvCell, toCsv, groupRows, WIDGETS, DASHBOARDS, STATIC_REPORTS,
  REPORT_SCHEDULE_CADENCES, loadMyDashboard, RESPONSE_BUCKET_LABELS,
} = helpers

test('formatMinutes renders short human durations', () => {
  assert.equal(formatMinutes(0), '0m')
  assert.equal(formatMinutes(45), '45m')
  assert.equal(formatMinutes(90), '1h 30m')
  assert.equal(formatMinutes(60), '1h')
  assert.equal(formatMinutes(1500), '1d 1h')
  assert.equal(formatMinutes(null), '—')
  assert.equal(formatMinutes(-5), '—')
  assert.equal(formatMinutes(Number.NaN), '—')
})

test('percentile interpolates on the sorted list and returns null when empty', () => {
  assert.equal(percentile([], 50), null)
  assert.equal(percentile([7], 50), 7)
  assert.equal(percentile([2, 5, 60], 50), 5)
  assert.equal(percentile([2, 5, 60], 90), 49)
  assert.equal(percentile([0, 25], 90), 22.5)
})

test('minutesSummary averages, medians and p90s a sample', () => {
  assert.deepEqual(minutesSummary([]), { count: 0, average: null, median: null, p90: null })
  assert.deepEqual(minutesSummary([5, 2, 60]), { count: 3, average: 22.3, median: 5, p90: 49 })
})

test('responseBucket puts minutes in the right bucket', () => {
  assert.equal(responseBucket(0), 'under_1h')
  assert.equal(responseBucket(59), 'under_1h')
  assert.equal(responseBucket(60), '1_to_4h')
  assert.equal(responseBucket(239), '1_to_4h')
  assert.equal(responseBucket(240), '4_to_24h')
  assert.equal(responseBucket(1439), '4_to_24h')
  assert.equal(responseBucket(1440), 'over_24h')
  assert.equal(Object.keys(RESPONSE_BUCKET_LABELS).length, 4)
})

test('lastDays returns the requested number of UTC dates ending today', () => {
  const days = lastDays(7)
  assert.equal(days.length, 7)
  assert.equal(days[6], new Date().toISOString().slice(0, 10))
  assert.equal(lastDays(1).length, 1)
  for (const day of days) assert.match(day, /^\d{4}-\d{2}-\d{2}$/)
})

test('csvCell quotes, doubles quotes and defuses formulas', () => {
  assert.equal(csvCell('plain'), '"plain"')
  assert.equal(csvCell('say "hi"'), '"say ""hi"""')
  assert.equal(csvCell('=2+2'), '"\'=2+2"')
  assert.equal(csvCell('@mention'), '"\'@mention"')
  assert.equal(csvCell(42), '"42"')
})

test('toCsv joins rows with commas and newlines', () => {
  assert.equal(toCsv([['a', 'b'], ['c', 'd']]), '"a","b"\n"c","d"')
  assert.equal(toCsv([]), '')
})

test('groupRows counts, sorts by count and labels blanks as Not set', () => {
  const rows = groupRows(
    [{ group: 'A' }, { group: 'B' }, { group: 'A' }, { group: '' }, { group: null }],
    'group',
  )
  assert.deepEqual(rows, [
    { key: 'A', count: 2 },
    { key: 'Not set', count: 2 },
    { key: 'B', count: 1 },
  ])
})

test('the widget library holds 15 widgets, including the live-chat KPIs widget', () => {
  assert.equal(WIDGETS.length, 15)
  const ids = new Set(WIDGETS.map((widget) => widget.id))
  assert.equal(ids.size, WIDGETS.length, 'widget ids must be unique')
  const chat = WIDGETS.find((widget) => widget.id === 'chat-kpis')
  assert.ok(chat, 'chat-kpis widget exists')
  assert.equal(chat.source, '/desk/reports/chat')
  for (const widget of WIDGETS) {
    assert.ok(widget.title.length > 0, `widget ${widget.id} has a title`)
    assert.ok(widget.source.startsWith('/'), `widget ${widget.id} points at a live endpoint`)
  }
})

test('ten prebuilt dashboards, and every dashboard widget exists in the library', () => {
  assert.equal(DASHBOARDS.length, 10)
  const ids = new Set(DASHBOARDS.map((dashboard) => dashboard.id))
  assert.equal(ids.size, 10, 'dashboard ids must be unique')
  const known = new Set(WIDGETS.map((widget) => widget.id))
  for (const dashboard of DASHBOARDS) {
    assert.ok(dashboard.widgets.length > 0, `dashboard ${dashboard.id} is not empty`)
    for (const widgetId of dashboard.widgets) {
      assert.ok(known.has(widgetId), `dashboard ${dashboard.id} references unknown widget ${widgetId}`)
    }
  }
  const openNow = DASHBOARDS.find((dashboard) => dashboard.id === 'open-now')
  assert.ok(openNow.widgets.includes('chat-kpis'), 'the open-now dashboard shows live-chat KPIs')
})

test('nine static reports in the audited order', () => {
  assert.deepEqual(
    STATIC_REPORTS.map((report) => report.id),
    ['agent-availability', 'agent-performance', 'incoming-threads', 'lifecycle', 'reopened', 'resolution-time', 'response-time', 'sla-tickets', 'ticket-stages'],
  )
  for (const report of STATIC_REPORTS) {
    assert.ok(report.source.startsWith('/desk/'), `report ${report.id} points at a live endpoint`)
  }
})

test('every report and widget source is a real bridge GET route', async () => {
  // Regression: Agent availability once called /desk/capacity/workload,
  // which the bridge never served (404); the route is under /desk/workforce.
  const { readdir } = await import('node:fs/promises')
  const dir = new URL('../../../services/bridge/priyo_bridge/', import.meta.url)
  const routes = new Set()
  for (const name of (await readdir(dir)).filter((n) => n.endsWith('.py'))) {
    const py = await readFile(new URL(name, dir), 'utf8')
    const prefix = (py.match(/router\s*=\s*APIRouter\(\s*prefix=['"]([^'"]+)['"]/) || [null, ''])[1]
    for (const match of py.matchAll(/@router\.get\(\s*['"]([^'"]*)['"]/g)) routes.add(prefix + match[1])
  }
  for (const item of [...STATIC_REPORTS, ...WIDGETS]) {
    assert.ok(routes.has('/cx' + item.source), `${item.id} source ${item.source} has no bridge GET route`)
  }
  const page = await readFile(new URL('../src/StaticReports.tsx', import.meta.url), 'utf8')
  assert.ok(!page.includes('/desk/capacity/'), 'StaticReports must not call the non-existent /desk/capacity routes')
})

test('report schedules support daily, weekly and monthly cadences', () => {
  assert.deepEqual([...REPORT_SCHEDULE_CADENCES], ['daily', 'weekly', 'monthly'])
})

test('the custom dashboard falls back to a safe default when nothing is stored', () => {
  // node has no localStorage; the helper must catch and return the default.
  assert.deepEqual(loadMyDashboard(), ['stat-cards', 'daily-volume', 'queue-kpis'])
})

test('the dashboard gallery renders the live-chat widget', async () => {
  const dashboards = await readFile(new URL('../src/Dashboards.tsx', import.meta.url), 'utf8')
  assert.match(dashboards, /id === 'chat-kpis'/)
  assert.match(dashboards, /\/desk\/reports\/chat\?days=30/)
  assert.match(dashboards, /Live chat KPIs/)
})

test('the deep dive has a live-chat section with volume, ratings and feedback', async () => {
  const deepDive = await readFile(new URL('../src/DeepDive.tsx', import.meta.url), 'utf8')
  assert.match(deepDive, /Live chat/)
  assert.match(deepDive, /Chat volume/)
  assert.match(deepDive, /Visitor ratings/)
  assert.match(deepDive, /Recent chat feedback/)
  assert.match(deepDive, /\/desk\/reports\/chat\?days=/)
})

test('the live pulse shows waiting and missed chats today', async () => {
  const pulse = await readFile(new URL('../src/Pulse.tsx', import.meta.url), 'utf8')
  assert.match(pulse, /\/desk\/reports\/chat\?days=1/)
  assert.match(pulse, /Chats waiting now/)
  assert.match(pulse, /Chats missed today/)
})

test('the visitor chat captures the closed session id and posts a rating', async () => {
  const visitor = await readFile(new URL('../src/VisitorChat.tsx', import.meta.url), 'utf8')
  assert.match(visitor, /chat_session_closed/)
  assert.match(visitor, /setClosedSession\(session\.current\)/)
  assert.match(visitor, /\/priyo\/cx\/desk\/reports\/chat\/ratings/)
  assert.match(visitor, /How was this chat\?/)
  assert.match(visitor, /Thank you — your rating has been recorded\./)
})

test('the bridge exposes the chat aggregate and the rating endpoint', async () => {
  const bridge = await readFile(new URL('../../../services/bridge/priyo_bridge/reports_analytics.py', import.meta.url), 'utf8')
  assert.match(bridge, /@router\.get\('\/reports\/chat'\)/)
  assert.match(bridge, /@router\.post\('\/reports\/chat\/ratings'/)
  assert.match(bridge, /CHAT_RATING_KIND = 'chat_ratings'/)
  assert.match(bridge, /native-per-model-search/)
  assert.match(bridge, /native-global-search/)
  assert.match(bridge, /no sync step/)
})
