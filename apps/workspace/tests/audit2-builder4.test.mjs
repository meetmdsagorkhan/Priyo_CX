import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
const read = f => readFile(new URL('../src/'+f, import.meta.url), 'utf8')

test('A2-C-2 workstation save sends only editable fields, errors are field-level', async () => {
  const src = await read('SetupPersonal.tsx')
  assert.match(src, /Pick only the editable fields/)
  assert.ok(!src.includes('...workstation}'), 'never spreads the server record back')
  assert.match(src, /workstationErrors\.ticket_columns/)
  assert.match(src, /Choose at least one ticket column/)
  assert.match(src, /error=\{workstationErrors\.default_queue\}/)
})

test('A2-C-1 setup anchoring re-aligns until stable, container-only', async () => {
  const src = await read('SetupHome.tsx')
  assert.match(src, /requestAnimationFrame\(tick\)/)
  assert.match(src, /container\.scrollTo\(\{top: desired\}\)/)
  assert.ok(!src.includes('target.scrollIntoView'), 'document never scrolls; top nav stays')
  assert.match(src, /addEventListener\('wheel', cancel/)
  assert.match(src, /#marketplace\/assistant/, 'Assistant card lands on the Assistant tab')
})

test('A2-E-2 ticket table mode is full width with a scroll region', async () => {
  const desk = await read('TicketDesk.tsx')
  const css = await read('ui-wave4.css')
  assert.match(desk, /ticket-table-scroll/)
  assert.match(css, /\.inbox-table-mode \.desk-ticket-columns\{flex-direction:column\}/)
  assert.match(css, /\.inbox-table-mode \.desk-ticket-list\{flex:1 1 auto;width:auto/)
  assert.match(css, /\.ticket-table-scroll\{[^}]*overflow:auto/)
})

test('A2-E-1 SLA phone cards carry per-value labels', async () => {
  const sla = await read('SlaPoliciesAdmin.tsx')
  const css = await read('ui-wave4.css')
  for (const label of ['Policy','Department','Priority','First response','Update','Resolution','Hours','Warn','Created','Actions'])
    assert.ok(sla.includes(`data-label="${label}"`), label)
  assert.match(css, /\.sla-table thead th\{position:absolute/)
})
