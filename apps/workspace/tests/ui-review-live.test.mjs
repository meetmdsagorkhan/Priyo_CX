// Live UI review (22 Dec 2026): portal sign-in, sign-out, menus closing, plain copy.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync, readdirSync} from 'node:fs'
const src = f => readFileSync(new URL('../src/' + f, import.meta.url), 'utf8')

test('customer portal signs in with its own card and has no dead classic links', () => {
  const portal = src('CustomerPortal.tsx')
  assert.ok(portal.includes('<LocalSignIn audience="customer" embedded'))
  assert.ok(!portal.includes('/#password_reset'))
  assert.ok(!portal.includes('/#signup'))
  assert.ok(portal.includes('className="rail-signout" aria-label="Sign out"'))
  const signin = src('LocalSignIn.tsx')
  assert.ok(signin.includes("audience==='customer'"))
  assert.ok(signin.includes("addEventListener('hashchange'"))
})

test('top bar menus close on navigation and on an outside click', () => {
  const bar = src('TopBar.tsx')
  assert.ok(bar.includes("addEventListener('hashchange'"))
  assert.ok(bar.includes("addEventListener('pointerdown'"))
})

test('every channel chart names the API channel', () => {
  for (const f of ['Dashboards.tsx', 'HqDashboard.tsx', 'Pulse.tsx', 'Reports.tsx', 'StaticReports.tsx'])
    assert.match(src(f), /api: ?'API channel'/, f)
})

test('screens do not show internal words to staff or customers', () => {
  const banned = [/test transport/i, /native (account|ticket|knowledge|category|composer|business)/i, /Increment \d+/, /analytics endpoint/, /by the bridge/i, /bridge-side/i]
  for (const f of readdirSync(new URL('../src/', import.meta.url)).filter(f => f.endsWith('.tsx'))) {
    // Only quoted UI strings and JSX text: comments and identifiers may still name the parts.
    const text = src(f).split('\n').filter(l => !/^\s*(\/\/|\*|\/\*)/.test(l)).join('\n').replace(/\{\/\*[\s\S]*?\*\/\}/g, '')
    for (const b of banned) assert.ok(!b.test(text), `${f}: ${b}`)
  }
})

// Tester's end-to-end run (22 Dec 2026).
test('ticket links and merges use the ticket number staff can see', () => {
  const links = src('CaseLinks.tsx')
  assert.ok(src('ticketNumber.ts').includes("q:'number:'+value") && links.includes("from './ticketNumber'"))
  // Incidents, approvals, forms, guides and contracts take the number too, never a raw "ticket ID".
  for (const f of ['Editor.tsx', 'Detail.tsx', 'Contracts.tsx']) {
    assert.ok(src(f).includes("from './ticketNumber'"), f)
    assert.ok(!src(f).includes('Number(ticket)') && !src(f).includes('Ticket ID'), f)
  }
  assert.ok(links.includes('Ticket number to merge') && links.includes('Ticket number to link'))
  assert.ok(!links.includes('This ticket is the survivor'))
})

test('a list narrowed to one ticket says so and can show all tickets again', () => {
  assert.ok(src('TicketDesk.tsx').includes('Showing only ticket #') && src('TicketDesk.tsx').includes('Show all tickets'))
})

test('customer profile: name at the top, a way back, and a portal access link', () => {
  const c = src('Customers.tsx')
  assert.ok(c.includes('All customers</button><h2>{selected.name}</h2>'))
  assert.ok(c.includes('/core/customers/${id}/portal-link'))
  assert.ok(!c.includes('shown in this scan'))
})

test('knowledge: "New article" from the published list; second manager normally approves, sole manager may self-approve (D53)', () => {
  const k = src('Knowledge.tsx')
  assert.ok(k.includes("'New article'"))
  // A2-D-2: self-approve is offered only when no second manager exists.
  assert.ok(k.includes('Another manager must approve your draft'))
  assert.ok(k.includes('d.other_managers_exist===false'))
  assert.ok(k.includes('Self-approve (sole manager)'))
  assert.ok(k.includes('recorded in the audit log'))
  assert.ok(!k.includes('<p>Native article'))
})

test('status and priority choices are shown as words, not raw values', () => {
  for (const f of ['MacroEditor.tsx', 'Automation.tsx', 'RoutingRulesAdmin.tsx', 'SlaPoliciesAdmin.tsx'])
    assert.ok(!src(f).includes('>{p.name}</option>') && !src(f).includes('>{s.name}</option>'), f)
})

test('fonts are served as files: the live security policy blocks embedded (data:) fonts', () => {
  const config = readFileSync(new URL('../vite.config.ts', import.meta.url), 'utf8')
  assert.ok(config.includes('assetsInlineLimit') && config.includes('woff2'))
})
