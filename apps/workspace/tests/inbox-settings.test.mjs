import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

// The pure helpers of the round 2.2 screens, loaded without React.
async function load(file, from, to) {
  const source = await readFile(new URL('../src/' + file, import.meta.url), 'utf8')
  const body = source.slice(source.indexOf(from), to ? source.indexOf(to) : undefined)
  const js = ts.transpileModule(body, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}
const {inboxSummary, inboxProblem} = await load('SetupInboxes.tsx', 'export const DAY_LABEL', 'function InboxEditor')
const {teamOutcome} = await load('TicketTeam.tsx', 'export function teamOutcome', 'export default function')
const {teamPayload} = await load('TeamMembers.tsx', 'export function teamPayload', 'export default function')

const hours = {mon: {open: '09:00', close: '18:00'}, tue: null, wed: null, thu: null, fri: null, sat: null, sun: null}
const base = {agents: [], auto_assign: false, max_open: 0, greeting_enabled: false, greeting: '', hours_enabled: false,
  timezone: 'Asia/Dhaka', hours, away_enabled: false, away_message: ''}

test('inbox summary says what the inbox does on its own', () => {
  assert.equal(inboxSummary(base, 3), 'No automatic assignment')
  assert.equal(inboxSummary({...base, auto_assign: true}, 3), 'Assigns in turn to 3 agents')
  assert.equal(inboxSummary({...base, auto_assign: true, agents: [5], max_open: 4, greeting_enabled: true, hours_enabled: true, away_enabled: true}, 3),
    'Assigns in turn to 1 agent (at most 4 open each) · greeting on · away message outside hours')
})

test('inbox settings are checked like the server checks them', () => {
  assert.equal(inboxProblem(base), '')
  assert.match(inboxProblem({...base, greeting_enabled: true, greeting: '  '}), /Write the greeting/)
  assert.match(inboxProblem({...base, away_enabled: true, away_message: 'Closed'}), /needs business hours/)
  assert.match(inboxProblem({...base, hours_enabled: true, hours: {...hours, mon: null}}), /at least one open day/)
  assert.match(inboxProblem({...base, hours_enabled: true, hours: {...hours, mon: {open: '18:00', close: '09:00'}}}), /close after/)
})

test('giving a ticket to a team is reported in plain words', () => {
  assert.equal(teamOutcome('Cards', 'Rafi Ahmed', true), 'Given to Cards and moved it to the team’s department; assigned to Rafi Ahmed.')
  assert.equal(teamOutcome('Cards', null, false), 'Given to Cards; waiting unassigned for the team.')
})

test('saving team members keeps the rest of the team', () => {
  const team = {id: 'x', data: {name: 'Cards', description: 'Card problems', sources: ['email'], member_ids: [4], auto_assign: true}}
  assert.deepEqual(teamPayload(team, 1, {member_ids: [4, 9]}),
    {group_id: 1, name: 'Cards', description: 'Card problems', sources: ['email'], member_ids: [4, 9], auto_assign: true})
  assert.equal(teamPayload(team, 1, {auto_assign: false}).auto_assign, false)
})
