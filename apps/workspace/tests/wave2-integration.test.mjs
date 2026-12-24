import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

const read = (name) => readFile(new URL('../src/' + name, import.meta.url), 'utf8')
const platform = await read('ChannelPlatform.tsx')
const setup = await read('SetupChannels.tsx')
const desk = await read('TicketDesk.tsx')
const whatsapp = await read('WhatsAppConnect.tsx')
const messenger = await read('MessengerConnect.tsx')
const logic = await read('emailConnectLogic.ts')

test('one entry per channel: panels own sendgrid/smtp/whatsapp/messenger, no duplicate platform card', () => {
  assert.match(platform, /PANEL_OWNED_KINDS = \['sendgrid','smtp','whatsapp','messenger','instagram'\]/)
  assert.match(platform, /state\.items\.filter\(c=>!PANEL_OWNED_KINDS\.includes\(c\.kind\)\)/)
})

test('panel order: email options first, SendGrid, WhatsApp, Messenger, SMTP (Advanced) last', () => {
  const order = [...platform.matchAll(/\{kind:'(\w+)',label:/g)].map((m) => m[1])
  assert.deepEqual(order, ['sendgrid', 'whatsapp', 'messenger', 'smtp'])
  assert.match(platform, /SMTP \(Advanced\)/)
  // Google/Microsoft/forwarding panel renders before the registry panels.
  assert.ok(platform.indexOf('<EmailConnectPanel') < platform.indexOf('ChannelConnectPanels.map'))
})

test('legacy section has no whatsapp/messenger/instagram forms (panels Advanced only)', () => {
  assert.match(setup, /const legacy=\['telegram','api'\]/)
  assert.match(setup, /r\.kinds\.filter\(k=>legacy\.includes\(k\.channel\)\)/)
  assert.match(setup, /r\.items\.filter\(c=>legacy\.includes\(c\.channel\)\)/)
  assert.match(setup, /Telegram and API/)
  assert.doesNotMatch(setup, /Messengers and API/)
})

test('thread UI: WhatsApp banner + template picker, Messenger private reply', () => {
  assert.match(desk, /WhatsAppWindowBanner ticketId=\{conversation\.ticket\.id\}/)
  assert.match(desk, /WhatsAppTemplatePicker ticketId=\{conversation\.ticket\.id\}/)
  assert.match(desk, /MessengerPrivateReply ticketId=\{conversation\.ticket\.id\}/)
  assert.match(whatsapp, /export function WhatsAppTemplatePicker/)
  assert.match(whatsapp, /\/core\/whatsapp\/send-template/)
  assert.match(whatsapp, /Outside the 24-hour window/)
  assert.match(messenger, /export function MessengerPrivateReply/)
  assert.match(messenger, /\/core\/messenger\/conversations\/\$\{ticketId\}\/private-reply/)
})

test('email status words are platform words (connected, smtp)', () => {
  assert.match(logic, /kind: 'sendgrid' \| 'smtp'/)
  assert.match(logic, /status: 'connected' \| 'degraded'/)
  assert.doesNotMatch(logic, /'live'/)
})

test('gap-fix F1: legacy mailbox Save is test-locked like SMTP Advanced', () => {
  assert.match(setup, /const \[tested,setTested\]=useState\(false\)/)
  assert.match(setup, /disabled=\{busy\|\|!form\.group_id\|\|!tested\}/)
  assert.match(setup, /Save” unlocks after a successful test connection/)
  // Editing reuses the stored password for the pre-save check.
  assert.match(setup, /account_id:id\|\|null/)
  // Any edit re-locks Save.
  assert.match(setup, /setForm\(\{\.\.\.form,\.\.\.patch\}\);setTested\(false\)/)
})

test('gap-fix F1: dead-letter replay UI and single panel headings', () => {
  assert.match(platform, /webhooks\/\$\{letter\.id\}\/replay/)
  assert.doesNotMatch(platform, /<h4>\{panel\.label\}<\/h4>/)
})
