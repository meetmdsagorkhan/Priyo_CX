/* Dark-mode round (Dec 2026): the public visitor widget's own theme
 * (DARK-SPEC.md §3.7, §5 S14). Pure helpers from widgetTypes.ts, plus
 * static wiring checks on SupportWidget / WidgetAdmin / the bridge
 * schema / dark-theme.css: no network, no browser. The widget never
 * follows the agent's workspace theme — its config setting (Light /
 * Dark / Follow visitor's system) resolves against the visitor's OS. */
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {mkdtempSync, writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import ts from 'typescript'

const dir = mkdtempSync(join(tmpdir(), 'priyo-widget-theme-'))
const src = await readFile(new URL('../src/widgetTypes.ts', import.meta.url), 'utf8')
const js = ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
writeFileSync(join(dir, 'widgetTypes.mjs'), js)
const {resolveWidgetTheme, widgetStyle, widgetContrastRatio, widgetLauncherCheck, deriveWidgetDark} =
 await import(join(dir, 'widgetTypes.mjs'))

const base = {
 enabled: true, title: 'Priyo Support', greeting: 'How can we help?', launcher: 'Support',
 chat_label: 'Live chat', ticket_label: 'Create a ticket', knowledge_label: 'Help articles',
 accent: '#196e4b', background: '#ffffff', text: '#263d2d', theme: 'system',
 font: 'manrope', font_size: 14, radius: 16, position: 'right',
 chat_topic: 1, tickets: true, knowledge_base: 1, knowledge_locale: 'en-us',
}

test('widget theme resolves from the config, system follows the visitor OS', () => {
 assert.equal(resolveWidgetTheme('dark', false), 'dark')
 assert.equal(resolveWidgetTheme('light', true), 'light')
 assert.equal(resolveWidgetTheme('system', true), 'dark')
 assert.equal(resolveWidgetTheme('system', false), 'light')
 // A stored row from before the theme setting existed reads as system.
 assert.equal(resolveWidgetTheme(undefined, true), 'dark')
 assert.equal(resolveWidgetTheme(undefined, false), 'light')
 assert.equal(resolveWidgetTheme('sepia', false), 'light')
})

test('widgetStyle dark derives from the configured colours instead of discarding them (D60)', () => {
 const style = widgetStyle(base, 'dark')
 const dark = deriveWidgetDark(base)
 assert.equal(style['--widget-accent'], dark.accent)
 assert.equal(style['--widget-background'], dark.background)
 assert.equal(style['--widget-text'], dark.text)
 assert.equal(style['--widget-radius'], '16px')
 // Derived dark is a dark surface with readable text and a visible accent.
 assert.ok(widgetContrastRatio(dark.text, dark.background) >= 7)
 assert.ok(widgetContrastRatio(dark.accent, dark.background) >= 4.5)
 // A different brand colour survives derivation (not hardcoded mint):
 // a blue accent stays blue-dominant, a red accent stays red-dominant.
 const blue = deriveWidgetDark({...base, accent: '#1d4ed8'})
 const red = deriveWidgetDark({...base, accent: '#b91c1c'})
 const channel = (hex, i) => parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16)
 assert.ok(channel(blue.accent, 2) > channel(blue.accent, 0), blue.accent)
 assert.ok(channel(red.accent, 0) > channel(red.accent, 2), red.accent)
 assert.notEqual(blue.accent, red.accent)
 // An already-dark configured background is respected, not replaced.
 const kept = deriveWidgetDark({...base, background: '#101820', text: '#f2f5f7'})
 assert.equal(kept.background, '#101820')
})

test('widgetStyle in light keeps the configured colours and computes the on-accent glyph', () => {
 const style = widgetStyle(base, 'light')
 assert.equal(style['--widget-accent'], '#196e4b')
 assert.equal(style['--widget-background'], '#ffffff')
 assert.equal(style['--widget-text'], '#263d2d')
 assert.equal(style['--widget-on-accent'], '#ffffff')
 // A light accent takes a dark glyph.
 assert.equal(widgetStyle({...base, accent: '#a4d9b1'}, 'light')['--widget-on-accent'], '#000000')
 // The theme argument defaults to light, so old callers keep working.
 assert.equal(widgetStyle(base)['--widget-accent'], '#196e4b')
})

