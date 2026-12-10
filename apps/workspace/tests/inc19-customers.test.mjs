import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

async function read(relative) {
  return readFile(new URL(relative, import.meta.url), 'utf8')
}

// Read the first candidate that exists: the pushed-repo layout puts
// every increment's files in the repo tree, while a run from the
// increment folder reads the sibling increment-22 delta instead.
async function readFirst(candidates) {
  let lastError
  for (const candidate of candidates) {
    try {
      return await read(candidate)
    } catch (e) {
      lastError = e
    }
  }
  throw lastError
}

async function loadTs(relative) {
  const src = await read(relative)
  const js = ts.transpileModule(src, {
    compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022},
  }).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}

const helpers = await loadTs('../src/customerDirectory.ts')
const {
  AZ_LETTERS,
  VIEW_LABELS,
  SORT_LABELS,
  initialOf,
  formatMinutes,
  happinessLabel,
  happinessTone,
  channelLabel,
  exportFileName,
  directoryQuery,
  importHeaderErrors,
} = helpers

const customers = await read('../src/Customers.tsx')
const stats = await read('../src/CustomerStats.tsx')
const tabs = await read('../src/CustomerProfileTabs.tsx')
const accounts = await read('../src/CustomerAccounts.tsx')
const dataAdmin = await read('../src/CustomerDataAdmin.tsx')
const bridge = await read('../../../services/bridge/priyo_bridge/customer_directory.py')
const css = await read('../src/zoho-inc19.css')
// Account search/create live in increment 22; this increment must not
// duplicate those routes — read its delta to assert they exist there.
// Candidates: pushed-repo layout first, sibling increment folder second.
const contracts = await readFirst([
  '../../../services/bridge/priyo_bridge/contracts.py',
  '../../../../increment-22/services/bridge/priyo_bridge/contracts.py',
])

// ------------------------------------------------------------ A–Z jump

test('initialOf maps names to A–Z and everything else to #', () => {
  assert.equal(initialOf('Amina Rahman'), 'A')
  assert.equal(initialOf('  zubair'), 'Z')
  assert.equal(initialOf('123 Corp'), '#')
  assert.equal(initialOf(''), '#')
  assert.equal(initialOf('Élodie'), 'É')
})

test('AZ_LETTERS is A–Z plus #', () => {
  assert.equal(AZ_LETTERS.length, 27)
  assert.equal(AZ_LETTERS[0], 'A')
  assert.equal(AZ_LETTERS[26], '#')
})

// ------------------------------------------------------------ formatting

test('formatMinutes renders minutes, hours and days, never a bare number', () => {
  assert.equal(formatMinutes(null), '—')
  assert.equal(formatMinutes(undefined), '—')
  assert.equal(formatMinutes(0), '0m')
  assert.equal(formatMinutes(45), '45m')
  assert.equal(formatMinutes(65), '1h 5m')
  assert.equal(formatMinutes(120), '2h')
  assert.equal(formatMinutes(1500), '1d 1h')
  assert.equal(formatMinutes(2880), '2d')
})

test('happinessLabel and happinessTone agree and never invent a rating', () => {
  assert.equal(happinessLabel(null), 'No ratings yet')
  assert.equal(happinessTone(null), 'none')
  assert.equal(happinessLabel(4.8), 'Delighted')
  assert.equal(happinessTone(4.8), 'good')
  assert.equal(happinessLabel(3.5), 'Mixed')
  assert.equal(happinessTone(3.5), 'okay')
  assert.equal(happinessLabel(1.5), 'Very unhappy')
  assert.equal(happinessTone(1.5), 'bad')
})

test('channelLabel names every traffic channel', () => {
  assert.equal(channelLabel('email'), 'Email')
  assert.equal(channelLabel('whatsapp'), 'WhatsApp')
  assert.equal(channelLabel('unknown-channel'), 'Other')
})

test('exportFileName is dated and directoryQuery only sends non-defaults', () => {
  assert.equal(exportFileName(new Date('2026-12-05T00:00:00Z')), 'priyo-customers-2026-12-05.csv')
  assert.equal(directoryQuery({}), '')
  assert.equal(directoryQuery({view: 'all', sort: 'name', page: 1}), '')
  assert.equal(directoryQuery({q: 'amina', initial: 'A', view: 'mine', sort: 'recent', page: 2}),
    '?q=amina&initial=A&view=mine&sort=recent&page=2')
})

test('importHeaderErrors requires firstname and email columns', () => {
  assert.deepEqual(importHeaderErrors(['FirstName', 'Email', 'Phone']), [])
  assert.deepEqual(importHeaderErrors(['name', 'mail']), [
    'The CSV needs a firstname column.',
    'The CSV needs an email column.',
  ])
})

// ------------------------------------------------------------ static wiring

