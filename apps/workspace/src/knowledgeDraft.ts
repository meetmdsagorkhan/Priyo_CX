// Pure knowledge-draft helpers, tested in tests/knowledge.test.mjs.
// No DOM, no network: the Knowledge screen renders these values.
export type DraftStatus = 'draft' | 'approved' | 'published' | 'revoked'

export function parseRelatedIds(value: string): number[] {
  const ids = value.split(/[\s,;]+/).map(part => Number(part)).filter(n => Number.isInteger(n) && n > 0)
  return [...new Set(ids)].sort((a, b) => a - b)
}

export function draftStatusLabel(status: DraftStatus, audience: 'public' | 'internal' = 'public'): string {
  // Audience-aware (A2-D-3): an internal article is never described as
  // published to the help centre, because it is not there.
  return status === 'draft'
    ? 'Awaiting editorial approval.'
    : status === 'approved'
      ? audience === 'internal'
        ? 'Approved — ready to publish for staff only.'
        : 'Approved — ready to publish to the help centre.'
      : status === 'published'
        ? audience === 'internal'
          ? 'Published for staff only — not in the help centre.'
          : 'Published to the help centre.'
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

// --- Increment 21: rich text -------------------------------------------------
// The rich editor (RichEditor.tsx) produces HTML. These helpers are the
// plain-text, DOM-free side of it: sanitising editor output before it is
// stored or rendered, and reading it back as text. The sanitiser is an
// allowlist stripper for the editor's own output — it is not a
// general-purpose HTML sanitiser, and the bridge never renders stored
// article HTML. Anything the editor did not produce (pasted markup,
// imported content) is reduced to the same allowlist.

const ALLOWED_TAGS = new Set([
  'p', 'br', 'strong', 'b', 'em', 'i', 'u', 's', 'h1', 'h2', 'h3', 'h4',
  'ul', 'ol', 'li', 'a', 'img', 'table', 'thead', 'tbody', 'tr', 'th', 'td',
  'blockquote', 'code', 'pre', 'hr', 'div', 'span',
])

const ALLOWED_ATTRS: Record<string, Set<string>> = {
  a: new Set(['href']),
  img: new Set(['src', 'alt']),
  td: new Set(['colspan', 'rowspan']),
  th: new Set(['colspan', 'rowspan']),
}

export function sanitizeRichHtml(html: string): string {
  if (!html) return ''
  let out = String(html)
  // Drop whole dangerous elements including their contents.
  out = out.replace(/<(script|style|iframe|object|embed|form|video|audio|input|button|select|textarea)[\s\S]*?<\/\1\s*>/gi, '')
  out = out.replace(/<(script|style|iframe|object|embed|form|video|audio|input|button|select|textarea)[^>]*\/?>/gi, '')
  out = out.replace(/<!--[\s\S]*?-->/g, '')
  // Strip event-handler attributes and javascript:/data: URLs anywhere.
  out = out.replace(/\s+on\w+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/gi, '')
  out = out.replace(/\s+(href|src)\s*=\s*("javascript:[^"]*"|'javascript:[^']*'|"data:text\/html[^"]*"|'data:text\/html[^']*')/gi, ' $1="#"')
  // Walk tags: keep allowlisted tags with allowlisted attributes, drop the rest
  // (keeping their inner text).
  out = out.replace(/<\/?([a-zA-Z][a-zA-Z0-9]*)\b([^>]*)>/g, (match, tag: string, attrs: string) => {
    const name = tag.toLowerCase()
    if (!ALLOWED_TAGS.has(name)) return ''
    if (match.startsWith('</')) return `</${name}>`
    const allowed = ALLOWED_ATTRS[name] || new Set<string>()
    let kept = ''
    if (allowed.size) {
      const attrPattern = /([a-zA-Z-]+)\s*=\s*("[^"]*"|'[^']*')/g
      let attr: RegExpExecArray | null
      while ((attr = attrPattern.exec(attrs)) !== null) {
        const attrName = attr[1].toLowerCase()
        if (!allowed.has(attrName)) continue
        const value = attr[2]
        if (attrName === 'href' && /^"(javascript|data):/i.test(value)) continue
        if (attrName === 'src' && /^"(javascript|data):/i.test(value)) continue
        kept += ` ${attrName}=${value}`
      }
    }
    if (name === 'img' || name === 'br' || name === 'hr') return `<${name}${kept}>`
    return `<${name}${kept}>`
  })
  return out.trim()
}

export function richHtmlToText(html: string): string {
  if (!html) return ''
  const text = String(html)
    .replace(/<(br|p|div|h[1-4]|li|tr)[^>]*>/gi, '\n')
    .replace(/<[^>]+>/g, '')
    .replace(/&nbsp;/gi, ' ')
    .replace(/&amp;/gi, '&')
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/&quot;/gi, '"')
    .replace(/&#39;|&apos;/gi, "'")
  return text.replace(/[ \t]+\n/g, '\n').replace(/\n{3,}/g, '\n\n').trim()
}

export function isRichHtmlEmpty(html: string): boolean {
  return richHtmlToText(html).length === 0
}

// --- Increment 21: tags + SEO ----------------------------------------------

export function parseTags(value: string): string[] {
  const seen = new Set<string>()
  const tags: string[] = []
  for (const part of value.split(/[,;\n]+/)) {
    const tag = part.trim()
    if (!tag || tag.length > 40) continue
    const key = tag.toLowerCase()
    if (seen.has(key)) continue
    seen.add(key)
    tags.push(tag)
    if (tags.length >= 10) break
  }
  return tags
}

export type SeoFields = {seo_title?: string | null; seo_keywords?: string | null; seo_description?: string | null}

export function seoWarnings(seo: SeoFields): string[] {
  const warnings: string[] = []
  const title = (seo.seo_title || '').trim()
  const description = (seo.seo_description || '').trim()
  if (!title) warnings.push('Add a title tag so search results show a useful title.')
  else if (title.length > 60) warnings.push('The title tag is over 60 characters and may be cut off in search results.')
  if (!description) warnings.push('Add a meta description so search results show a useful summary.')
  else if (description.length > 155) warnings.push('The meta description is over 155 characters and may be cut off in search results.')
  if (!(seo.seo_keywords || '').trim()) warnings.push('Add meta keywords to help the article surface in searches.')
  return warnings
}

export function helpfulnessPct(helpfulYes: number, helpfulNo: number): number | null {
  const total = (helpfulYes || 0) + (helpfulNo || 0)
  if (!total) return null
  return Math.round((100 * (helpfulYes || 0)) / total)
}
