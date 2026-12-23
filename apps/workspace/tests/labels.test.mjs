import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

async function load(file, from, to) {
  const source = await readFile(new URL('../src/' + file, import.meta.url), 'utf8')
  const body = source.slice(source.indexOf(from), to ? source.indexOf(to) : undefined)
  const js = ts.transpileModule(body, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}
const {cleanLabel, addLabels} = await load('CustomerLabels.tsx', 'export const MAX_LABELS', 'export default function')
const {hoursText, labelCsv} = await load('LabelReport.tsx', 'export function hoursText', 'export default function')

test('labels are spelled the way the server stores them', () => {
  assert.equal(cleanLabel('  Late   Payer '), 'late payer')
  assert.equal(cleanLabel('a,b'), '')
  assert.equal(cleanLabel('x'.repeat(41)), '')
})

test('typed labels are added once, comma lists allowed, with a reason when refused', () => {
  assert.deepEqual(addLabels(['vip'], 'VIP, Dhaka'), {labels: ['vip', 'dhaka'], problem: ''})
  assert.match(addLabels([], 'x'.repeat(50)).problem, /cannot be a label/)
  assert.match(addLabels(Array.from({length: 20}, (_, n) => 'l' + n), 'one more').problem, /at most 20/)
})

test('label report shows times in plain units and exports safe CSV', () => {
  assert.equal(hoursText(null), '—')
  assert.equal(hoursText(0.25), '15 min')
  assert.equal(hoursText(5), '5.0 h')
  assert.equal(hoursText(72), '3.0 days')
  const csv = labelCsv([{label: '=cmd', tickets: 2, open: 1, closed: 1, avg_first_response_hours: 1.5, avg_resolution_hours: null, customers: 0}])
  assert.match(csv, /"'=cmd","2","1","1","1.5","","0"/)
})
