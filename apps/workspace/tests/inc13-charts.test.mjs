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

const math = await loadTs('../src/chartMath.ts')
const {
  trendAppend,
  seriesDelta,
  barPercent,
  donutSegments,
  linePoints,
  areaPath,
  formatWait,
  oldestWaitingMs,
  countByState,
  timeOfDay,
} = math

const charts = await read('../src/charts.tsx')
const reports = await read('../src/Reports.tsx')
const hqDashboard = await read('../src/HqDashboard.tsx')
const pulse = await read('../src/Pulse.tsx')
const desk = await read('../src/TicketDesk.tsx')
const chatPanel = await read('../src/LiveChatPanel.tsx')
const supportWidget = await read('../src/SupportWidget.tsx')
const visitorChat = await read('../src/VisitorChat.tsx')
const knowledge = await read('../src/Knowledge.tsx')
const operations = await read('../src/Operations.tsx')
const customers = await read('../src/Customers.tsx')
const css = await read('../src/design-system.css')
const widgetCss = await read('../src/widget.css')

const increment13Css = css.slice(css.indexOf('/* Increment 13'))
const increment13WidgetCss = widgetCss.slice(widgetCss.indexOf('/* Increment 13'))

test('trendAppend caps the session series and keeps the latest points', () => {
  const points = Array.from({length: 5}, (_, i) => ({at: i, values: {open: i}}))
  const capped = trendAppend(points, {at: 5, values: {open: 5}}, 5)
  assert.equal(capped.length, 5)
  assert.equal(capped[0].at, 1)
  assert.equal(capped[4].values.open, 5)
})

test('seriesDelta compares first and last polls, and is 0 with one point', () => {
  assert.equal(seriesDelta([{at: 1, values: {open: 4}}, {at: 2, values: {open: 6}}], 'open'), 2)
  assert.equal(seriesDelta([{at: 1, values: {open: 4}}], 'open'), 0)
  assert.equal(seriesDelta([], 'open'), 0)
})

test('barPercent scales to the max, clamps, and is 0 when there is no max', () => {
  assert.equal(barPercent(50, 100), 50)
  assert.equal(barPercent(150, 100), 100)
  assert.equal(barPercent(0, 0), 0)
  assert.equal(barPercent(5, 0), 0)
})

test('donutSegments fractions sum to 1 and offsets accumulate in order', () => {
  const segments = donutSegments([2, 1, 1])
  assert.equal(segments.reduce((sum, s) => sum + s.fraction, 0), 1)
  assert.equal(segments[0].offset, 0)
  assert.equal(segments[1].offset, 0.5)
  assert.equal(segments[2].offset, 0.75)
  assert.deepEqual(donutSegments([0, 0]).map((s) => s.fraction), [0, 0])
})

test('linePoints and areaPath scale into the box and are empty with no values', () => {
  assert.equal(linePoints([], 100, 50), '')
  assert.equal(areaPath([], 100, 50), '')
  const points = linePoints([0, 10], 100, 50)
  assert.match(points, /^0\.0,48\.0 100\.0,2\.0$/)
  assert.match(areaPath([0, 10], 100, 50), /^M0\.0,50 L0\.0,48\.0 L100\.0,2\.0 L100\.0,50 Z$/)
})

test('formatWait renders minutes, hours and days, and never a negative wait', () => {
  assert.equal(formatWait(0), 'just now')
  assert.equal(formatWait(12 * 60000), '12m')
  assert.equal(formatWait((3 * 60 + 20) * 60000), '3h 20m')
  assert.equal(formatWait((2 * 24 * 60 + 4 * 60) * 60000), '2d 4h')
  assert.equal(formatWait(-5), '—')
})

test('oldestWaitingMs skips closed tickets and returns null when none wait', () => {
  const now = Date.parse('2026-12-05T12:00:00Z')
  const tickets = [
    {created_at: '2026-12-05T10:00:00Z', state_type: 'closed'},
    {created_at: '2026-12-05T09:30:00Z', state_type: 'open'},
    {created_at: '2026-12-05T11:00:00Z', state_type: 'pending'},
  ]
  assert.equal(oldestWaitingMs(tickets, now), 2.5 * 3600000)
  assert.equal(oldestWaitingMs([{created_at: '2026-12-05T10:00:00Z', state_type: 'closed'}], now), null)
  assert.equal(oldestWaitingMs([{created_at: 'not-a-date', state_type: 'open'}], now), null)
})

