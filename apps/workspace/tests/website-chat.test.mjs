import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

async function load(file, from, to) {
  const source = await readFile(new URL('../src/' + file, import.meta.url), 'utf8')
  const body = source.slice(from ? source.indexOf(from) : 0, to ? source.indexOf(to) : undefined)
  const js = ts.transpileModule(body, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}
const files = await load('chatFiles.ts')
const {identityFromMessage} = await load('widgetTypes.ts', 'export function identityFromMessage')

test('chat files: type, size and name are checked before sending', () => {
  assert.equal(files.chatFileProblem('card.PNG', 2000), '')
  assert.match(files.chatFileProblem('run.exe', 10), /PNG or JPEG/)
  assert.match(files.chatFileProblem('big.pdf', 6 * 1024 * 1024), /at most 5 MB/)
  assert.match(files.chatFileProblem('empty.txt', 0), /empty/)
  assert.equal(files.chatFileHref('/chat/visitor/files/abc/def'), '/priyo/cx/chat/visitor/files/abc/def')
  assert.equal(files.chatFileHref('https://evil.example/x'), '')
  assert.equal(files.fileSize(2048), '2 KB')
})

test('typing is signalled at most every 2.5 seconds, and "stopped" only after "typing"', () => {
  assert.equal(files.typingSignal(null, 1000, true), true)
  assert.equal(files.typingSignal(1000, 2000, true), false)
  assert.equal(files.typingSignal(1000, 3600, true), true)
  assert.equal(files.typingSignal(null, 5000, false), false)
  assert.equal(files.typingSignal(1000, 1200, false), true)
})

test('the widget accepts only a well-formed identity message', () => {
  const hash = 'a'.repeat(64)
  assert.deepEqual(identityFromMessage({type: 'priyo-support:identify', user: {identifier: ' u-1 ', hash: hash.toUpperCase(), name: 'Nadia'}}),
    {identifier: 'u-1', hash, name: 'Nadia'})
  assert.equal(identityFromMessage({type: 'priyo-support:identify', user: null}), null)
  assert.equal(identityFromMessage({type: 'priyo-support:identify', user: {identifier: 'u-1', hash: 'short'}}), undefined)
  assert.equal(identityFromMessage({type: 'other'}), undefined)
})
