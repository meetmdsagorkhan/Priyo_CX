import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import ts from 'typescript'
import {inlineDatetime} from './load-module.mjs'

async function read(relative) {
  return readFile(new URL(relative, import.meta.url), 'utf8')
}

async function loadTs(relative) {
  const src = await inlineDatetime(await read(relative))
  const js = ts.transpileModule(src, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}

const desk = await read('../src/TicketDesk.tsx')
const tabs = await read('../src/TicketDetailTabs.tsx')
const delivery = await read('../src/EmailDelivery.tsx')
const system = await read('../src/design-system.css')
const inc16 = await read('../src/zoho-inc16.css')
const { waitLevel } = await loadTs('../src/chartMath.ts')
const { deliveryStatusDetail } = await loadTs('../src/deskTypes.ts')

test('green dot: 8px gap from the name and a brighter green than the name text', () => {
  assert.match(inc16, /\.inc16-unread-dot\{[^}]*margin-right:8px/)
  assert.match(inc16, /\.inc16-unread-dot\{[^}]*background:var\(--cx-color-focus\)/)
  // The dot is the unread marker: name + tooltip say so (see PR description).
  assert.match(desk, /aria-label="Unread ticket"/)
  assert.match(desk, /title="Unread ticket"/)
})

test('queue rows: subject clamps to one line with a tooltip for the full text', () => {
  assert.match(system, /\.ticket-item-title\{[^}]*display:-webkit-box;[^}]*-webkit-line-clamp:1/)
  assert.match(desk, /className="ticket-item-title" title=\{t\.title\}/)
})

test('left nav: scroll affordance for the Channels list below the fold', () => {
  assert.match(system, /\.desk-views::after\{[^}]*position:sticky;bottom:0/)
  assert.match(system, /\.desk-views::after\{[^}]*linear-gradient/)
  assert.match(system, /\.desk-views\{[^}]*scrollbar-width:thin/)
})

test('conversation avatar initials meet AA contrast (agent text on agent surface)', () => {
  assert.match(system, /\.message-avatar\{[^}]*color:var\(--cx-color-agent-text\)/)
  assert.match(system, /\.message-avatar\{[^}]*font-size:9px/)
})

test('disabled Assign to me looks disabled and says it is already assigned', () => {
  assert.match(system, /\.desk-shell \.desk-primary:disabled[^{]*\{[^}]*background:var\(--cx-color-subtle-surface\)/)
  assert.match(desk, /'Assigned to you':'Assign to me'/)
  assert.match(desk, /title=\{ticket!\.owner_id===user\.id\?'Already assigned to you'/)
})

test('detail tabs: no duplicated tab names, and a tab click expands the dock', () => {
  assert.doesNotMatch(tabs, /Resolution · Time entry · Attachments/)
  assert.match(tabs, /function chooseTab/)
  assert.match(tabs, /if \(!open\) onToggle\(true\)/)
})

test('private note is labelled once, not twice', () => {
  // channel 'note' also resolves to "Private note", so the channel span is
  // omitted for private messages; the private label is the only one.
  assert.match(desk, /\(m\.visibility==='private'\|\|m\.internal\)\?null:<span className="message-channel">/)
})

test('delivery unconfirmed: no resend promise, a check-status action instead', () => {
  assert.match(deliveryStatusDetail('unconfirmed'), /No provider receipt/)
  assert.match(deliveryStatusDetail('unconfirmed'), /Do not send this message again/)
  assert.doesNotMatch(deliveryStatusDetail('unconfirmed'), /can be resent/)
  assert.match(delivery, /Check delivery status/)
  assert.match(delivery, /Resend is not available in the sample workspace/)
  assert.match(desk, /onCheckStatus=\{\(\)=>void refreshConversation\(\)\}/)
})

test('the ticket link is hidden in preview instead of shown disabled, and opens the ticket in this workspace', () => {
  assert.match(desk, /\{!preview&&<a className="desk-icon" href=\{'#tickets\?ticket='\+ticket!\.id\}/)
  assert.doesNotMatch(desk, /#ticket\/zoom\//)
  assert.doesNotMatch(desk, /Native ticket unavailable in sample workspace/)
})

test('queue-health bar follows the longest wait, not a full green bar', () => {
  assert.equal(waitLevel(null), 'ok')
  assert.equal(waitLevel(14 * 60000), 'ok')
  assert.equal(waitLevel(15 * 60000), 'attention')
  assert.equal(waitLevel(44 * 60000), 'attention')
  assert.equal(waitLevel(45 * 60000), 'critical')
  assert.equal(waitLevel(48 * 60000), 'critical')
  assert.match(desk, /const level=waitLevel\(oldestMs\)/)
  assert.match(desk, /queue-health-wait-/)
  assert.match(desk, /Needs attention/)
  assert.match(system, /\.queue-health-state-wait-critical\{background:var\(--cx-color-error-text\)\}/)
  assert.match(system, /\.queue-health-state-wait-attention\{background:var\(--cx-color-warning-text\)\}/)
})
