// Wave 1 integration wiring guards: cross-file remainders from
// Engineers A-D (see audit-fix/evidence/wave1-integration.md).
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
const src = f => readFileSync(new URL('../src/' + f, import.meta.url), 'utf8')
const desk = src('TicketDesk.tsx')

test('D35 status select uses selectable flag so Pending and Urgent are reachable', () => {
  assert.ok(desk.includes("s.selectable??['new','open','pending','closed'].includes(s.name)"))
  assert.ok(!desk.includes("!s.name.startsWith('pending')"), 'old pending filter survives')
  assert.ok(src('deskTypes.ts').includes('selectable?:boolean'))
})

test('D50 merged ticket shows banner linking to survivor; D38 MessageBody renders timeline', () => {
  assert.ok(desk.includes('conversation.merged_into'))
  assert.ok(desk.includes('Open surviving ticket'))
  assert.ok(desk.includes('<MessageBody body={m.body} mergedFrom={m.merged_from}/>'))
  assert.ok(!desk.includes('<p>{m.body}</p>'))
})

test('D51 delete clears selection and recycle bin is mounted in ticket views', () => {
  assert.ok(desk.includes('onDeleted={()=>{setSelected(null);setConversation(null)'))
  const nav = src('InboxNavigation.tsx')
  assert.ok(nav.includes('<TicketRecycleBin onRestored={onTicketRestored}/>'))
  assert.ok(nav.includes('Ticket recycle bin'))
  assert.ok(desk.includes('onTicketRestored={()=>setRefresh(n=>n+1)}'))
})

test('D28 dashboard opens create form on #hq?new=1', () => {
  const hq = src('HqDashboard.tsx')
  assert.ok(hq.includes("window.location.hash.includes('?new=1')"))
  assert.ok(hq.includes('setShowNew(true)'))
  assert.ok(hq.includes('newNameRef.current?.focus()'))
})

test('D4 one filter model: built-in view drops custom overlay, clear returns to built-in', () => {
  assert.ok(!desk.includes('inbox-queue-tabs'))
  assert.ok(desk.includes('if(!keepCustomView){setActiveViewId(null);setDueBand(null)}'))
  assert.ok(desk.includes('applyFilters(viewDef.filters,true)'))
})

test('D44 email template focuses first invalid; D23 inline Setup forms have field errors', () => {
  const setup = src('SetupCustom.tsx')
  assert.ok(setup.includes('`[name="template-${first}"]`'))
  assert.ok(setup.includes("setSkillError('Skill name is required.')"))
  assert.ok(setup.includes("setTicketTemplateError('Ticket template name is required.')"))
})

test('widget engineering copy purged from src', () => {
  for (const f of ['SelfServiceWidget.tsx', 'Social.tsx', 'Marketplace.tsx', 'zoho-inc18.css'])
    assert.ok(!src(f).includes('at push time'), f)
})
