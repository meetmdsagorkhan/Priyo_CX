// Persisted panel widths for the draggable splitters (dark-mode round,
// Dec 2026, DARK-SPEC.md §6.6). Pure helpers — no DOM, no React — so the
// node test suite can assert them without a browser. Storage keys follow
// the existing composer convention (`priyo:composer-height`):
// `priyo:panel-queue`, `priyo:panel-inspector`, `priyo:panel-knowledge`,
// `priyo:panel-ops-inspector`, `priyo:panel-portal`.
//
// No inline width until the first drag (§6.3): a missing key means the
// panel keeps whatever the breakpoint CSS gives it, so the read helpers
// return null — not a default — when nothing is stored.

/** Clamp a width into [min, max]; a non-finite value falls back. */
export function clampPanelWidth(width: number, min: number, max: number, fallback: number): number {
  if (!Number.isFinite(width)) return fallback
  if (width < min) return min
  if (width > max) return max
  return Math.round(width)
}

/**
 * Read a stored width, clamped; null when nothing is stored or the
 * stored value is not a number (the CSS default governs then).
 * A stored value outside min/max is clamped, not discarded — clamping
 * keeps the user's intent (wide stays wide) while keeping the layout
 * valid.
 */
export function readStoredPanelWidth(storageKey: string, min: number, max: number): number | null {
  try {
    if (typeof localStorage === 'undefined') return null
    const raw = localStorage.getItem(storageKey)
    if (raw === null) return null
    const value = Number(raw)
    if (!Number.isFinite(value)) return null
    return clampPanelWidth(value, min, max, min)
  } catch {
    return null
  }
}

/** Persist a width (already clamped by the caller). Never throws. */
export function storePanelWidth(storageKey: string, width: number): void {
  try {
    if (typeof localStorage === 'undefined') return
    localStorage.setItem(storageKey, String(width))
  } catch { /* private mode / blocked storage: width still applies this session */ }
}

/** Remove a stored width (double-click reset). Never throws. */
export function clearStoredPanelWidth(storageKey: string): void {
  try {
    if (typeof localStorage !== 'undefined') localStorage.removeItem(storageKey)
  } catch { /* already gone */ }
}
