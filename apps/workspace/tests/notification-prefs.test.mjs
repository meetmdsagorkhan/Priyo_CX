import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

const source = await readFile(new URL('../src/notificationPrefs.ts', import.meta.url), 'utf8')
const js = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
const m = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))

const kinds = [
  {key: 'mention', label: 'M', bell: true, email: true, browser: true, email_available: false, email_why_not: 'off'},
  {key: 'new_ticket', label: 'N', bell: false, email: false, browser: false, email_available: false, email_why_not: 'off'},
]

test('turning the bell off turns the pop-up off; the payload sends only the three choices', () => {
  const next = m.toggle(kinds, 'mention', 'bell', false)
  assert.deepEqual([next[0].bell, next[0].browser, next[0].email], [false, false, true])
  assert.equal(kinds[0].bell, true)
  assert.deepEqual(m.prefsPayload(kinds), {preferences: {mention: {bell: true, email: true, browser: true}, new_ticket: {bell: false, email: false, browser: false}}})
  assert.deepEqual([...m.wantedKinds(kinds)], ['mention'])
})

test('pop-ups: only new, wanted kinds, only while Priyo is not in front, at most three', () => {
  const items = ['a', 'b', 'c', 'd', 'e'].map(id => ({id, kind: id === 'b' ? 'new_ticket' : 'mention', title: id, href: '#', updated_at: ''}))
  const wanted = new Set(['mention'])
  assert.deepEqual(m.popUps(items, new Set(), wanted, true), [])
  assert.deepEqual(m.popUps(items, new Set(['a']), wanted, false).map(i => i.id), ['c', 'd', 'e'])
  assert.deepEqual(m.popUps(items, new Set(['a', 'c', 'd']), wanted, false).map(i => i.id), ['e'])
})

test('browser permission is read safely', () => {
  assert.equal(m.browserPermission({}), 'unsupported')
  assert.equal(m.browserPermission({Notification: {permission: 'granted'}}), 'granted')
  assert.equal(m.browserPermission({Notification: {permission: 'denied'}}), 'denied')
  assert.equal(m.browserPermission({Notification: {permission: 'default'}}), 'default')
})
