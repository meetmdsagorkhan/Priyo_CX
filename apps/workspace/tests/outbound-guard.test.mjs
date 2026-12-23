// Outbound reply safety guard: parsing the bridge's refusal and the
// wiring in the composer and Setup. The rules themselves are tested in
// the bridge (services/bridge/tests/test_outbound_guard.py).
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

async function load(name) {
  let src = await readFile(new URL(`../src/${name}`, import.meta.url), 'utf8')
  src = src.replace("import {ApiError} from './types'", 'class ApiError extends Error {constructor(m,s,d){super(m);this.status=s;this.detail=d}}\nexport {ApiError}')
  const js = ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}
const {guardFindings, parseTerms, ApiError} = await load('outboundGuard.ts')
const warn = {kind: 'secret_request', level: 'warn', label: 'A request for a password', guidance: 'Remove it.', excerpt: 'share your OTP'}
const block = {kind: 'card_number', level: 'block', label: 'A full card number', guidance: 'Last four only.', excerpt: '•••• 4242'}

test('guardFindings reads only outbound-guard refusals', () => {
  const ok = guardFindings(new ApiError('x', 422, {code: 'outbound_guard', message: 'Not sent.', overridable: true, findings: [warn]}))
  assert.deepEqual(ok, {message: 'Not sent.', overridable: true, findings: [warn]})
  assert.equal(guardFindings(new ApiError('x', 422, 'plain validation')), null)
  assert.equal(guardFindings(new ApiError('x', 409, {code: 'outbound_guard', findings: [warn]})), null)
  assert.equal(guardFindings(new Error('network')), null)
  assert.equal(guardFindings(new ApiError('x', 422, {code: 'outbound_guard', findings: [{kind: 'x'}]})), null)
})

test('a blocking finding is never overridable, whatever the payload says', () => {
  const r = guardFindings(new ApiError('x', 422, {code: 'outbound_guard', overridable: true, findings: [warn, block]}))
  assert.equal(r.overridable, false)
})

test('protected terms are trimmed, de-duplicated and bounded', () => {
  assert.deepEqual(parseTerms(' Acmebank \nacmebank\n\nx\nExamplepay   Rails'), ['Acmebank', 'Examplepay Rails'])
})

test('the composer shows the notice and resends with the override only on request', async () => {
  const desk = await readFile(new URL('../src/TicketDesk.tsx', import.meta.url), 'utf8')
  assert.ok(desk.includes('<OutboundGuardNotice result={guard}'))
  assert.ok(desk.includes('onOverride={()=>void send(true)}'))
  assert.ok(desk.includes('guard_override:override||undefined})'), 'ticket send carries the override flag')
  assert.ok(desk.includes("body:body.trim(),guard_override:override||undefined}"), 'live-chat send carries the override flag')
  // No caller passes the click event as the override.
  assert.ok(!/onClick=\{send\}/.test(desk))
  const notice = await readFile(new URL('../src/OutboundGuardNotice.tsx', import.meta.url), 'utf8')
  assert.ok(notice.includes('role="alert"') && notice.includes('Nothing was sent'))
  assert.ok(notice.includes('result.overridable'))
})

test('Setup lets supervisors manage protected terms', async () => {
  const page = await readFile(new URL('../src/SetupPrivacy.tsx', import.meta.url), 'utf8')
  assert.ok(page.includes('<OutboundGuardTerms canManage={user.manager} />'))
  const panel = await readFile(new URL('../src/OutboundGuardTerms.tsx', import.meta.url), 'utf8')
  for (const state of ['Loading protected terms', 'No protected terms yet', 'Only a supervisor', 'Reload', 'Saving…']) assert.ok(panel.includes(state), state)
})
