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
const {statusLabel, statusHint, windowLabel, pagePickerProblem, manualProblem} =
  await load('MessengerConnect.tsx', 'export function statusLabel', 'function when(')
const source = await readFile(new URL('../src/MessengerConnect.tsx', import.meta.url), 'utf8')

const base = {status: 'connected_not_live', test: {inbound_at: null, outbound_at: null}}

test('honest states: connected is not live until both tests pass', () => {
  assert.equal(statusLabel(base), 'Connected — not live yet')
  assert.match(statusHint(base), /send the Page a DM/)
  assert.match(statusHint(base), /send a test reply/)
  assert.equal(statusLabel({status: 'live', test: {inbound_at: 'x', outbound_at: 'y'}}), 'Live')
  assert.equal(statusLabel({status: 'disconnected', test: {}}), 'Disconnected')
})

test('24-hour window is explained in plain words', () => {
  const now = Date.parse('2026-12-23T12:00:00Z')
  assert.match(windowLabel('2026-12-23T10:00:00Z', now), /open for about 22 more hours/)
  assert.match(windowLabel('2026-12-21T10:00:00Z', now), /Human Agent tag/)
  assert.match(windowLabel('2026-12-01T10:00:00Z', now), /Wait for the customer/)
  assert.match(windowLabel(null, now), /cannot start/)
})

test('page picker and manual advanced validation', () => {
  assert.match(pagePickerProblem([], ''), /admin of the Priyo Page/)
  assert.match(pagePickerProblem([{page_id: '9090'}], ''), /Pick the Page/)
  assert.equal(pagePickerProblem([{page_id: '9090'}], '9090'), '')
  assert.deepEqual(Object.keys(manualProblem({page_id: 'priyo', page_access_token: 'a b'})).sort(),
    ['page_access_token', 'page_id'])
  assert.deepEqual(manualProblem({page_id: '9090', page_access_token: 'TOKEN'}), {})
})

test('Connect Facebook is primary; token form is Advanced and masked', () => {
  assert.ok(source.indexOf('Connect Facebook') < source.indexOf('Advanced: connect with a Page token'))
  assert.match(source, /<details>[\s\S]*Advanced: connect with a Page token/)
  assert.equal((source.match(/type="password"/g) || []).length, 2)
  assert.match(source, /Pick the Page/)
  assert.match(source, /Reconnect/)
  assert.match(source, /Disconnect/)
  assert.doesNotMatch(source, /page_access_token[^}]*value=\{c\./)
})

test('F2 private reply once: already-replied state shown plainly, no second send UI', () => {
  assert.match(source, /already_replied/)
  assert.match(source, /only one private reply per comment/)
  assert.ok(!source.includes('Meta may refuse a second private reply'))
})
