import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import ts from 'typescript'

const src = (name) => readFile(new URL('../src/' + name, import.meta.url), 'utf8')

async function loadTs(name) {
  const source = await src(name)
  const js = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}

const card = (patch = {}) => ({
  status: 'not_live',
  active: false,
  tests: { inbound: false, outbound: false },
  ...patch,
})

test('E3 status is honest: not live until tests pass and switched on', async () => {
  const { statusLabel, nextSteps } = await loadTs('whatsappConnectModel.ts')
  assert.equal(statusLabel(card()), 'Not live yet')
  assert.equal(statusLabel(card({ status: 'live', active: false })), 'Not live yet')
  assert.equal(statusLabel(card({ status: 'live', active: true })), 'Live')
  assert.equal(statusLabel(card({ status: 'disconnected' })), 'Disconnected')
  assert.equal(nextSteps(card()).length, 2)
  assert.match(nextSteps(card({ tests: { inbound: true, outbound: true } }))[0], /Both tests passed/)
  assert.deepEqual(nextSteps(card({ status: 'live', active: true, tests: { inbound: true, outbound: true } })), [])
})

test('E3 window countdown plain language', async () => {
  const { windowCountdownText } = await loadTs('whatsappConnectModel.ts')
  assert.match(windowCountdownText(23 * 3600 + 12 * 60), /23h 12m left/)
  assert.match(windowCountdownText(45 * 60), /45m left/)
  assert.match(windowCountdownText(0), /closed — send an approved template/)
  assert.match(windowCountdownText(-5), /closed/)
})

test('E3 embedded signup options: code flow, config id, coexistence feature', async () => {
  const { embeddedSignupLoginOptions, parseSessionInfo } = await loadTs('whatsappConnectModel.ts')
  const normal = embeddedSignupLoginOptions('cfg-1', false)
  assert.equal(normal.config_id, 'cfg-1')
  assert.equal(normal.response_type, 'code')
  assert.equal(normal.override_default_response_type, true)
  assert.equal(normal.extras.sessionInfoVersion, '3')
  const coex = embeddedSignupLoginOptions('cfg-1', true)
  assert.equal(coex.extras.featureType, 'whatsapp_business_app_onboarding')
  // Session info comes from Meta's popup, never typed.
  assert.deepEqual(
    parseSessionInfo({ type: 'WA_EMBEDDED_SIGNUP', data: { waba_id: '4444555566', phone_number_id: '1111222233' } }),
    { waba_id: '4444555566', phone_number_id: '1111222233' },
  )
  assert.deepEqual(
    parseSessionInfo(JSON.stringify({ type: 'WA_EMBEDDED_SIGNUP', data: { waba_id: 'x' } })),
    { waba_id: null, phone_number_id: null },
  )
  assert.equal(parseSessionInfo({ type: 'OTHER', data: {} }), null)
  assert.equal(parseSessionInfo('not json'), null)
})

test('E3 template approval + plain errors', async () => {
  const { templateStatusLabel, plainApiError, fieldErrorsOf } = await loadTs('whatsappConnectModel.ts')
  assert.equal(templateStatusLabel('APPROVED'), 'Approved')
  assert.equal(templateStatusLabel('PENDING'), 'Waiting for Meta approval')
  const error = { detail: { message: 'Outside the 24-hour reply window.', fix: 'Send an approved template.' } }
  assert.equal(plainApiError(error), 'Outside the 24-hour reply window. Send an approved template.')
  assert.deepEqual(fieldErrorsOf({ detail: { field_errors: { access_token: 'bad' } } }), { access_token: 'bad' })
})

test('E3 component: primary Embedded Signup, manual demoted to Advanced masked', async () => {
  const source = await src('WhatsAppConnect.tsx')
  assert.match(source, /Connect WhatsApp/)
  assert.match(source, /connect\.facebook\.net\/en_US\/sdk\.js/)
  assert.match(source, /WA_EMBEDDED_SIGNUP|parseSessionInfo/)
  assert.match(source, /isFacebookOrigin\(event\.origin\)/)
  assert.match(source, /\/core\/whatsapp\/embedded-signup/)
  // Manual form only inside Advanced details, secrets masked.
  const advancedAt = source.indexOf('Advanced: connect with IDs and a token by hand')
  assert.ok(advancedAt > source.indexOf('Connect WhatsApp'), 'manual form must come after the primary connect')
  assert.match(source, /<details>[\s\S]*AdvancedForm/)
  assert.equal((source.match(/type="password"/g) || []).length, 2)
  // Honest states + no window.confirm, in-app disconnect confirm.
  assert.ok(!source.includes('window.confirm'))
  assert.match(source, /Yes, disconnect/)
  assert.match(source, /Not live yet|statusLabel/)
  assert.match(source, /Switch on \(go live\)/)
  assert.match(source, /can_activate/)
  // Quality, limit, templates, coexistence and window banner are shown.
  assert.match(source, /quality_words/)
  assert.match(source, /messaging_limit_words/)
  assert.match(source, /templateStatusLabel/)
  assert.match(source, /coexistence/)
  assert.match(source, /WhatsAppWindowBanner/)
  assert.match(source, /windowCountdownText/)
})

test('F2 origin check: exact facebook.com host allowlist, spoofs rejected', async () => {
  const { isFacebookOrigin } = await loadTs('whatsappConnectModel.ts')
  assert.equal(isFacebookOrigin('https://www.facebook.com'), true)
  assert.equal(isFacebookOrigin('https://facebook.com'), true)
  assert.equal(isFacebookOrigin('https://business.facebook.com'), true)
  assert.equal(isFacebookOrigin('https://evilfacebook.com'), false)
  assert.equal(isFacebookOrigin('https://facebook.com.evil.com'), false)
  assert.equal(isFacebookOrigin('https://www.facebook.com.evil.com'), false)
  assert.equal(isFacebookOrigin('http://www.facebook.com'), false)
  assert.equal(isFacebookOrigin('null'), false)
  assert.equal(isFacebookOrigin(''), false)
  assert.equal(isFacebookOrigin(undefined), false)
  const source = await src('WhatsAppConnect.tsx')
  assert.match(source, /isFacebookOrigin\(event\.origin\)/)
  assert.ok(!source.includes("endsWith('facebook.com')"), 'suffix origin check must be gone')
})

test('F2 one WhatsApp card/entry only, Advanced form inside the same panel', async () => {
  const { dedupeWhatsAppCards } = await loadTs('whatsappConnectModel.ts')
  const cards = [
    { id: 1, identity: { phone_number_id: '111' } },
    { id: 2, identity: { phone_number_id: '111' } },
    { id: 3, identity: { phone_number_id: '222' } },
    { id: 3, identity: { phone_number_id: '222' } },
  ]
  assert.deepEqual(dedupeWhatsAppCards(cards).map((c) => c.id), [1, 3])
  const source = await src('WhatsAppConnect.tsx')
  assert.equal((source.match(/<Section/g) || []).length, 1, 'one WhatsApp panel')
  assert.equal((source.match(/<AdvancedForm/g) || []).length, 1, 'one Advanced form, inside the panel')
  assert.match(source, /dedupeWhatsAppCards\(list\.items\)/)
})
