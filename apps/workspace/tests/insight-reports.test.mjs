import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

const source = await readFile(new URL('../src/insightReports.ts', import.meta.url), 'utf8')
const js = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022}}).outputText
const m = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))

const row = {key: 'channel:1', name: '=Shop', tickets: 3, open: 1, closed: 2, avg_first_response_hours: 1.5, avg_resolution_hours: null,
  csat_responses: 1, csat_average: 4, channel: 'API channel', group_name: 'Billing'}

test('inbox and team CSV: right first columns, formula-looking names defused', () => {
  const inbox = m.groupCsv([row], 'inboxes').split('\r\n')
  assert.equal(inbox[0].split(',')[0], '"Inbox"')
  assert.equal(inbox[1], `"'=Shop","API channel","3","1","2","1.5","","1","4"`)
  assert.ok(m.groupCsv([row], 'teams').split('\r\n')[1].includes('"Billing"'))
})

test('satisfaction CSV lists departments, agents and channels; stars never divide by zero', () => {
  const report = {by_department: [{key: 1, name: 'Support', responses: 2, average: 4.5, satisfied_percent: 100}],
    by_agent: [{key: null, name: 'Nobody', responses: 2, average: 4.5, satisfied_percent: 100}], by_channel: []}
  const lines = m.satisfactionCsv(report).split('\r\n')
  assert.equal(lines.length, 3)
  assert.equal(lines[2], '"Agent","Nobody","2","4.5","100"')
  assert.deepEqual(m.distributionShares({'1': 0, '2': 0, '3': 0, '4': 0, '5': 0}).map(d => d.share), [0, 0, 0, 0, 0])
  assert.deepEqual(m.distributionShares({'1': 1, '2': 0, '3': 0, '4': 1, '5': 2}).map(d => [d.star, d.share]), [[5, 50], [4, 25], [3, 0], [2, 0], [1, 25]])
  assert.equal(m.ratingText(null), '—')
  assert.equal(m.ratingText(3.666), '3.7 / 5')
  assert.equal(m.percentText(66.7), '67%')
})
