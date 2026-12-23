import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

const source = await readFile(new URL('../src/webhookHelpers.ts', import.meta.url), 'utf8')
const js = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
const m = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))

test('delivery results in words: queued is never delivered, uncertain says it is not retried', () => {
  assert.equal(m.deliveryText({status: 'queued', http_status: null, error: '', attempts: 0}), 'Queued, not sent yet')
  assert.equal(m.deliveryText({status: 'sent', http_status: 204, error: '', attempts: 1}), 'Delivered (answer 204)')
  assert.match(m.deliveryText({status: 'queued', http_status: 503, error: 'http_503', attempts: 1}), /^Waiting to try again/)
  assert.match(m.deliveryText({status: 'uncertain', http_status: null, error: 'no_answer_after_sending', attempts: 1}), /Not retried automatically/)
  assert.match(m.deliveryText({status: 'failed', http_status: null, error: 'private_address', attempts: 1}), /private or local network/)
  assert.match(m.deliveryText({status: 'failed', http_status: 503, error: 'http_503; gave up after 5 tries', attempts: 5}), /gave up after 5 tries/)
})

test('a subscription needs a name, an https address and an event; the payload is exactly what the server takes', () => {
  const d = m.emptyDraft()
  assert.equal(m.draftProblem(d), 'Give the subscription a name.')
  assert.match(m.draftProblem({...d, name: 'CRM', url: 'http://x.example'}), /https/)
  assert.equal(m.draftProblem({...d, name: 'CRM', url: 'https://hooks.example.com/p', events: []}), 'Choose at least one event.')
  assert.equal(m.draftProblem({...d, name: 'CRM', url: 'https://hooks.example.com/p'}), '')
  assert.deepEqual(Object.keys(m.draftPayload(3, {...d, name: ' CRM '})).sort(), ['active', 'events', 'group_id', 'include_text', 'name', 'secret_ref', 'url'])
  assert.equal(m.eventLabel('comment.added'), 'Public message added (customer or agent)')
})
