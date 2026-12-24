import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

async function loadTs(relative) {
  const src = await readFile(new URL(relative, import.meta.url), 'utf8')
  const js = ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}
const logic = await loadTs('../src/emailConnectLogic.ts')
const sendgrid = await readFile(new URL('../src/SendGridConnect.tsx', import.meta.url), 'utf8')
const smtp = await readFile(new URL('../src/SmtpAdvancedConnect.tsx', import.meta.url), 'utf8')

const base = {id: 'sg-1', kind: 'sendgrid', status: 'not_live', identity: 'support@priyo.example', group_id: 1,
  settings: {}, secret_hint: '••••1234', has_secret: true, last_event: null, last_error: '', health: 'unknown',
  tests: {}, suppressions: [], deliveries: [], retry: {count: 0, next_retry_at: null}}

test('honest status: not live until test send (and inbound test) passes', () => {
  assert.match(logic.statusLabel(base), /send a test email first/)
  assert.match(logic.statusLabel({...base, has_secret: false}), /no key\/password/)
  const inbound = {...base, settings: {inbound_enabled: true}, tests: {outbound_passed_at: '2026-12-23T00:00:00Z'}}
  assert.match(logic.statusLabel(inbound), /inbound test/)
  assert.equal(logic.statusLabel({...base, status: 'connected'}), 'Live')
  assert.equal(logic.statusLabel({...base, status: 'disconnected'}), 'Disconnected')
})

test('sendgrid key shape + Mail Send scope guidance', () => {
  assert.equal(logic.isSendGridKey('SG.' + 'a'.repeat(22) + '.' + 'b'.repeat(43)), true)
  assert.equal(logic.isSendGridKey('password123'), false)
  assert.match(logic.SENDGRID_KEY_GUIDANCE, /Mail Send/)
  assert.match(logic.SENDGRID_KEY_GUIDANCE, /never shown again/)
})

test('smtp field errors are plain language and field-level', () => {
  const clear = logic.smtpFieldErrors({host: 'smtp.example.com', port: 587, security: 'none', username: 'u', password: 'p'})
  assert.match(clear.security, /plain text/)
  const mismatch = logic.smtpFieldErrors({host: 'smtp.example.com', port: 587, security: 'ssl', username: 'u', password: 'p'})
  assert.match(mismatch.port, /465/)
  assert.deepEqual(logic.smtpFieldErrors({host: '127.0.0.1', port: 2525, security: 'none', username: 'u', password: 'p'}), {})
})

test('cards: masked secrets, test/reconnect/disconnect, send test, delivery log', () => {
  for (const src of [sendgrid, smtp]) {
    assert.match(src, /type="password"/)
    assert.match(src, /Send test email/)
    assert.match(src, /Disconnect/)
    assert.match(src, /Reconnect/)
    assert.match(src, /Delivery log/)
    assert.match(src, /statusLabel\(c\)/)
    assert.doesNotMatch(src, /type="text"[^>]*api_key|value=\{form\.api_key\} onChange[^}]*type="text"/)
  }
})

test('sendgrid card: domain auth, suppressions, rotate/revoke, webhooks', () => {
  assert.match(sendgrid, /Check domain \(SPF\/DKIM\)/)
  assert.match(sendgrid, /Suppressed addresses/)
  assert.match(sendgrid, /Unsuppress/)
  assert.match(sendgrid, /Rotate key/)
  assert.match(sendgrid, /Revoke key/)
  assert.match(sendgrid, /Event Webhook URL/)
  assert.match(sendgrid, /Inbound Parse/)
})

test('smtp card is labelled Advanced and tests before save', () => {
  assert.match(smtp, /Custom SMTP \(Advanced\)/)
  assert.match(smtp, /Test connection/)
  assert.match(smtp, /!tested/)
  assert.match(smtp, /Save.*unlocks after a successful test/)
  assert.match(smtp, /Retry/)
})

test('gap-fix F1: disconnect stops test sends on both cards', () => {
  for (const src of [sendgrid, smtp]) {
    assert.match(src, /c\.status === 'disconnected'/)
    assert.match(src, /Disconnected: reconnect first, then send a test email/)
  }
  assert.equal(logic.deliveryLabel('disconnected'), 'Not sent — connection disconnected')
})

test('gap-fix F1: smtp rotate tests the new password before saving', () => {
  assert.match(smtp, /tested against the server before anything is saved/)
  assert.match(smtp, /never un-disconnects/)
})
