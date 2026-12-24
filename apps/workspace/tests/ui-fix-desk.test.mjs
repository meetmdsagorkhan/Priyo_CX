/* UI fix — ticket workspace batch (audit D1–D8, D16): frontend tests.
 * Pure helpers from ticketCore.ts and draftText.ts plus static wiring
 * checks on the edited TSX and the new CSS: no DOM, no network. */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import ts from 'typescript'
import {inlineDatetime} from './load-module.mjs'

async function loadTs(relative) {
  const src = await inlineDatetime(await readFile(new URL(relative, import.meta.url), 'utf8'))
  const js = ts.transpileModule(src, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}

const { sortTickets } = await loadTs('../src/ticketCore.ts')
const { restoreDraftMode } = await loadTs('../src/draftText.ts')
const ticketDesk = await readFile(new URL('../src/TicketDesk.tsx', import.meta.url), 'utf8')
const ticketViews = await readFile(new URL('../src/TicketViews.tsx', import.meta.url), 'utf8')
const detailTabs = await readFile(new URL('../src/TicketDetailTabs.tsx', import.meta.url), 'utf8')
const ticketActions = await readFile(new URL('../src/TicketActions.tsx', import.meta.url), 'utf8')
const inboxNav = await readFile(new URL('../src/InboxNavigation.tsx', import.meta.url), 'utf8')
const deskCss = await readFile(new URL('../src/ui-fix-desk.css', import.meta.url), 'utf8')

function rows() {
  return [
    { updated_at: '2026-12-05T10:00:00Z', created_at: '2026-12-05T10:00:00Z', state_type: 'open' },
    { updated_at: '2026-12-05T08:00:00Z', created_at: '2026-12-05T08:00:00Z', state_type: 'open' },
    { updated_at: '2026-12-05T07:00:00Z', created_at: '2026-12-05T07:00:00Z', state_type: 'closed' },
    { updated_at: '2026-12-05T09:00:00Z', created_at: '2026-12-05T09:00:00Z', state_type: 'new' },
  ]
}

test('D8: waiting sort puts the oldest waiting ticket first and closed tickets last', () => {
  const asc = sortTickets(rows(), 'waiting', 'asc')
  assert.deepEqual(asc.map((r) => r.created_at), [
    '2026-12-05T08:00:00Z',
    '2026-12-05T09:00:00Z',
    '2026-12-05T10:00:00Z',
    '2026-12-05T07:00:00Z',
  ])
  const desc = sortTickets(rows(), 'waiting', 'desc')
  assert.deepEqual(desc.map((r) => r.created_at), [
    '2026-12-05T10:00:00Z',
    '2026-12-05T09:00:00Z',
    '2026-12-05T08:00:00Z',
    '2026-12-05T07:00:00Z',
  ])
})

test('D8: the queue offers a Longest waiting sort', () => {
  assert.match(ticketViews, /key: 'waiting', label: 'Longest waiting'/)
})

test('D1: the composer is a collapsible, resizable dock with a slim bar', () => {
  assert.match(ticketDesk, /composer-collapsed-bar/)
  assert.match(ticketDesk, /aria-label="Expand composer"/)
  assert.match(ticketDesk, /aria-label="Collapse composer"/)
  assert.match(ticketDesk, /aria-label="Drag to resize the composer"/)
  assert.match(ticketDesk, /priyo:composer-open/)
  assert.match(ticketDesk, /priyo:composer-height/)
  assert.match(deskCss, /\.conversation-timeline\{flex:1 1 auto;min-height:220px\}/)
  assert.match(deskCss, /\.desk-composer\{flex:0 0 auto;max-height:55%/)
  assert.match(deskCss, /\.inc16-detail-tabs\{flex:0 0 auto;max-height:45%/)
})

test('D1: the detail-tabs dock collapses and shows a resolution summary', () => {
  assert.match(detailTabs, /detail-dock-collapsed/)
  assert.match(detailTabs, /aria-label=\{open \? 'Collapse ticket details' : 'Expand ticket details'\}/)
  assert.match(detailTabs, /Resolution: \$\{latestResolution/)
  assert.match(ticketDesk, /open=\{tabsOpen\} onToggle=\{setTabsOpenStored\}/)
})

test('D2: a live-chat ticket has a working reply composer in the ticket', () => {
  assert.match(ticketDesk, /\/chat\/tickets\/\$\{conversation\.ticket\.id\}\/session/)
  assert.match(ticketDesk, /\/chat\/sessions\/'\s*\+\s*chatSession\.id\s*\+\s*'\/messages'/)
  assert.match(ticketDesk, /\/chat\/sessions\/\$\{chatSession\.id\}\/accept/)
  assert.match(ticketDesk, /Live chat<\/button>/)
  assert.match(ticketDesk, /Accept this chat/)
  assert.match(ticketDesk, /No live chat session is linked to this ticket/)
  assert.match(ticketDesk, /mergedTimeline\(\)/)
  assert.equal(restoreDraftMode(null, false, false, false, false, true), 'chat')
  assert.equal(restoreDraftMode('chat', false, false, false), 'chat')
})

test('D3: Resolve / Reopen is a visible primary action, not only a dropdown', () => {
  assert.match(ticketDesk, />Resolve<\/button>/)
  assert.match(ticketDesk, />Reopen<\/button>/)
  assert.match(ticketDesk, /resolveTicket\(\)/)
  assert.match(ticketActions, /Close ticket/)
  assert.match(ticketActions, /Reopen ticket/)
})

test('D4: the views panel scrolls itself instead of scrolling the stage', () => {
  assert.match(inboxNav, /scrollIntoView\(\{block:'nearest'\}\)/)
  assert.doesNotMatch(inboxNav, /block:'center'/)
  assert.match(deskCss, /\.desk-views\{overflow-y:auto\}/)
})

test('D5: the Reply-all checkbox no longer stretches across the row', () => {
  assert.match(deskCss, /\.inc16-composer-cc input\[type="checkbox"\]\{flex:none/)
})

test('D6: the composer footer wraps and Suggest draft can collapse to icon-only', () => {
  assert.match(deskCss, /\.desk-composer>footer\{flex-wrap:wrap/)
  assert.match(deskCss, /\.composer-btn-label\{display:none\}/)
  assert.match(ticketDesk, /composer-btn-label/)
})

test('D7: Work mode and Layout live behind More, so the queue fits one row', () => {
  assert.match(ticketViews, /More <ChevronDown/)
  assert.match(ticketViews, /moreOpen/)
  // UI redesign (spec §2) supersedes D7's horizontal-scroll toolbar: the
  // bar now wraps and never scrolls; the override lives in ui-redesign.css.
  assert.match(deskCss, /\.inc16-views-bar\{flex-wrap:nowrap;overflow-x:auto/)
})

test('D14: the ticket header keeps the customer name readable on a phone', () => {
  assert.match(deskCss, /@media\(max-width:760px\)\{\s*\n?\s*\.conversation-head-actions a\[aria-label="Open this ticket in a new tab"\]/)
  assert.match(deskCss, /\.conversation-person>div>span\{white-space:nowrap\}/)
})

test('D16: Cc/Bcc placeholders are short and the tab bar never wraps mid-word', () => {
  assert.match(ticketDesk, /placeholder="cc@example\.com"/)
  assert.match(ticketDesk, /placeholder="bcc@example\.com"/)
  assert.doesNotMatch(ticketDesk, /up to 5, comma separated\)"/)
  assert.match(deskCss, /\.inc16-tab-bar\{flex-wrap:nowrap;overflow-x:auto\}/)
})

test('ui-fix-desk.css uses approved tokens only (no literal colours)', () => {
  assert.doesNotMatch(deskCss, /#[0-9a-fA-F]{3,8}\b/)
  assert.doesNotMatch(deskCss, /\brgb\(|\bhsl\(/)
})
