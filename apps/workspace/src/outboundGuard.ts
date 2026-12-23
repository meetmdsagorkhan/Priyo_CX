/* Outbound reply safety guard: frontend side.
   The bridge checks every customer-facing message before it leaves
   (services/bridge/priyo_bridge/outbound_guard.py) and answers 422
   with code 'outbound_guard'. This module only reads that answer; the
   rules live on the server so the composer can never skip them. */
import {ApiError} from './types'

export type GuardFinding = {kind: string; level: 'block' | 'warn'; label: string; guidance: string; excerpt: string}
export type GuardResult = {message: string; overridable: boolean; findings: GuardFinding[]}

/** The guard's findings when `error` is an outbound-guard refusal, else null. */
export function guardFindings(error: unknown): GuardResult | null {
  if (!(error instanceof ApiError) || error.status !== 422) return null
  const detail = error.detail as Record<string, unknown> | undefined
  if (!detail || typeof detail !== 'object' || detail.code !== 'outbound_guard' || !Array.isArray(detail.findings)) return null
  const findings = (detail.findings as unknown[]).filter((f): f is GuardFinding => {
    const row = f as Record<string, unknown> | null
    return !!row && typeof row.kind === 'string' && (row.level === 'block' || row.level === 'warn')
      && typeof row.label === 'string' && typeof row.guidance === 'string' && typeof row.excerpt === 'string'
  })
  if (!findings.length) return null
  // A blocking finding is never overridable, whatever the payload says.
  const overridable = detail.overridable === true && findings.every((f) => f.level === 'warn')
  const message = typeof detail.message === 'string' ? detail.message : 'This message was not sent.'
  return {message, overridable, findings}
}

/** Protected terms are typed one per line in Setup. */
export function parseTerms(text: string): string[] {
  const seen = new Set<string>()
  const terms: string[] = []
  for (const line of text.split('\n')) {
    const value = line.trim().replace(/\s+/g, ' ')
    if (value.length < 2 || value.length > 80) continue
    const key = value.toLocaleLowerCase()
    if (seen.has(key)) continue
    seen.add(key)
    terms.push(value)
  }
  return terms
}
