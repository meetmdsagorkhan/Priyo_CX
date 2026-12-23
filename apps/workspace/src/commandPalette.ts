// Command palette helpers (UI round, 14 Dec 2026). Ctrl/Cmd+K and "/"
// open the global search palette; besides searching tickets, customers,
// articles and community it now lists "Go to" and "Create" commands so an
// agent can move around the desk without the mouse. Pure functions only —
// no DOM, no network — so the node test suite can assert them.

export type PaletteCommand = {key: string; group: 'Go to' | 'Create'; label: string; hint: string; href: string}

type Source = {key: string; label: string; hint: string; href: string}

/** Every command, in display order: destinations first, then create actions. */
export function allCommands(modules: Source[], quickAdd: Source[]): PaletteCommand[] {
  return [
    ...modules.map(m => ({key: 'go-' + m.key, group: 'Go to' as const, label: m.label, hint: m.hint, href: m.href})),
    ...quickAdd.map(a => ({key: 'add-' + a.key, group: 'Create' as const, label: a.label, hint: a.hint, href: a.href})),
  ]
}

/**
 * Commands matching the query. Every word of the query must appear in the
 * label or hint (case-insensitive), so "new tic" finds "New ticket" and
 * "renewal" finds Contracts by its hint. An empty query lists everything;
 * `limit` keeps the palette short while searching.
 */
export function matchCommands(commands: PaletteCommand[], query: string, limit = 6): PaletteCommand[] {
  const words = query.toLowerCase().trim().split(/\s+/).filter(Boolean)
  if (words.length === 0) return commands
  const hits = commands.filter(c => {
    const text = (c.label + ' ' + c.hint).toLowerCase()
    return words.every(w => text.includes(w))
  })
  // Label matches before hint-only matches: "set" should put Setup first.
  hits.sort((a, b) => Number(!a.label.toLowerCase().includes(words[0])) - Number(!b.label.toLowerCase().includes(words[0])))
  return hits.slice(0, limit)
}

/** Next index for arrow-key movement through `count` results, wrapping at both ends; -1 means "back to the input". */
export function stepIndex(current: number, count: number, key: 'ArrowDown' | 'ArrowUp'): number {
  if (count === 0) return -1
  if (key === 'ArrowDown') return current + 1 >= count ? 0 : current + 1
  return current <= 0 ? count - 1 : current - 1
}

/** True when a key event should be left alone because the person is typing in a field. */
export function isTypingTarget(target: {tagName?: string; isContentEditable?: boolean} | null): boolean {
  if (!target) return false
  return target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT' || target.isContentEditable === true
}

/** Queue movement for J (next) and K (previous): returns the ticket id to select, or null at the ends / empty queue. */
export function queueStep(ids: number[], selected: number | null, key: 'j' | 'k'): number | null {
  if (ids.length === 0) return null
  const at = selected === null ? -1 : ids.indexOf(selected)
  if (at === -1) return key === 'j' ? ids[0] : ids[ids.length - 1]
  const next = key === 'j' ? at + 1 : at - 1
  return next < 0 || next >= ids.length ? null : ids[next]
}