test('Customers.tsx wires the directory, views, A–Z, tabs and data admin', () => {
  for (const needle of [
    '/desk/customer-directory', '/desk/customer-views', '/desk/customers/',
    'CustomerAccounts', 'CustomerDataAdmin', 'CustomerProfileTabs', 'CustomerStats',
    'AZ_LETTERS', 'VIEW_LABELS', 'Mark as spam', 'Mark as favourite', 'Follow',
    'Delete customer', 'No customers in this view',
  ]) assert.ok(customers.includes(needle), `Customers.tsx missing: ${needle}`)
  // The old search-only empty state is gone: the directory browses.
  assert.ok(!customers.includes('Enter at least two characters of their name or email.'),
    'Customers.tsx still shows the search-only empty state')
})

test('stats, tabs, accounts and data admin call the increment-19 endpoints', () => {
  assert.ok(stats.includes('/desk/customers/${customerId}/stats'))
  assert.ok(stats.includes('tickets_analysed'))
  assert.ok(stats.includes('Not enough') || stats.includes('not counted'))
  for (const needle of ['/history', '/activities', '/interactions', '/desk/tickets?customer_id='])
    assert.ok(tabs.includes(needle), `CustomerProfileTabs.tsx missing: ${needle}`)
  assert.ok(accounts.includes('/desk/accounts?q='))
  assert.ok(accounts.includes('/desk/customer-accounts/${id}'))
  assert.ok(accounts.includes('/desk/accounts'), 'account create endpoint')
  assert.ok(dataAdmin.includes('/desk/customer-directory/export'))
  assert.ok(dataAdmin.includes('/desk/customer-directory/import?confirm='))
  assert.ok(dataAdmin.includes('Preview only') || dataAdmin.includes('Preview import'))
})

test('bridge exposes every endpoint the frontend calls', () => {
  for (const route of [
    "'/customer-directory'", "'/customer-directory/export'", "'/customer-directory/import'",
    "'/customer-accounts/{account_id}'", "'/customers/{customer_id}/stats'",
    "'/customers/{customer_id}/history'", "'/customers/{customer_id}/interactions'",
    "'/customers/{customer_id}/activities'", "'/customers/{customer_id}/follow'",
    "'/customers/{customer_id}/unfollow'", "'/customers/{customer_id}/followers'",
    "'/customers/{customer_id}/favorite'", "'/customers/{customer_id}/unfavorite'",
    "'/customers/{customer_id}/spam'", "'/customers/{customer_id}/unspam'",
    "'/customers/{customer_id}/flags'", "'/customer-views'",
    "'/customer-views/{view_id}/delete'", "'/customers/{customer_id}/delete'",
  ]) assert.ok(bridge.includes(route), `customer_directory.py missing route: ${route}`)
})

test('account search/create are NOT duplicated here — they live in increment 22', () => {
  assert.ok(!bridge.includes("'/accounts'"), 'customer_directory.py duplicates the inc-22 /desk/accounts route')
  assert.ok(contracts.includes("@router.get('/accounts')"), 'inc-22 contracts.py lost the account search route')
  assert.ok(contracts.includes("def create_account"), 'inc-22 contracts.py lost the account create route')
})

test('bridge uses workspace.timestamp for stored datetimes, never raw comparisons', () => {
  assert.ok(bridge.includes('from .workspace import audit, timestamp'))
  assert.ok(bridge.includes('timestamp(row.created_at)'))
  assert.ok(bridge.includes('timestamp(r.created_at)'))
  assert.ok(!bridge.includes('row.created_at <') && !bridge.includes('row.created_at >'),
    'raw naive/aware datetime comparison present')
})

test('zoho-inc19.css uses design tokens only — no literal colours', () => {
  assert.ok(!/#[0-9a-fA-F]{3,8}\b/.test(css), 'literal hex colour in zoho-inc19.css')
  assert.ok(!/\brgb\(/.test(css), 'rgb() colour in zoho-inc19.css')
  assert.ok(css.includes('var(--cx-color-'), 'no design tokens used')
})

test('no new CSS lands in the shared design files from this increment', async () => {
  const designSystem = await read('../src/design-system.css')
  const designTokens = await read('../src/design-tokens.css')
  assert.ok(!designSystem.includes('cx-customer-stats'), 'inc-19 styles leaked into design-system.css')
  assert.ok(!designTokens.includes('cx-customer-stats'), 'inc-19 styles leaked into design-tokens.css')
})

test('D14 — Happiness copy says "No ratings yet" once, not twice', () => {
  assert.ok(!stats.includes('no ratings left yet'), 'the redundant second phrase is gone from CustomerStats')
  assert.ok(stats.includes("happinessLabel(stats.happiness.average_rating)"), 'the single phrase still comes from happinessLabel')
})
