// Final fix R1: frontend CSV writers neutralise on the first
// non-whitespace trigger character (= + - @ and full-width ＝＋－＠),
// so ' =2+5' / '\n=2+5' cannot smuggle a formula past the cell helpers.
// Real numbers stay numbers in every writer.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

async function load(file, from, to) {
  const source = await readFile(new URL('../src/' + file, import.meta.url), 'utf8')
  const body = from ? source.slice(source.indexOf(from), to ? source.indexOf(to) : undefined) : source
  const js = ts.transpileModule(body, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}

const analytics = await load('analyticsHelpers.ts')
const insight = await load('insightReports.ts')
const label = await load('LabelReport.tsx', 'export function hoursText', 'export default function')
// Reports.tsx csvCell is module-private; extract just that function.
const reportsSource = await readFile(new URL('../src/Reports.tsx', import.meta.url), 'utf8')
const csvCellLine = reportsSource.split('\n').find(l => l.startsWith('function csvCell'))
assert.ok(csvCellLine, 'Reports.tsx csvCell not found')
const reports = await import('data:text/javascript;base64,' + Buffer.from(
  ts.transpileModule(csvCellLine + '\nexport {csvCell}', {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
).toString('base64'))

const PAYLOADS = [' =2+5', '\n=2+5', '\r=2+5', '\t=2+5', '  +2+5', ' -2+5',
  ' @SUM(A1)', '＝2+5', '＋2+5', '－2+5', '＠SUM(A1)', ' ＝2+5', '\n＠SUM(A1)']

test('R1 analyticsHelpers csvCell/toCsv: whitespace + full-width inert, numbers untouched', () => {
  for (const raw of PAYLOADS) assert.equal(analytics.csvCell(raw), `"'${raw}"`, JSON.stringify(raw))
  assert.equal(analytics.csvCell(' hello'), '" hello"')
  assert.equal(analytics.csvCell(-5), '"-5"')
  assert.equal(analytics.csvCell(42), '"42"')
  assert.equal(analytics.toCsv([[' =2+5', -5]]), `"' =2+5","-5"`)
})

test('R1 Reports csvCell: whitespace + full-width inert, numbers untouched', () => {
  for (const raw of PAYLOADS) assert.equal(reports.csvCell(raw), `"'${raw}"`, JSON.stringify(raw))
  assert.equal(reports.csvCell(' hello'), '" hello"')
  assert.equal(reports.csvCell(-5), '"-5"')
})

test('R1 insightReports group/satisfaction CSV: whitespace + full-width inert', () => {
  for (const raw of PAYLOADS) {
    const row = {key: 'channel:1', name: raw, tickets: -5, open: 1, closed: 2,
      avg_first_response_hours: 1.5, avg_resolution_hours: null,
      csat_responses: 1, csat_average: 4, channel: 'API', group_name: 'Billing'}
    const line = insight.groupCsv([row], 'inboxes').split('\r\n')[1]
    assert.ok(line.startsWith(`"'${raw}","API","-5",`), JSON.stringify(raw) + ' -> ' + line)
    const report = {by_department: [{key: 1, name: raw, responses: 2, average: 4.5, satisfied_percent: 100}],
      by_agent: [], by_channel: []}
    assert.ok(insight.satisfactionCsv(report).includes(`"'${raw}"`), JSON.stringify(raw))
  }
})

test('R1 LabelReport labelCsv: whitespace + full-width inert, numbers untouched', () => {
  for (const raw of PAYLOADS) {
    const csv = label.labelCsv([{label: raw, tickets: -5, open: 1, closed: 1,
      avg_first_response_hours: 1.5, avg_resolution_hours: null, customers: 0}])
    assert.ok(csv.split('\r\n')[1].startsWith(`"'${raw}","-5",`), JSON.stringify(raw) + ' -> ' + csv)
  }
})
