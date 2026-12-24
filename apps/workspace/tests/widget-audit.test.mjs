/* Audit wave 1 widget (D55, D60-D67): no silent failure, preview =
   production, guest submission + thread, publish readiness, honest
   modes, panel craft. Pure helpers + static wiring checks. */
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {mkdtempSync, writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import ts from 'typescript'

const dir = mkdtempSync(join(tmpdir(), 'priyo-widget-audit-'))
const src = await readFile(new URL('../src/widgetTypes.ts', import.meta.url), 'utf8')
writeFileSync(join(dir, 'widgetTypes.mjs'),
  ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText)
const {widgetModeAvailability, availableWidgetModes, widgetPublishProblems} = await import(join(dir, 'widgetTypes.mjs'))

const base = {
  enabled: true, origins: ['https://shop.example'], title: 'Priyo Support', greeting: 'How can we help?',
  launcher: 'Support', chat_label: 'Live chat', ticket_label: 'Create a ticket', knowledge_label: 'Help articles',
  accent: '#196e4b', background: '#ffffff', text: '#263d2d', theme: 'system',
  font: 'manrope', font_size: 14, radius: 16, position: 'right',
  chat_topic: null, tickets: true, knowledge_base: null, knowledge_locale: 'en-us',
}
const read = name => readFile(new URL('../src/' + name, import.meta.url), 'utf8')

test('modes are only available when actually usable, with named reasons (D63)', () => {
  assert.deepEqual(availableWidgetModes(base), ['ticket'])
  const rows = widgetModeAvailability(base)
  assert.match(rows.find(r => r.mode === 'chat').reason, /Live chat is off/)
  assert.match(rows.find(r => r.mode === 'knowledge').reason, /No knowledge base/)
  // KB set but nothing published: hidden, reason says publish first.
  const emptyKb = {...base, knowledge_base: 1, knowledge_published: false}
  assert.deepEqual(availableWidgetModes(emptyKb), ['ticket'])
  assert.match(widgetModeAvailability(emptyKb).find(r => r.mode === 'knowledge').reason, /no published articles/)
  assert.deepEqual(availableWidgetModes({...base, knowledge_base: 1, knowledge_published: true}), ['ticket', 'knowledge'])
  assert.deepEqual(availableWidgetModes({...base, chat_topic: 1}), ['chat', 'ticket'])
})

test('publish gate blocks zero origins and zero modes with reasons (D62)', () => {
  assert.deepEqual(widgetPublishProblems(base, base.origins), [])
  assert.match(widgetPublishProblems(base, []).join(' '), /allowed website origin/)
  assert.match(widgetPublishProblems({...base, tickets: false}, base.origins).join(' '), /at least one visitor action/)
  // Unpublished drafts may be incomplete.
  assert.deepEqual(widgetPublishProblems({...base, enabled: false, tickets: false}, []), [])
  // Server-resolved chat counts even when stored topic is empty.
  assert.deepEqual(widgetPublishProblems({...base, tickets: false}, base.origins, {...base, chat_topic: 1}), [])
})

test('loader never fails silently: watchdog, dataset state, ping, fallback (D66/D67)', async () => {
  const loader = await readFile(new URL('../public/widget.js', import.meta.url), 'utf8')
  assert.match(loader, /widget did not start within 8 seconds/)
  assert.match(loader, /console\.error\('\[Priyo widget\] '/)
  assert.match(loader, /priyoSupportState = 'failed'/)
  assert.match(loader, /ping\.gif/)
  assert.match(loader, /priyo-support:diagnostic/)
  assert.match(loader, /already installed/)
  assert.match(loader, /loader script not found/)
  assert.match(loader, /fallback: 'link'|settings\.fallback !== 'link'/)
  assert.match(loader, /min\(420px, calc\(100vw - 16px\)\)/) // mobile full-screen sizing
})

test('widget reports unpublished, no-modes and config-error instead of hiding silently', async () => {
  const source = await read('SupportWidget.tsx')
  for (const reason of ['unpublished', 'no-modes', 'config-error']) assert.match(source, new RegExp(reason))
  assert.match(source, /reportDiagnostic/)
  assert.match(source, /Support is temporarily unavailable/)
  assert.match(source, /t\.tryAgain/)
})

test('preview renders the real panel; no hand-rolled mock or mystery disabled buttons (D60/D61/D64)', async () => {
  const admin = await read('WidgetAdmin.tsx')
  assert.match(admin, /<SupportWidgetPanel/)
  assert.doesNotMatch(admin, /widget-preview-launcher/)
  assert.doesNotMatch(admin, /<button disabled type="button" key=\{mode\}>/)
  assert.match(admin, /Preview visitor theme/)
  assert.match(admin, /Publish readiness/)
  assert.match(admin, /Test installation/)
  assert.match(admin, /Widget detected \(last seen\)/)
  assert.match(admin, /onerror=/)
  const widget = await read('SupportWidget.tsx')
  assert.match(widget, /export function SupportWidgetPanel/)
  assert.match(widget, /t\.previewUnpublished/)
  assert.match(widget, /aria-label=\{t\.minimise\}/)
  assert.match(widget, /aria-label=\{t\.close\}/)
  assert.match(widget, /widget-footer/)
  assert.match(widget, /t\.searchHelp/)
  // Launcher is outside the panel section.
  assert.ok(widget.indexOf('widget-launcher-wrap') < widget.indexOf('widget-panel'))
})

test('guest form and thread are the primary ticket route (D55/D61)', async () => {
  const widget = await read('SupportWidget.tsx')
  assert.match(widget, /\/widget\/guest\/tickets/)
  assert.match(widget, /t\.noAccount/)
  assert.match(widget, /widget-honeypot/)
  assert.match(widget, /X-Priyo-Guest-Token/)
  assert.match(widget, /t\.viewReplies/)
  assert.match(widget, /t\.checkReplies/)
  assert.match(widget, /SameSite=Lax/)
  assert.doesNotMatch(widget, /Sign in to attach this ticket/)
})

test('chat switch links respect available modes (D63)', async () => {
  const chat = await read('VisitorChat.tsx')
  assert.match(chat, /availableModes/)
  assert.match(chat, /canTicket&&/)
  assert.match(chat, /canKnowledge&&/)
})
