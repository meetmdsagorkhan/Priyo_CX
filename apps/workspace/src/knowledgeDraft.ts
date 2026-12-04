// Pure knowledge-draft helpers, tested in tests/knowledge.test.mjs.
// No DOM, no network: the Knowledge screen renders these values.
export type DraftStatus = 'draft' | 'approved' | 'published' | 'revoked'

export function parseRelatedIds(value: string): number[] {
  const ids = value.split(/[\s,;]+/).map(part => Number(part)).filter(n => Number.isInteger(n) && n > 0)
  return [...new Set(ids)].sort((a, b) => a - b)
}

export function draftStatusLabel(status: DraftStatus): string {
  return status === 'draft'
    ? 'Awaiting editorial approval.'
    : status === 'approved'
      ? 'Approved — ready to publish to the help center.'
      : status === 'published'
        ? 'Published to the native help center.'
        : 'Revoked — no longer visible to agents or customers.'
}

function past(date: string | null | undefined, status: DraftStatus): boolean {
  if (!date || status === 'revoked') return false
  return date < new Date().toISOString().slice(0, 10)
}

export function isReviewOverdue(reviewAt: string | null | undefined, status: DraftStatus): boolean {
  return past(reviewAt, status)
}

export function isExpired(expiresAt: string | null | undefined, status: DraftStatus): boolean {
  return past(expiresAt, status)
}

export function translationFor<T extends {locale: string}>(translations: T[], locale: string): T | undefined {
  return translations.find(t => t.locale === locale)
}