test('widget contrast ratios match the spec figures', () => {
 assert.equal(widgetContrastRatio('#ffffff', '#000000'), 21)
 // Spec §2.3: the dark on-accent glyph #062015 on primary #5cc394 is
 // 7.91:1 (white on the same fill fails at 2.17:1).
 assert.ok(Math.abs(widgetContrastRatio('#062015', '#5cc394') - 7.91) < 0.02)
 assert.ok(Math.abs(widgetContrastRatio('#ffffff', '#5cc394') - 2.17) < 0.02)
 // Primary on the dark surface also passes 4.5:1.
 assert.ok(widgetContrastRatio('#5cc394', '#132a1e') >= 4.5)
 // The default light launcher pair passes 4.5:1.
 assert.ok(widgetContrastRatio('#196e4b', '#ffffff') >= 4.5)
})

test('widget launcher check passes the defaults and refuses dark-on-dark', () => {
 const ok = widgetLauncherCheck(base)
 assert.equal(ok.ok, true)
 assert.ok(ok.ratio >= 4.5)
 const bad = widgetLauncherCheck({...base, accent: '#1b3527', background: '#132a1e'})
 assert.equal(bad.ok, false)
 assert.ok(bad.ratio < 4.5)
 assert.match(bad.reason, /4\.5:1/)
 assert.match(bad.reason, /#1b3527/)
 assert.match(bad.reason, /#132a1e/)
 // The dark theme's own pair passes.
 assert.equal(widgetLauncherCheck({accent: '#5cc394', background: '#132a1e'}).ok, true)
})

const workspace = new URL('../src/', import.meta.url)
async function readSrc(name) { return readFile(new URL(name, workspace), 'utf8') }

test('SupportWidget resolves the config theme and applies an explicit choice as fixed', async () => {
 const source = await readSrc('SupportWidget.tsx')
 assert.match(source, /resolveWidgetTheme\(settings\.theme,osDark\)/)
 assert.match(source, /widgetStyle\(settings,theme\)/)
 assert.match(source, /applyFixedTheme\(theme\)/)
 assert.doesNotMatch(source, /widgetStyle\(settings\)[^,]/)
})

test('WidgetAdmin offers the theme choice and refuses a failing launcher pair at save', async () => {
 const source = await readSrc('WidgetAdmin.tsx')
 assert.match(source, /Widget theme/)
 assert.match(source, /Follow visitor's system/)
 assert.match(source, /widgetLauncherCheck\(settings\)/)
 assert.match(source, /if\(!check\.ok\)\{setError\(check\.reason\);return\}/)
 assert.match(source, /SupportWidgetPanel/)
 assert.match(source, /previewTheme/)
 assert.match(source, /never follows the agent workspace theme/)
})

test('bridge widget schema carries the theme field, default follow system', async () => {
 const source = await readFile(new URL('../../../services/bridge/priyo_bridge/widget.py', import.meta.url), 'utf8')
 assert.match(source, /theme: Literal\['light', 'dark', 'system'\] = 'system'/)
})

test('dark sheet overrides the widget launcher shadow and both entries import it last', async () => {
 const dark = await readSrc('dark-theme.css')
 assert.match(dark, /html\[data-theme="dark"\] \.widget-launcher \{box-shadow:0 4px 16px rgba\(0,0,0,\.45\)\}/)
 const main = await readSrc('main.tsx')
 assert.ok(main.indexOf("import './dark-theme.css'") > main.indexOf("import './ui-topnav.css'"))
 const entry = await readSrc('widget-entry.tsx')
 assert.ok(entry.indexOf("import './dark-theme.css'") > entry.indexOf("import './widget.css'"))
})
