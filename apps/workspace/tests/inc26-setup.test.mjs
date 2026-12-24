import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

async function read(relative) {
  return readFile(new URL(relative, import.meta.url), 'utf8')
}

async function loadTs(relative) {
  const src = await read(relative)
  const js = ts.transpileModule(src, {
    compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022},
  }).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}

const validation = await loadTs('../src/setupValidation.ts')
const {
  SETUP_INDEX,
  searchSetupIndex,
  isValidHexColour,
  isValidDomain,
  isValidTimeWindow,
  unknownTemplateVariables,
  parseHolidayDates,
  SETUP_ENDPOINTS,
} = validation

const home = await read('../src/SetupHome.tsx')
const org = await read('../src/SetupOrg.tsx')
const people = await read('../src/SetupPeople.tsx')
const custom = await read('../src/SetupCustom.tsx')
const data = await read('../src/SetupData.tsx')
const dev = await read('../src/SetupDev.tsx')
const webhooksAdmin = await read('../src/WebhooksAdmin.tsx')
const privacy = await read('../src/SetupPrivacy.tsx')
const personal = await read('../src/SetupPersonal.tsx')
const shared = await read('../src/SetupShared.tsx')
const css = await read('../src/zoho-inc26.css')
const bridgeOrg = await read('../../../services/bridge/priyo_bridge/setup_org.py')
const bridgeCommon = await read('../../../services/bridge/priyo_bridge/setup_common.py')
const bridgeCustom = await read('../../../services/bridge/priyo_bridge/setup_custom.py')

// ------------------------------------------------------------ Setup index
// The index is the contract: every Setup page Zoho lists in §16 that
// Priyo builds must be findable, and the search must match on wording
// an agent would actually type.

test('Setup index covers every built sub-area', () => {
  const titles = new Set(SETUP_INDEX.map(e => e.title))
  for (const needed of [
    'Company', 'Rebranding', 'Business hours', 'Holiday lists', 'Products',
    'Customer happiness', 'Quality board', 'Agents', 'Teams', 'Roles',
    'Profiles', 'Data sharing', 'Modules & tabs', 'Layouts & fields',
    'General settings', 'Notifications', 'Languages', 'Skills',
    'Time tracking', 'Email templates', 'Ticket templates', 'Sandbox',
    'Data backup', 'Migration', 'Bulk action log', 'Exports', 'Recycle bin',
    'Connections', 'Functions', 'Webhooks', 'Mobile', 'Extensions',
    'Data subject requests', 'Read receipts', 'Audit log',
    'Attachments control', 'Trusted domains', 'Email recipients',
    'PII anonymization', 'Allowlist & blocklist', 'My profile',
    'My information', 'Workstation', 'Team & access', 'SLA policies',
    'Routing rules', 'Macros', 'Automation',
    // Helpdesk page (only shown when Priyo Helpdesk runs on its own core)
    'Staff and departments', 'Email', 'Saved replies', 'Helpdesk switches', 'Two-step sign-in',
  ]) assert.ok(titles.has(needed), `missing index entry: ${needed}`)
  assert.equal(SETUP_INDEX.length, 58)
})

test('searchSetupIndex matches on title, blurb and keywords', () => {
  assert.ok(searchSetupIndex('holiday').some(e => e.id === 'holiday-lists'))
  assert.ok(searchSetupIndex('webhook').some(e => e.id === 'webhooks'))
  assert.ok(searchSetupIndex('erasure').some(e => e.id === 'dsr'))
  assert.ok(!searchSetupIndex('gamescope').some(e => e.id === 'gamescope'), 'the Zoho term no longer surfaces the Quality board entry (redesign S11)')
  assert.ok(searchSetupIndex('quality board').some(e => e.id === 'gamescope'))
  assert.ok(searchSetupIndex('ticket template').some(e => e.id === 'ticket-templates'))
  assert.equal(searchSetupIndex('zzz-no-such-setting').length, 0)
  assert.equal(searchSetupIndex('').length, SETUP_INDEX.length)
  assert.ok(searchSetupIndex('business hours').every(e => e.page === 'organisation'))
})

test('searchSetupIndex surfaces Admin shortcuts, ranked by word boundary', () => {
  // D14 — "SLA" must find SLA policies first: the title word-boundary
  // match outranks the "sla" keyword in Notifications and the bare
  // substring inside "translation" (Languages).
  const sla = searchSetupIndex('SLA')
  assert.equal(sla[0].id, 'shortcut-sla-policies')
  assert.ok(sla.some(e => e.id === 'notifications'), 'SLA notifications still surface, below the real entry')
  assert.ok(sla.findIndex(e => e.id === 'languages') > sla.findIndex(e => e.id === 'shortcut-sla-policies'), 'the "translation" substring match must not outrank SLA policies')
  assert.ok(searchSetupIndex('routing').some(e => e.id === 'shortcut-routing-rules'))
  assert.ok(searchSetupIndex('macros').some(e => e.id === 'shortcut-macros'))
  assert.ok(searchSetupIndex('automation').some(e => e.id === 'shortcut-automation'))
  const team = searchSetupIndex('team access')
  assert.ok(team.some(e => e.id === 'shortcut-team-access'))
  // Shortcut entries link out instead of opening a Setup page.
  assert.equal(searchSetupIndex('SLA')[0].href, '#operations/sla')
  assert.equal(searchSetupIndex('SLA')[0].page, undefined)
})

