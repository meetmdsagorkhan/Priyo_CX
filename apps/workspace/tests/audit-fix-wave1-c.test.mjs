// Audit-fix wave 1, Engineer C: Setup IA (D20), placeholder honesty
// (D21/D56), raw-internal/copy purge (D22/D6), forms (D23), fixed nav
// (D24/D4), Add menu (D28), scroll retention (D46), staff (D14),
// template validation (D44), Activities/Contracts (D30), Notices and
// Marketplace craft (D34/D29). Guard: these patterns must not return.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile, readdir} from 'node:fs/promises'
import ts from 'typescript'
import {inlineDatetime} from './load-module.mjs'

async function read(relative) { return readFile(new URL(relative, import.meta.url), 'utf8') }
async function loadTs(relative) {
  const src = await inlineDatetime(await read(relative))
  const js = ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}
const {SETUP_INDEX} = await loadTs('../src/setupValidation.ts')
const present = await loadTs('../src/present.ts')
const hqTypes = await read('../src/hqTypes.ts')

const srcDir = new URL('../src/', import.meta.url)
// ChannelPlatform.tsx renders the Connected channels section of Setup › Channels (Wave 2).
const setupFiles = (await readdir(srcDir)).filter(f => /^Setup.*\.tsx$/.test(f) || f === 'ChannelPlatform.tsx')
const setupSources = {}
for (const f of setupFiles) setupSources[f] = await read('../src/' + f)
const home = setupSources['SetupHome.tsx']
const shared = setupSources['SetupShared.tsx']
const topBar = await read('../src/TopBar.tsx')
const topNavCss = await read('../src/ui-topnav.css')
const marketplace = await read('../src/Marketplace.tsx')

