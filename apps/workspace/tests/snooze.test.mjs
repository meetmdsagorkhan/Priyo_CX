import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

async function load(name){
 const source=await readFile(new URL('../src/'+name,import.meta.url),'utf8')
 const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText
 return import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))
}
const {snoozePresets,toIsoFromLocalInput,pendingTimeLabel}=await load('snooze.ts')
const {mentionedIds}=await load('mentions.ts')

test('snooze presets are in the future and next Monday is a Monday', () => {
  for (const day of [0, 1, 3, 6]) {
    const now = new Date(2026, 11, 13 + day, 15, 30)
    const [hour, tomorrow, monday] = snoozePresets(now)
    assert.ok(hour.at > now && tomorrow.at > now && monday.at > now)
    assert.equal(tomorrow.at.getHours(), 9)
    assert.equal(monday.at.getDay(), 1)
    assert.ok(monday.at.getTime() - now.getTime() <= 7 * 24 * 3600 * 1000)
  }
})

test('a local date-time becomes an instant; bad input is refused', () => {
  assert.equal(toIsoFromLocalInput(''), null)
  assert.equal(toIsoFromLocalInput('tomorrow'), null)
  assert.match(toIsoFromLocalInput('2026-12-24T09:00'), /^2026-12-2\dT\d\d:00:00\.000Z$/)
  assert.equal(pendingTimeLabel(null), 'no time set')
})

test('only mentions still written in the note are sent, each once', () => {
  const people = [{id: 4, name: 'Rafi Ahmed'}, {id: 5, name: 'Sagor'}, {id: 4, name: 'Rafi Ahmed'}]
  assert.deepEqual(mentionedIds('@Rafi Ahmed please check', people), [4])
  assert.deepEqual(mentionedIds('no names', people), [])
})