// ------------------------------------------------------------ validators

test('isValidHexColour accepts #RRGGBB only', () => {
  assert.equal(isValidHexColour('#196e4b'), true)
  assert.equal(isValidHexColour('#FFFFFF'), true)
  for (const bad of ['green', '#196', '#196e4b0', '196e4b', '#gggggg', '']) {
    assert.equal(isValidHexColour(bad), false, bad)
  }
})

test('isValidDomain accepts real domains only', () => {
  assert.equal(isValidDomain('support.priyo.com'), true)
  assert.equal(isValidDomain('priyo.com'), true)
  for (const bad of ['not a domain', 'http://priyo.com', 'priyo', '.priyo.com', 'priyo..com']) {
    assert.equal(isValidDomain(bad), false, bad)
  }
})

test('isValidTimeWindow checks HH:MM ranges', () => {
  assert.equal(isValidTimeWindow('09:00-18:00'), true)
  assert.equal(isValidTimeWindow('18:00-09:00'), false)
  assert.equal(isValidTimeWindow('9:00-18:00'), false)
  assert.equal(isValidTimeWindow('09:00-25:00'), false)
  assert.equal(isValidTimeWindow('09:00'), false)
})

test('unknownTemplateVariables flags only unknown {{variables}}', () => {
  assert.deepEqual(unknownTemplateVariables('Hi {{customer_name}}, ticket {{ticket_number}}.'), [])
  assert.deepEqual(unknownTemplateVariables('Your secret is {{password}}.'), ['password'])
  assert.deepEqual(unknownTemplateVariables('{{ticket_number}} {{ticket_number}} {{nope}}'), ['nope'])
})

test('parseHolidayDates accepts real dates, rejects the rest', () => {
  assert.deepEqual(parseHolidayDates('2026-12-25\n2027-01-01'), {ok: true, dates: ['2026-12-25', '2027-01-01']})
  assert.deepEqual(parseHolidayDates('2026-12-25, 2026-12-25'), {ok: true, dates: ['2026-12-25']})
  assert.equal(parseHolidayDates('2026-02-31').ok, false)
  assert.equal(parseHolidayDates('25/12/2026').ok, false)
  assert.equal(parseHolidayDates('not a date').ok, false)
})

// ------------------------------------------------------------ endpoint map

test('every Setup page calls its own bridge prefix', () => {
  assert.equal(SETUP_ENDPOINTS.org, '/desk/setup/org')
  assert.equal(SETUP_ENDPOINTS.people, '/desk/setup/people')
  assert.equal(SETUP_ENDPOINTS.custom, '/desk/setup/custom')
  assert.equal(SETUP_ENDPOINTS.data, '/desk/setup/data')
  assert.equal(SETUP_ENDPOINTS.dev, '/desk/setup/dev')
  assert.equal(SETUP_ENDPOINTS.privacy, '/desk/setup/privacy')
  assert.equal(SETUP_ENDPOINTS.personal, '/desk/setup/personal')
  for (const [page, prefix] of Object.entries(SETUP_ENDPOINTS)) {
    const src = {org, people, custom, data, dev, privacy, personal}[page]
    assert.ok(src.includes(prefix), `${page} page never calls ${prefix}`)
  }
})

// ------------------------------------------------------------ honesty copy
// Pages must say what is NOT built, in their own words — never claim a
// live feature that is only a record.

test('pages state their honest limits in copy', () => {
  assert.match(org, /quality leaderboard/)
  assert.match(org, /no trial/i)
  assert.match(people, /Priyo Helpdesk/)
  assert.match(custom, /still uses its .*fixed layout/)
  assert.match(data, /Preview — not live|preview/)
  assert.match(data, /not generated here yet|no second environment yet/)
  assert.match(dev, /do not run yet/)
  // round 2.9: webhooks are really sent now; the page says when they are not (switched off, Zammad, no secret key)
  assert.match(webhooksAdmin, /switched off for the helpdesk: nothing is queued or sent/)
  assert.match(privacy, /managed in their own admin pages/)
  assert.match(home, /Lives elsewhere/)
})

test('no page claims a live import, live connection or live execution', () => {
  for (const [name, src] of Object.entries({org, people, custom, data, dev, privacy, personal})) {
    assert.doesNotMatch(src, /live import/i, name)
    assert.doesNotMatch(src, /successfully imported/i, name)
  }
  assert.match(data, /nothing is imported/i)
})