function stripComments(src) {
  return src.replace(/\/\*[\s\S]*?\*\//g, m => m.replace(/[^\n]/g, ' '))
    .split('\n').filter(l => !/^\s*(\/\/|\*)/.test(l)).join('\n')
}

// ---------------------------------------------------------------- D20
test('D20: all 58 Setup cards land on a named, anchored section', () => {
  assert.equal(SETUP_INDEX.length, 58, '53 cards + 5 admin shortcuts')
  // Every Section title in the Setup screens, slugified the way
  // present.sectionAnchor does it — the anchor a card carries must
  // resolve to a real rendered section.
  const sectionAnchors = new Set()
  for (const src of Object.values(setupSources)) {
    for (const m of src.matchAll(/<Section title="([^"]+)"/g)) {
      sectionAnchors.add(present.sectionAnchor(m[1]).replace('setup-section-', ''))
    }
  }
  let landed = 0
  for (const entry of SETUP_INDEX) {
    if (entry.page) {
      assert.ok(entry.anchor, `${entry.title} card has no anchor`)
      assert.ok(sectionAnchors.has(entry.anchor),
        `${entry.title} anchor "${entry.anchor}" matches no Section title`)
      landed++
    } else {
      assert.match(entry.href, /^#(setup|operations)\//, `${entry.title} shortcut href`)
      if (entry.href.startsWith('#setup/')) {
        const anchor = entry.href.split('/')[2]
        assert.ok(sectionAnchors.has(anchor), `${entry.title} shortcut anchor "${anchor}"`)
      }
      landed++
    }
  }
  assert.equal(landed, 58, '58/58 cards land on their named section')
})

test('D20/D46: deep link, card title, highlight and scroll reset are wired', () => {
  assert.match(home, /#setup\/\$\{entryPage\}\/\$\{entryAnchor\}/, 'card click deep-links to its section')
  assert.match(home, /card \? card\.title : current\?\.title/, 'page title is the card name when anchored')
  assert.match(home, /scrollIntoView/, 'anchor landing scrolls the section into view')
  assert.match(home, /cx-setup-section-highlight/, 'landed section is highlighted')
  assert.match(home, /container\.scrollTo\(\{top: 0\}\)/, 'route change scrolls Setup to top (D46)')
  assert.match(shared, /id=\{sectionAnchor\(title\)\}/, 'sections are addressable')
})

// ---------------------------------------------------------------- D21
test('D21/D56: preview modules are labelled at the entry point', () => {
  const previewCards = SETUP_INDEX.filter(e => e.preview).map(e => e.id)
  for (const id of ['functions', 'mobile', 'layouts-fields', 'data-sharing']) {
    assert.ok(previewCards.includes(id), `${id} hub card must be labelled Preview`)
  }
  assert.match(home, /PreviewBadge/, 'hub cards render the Preview badge')
  assert.match(topBar, /preview:true/, 'Social/Marketplace flagged in nav data')
  assert.match(topBar, /Preview — not live/, 'More menu labels preview modules')
  for (const key of ['social', 'marketplace']) {
    assert.match(hqTypes, new RegExp(`key: '${key}'[^}]*preview: true`), `${key} launcher entry labelled`)
  }
  assert.match(marketplace, /PreviewBadge/, 'Marketplace header labelled')
  assert.match(marketplace, /Add \(preview\)|added to your list \(preview\)/, 'install does not imply a live integration')
  assert.doesNotMatch(stripComments(marketplace), />Install</, 'no bare Install button')
})

// ------------------------------------------------------------- D22/D6
test('D22/D6: raw internals and engineering copy do not reach the UI', async () => {
  const banned = [
    /\{(sandbox|drill|item|entry|row)\.(status|state)\}/, /scripts\/[\w.]+\.(py|sh)/,
    /admin_security/, /bridge-held/, /Testbusiness/, /BRIDGE_CORE_SECRET_KEY/,
    /ai_eval_programme/, /Agent #|Account #|Customer #|Department #/,
    /\b1 minutes\b/, /no separate Teams entity/, /loaded page/,
    /not wired/, /registry entry/, /live-connected/, /live-qualification/,
    />\{String\(\w+\.data\./, /\{entry\.actor_id\}/, /\{entry\.created_at\}/,
    /customer \{Number\(item\.data\.customer_id\)\}/,
    // D22 remainder (wave1 gap-fix): moderation/recycle raw ids + ISO dates.
    /Member #/, /Target \{report\.target_id\}/, /#\{report\.reporter_id\}/,
    /deleted \{String\(row\.deleted_at/, /String\(row\.(title|body) \|\| row\.id\)/,
  ]
  const files = [...setupFiles, 'Marketplace.tsx', 'Social.tsx', 'Activities.tsx',
    'Contracts.tsx', 'TopBar.tsx', 'setupValidation.ts', 'TicketQueues.tsx',
    'Pulse.tsx', 'NewTicket.tsx', 'KbManage.tsx', 'DeepDive.tsx',
    'StaffCommunity.tsx']
  for (const f of files) {
    const text = stripComments(await read('../src/' + f))
    for (const pattern of banned) {
      assert.doesNotMatch(text, pattern, `${f} must not render ${pattern}`)
    }
  }
  // The one backend string that leaked to the UI is fixed at source.
  const zia = await read('../../../services/bridge/priyo_bridge/zia.py')
  assert.doesNotMatch(zia, /ai_eval_programme\.py|Zia Agents/, 'zia.py user-facing strings')
})

test('D22: presentation layer never renders undefined or raw codes', () => {
  assert.equal(present.label('not_created'), 'Not created yet')
  assert.equal(present.label('not_run'), 'Not run yet')
  assert.equal(present.label('in_review'), 'In review')
  assert.equal(present.label('some_new_code'), 'Some new code')
  assert.equal(present.label(undefined), 'Not set')
  assert.equal(present.text(undefined), 'Not set')
  assert.equal(present.text(null, '—'), '—')
  assert.equal(present.text('undefined'), 'Not set')
  assert.equal(present.personName(undefined), 'Name unavailable')
  assert.match(present.presentDateTime('2026-12-23T10:00:00Z'), /2026/)
  assert.equal(present.presentDateTime('not a date'), '')
  assert.equal(present.presentDateTime(null), '')
  assert.equal(present.sectionAnchor('Layouts & fields'), 'setup-section-layouts-and-fields')
})

// ---------------------------------------------------------------- D23
test('D23: persistent labels, required markers, proportional widths', async () => {
  assert.match(shared, /required\?/, 'Field gains required support')
  assert.match(shared, /cx-required/, 'required marker rendered')
  assert.match(shared, /InlineField/, 'inline forms get persistent labels')
  const css = await read('../src/zoho-inc26.css')
  assert.match(css, /\.cx-setup-inline\{display:flex/, 'inline forms are not a full-width grid')
  assert.doesNotMatch(css.slice(css.indexOf('Audit-fix wave 1')), /width:100%.*input|860px/,
    'no full-width single-value inputs in the fix block')
  assert.match(css, /input\[type="number"\]\{width:120px\}/, 'number inputs are proportional')
  // No placeholder-only inline create fields remain in Setup screens:
  // every placeholder input sits inside a Field/InlineField label.
  for (const [name, src] of Object.entries(setupSources)) {
    for (const line of src.split('\n')) {
      if (line.includes('placeholder=') && line.includes('<input') &&
          !line.includes('Field') && !line.includes('aria-label')) {
        assert.fail(`${name}: placeholder-only input: ${line.trim().slice(0, 120)}`)
      }
    }
  }
})

// ---------------------------------------------------------------- D24
test('D24/D4: fixed top nav, one More, stable contents', () => {
  assert.match(topBar, /items\.filter\(item=>!item\.secondary\)/,
    'bar renders primary modules only — visiting a module never inserts/shifts items')
  assert.match(topNavCss, /\.topnav-link\.topnav-secondary\{display:none\}/)
  assert.doesNotMatch(topBar, /More top bar actions|hq-topbar-more/, 'only one More')
  assert.equal((topBar.match(/<span>More<\/span>/g) || []).length, 1, 'one More button')
  assert.match(topBar, /All Priyo Helpdesk modules/, 'launcher reachable from the one More')
})

// ---------------------------------------------------------------- D28
test('D28: every Add action opens its create form directly', async () => {
  const block = hqTypes.slice(hqTypes.indexOf('QUICK_ADD_ACTIONS:'), hqTypes.indexOf('LAUNCHER_MODULES'))
  const hrefs = [...block.matchAll(/href: '([^']+)'/g)].map(m => m[1])
  assert.equal(hrefs.length, 6, 'six Add actions')
  for (const href of hrefs) {
    assert.ok(href === '#tickets/new' || href.includes('?new=1'),
      `Add action must deep-link to its form, got ${href}`)
  }
  for (const [file, opener] of [['Knowledge.tsx', 'openDraftForm()'],
      ['Customers.tsx', 'setAdding(true)'], ['StaffCommunity.tsx', 'setNewOpen(true)'],
      ['TeamFeeds.tsx', 'composerRef.current?.focus()']]) {
    const src = await read('../src/' + file)
    assert.ok(src.includes("hash.includes('?new=1')") && src.includes(opener),
      `${file} opens its create form on ?new=1`)
  }
})

// ---------------------------------------------------------------- D14
test('D14: staff first, destructive actions red with consequence confirms', () => {
  const helpdesk = setupSources['SetupHelpdesk.tsx']
  assert.ok(helpdesk.indexOf('<StaffSection') < helpdesk.indexOf('<TwoStepSection/>'),
    'staff section comes before two-step sign-in')
  assert.match(helpdesk, /cx-danger-action/, 'destructive actions styled red')
  assert.match(helpdesk, /Remove administrator access from/, 'remove-admin confirm names the consequence')
  assert.match(helpdesk, /Switch off \$\{s\.email\}/, 'switch-off confirm names the consequence')
  assert.match(helpdesk, /<Field label="Work email" required>/, 'required marked')
})

// ---------------------------------------------------------------- D44
test('D44: email template errors are field-level and name empty fields', () => {
  const custom = setupSources['SetupCustom.tsx']
  assert.match(custom, /Template name is required\./)
  assert.match(custom, /Subject is required\./)
  assert.match(custom, /Body is required\./)
  assert.match(custom, /error=\{templateErrors\.subject\}/, 'subject error at the field')
  assert.match(custom, /error=\{templateErrors\.body\}/, 'body error at the field')
  assert.match(custom, /Unknown variable in the subject/, 'unknown variable named per field')
})

// ---------------------------------------------------------------- D30
test('D30: Activities/Contracts search, CTAs, count and plan guide', async () => {
  const contracts = await read('../src/Contracts.tsx')
  const activities = await read('../src/Activities.tsx')
  assert.match(contracts, /tab==='contracts'&&<label className="desk-search">/,
    'contracts search only on the Contracts tab')
  assert.doesNotMatch(contracts, /create one on the Support plans tab first/,
    'no dead-end instruction')
  assert.match(contracts, /Create a support plan first/, 'contract form guides to plan creation')
  assert.ok(contracts.indexOf('cx-list-count') < contracts.indexOf('Loading contracts'),
    'count sits with the list, above it')
  assert.doesNotMatch(activities, /Add your first task/, 'no duplicate create CTA')
  assert.match(activities, /cx-sticky-head/, 'sticky header')
  assert.match(contracts, /cx-sticky-head/, 'sticky header/table head')
})

// ------------------------------------------------------------ D34/D29
test('D34/D29: notices search/anchors and marketplace craft', async () => {
  const notices = await read('../src/NoticesView.tsx')
  assert.match(notices, /Search notices/, 'notices are searchable')
  assert.match(notices, /notices-nav/, 'section anchor nav')
  assert.match(notices, /scrollIntoView/, 'anchors scroll to sections')
  const css = await read('../src/zoho-inc26.css')
  assert.match(css, /\.eco-page \.eco-search\{[^}]*border:/, 'search icon inside a bordered field')
  assert.match(css, /\.eco-page \.eco-card\{height:100%/, 'even cards')
  assert.match(marketplace, /eco-card-icon/, 'cards carry an icon')
  assert.match(marketplace, /No triggers available yet\./, 'no empty Triggers heading')
  assert.match(marketplace, /No actions available yet\./, 'no empty Actions heading')
})