test('countByState groups by state type and falls back to the state name', () => {
  assert.deepEqual(
    countByState([
      {state_type: 'open', state: 'Open'},
      {state_type: 'open', state: 'Open'},
      {state: 'Pending'},
    ]),
    {open: 2, Pending: 1},
  )
})

test('timeOfDay returns a short time for valid input and blank for bad input', () => {
  assert.match(timeOfDay('2026-12-05T09:30:00Z'), /^\d{1,2}:\d{2}/)
  assert.equal(timeOfDay('not-a-date'), '')
})

test('charts use token variables only: no literal hex in the new code or CSS', () => {
  const hex = /#[0-9a-fA-F]{3,6}\b/
  assert.ok(!hex.test(charts), 'charts.tsx must not contain literal colours')
  assert.ok(!hex.test(increment13Css), 'Increment 13 design-system.css must not contain literal colours')
  assert.ok(!hex.test(increment13WidgetCss), 'Increment 13 widget.css must not contain literal colours')
  assert.ok(!charts.includes('recharts') && !charts.includes('chart.js'), 'no charting dependency is introduced')
})

test('dashboard styles exist for live status, stat cards, charts and strips', () => {
  for (const selector of [
    '.live-pill', '.live-live', '.live-stale', '.stat-grid', '.stat-card',
    '.chart-grid', '.chart-card', '.chart-bars', '.chart-donut',
    '.queue-health', '.chat-presence', '.chat-waiting-pulse',
    '.knowledge-strip', '.ops-glance',
  ]) {
    assert.ok(increment13Css.includes(selector), `missing ${selector}`)
  }
  assert.ok(increment13Css.includes('@media(max-width:760px)'), 'phone layout rules exist')
  assert.ok(increment13Css.includes('@media(max-width:360px)'), '320px layout rules exist')
})

test('Reports polls live every 30 seconds, can pause, and labels the trend honestly', () => {
  // Consolidation: increment 24 rewrote Reports.tsx and formats the
  // constant with spaces (REFRESH_MS = 30000); the 30s refresh itself
  // is unchanged.
  assert.ok(/REFRESH_MS\s*=\s*30000/.test(reports), '30 second live refresh')
  assert.ok(reports.includes('Pause live updates') && reports.includes('Resume live updates'))
  assert.ok(reports.includes('<LiveStatus'), 'live indicator is rendered')
  assert.ok(reports.includes('<StatCard') && reports.includes('<AreaChart') && reports.includes('<DonutChart') && reports.includes('<BarList'))
  assert.ok(reports.includes('since the page opened'), 'session trend is labelled as session-only')
  // Consolidation: increment 24 implemented real daily-volume history
  // from the analytics endpoint, so the old "needs a daily-counts
  // endpoint" placeholder label is gone — the chart now labels itself
  // as real multi-day history, not the session trend.
  assert.ok(reports.includes('saved history, not just what happened since this page opened'), 'multi-day history is real, not faked')
  assert.ok(reports.includes('Sample workload · synthetic records'), 'sample labelling is kept in preview')
  assert.ok(reports.includes('Export CSV') && reports.includes('report-unavailable'), 'export and unavailable states are kept')
})

test('TicketDesk queue strip is computed from the loaded page, not invented', () => {
  assert.ok(desk.includes('queue-health'), 'queue strip is rendered')
  assert.ok(desk.includes('oldestWaitingMs(tickets'), 'oldest wait comes from loaded tickets')
  assert.ok(desk.includes('on this page'), 'strip is labelled as page-local')
})

test('LiveChatPanel shows presence, update time, waiting pulse and last messages', () => {
  assert.ok(chatPanel.includes('chat-presence'), 'presence pill exists')
  assert.ok(chatPanel.includes('chat-updated'), 'last socket update time is shown')
  assert.ok(chatPanel.includes('chat-waiting-pulse'), 'waiting count pulses when chats wait')
  assert.ok(chatPanel.includes('chat-last-message'), 'sessions preview their last message')
  assert.ok(chatPanel.includes('chat-sessions-bar'), 'sessions by state are shown')
})

test('SupportWidget uses a coin launcher with greeting pill and unread badge', () => {
  assert.ok(supportWidget.includes('widget-launcher-wrap'), 'launcher wrap exists')
  assert.ok(supportWidget.includes('widget-greeting'), 'greeting pill exists')
  assert.ok(supportWidget.includes('widget-unread'), 'unread badge exists')
  assert.ok(supportWidget.includes('widget-brand-mark'), 'branded header mark exists')
  assert.ok(supportWidget.includes('aria-label={settings.launcher}'), 'coin keeps an accessible label')
  assert.ok(supportWidget.includes('onAgentMessage'), 'agent messages can raise the unread badge')
})

