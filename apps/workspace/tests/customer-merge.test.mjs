import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

// mergeSummary is pure; load the module with React/lucide imports stripped.
const source=(await readFile(new URL('../src/CustomerMerge.tsx',import.meta.url),'utf8'))
const body=source.slice(source.indexOf('export function mergeSummary'),source.indexOf('export default function'))
const js=ts.transpileModule(body,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText
const {mergeSummary}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))

test('merge summary says what moved, in plain words', () => {
  const base = {source_id: 4, target_id: 3, messenger_identities_moved: 0, fields_filled: [], sign_in_moved: false}
  assert.equal(mergeSummary({...base, tickets_moved: 1}, 'Amina Begum'), 'Merged into Amina Begum: moved 1 ticket.')
  assert.equal(mergeSummary({...base, tickets_moved: 3, messenger_identities_moved: 2, fields_filled: ['phone'], sign_in_moved: true}, 'Amina'),
    'Merged into Amina: moved 3 tickets and 2 messenger contacts. Filled in: phone. Portal sign-in moved too.')
})
