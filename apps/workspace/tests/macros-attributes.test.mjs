import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'
import {inlineDatetime} from './load-module.mjs'

async function load(file, from, to) {
  const source = await readFile(new URL('../src/' + file, import.meta.url), 'utf8')
  const sliced = source.slice(from ? source.indexOf(from) : 0, to ? source.indexOf(to) : undefined)
  const body = await inlineDatetime(source.includes("from './datetime'") ? "import {} from './datetime'\n" + sliced : sliced)
  const js = ts.transpileModule(body, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}
const steps = await load('macroSteps.ts')
const {attributeText, attributeValue} = await load('AttributeInput.tsx', 'const NUMBER_TYPES', 'export default function')
const {changedValues} = await load('TicketAttributes.tsx', 'export function changedValues', 'export default function')

test('a macro is described step by step, the customer reply first and marked public', () => {
  const m = {...steps.emptyMacro(1), title: 'Refund sent', reply_body: 'Hello {customer_name}', state_id: 3, snooze_hours: 48,
    owner: 'me', add_labels: ['refund'], attributes: {f1: 'Visa'}}
  const out = steps.macroSteps(m, {states: [{id: 3, name: 'pending reminder'}], fields: [{id: 'f1', label: 'Card type'}]})
  assert.equal(out[0].public, true)
  assert.deepEqual(out.map(s => s.text).slice(1), ['Status → Pending reminder for 48 h', 'Assign to whoever applies it', 'Add labels: refund', 'Card type → Visa'])
})

test('macro checks match the server', () => {
  const base = {...steps.emptyMacro(1), title: 'Test'}
  assert.match(steps.macroProblem(base), /at least one/)
  assert.match(steps.macroProblem({...base, state_id: 3}, true), /hours/)
  assert.match(steps.macroProblem({...base, owner: 'agent'}), /agent/)
  assert.match(steps.macroProblem({...base, owner: 'me', team_id: 't'}), /not both/)
  assert.match(steps.macroProblem({...base, add_labels: ['a'], remove_labels: ['a']}), /both added and removed/)
  assert.equal(steps.macroProblem({...base, note_body: 'x'}), '')
  assert.deepEqual(steps.parseLabels(' Refund ,refund, Billing  Team,'), ['refund', 'billing team'])
  assert.equal(steps.macroPayload({...base, owner: 'me', owner_id: 5, snooze_hours: 4}, false).owner_id, null)
  const edited = steps.macroPayload({...base, id: 'abc', version: 3, created_at: 'x', note_body: 'n'})
  assert.equal('id' in edited || 'version' in edited || 'created_at' in edited, false)
})

test('attribute values: shown and sent by type, and only changes are saved', () => {
  assert.equal(attributeText({field_type: 'multiselect'}, ['Pay', 'Ride']), 'Pay, Ride')
  assert.equal(attributeText({field_type: 'checkbox'}, true), 'Yes')
  assert.equal(attributeValue({field_type: 'text'}, '  '), null)
  assert.match(attributeValue({field_type: 'datetime'}, '2026-12-20T10:00'), /Z$/)
  const items = [{id: 'a', value: 'x'}, {id: 'b', value: null}, {id: 'c', value: ['p']}]
  assert.deepEqual(changedValues(items, {a: 'x', b: 'new', c: ['p']}), {b: 'new'})
  assert.deepEqual(changedValues(items, {a: null}), {a: null})
})
