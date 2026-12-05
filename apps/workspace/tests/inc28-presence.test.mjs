import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

const src = await readFile(new URL('../src/inc28Validation.ts', import.meta.url), 'utf8')
const js = ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
const {presenceAgeMinutes, presenceLine} = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))

test('presence age is whole minutes, never negative, null when unparseable', () => {
 const since = '2026-12-05T02:00:00Z'
 const now = Date.parse('2026-12-05T02:07:30Z')
 assert.equal(presenceAgeMinutes(since, now), 7)
 assert.equal(presenceAgeMinutes(since, Date.parse('2026-12-05T02:00:20Z')), 0)
 assert.equal(presenceAgeMinutes(since, Date.parse('2026-12-05T01:00:00Z')), 0)
 assert.equal(presenceAgeMinutes('not-a-date', now), null)
})

test('presence line says viewing/editing and how long', () => {
 const agent = {agent_id: 7, agent_name: 'Test Agent', mode: 'editing', since: '2026-12-05T02:00:00Z', last_seen: '2026-12-05T02:05:00Z'}
 const now = Date.parse('2026-12-05T02:05:00Z')
 assert.equal(presenceLine(agent, now), 'Test Agent is editing this request (here 5 min)')
 assert.equal(presenceLine({...agent, mode: 'viewing', since: '2026-12-05T02:04:30Z'}, now), 'Test Agent is viewing this request (just arrived)')
 assert.equal(presenceLine({...agent, since: '2026-12-05T02:04:00Z'}, now), 'Test Agent is editing this request (here 1 min)')
})
