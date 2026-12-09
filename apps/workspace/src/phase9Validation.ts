// Phase 9 — go-live gates register (frontend mirror of
// services/bridge/priyo_bridge/golive.py).
//
// A gate is never marked "passed" here. Statuses are:
//   "local"       — verified by the local test suites on this VM
//   "ci-deferred" — needs the final-push CI run
//   "blocked"     — needs a user-supplied input
//   "not-run"     — needs a staging host / live drill
// The unsigned acceptance template lives in docs/GO-LIVE-ACCEPTANCE.md.

export type GateStatus = 'local' | 'ci-deferred' | 'blocked' | 'not-run'

export type GoLiveGate = {
	id: string
	area: string
	status: GateStatus
	evidence: string
}

export const GO_LIVE_GATES: GoLiveGate[] = [
	{id: 'G1', area: 'staging-deployment', status: 'not-run', evidence: 'docs/STAGING-RUNBOOK.md — procedure only; no staging host exists here'},
	{id: 'G2', area: 'sign-in-and-password-recovery', status: 'local', evidence: 'tests/test_phase9_golive.py — sign-in and password-recovery flags against test doubles'},
	{id: 'G3', area: 'authorisation-matrix', status: 'local', evidence: 'tests/test_phase9_golive.py — permission regression suite (roles × actions)'},
	{id: 'G4', area: 'core-flows', status: 'local', evidence: 'tests/test_phase9_golive.py — create/reply/close/reopen against test doubles'},
	{id: 'G5', area: 'upgrade-and-restore-rehearsal', status: 'blocked', evidence: 'docs/UPGRADE-RESTORE-REHEARSAL.md — procedure only; the restore drill has NOT been run'},
	{id: 'G6', area: 'capacity-and-load', status: 'local', evidence: 'tests/test_phase9_golive.py — capacity smoke against test doubles; not a load qualification'},
	{id: 'G7', area: 'security', status: 'local', evidence: 'tests/test_phase9_golive.py — security headers, config checks, operator-token tests'},
	{id: 'G8', area: 'privacy', status: 'local', evidence: 'tests/test_phase9_golive.py — masking for non-managers; retention policy still open'},
	{id: 'G9', area: 'accessibility', status: 'local', evidence: 'tests/test_phase9_golive.py — static CSS floor checks only; live browser pass still open'},
	{id: 'G10', area: 'localisation', status: 'local', evidence: 'tests/test_phase9_golive.py — Bengali + English core strings; live locale pass still open'},
	{id: 'G11', area: 'go-live-acceptance', status: 'blocked', evidence: 'docs/GO-LIVE-ACCEPTANCE.md — UNSIGNED template'},
]

export const GO_LIVE_BLOCKERS: string[] = [
	'B1', 'B2', 'B3', 'B4', 'B5', 'B6', 'B7', 'B8', 'B9', 'B10', 'B11', 'B12',
]

export function gateSummary(gates: GoLiveGate[] = GO_LIVE_GATES): {
	total: number
	byStatus: Record<GateStatus, number>
	productionReady: boolean
} {
	const byStatus: Record<GateStatus, number> = {'local': 0, 'ci-deferred': 0, 'blocked': 0, 'not-run': 0}
	for (const gate of gates) byStatus[gate.status] += 1
	return {total: gates.length, byStatus, productionReady: false}
}

export function gateById(id: string, gates: GoLiveGate[] = GO_LIVE_GATES): GoLiveGate | undefined {
	return gates.find((gate) => gate.id === id)
}

// Cascade-aware 12px floor check for the shipped workspace CSS.
// A selector only fails when its *last* font-size declaration in
// file order is 10px or 11px. The three documented incidental
// exceptions (Phase 8) are the Sample chip and the avatar-initials
// selectors; every other sub-12px ending is a failure.
const CSS_FLOOR_EXCEPTIONS = new Set(['.conversation-sample', '.customer-avatar', '.ticket-avatar'])

export function cssBelowFloorSelectors(css: string): {selector: string, size: string}[] {
	const text = css.replace(/\/\*[\s\S]*?\*\//g, '')
	const final = new Map<string, string>()
	const rule = /([^{}]+)\{([^{}]*)\}/g
	let match: RegExpExecArray | null
	while ((match = rule.exec(text)) !== null) {
		const sizes = [...match[2].matchAll(/font-size:\s*([\d.]+)px/g)].map((m) => m[1])
		if (sizes.length === 0) continue
		for (const selector of match[1].split(',')) {
			final.set(selector.trim(), sizes[sizes.length - 1])
		}
	}
	return [...final.entries()]
		.filter(([selector, size]) => (size === '10' || size === '11') && !CSS_FLOOR_EXCEPTIONS.has(selector))
		.map(([selector, size]) => ({selector, size}))
}
