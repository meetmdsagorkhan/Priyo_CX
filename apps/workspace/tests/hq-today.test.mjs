import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'
import {inlineDatetime} from './load-module.mjs'

const source = await inlineDatetime(await readFile(new URL('../src/hqToday.ts', import.meta.url), 'utf8'))
const js = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
const m = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
const now = new Date('2026-12-22T09:30:00Z')  // 15:30 in Asia/Dhaka
const at = (d, h) => new Date(Date.UTC(2026, 11, d, h - 6, 5)).toISOString()  // h = Dhaka hour

test("today's tickets by status: only today, in workflow order, as words", () => {
  const rows = [{state: 'closed', created_at: at(22, 9)}, {state: 'new', created_at: at(22, 10)}, {state: 'new', created_at: at(22, 14)},
                {state: 'pending reminder', created_at: at(22, 11)}, {state: 'open', created_at: at(21, 23)}, {state: 'open', created_at: null}]
  assert.deepEqual(m.todayByStatus(rows, now).map(r => [r.label, r.value]), [['New', 2], ['Pending reminder', 1], ['Closed', 1]])
})

test("today's tickets by hour: midnight to the current hour", () => {
  const hourly = m.todayByHour([{state: 'new', created_at: at(22, 9)}, {state: 'new', created_at: at(22, 9)}, {state: 'new', created_at: at(21, 9)}], now)
  assert.equal(hourly.labels.length, 16)
  assert.equal(hourly.labels[9], '09:00')
  assert.equal(hourly.values[9], 2)
  assert.equal(hourly.values.reduce((a, b) => a + b, 0), 2)
})

test('durations read like a person would say them', () => {
  assert.equal(m.duration(null), '—')
  assert.equal(m.duration(45), '45 min')
  assert.equal(m.duration(120), '2 h')
  assert.equal(m.duration(200), '3 h 20 min')
  assert.equal(m.duration(3120), '2 d 4 h')
})

test('SLA met share counts only decided clocks', () => {
  assert.equal(m.metPercent({met: 3, breached: 1, waiting: 9}), 75)
  assert.equal(m.metPercent({waiting: 2}), null)
})

test('the dashboard never shows developer notes, and contracts keep their linked ticket when edited', async () => {
  const hq = await readFile(new URL('../src/HqDashboard.tsx', import.meta.url), 'utf8')
  assert.ok(!hq.includes('Not built yet'))
  const contracts = await readFile(new URL('../src/Contracts.tsx', import.meta.url), 'utf8')
  assert.ok(contracts.includes('const linkedTicketId=async'))
  assert.ok(!contracts.includes('setTicketId(contract.ticket_id?String(contract.ticket_id)'))
  // the number lookup runs inside try, so a wrong number shows an error instead of a stuck "Saving…"
  assert.ok(contracts.indexOf('const shared=') > contracts.indexOf('try{', contracts.indexOf('const linkedTicketId')))
})
