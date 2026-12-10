import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

const src = async (name) => readFile(new URL(`../src/${name}`, import.meta.url), 'utf8')
const count = (text, needle) => text.split(needle).length - 1

test('D12 — portal "Your requests" heading never splits a word', async () => {
  const css = await src('portal.css')
  // The heading gets its own full-width row in the 300px queue column.
  assert.match(css, /\.portal-queue h1\{[^}]*flex:1 1 100%/)
  assert.match(css, /\.portal-queue h1\{[^}]*overflow-wrap:normal/)
  assert.match(css, /\.portal-queue h1\{[^}]*word-break:normal/)
  assert.match(css, /\.portal-queue>header\{flex-wrap:wrap\}/)
  // The ticket-thread heading keeps its own rule; the queue heading must
  // not inherit the old overflow-wrap:anywhere that split "requests".
  assert.doesNotMatch(css, /\.portal-queue h1,[^}]*overflow-wrap:anywhere/)
  // Request titles may still break, but only as a last resort for one
  // unbreakable word — never mid-word for ordinary words.
  assert.match(css, /\.portal-request>b\{[^}]*overflow-wrap:break-word/)
  assert.doesNotMatch(css, /\.portal-request>b\{[^}]*overflow-wrap:anywhere/)
})

test('D13 — portal gate links are separated, never glued together', async () => {
  const portal = await src('CustomerPortal.tsx')
  const css = await src('portal.css')
  assert.match(portal, /<nav className="portal-gate-links"[^>]*>/)
  assert.ok(portal.includes('<a href="/help">Help center</a>'), 'Help center link kept')
  assert.ok(portal.includes('<a href="#tickets">Agent workspace</a>'), 'Agent workspace link kept')
  const nav = portal.slice(portal.indexOf('<nav className="portal-gate-links"'), portal.indexOf('</nav>', portal.indexOf('<nav className="portal-gate-links"')))
  assert.ok(nav.includes('Help center') && nav.includes('Agent workspace'), 'both links live inside the separated nav')
  assert.match(css, /\.portal-gate-links\{[^}]*gap:8px 20px/)
  assert.match(css, /\.portal-gate-links a\{[^}]*white-space:nowrap/)
})

test('D15 — customers table becomes labelled cards on a phone', async () => {
  const customers = await src('Customers.tsx')
  for (const label of ['Customer', 'Email', 'Phone', 'Support history']) {
    assert.ok(customers.includes(`data-label="${label}"`), `DirectoryTable cell carries data-label="${label}"`)
  }
  const css = await src('ui-fix-portal.css')
  const main = await src('main.tsx')
  assert.ok(main.includes("import './ui-fix-portal.css'"), 'ui-fix-portal.css is wired into main.tsx')
  assert.match(css, /@media \(max-width: 760px\)/)
  assert.match(css, /\.desk-customers \.customer-table \{[^}]*min-width: 0/)
  assert.match(css, /\.desk-customers \.customer-table td::before \{[^}]*content: attr\(data-label\)/)
  assert.match(css, /\.desk-customers \.customer-table thead \{[^}]*clip: rect\(0 0 0 0\)/)
  // The Contracts table reuses .customer-table, so its cells get labels too.
  const contracts = await src('Contracts.tsx')
  for (const label of ['Contract', 'Account', 'Support plan', 'End date', 'Expiry', 'Tickets']) {
    assert.ok(contracts.includes(`data-label="${label}"`), `Contracts table cell carries data-label="${label}"`)
  }
})

test('D17 — Knowledge auto-selects its first article on desktop only', async () => {
  const knowledge = await src('Knowledge.tsx')
  // Desktop-only: below 761px opening an article hides the list.
  assert.match(knowledge, /matchMedia\('\(min-width:761px\)'\)/)
  assert.match(knowledge, /void open\(rows\[0\]\.id\)/)
  // Guarded: only when there are rows, nothing is open, and the user
  // has not just backed out of the reader.
  assert.match(knowledge, /!rows\.length\|\|article\|\|articleLoading\|\|autoSelectDone\.current/)
  assert.match(knowledge, /section!=='articles'\|\|tab!=='published'/)
  // A new search re-arms it; "Back to articles" disarms it.
  assert.ok(knowledge.includes('autoSelectDone.current=false;setQuery'), 'new search re-arms auto-select')
  assert.ok(knowledge.includes('autoSelectDone.current=true;articleRequest.current++'), 'Back to articles disarms auto-select')
  // The empty state survives for the genuinely-empty case.
  assert.ok(knowledge.includes('<h2>Select an article</h2>'), 'empty state kept when there are no articles')
  assert.match(knowledge, /!rows\.length\?<div className="desk-empty">/)
})

test('D18 — widget admin preview launcher shows its whole label', async () => {
  const admin = await src('WidgetAdmin.tsx')
  assert.match(admin, /className="widget-launcher widget-primary widget-preview-launcher"/)
  const css = await src('ui-fix-portal.css')
  // A pill that sizes to its label, not the live widget's 56px coin.
  assert.match(css, /\.widget-preview-launcher \{[^}]*width: auto/)
  assert.match(css, /\.widget-preview-launcher \{[^}]*min-height: 44px/)
  assert.match(css, /\.widget-preview-launcher \{[^}]*border-radius: 999px/)
  assert.match(css, /\.widget-preview-launcher \{[^}]*white-space: nowrap/)
})

test('D19 — Contracts search placeholder reads in full', async () => {
  const contracts = await src('Contracts.tsx')
  assert.ok(contracts.includes('placeholder="Search contracts…"'), 'short placeholder that fits the field')
  assert.ok(!contracts.includes('placeholder="Search name, number, account…"'), 'old truncating placeholder gone')
  const css = await src('ui-fix-portal.css')
  assert.match(css, /\.cx-contracts > header \.desk-search \{[^}]*flex: 1 1 280px/)
  assert.match(css, /\.cx-contracts > header \.desk-search \{[^}]*min-width: 220px/)
})

test('D21 — Feeds composer label is not duplicated as a placeholder', async () => {
  const feeds = await src('TeamFeeds.tsx')
  // The visible label is the only place the text appears now.
  assert.equal(count(feeds, 'Share an update with your team…'), 1, 'label text appears exactly once')
  assert.doesNotMatch(feeds, /placeholder="Share an update with your team/)
  assert.ok(feeds.includes('<label htmlFor="hq-feed-body">Share an update with your team…</label>'), 'accessible label kept')
  assert.ok(feeds.includes('id="hq-feed-body"'), 'textarea still labelled by that label')
})
