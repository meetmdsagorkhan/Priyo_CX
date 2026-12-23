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
const s = await load('agentStatus.ts')

test('status words: Away when automatic, the chosen status otherwise', () => {
  assert.equal(s.statusLabel({status: 'offline', auto_away: true}), 'Away')
  assert.equal(s.statusLabel({status: 'break', auto_away: false}), 'On a break')
  assert.equal(s.statusTone({status: 'available', auto_away: false}), 'on')
  assert.equal(s.statusTone({status: 'busy', auto_away: false}), 'busy')
  assert.equal(s.statusTone({status: 'available', auto_away: true}), 'off')
})

test('idle time counts from the last use, or from when the tab was hidden', () => {
  assert.equal(s.idleSeconds(1000, 61000, null), 60)
  assert.equal(s.idleSeconds(50000, 61000, 20000), 41)
  assert.equal(s.idleSeconds(5000, 1000, null), 0)
})

test('the board counts statuses and words the last activity', async () => {
  const fake = 'const formatWait=(ms)=>ms<60000?"just now":Math.floor(ms/60000)+"m";\n'
  const source = await readFile(new URL('../src/AgentBoard.tsx', import.meta.url), 'utf8')
  const statusSrc = await readFile(new URL('../src/agentStatus.ts', import.meta.url), 'utf8')
  const body = statusSrc + fake + source.slice(source.indexOf('/** Counts per status'), source.indexOf('export default function'))
  const js = ts.transpileModule(body, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
  const m = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
  assert.equal(m.statusCounts([{status: 'available', auto_away: false}, {status: 'available', auto_away: false}, {status: 'offline', auto_away: true}]), '2 available · 1 away')
  const now = Date.parse('2026-12-20T10:10:00Z')
  assert.equal(m.lastActive('2026-12-20T10:00:00Z', now), '10m ago')
  assert.equal(m.lastActive('2026-12-20T10:09:50Z', now), 'just now')
  assert.equal(m.lastActive(null, now), '—')
})
