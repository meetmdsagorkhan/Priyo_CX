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
const {slashQuery, applySlash, insertAt, findEmoji} = await load('composerExtras.ts')
const {signaturePreview} = await load('MySignature.tsx', 'export const MAX_SIGNATURE', 'export default function')

test('"/" opens the saved-reply search only at the start of a word', () => {
  assert.deepEqual(slashQuery('/ref', 4), {start: 0, query: 'ref'})
  assert.deepEqual(slashQuery('Hello /card', 11), {start: 6, query: 'card'})
  assert.deepEqual(slashQuery('Hi\n/', 4), {start: 3, query: ''})
  assert.equal(slashQuery('see https://priyo.com/help', 26), null)
  assert.equal(slashQuery('and/or', 6), null)
  assert.equal(slashQuery('/card done', 10), null)
})

test('the chosen reply replaces only the "/word"', () => {
  assert.deepEqual(applySlash('Hello /card thanks', 6, 11, 'Your card is on its way.'), {body: 'Hello Your card is on its way. thanks', cursor: 30})
  assert.throws(() => applySlash('/x', 0, 2, 'y'.repeat(40001)), /40,000/)
  assert.deepEqual(insertAt('Thanks!', 6, 6, ' 🙏'), {body: 'Thanks 🙏!', cursor: 6 + ' 🙏'.length})
})

test('emoji search and signature preview', () => {
  assert.equal(findEmoji('').length > 20, true)
  assert.deepEqual(findEmoji('thank').map(e => e.char), ['🙏'])
  assert.equal(findEmoji('zzz').length, 0)
  assert.equal(signaturePreview('  Regards,\r\n{agent_name}  ', 'Priyo Admin'), 'Regards,\nPriyo Admin')
})
