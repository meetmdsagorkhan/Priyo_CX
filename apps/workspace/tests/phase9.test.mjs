import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

const src = await readFile(new URL('../src/phase9Validation.ts', import.meta.url), 'utf8')
const js = ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
const {GO_LIVE_GATES, GO_LIVE_BLOCKERS, gateSummary, gateById, cssBelowFloorSelectors} = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))

const css = await readFile(new URL('../src/design-system.css', import.meta.url), 'utf8')
const appTsx = await readFile(new URL('../src/App.tsx', import.meta.url), 'utf8')
const customerPortal = await readFile(new URL('../src/CustomerPortal.tsx', import.meta.url), 'utf8')

test('go-live gates cover all eleven areas and none claims passed', () => {
	assert.equal(GO_LIVE_GATES.length, 11)
	const areas = GO_LIVE_GATES.map((g) => g.area)
	assert.deepEqual([...new Set(areas)].sort(), [...areas].sort(), 'gate areas must be unique')
	for (const gate of GO_LIVE_GATES) {
		assert.match(gate.id, /^G\d+$/)
		assert.ok(['local', 'ci-deferred', 'blocked', 'not-run'].includes(gate.status), `${gate.id} has an unknown status`)
		assert.notEqual(gate.status, 'passed', `${gate.id} must not claim passed`)
		assert.ok(gate.evidence.length > 0, `${gate.id} has no evidence pointer`)
	}
})

test('gate summary is never production-ready while gates are open', () => {
	const summary = gateSummary()
	assert.equal(summary.total, 11)
	assert.equal(summary.productionReady, false)
	assert.ok(summary.byStatus.blocked >= 1, 'at least one gate must be blocked')
	assert.ok(summary.byStatus['not-run'] >= 1, 'staging deployment must still be not-run')
	assert.equal(gateById('G5')?.status, 'blocked', 'restore rehearsal stays blocked until the drill runs')
	assert.equal(gateById('G11')?.status, 'blocked', 'acceptance stays blocked until signed')
	assert.equal(gateById('G1')?.status, 'not-run', 'staging deployment has not run')
	assert.equal(GO_LIVE_BLOCKERS.length, 12)
	assert.deepEqual(GO_LIVE_BLOCKERS, ['B1', 'B2', 'B3', 'B4', 'B5', 'B6', 'B7', 'B8', 'B9', 'B10', 'B11', 'B12'])
})

test('sign-in entry point exists and password recovery is a native link, not a workspace form', () => {
	assert.match(appTsx, /Sign in to Priyo Helpdesk/)
	assert.match(appTsx, /\/preview\/session|Sign in to Priyo Helpdesk/)
	// The workspace sends the existing native session cookie; there is
	// no second password database in the frontend.
	assert.doesNotMatch(appTsx, /new password|reset password|changePassword/i)
	// The customer portal offers recovery only when the account options allow it.
	// With Priyo's own sign-in, the shared sign-in card handles "Forgot password?";
	// the old links to the retired Zammad pages (/#password_reset, /#signup) are gone.
	assert.match(customerPortal, /accountOptions\?\.password_reset/)
	assert.doesNotMatch(customerPortal, /\/#password_reset|\/#signup/)
	assert.match(customerPortal, /<LocalSignIn audience="customer" embedded/)
	assert.match(customerPortal, /Reset your password/)
	assert.doesNotMatch(customerPortal, /changePassword/i)
})

test('shipped CSS keeps the 12px floor and focus visibility', () => {
	assert.deepEqual(cssBelowFloorSelectors(css), [])
	assert.match(css, /:focus-visible/)
	assert.match(css, /prefers-reduced-motion/)
})
