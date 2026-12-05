/* UI fix — top bar (audit D4, D14): static wiring checks, no DOM, no
 * network. The live behaviour (sticky pinning, Hide/Show round-trip,
 * persistence across reload, 390px fit) is verified against the running
 * preview with Playwright; these tests pin the wiring so a later edit
 * cannot silently drop it. */
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

const topBar = await readFile(new URL('../src/TopBar.tsx', import.meta.url), 'utf8')
const css = await readFile(new URL('../src/ui-fix-topbar.css', import.meta.url), 'utf8')
const main = await readFile(new URL('../src/main.tsx', import.meta.url), 'utf8')

test('D4: top bar and hidden strip are sticky at the top of the stage', () => {
	assert.match(css, /\.hq-topbar\s*\{[^}]*position:\s*sticky;[^}]*top:\s*0;/)
	assert.match(css, /\.hq-topbar-hidden\s*\{[^}]*position:\s*sticky;[^}]*top:\s*0;/)
})

test('D4: Show top bar control renders when hidden, with search and notifications kept reachable', () => {
	// The hidden branch renders the Show control plus a search trigger
	// and a notifications button (with the unread badge), so hiding the
	// bar never strands global search or notifications.
	assert.ok(topBar.includes('Show top bar'), 'Show top bar button missing')
	assert.ok(topBar.includes('hq-topbar-hidden'), 'hidden strip missing')
	const hiddenBranch = topBar.slice(topBar.indexOf('if(hidden)return'), topBar.indexOf('return <>\n  <div className="hq-topbar"'))
	assert.ok(hiddenBranch.includes("aria-label=\"Search everything\""), 'hidden strip has no search control')
	assert.ok(hiddenBranch.includes("aria-label={unread>0?`Notifications"), 'hidden strip has no notifications control')
	assert.ok(hiddenBranch.includes('hq-topbar-hidden-note'), 'hidden strip does not explain where search/notifications went')
	assert.ok(hiddenBranch.includes('Show top bar'), 'Show control is not in the hidden branch')
})

test('D4: hidden/shown preference is read on mount and written on every toggle', () => {
	assert.ok(topBar.includes('priyo-cx:topbar-hidden'), 'localStorage key missing')
	assert.match(topBar, /useState<boolean>\(readHiddenPreference\)/)
	assert.match(topBar, /localStorage\.getItem\(TOPBAR_HIDDEN_KEY\)/)
	assert.match(topBar, /localStorage\.setItem\(TOPBAR_HIDDEN_KEY/)
	// Both directions go through the persisting setter, not raw setState.
	assert.ok(!/setHiddenState\(true\)|setHiddenState\(false\)/.test(topBar), 'a hide/show path bypasses persistence')
})

test('D14: below 640px the search collapses to an icon and lower-priority actions move behind a More menu', () => {
	assert.match(css, /@media\s*\(max-width:\s*640px\)/)
	assert.ok(css.includes('.hq-topbar-prefs'), 'preferences control not marked for collapsing')
	assert.ok(css.includes('.hq-topbar-apps'), 'modules control not marked for collapsing')
	assert.ok(css.includes('.hq-topbar-more'), 'More menu control missing')
	assert.match(css, /\.hq-topbar-prefs,\.hq-topbar-apps,[^}]*display:\s*none/)
	assert.ok(topBar.includes("aria-label=\"More top bar actions\""), 'More menu button missing')
	assert.ok(topBar.includes('Hide top bar</button>') || topBar.includes('>Hide top bar<'), 'Hide top bar missing from the More menu')
	// Search, Add, notifications and the avatar stay visible at phone width.
	assert.ok(topBar.includes('hq-search-trigger'), 'search trigger missing')
	assert.ok(topBar.includes('hq-user-chip'), 'avatar missing')
})

test('top bar fix CSS is wired into main.tsx and uses approved tokens only', () => {
	assert.ok(main.includes("import './ui-fix-topbar.css'"), 'ui-fix-topbar.css not imported by main.tsx')
	assert.ok(!/#[0-9a-fA-F]{3,8}\b/.test(css), 'CSS contains a hex colour literal')
	assert.ok(!/\brgba?\(|\bhsla?\(/.test(css), 'CSS contains an rgb/hsl literal')
	for (const match of css.matchAll(/var\((--[a-z0-9-]+)/g)) {
		assert.ok(match[1].startsWith('--cx-'), `non-token variable ${match[1]}`)
	}
})
