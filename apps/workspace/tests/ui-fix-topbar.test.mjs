/* UI fix — top bar (audit D4, D14): static wiring checks, no DOM, no
 * network. The live behaviour (sticky pinning, 390px fit) is verified
 * against the running preview with Playwright; these tests pin the
 * wiring so a later edit cannot silently drop it.
 *
 * Layout redesign round 2 (Dec 2026): the top bar is now the product
 * navigation, so it can no longer be hidden — the Hide/Show round-trip
 * and its persistence are deleted, not merely moved. The Preferences
 * gear is deleted too: the avatar is the single account/preferences
 * entry. The D4/D14 tests below pin the new wiring instead. */
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

const topBar = await readFile(new URL('../src/TopBar.tsx', import.meta.url), 'utf8')
const css = await readFile(new URL('../src/ui-fix-topbar.css', import.meta.url), 'utf8')
const topnavCss = await readFile(new URL('../src/ui-topnav.css', import.meta.url), 'utf8')
const main = await readFile(new URL('../src/main.tsx', import.meta.url), 'utf8')

test('D4: top bar is sticky at the top of the stage and can never be hidden', () => {
	assert.match(css, /\.hq-topbar\s*\{[^}]*position:\s*sticky;[^}]*top:\s*0;/)
	assert.ok(!topBar.includes('TOPBAR_HIDDEN_KEY'), 'top-bar hidden persistence survives')
	assert.ok(!topBar.includes('hq-topbar-hidden'), 'hidden strip survives')
	assert.ok(!topBar.includes('Show top bar'), 'Show top bar control survives')
	assert.ok(!topBar.includes('Hide top bar'), 'Hide top bar control survives')
	assert.ok(!topBar.includes('readHiddenPreference'), 'hidden-preference reader survives')
})

test('D4: search, Add, notifications and the avatar stay reachable in the bar', () => {
	assert.ok(topBar.includes('hq-search-trigger'), 'search trigger missing')
	assert.ok(topBar.includes("aria-label=\"Search everything\""), 'search trigger has no label')
	assert.ok(topBar.includes("aria-label={unread>0?`Notifications"), 'notifications button missing')
	assert.ok(topBar.includes('hq-user-chip'), 'avatar missing')
	assert.ok(topBar.includes('hq-topbar-add'), 'Add control missing')
})

test('D14: below 640px the search collapses to an icon and lower-priority actions move behind a More menu', () => {
	assert.match(css, /@media\s*\(max-width:\s*640px\)/)
	assert.ok(css.includes('.hq-topbar-apps'), 'modules control not marked for collapsing')
	assert.ok(!css.includes('.hq-topbar-more'), 'second More menu must be gone — one More meaning')
	assert.ok(!topBar.includes('More top bar actions'), 'second More menu must be gone')
	assert.ok(topBar.includes('All Priyo Helpdesk modules'), 'All modules missing from the More menu')
	// Search, Add, notifications and the avatar stay visible at phone width.
	assert.ok(topBar.includes('hq-search-trigger'), 'search trigger missing')
	assert.ok(topBar.includes('hq-user-chip'), 'avatar missing')
})

test('D14 (round 2): the Preferences gear is gone — the avatar is the one account entry', () => {
	assert.ok(!topBar.includes('<SlidersHorizontal'), 'Preferences gear survives in TopBar')
	assert.ok(!topBar.includes('hq-topbar-prefs'), 'preferences control survives in TopBar')
	assert.ok(topBar.includes('hq-account-menu'), 'account menu missing')
	assert.ok(topBar.includes('aria-label="Account and preferences"'), 'avatar is not labelled as the account entry')
	assert.ok(topBar.includes("onClick={()=>setPanel('prefs')}"), 'account menu has no Preferences entry')
	assert.ok(topBar.includes('>Preferences<'), 'Preferences label missing from the account menu')
	assert.ok(topnavCss.includes('.hq-topbar .hq-search-trigger{flex:0 1 168px'), 'global search is not a compact trigger')
})

test('top bar fix CSS is wired into main.tsx and uses approved tokens only', () => {
	assert.ok(main.includes("import './ui-fix-topbar.css'"), 'ui-fix-topbar.css not imported by main.tsx')
	assert.ok(!/#[0-9a-fA-F]{3,8}\b/.test(css), 'CSS contains a hex colour literal')
	assert.ok(!/\brgba?\(|\bhsla?\(/.test(css), 'CSS contains an rgb/hsl literal')
	for (const match of css.matchAll(/var\((--[a-z0-9-]+)/g)) {
		assert.ok(match[1].startsWith('--cx-'), `non-token variable ${match[1]}`)
	}
})