// ------------------------------------------------------------ bridge shape

test('bridge modules share one router prefix family and one storage helper', () => {
  for (const src of [bridgeOrg, bridgeCommon]) {
    assert.ok(src.length > 1000)
  }
  assert.match(bridgeOrg, /prefix='\/cx\/desk\/setup\/org'/)
  assert.match(bridgeCommon, /soft-deleted/)
  assert.match(bridgeCommon, /workspace\.timestamp/)
  assert.match(bridgeCommon, /SQLite drops tzinfo/)
})

// ------------------------------------------------------------ CSS tokens

test('zoho-inc26.css uses design tokens only — no literal colours', () => {
  const literal = css.match(/#[0-9a-fA-F]{3,8}\b/g) || []
  assert.deepEqual(literal, [], `literal colours found: ${literal.join(', ')}`)
  assert.match(css, /var\(--cx-color-primary\)/)
  assert.match(css, /var\(--cx-color-error-surface\)/)
  assert.match(css, /\.cx-setup-home/)
  assert.match(css, /\.cx-setup-index/)
  assert.match(css, /\.cx-setup-list/)
})

// ------------------------------------------------------------ shared bits

test('SetupShared exports the pieces every page relies on', () => {
  for (const name of ['SetupNote', 'Field', 'Toggle', 'GroupPicker', 'useSetupList', 'setupDelete', 'Section', 'Empty']) {
    assert.ok(shared.includes(`export function ${name}`) || shared.includes(`export async function ${name}`), name)
  }
  // Deletes send an empty JSON body: the mutation guard rejects body-less POSTs.
  assert.match(shared, /'POST', \{\}\)/)
})

// ------------------------------------------------------------ supplement:
// Layouts & Fields is audit-verified spec now (ZOHO-AUDIT.md supplement,
// 2026-12-05), not doc-sourced. The bridge must carry the inventoried
// detail: 21 seeded fields, the Testbusiness default layout, the field
// limits, the three rule actions, by-field validation rules, pick-list
// only dependencies, the three permission levels and the four statuses.

test('Layouts spec is audit-verified: seeded fields, default layout, limits', () => {
  assert.match(bridgeCustom, /SEEDED_FIELDS/)
  assert.match(bridgeCustom, /'field-category'/)
  assert.match(bridgeCustom, /'field-sub_category'/)
  assert.match(bridgeCustom, /Testbusiness/)
  assert.match(bridgeCustom, /Ticket Information/)
  assert.match(bridgeCustom, /Additional Information/)
  assert.match(bridgeCustom, /FIELD_LIMITS/)
  assert.match(bridgeCustom, /'lookup': 5/)
  assert.match(bridgeCustom, /'string': 100/)
  assert.match(bridgeCustom, /show_sections/)
  assert.match(bridgeCustom, /set_mandatory/)
  assert.match(bridgeCustom, /by_field/)
  assert.match(bridgeCustom, /PICKLIST_TYPES/)
  assert.match(bridgeCustom, /Read & Write/)
  assert.match(bridgeCustom, /Ticket status will be reset to default on customer reply/)
  assert.match(bridgeCustom, /'Escalated'/)
})

test('SetupCustom renders the supplement detail', () => {
  assert.match(custom, /Create field/)
  assert.match(custom, /Unused fields/)
  assert.match(custom, /Ticket Information/)
  assert.match(custom, /Custom fields left/)
  assert.match(custom, /Read and write/)
  assert.match(custom, /All fields/)
  assert.match(custom, /returns to the default status/)
  assert.match(custom, /Add to first section/)
  assert.match(custom, /Show sections/)
  assert.match(custom, /Make fields required/)
  assert.match(custom, /Apply to help centre/)
})

test('SetupHome renders every section page and the elsewhere list', () => {
  for (const name of ['SetupOrg', 'SetupPeople', 'SetupCustom', 'SetupData', 'SetupDev', 'SetupPrivacy', 'SetupPersonal']) {
    assert.ok(home.includes(name), name)
  }
  assert.match(home, /Search in Setup/)
  assert.match(home, /Automation/)
  assert.match(home, /Automation/)
  assert.match(home, /Marketplace/)
  // Setup copy is for agents: no build numbers in the elsewhere notes (ui-polish.test.mjs checks all copy).
  assert.doesNotMatch(home.slice(home.indexOf('const ELSEWHERE')), /inc-\d/)
})

test('Setup, Operations and an open ticket can be scrolled inside the clipped frame', () => {
  // .desk-stage hides overflow, so each page must be its own scroll area.
  assert.match(css, /\.desk-stage>:is\(\.desk-operations,\.cx-setup-home\)\{flex:1 1 auto;min-height:0;overflow-y:auto\}/)
  assert.match(css, /@media \(max-height:640px\)\{\.desk-stage \.desk-conversation\{overflow-y:auto\}\}/)
})