test('VisitorChat has a welcome card, queue card, bubbles and Enter-to-send', () => {
  assert.ok(visitorChat.includes('widget-welcome'), 'welcome card exists')
  assert.ok(visitorChat.includes('widget-queue'), 'queue card exists')
  assert.ok(visitorChat.includes('widget-offline'), 'offline card exists')
  assert.ok(visitorChat.includes('widget-message-visitor') && visitorChat.includes('widget-message-agent'), 'bubbles split by sender')
  assert.ok(visitorChat.includes('widget-send'), 'circular send button exists')
  assert.ok(visitorChat.includes('t.enterHint'), 'Enter-to-send hint exists (widgetI18n)')
  assert.ok(visitorChat.includes('onSwitchMode'), 'visitor can switch to ticket or knowledge')
})

test('widget CSS carries the new launcher, bubbles and composer, and respects reduced motion', () => {
  for (const selector of [
    '.widget-launcher-wrap', '.widget-launcher{', '.widget-unread', '.widget-greeting',
    '.widget-brand-mark', '.widget-welcome', '.widget-queue', '.widget-typing',
    '.widget-message-visitor', '.widget-message-agent', '.widget-send',
  ]) {
    assert.ok(increment13WidgetCss.includes(selector), `missing ${selector}`)
  }
  assert.ok(increment13WidgetCss.includes('@media(prefers-reduced-motion:reduce)'), 'typing animation stops under reduced motion')
  assert.ok(increment13WidgetCss.includes('@media(max-width:480px)'), 'panel becomes a sheet on narrow screens')
})

test('Knowledge and Operations strips are computed from loaded rows', () => {
  assert.ok(knowledge.includes('knowledge-strip'), 'knowledge strip exists')
  assert.ok(knowledge.includes('loaded article'), 'published strip is labelled as loaded-only')
  assert.ok(operations.includes('ops-glance'), 'operations glance strip exists')
  assert.ok(operations.includes('loaded record'), 'operations strip is labelled as loaded-only')
})

test('Customers is deliberately left without charts: no aggregate source exists', () => {
  assert.ok(!customers.includes('charts') && !customers.includes('chartMath'), 'no chart is forced onto Customers')
  assert.ok(!customers.includes('AreaChart') && !customers.includes('DonutChart'))
})

test('redesign S4: StatCard shows a delta only with session history, and an all-zero spark reads as no activity', async () => {
  const charts = await read('../src/charts.tsx')
  assert.ok(charts.includes('hasHistory'), 'StatCard must gate the delta on recorded history')
  assert.ok(charts.includes('No activity yet'), 'an all-zero sparkline must read as no activity, not a flat trend')
  assert.ok(charts.includes('cx-display'), 'KPI numerals must use the display type')
})

test('D14 — BarList keys rows by a stable id, never by label alone', () => {
  // Two agents with unloaded names both render "Agent (name unavailable)";
  // keying by label made React drop a row on every Reports load.
  assert.ok(charts.includes('key={row.id ?? `${row.label}:${index}`}'), 'BarList must key by id with a label+index fallback')
  const barList = charts.slice(charts.indexOf('export function BarList'))
  assert.ok(!barList.includes('<li key={row.label}>'), 'no BarList row may be keyed by label alone')
  for (const [name, src] of [['Reports', reports], ['HqDashboard', hqDashboard], ['Pulse', pulse]]) {
    assert.ok(/id:\s*`agent-\$\{a\.agent_id\}`/.test(src), `${name} must pass a stable agent id to its Quality-recognition rows`)
  }
})

test('D14 — inspector micro-headings keep a readable word gap', () => {
  // The 12px section headings ("Conversation details") inherited -0.025em
  // tracking, shrinking the word gap to ~2px so the words read joined.
  // Dark round: the heading colour is the body token now (the old
  // literal #355340 was swept — it would be unreadable on dark).
  assert.ok(css.includes('.desk-shell h3{letter-spacing:0}'), 'h3 must not carry negative tracking')
  assert.ok(css.includes('.desk-ticket-properties h3,.desk-related-tools h3{font-size:12px;color:var(--cx-color-body);margin-bottom:15px;word-spacing:.12em}'), 'inspector micro-headings widen the word gap')
  assert.ok(css.includes('.customer-contact-details h3{font-size:12px;margin:0 0 1px;color:var(--cx-ink);word-spacing:.12em}'), 'contact-details heading widens the word gap too')
})
