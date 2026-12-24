// Headquarters dashboard, Team Feeds and top-bar chrome (Zoho rebuild,
// increment 17). Shared types and pure helpers — no DOM, no network — so
// the node test suite can assert them without a browser.
//
// The top bar here is a utility strip (search, quick add, notifications,
// preferences, app launcher), NOT a navigation bar: the product rail and
// the evergreen inbox layout stay exactly as approved. No module links
// live in the strip; module navigation stays in the rail.
//
// Dark-mode round (Dec 2026, DARK-SPEC.md §3): this module also owns the
// single whole-workspace theme. The old scoped "Night" treatment is
// gone: one preference (`light` | `dark` | `auto`, stored in
// `/hq/preferences` `appearance`), one attribute
// (`documentElement.dataset.theme`), one code path. Font size stays
// scoped to the top bar / HQ / Feeds (`dataset.hqFont`) — it is a
// separate preference, not part of the theme.
import type {User} from './types'
import {api} from './types'

export type DashboardScope = 'mine' | 'workspace'
export type ComponentType = 'kpi' | 'widget'
export type DashboardComponent = {id: string; type: ComponentType; component: string}
export type Dashboard = {
  id: string; slug?: string; name: string; description?: string
  scope: DashboardScope; owner_id: number | null; read_only: boolean
  available?: boolean; needs?: string; components: DashboardComponent[]
  created_at?: string; updated_at?: string
}
export type CatalogueEntry = {
  slug: string; name: string; hint?: string; description?: string
  available: boolean; needs?: string
}
export type Catalogue = {
  prebuilt: (CatalogueEntry & {components: {type: ComponentType; component: string}[]})[]
  kpi_cards: CatalogueEntry[]
  widgets: CatalogueEntry[]
}
export type DashboardData = {
  dashboard: Dashboard; scope: DashboardScope; as_of: string
  counts: Record<string, number | null> | {error: string}
  channels: {channels: Record<string, number>; as_of: string} | {error: string}
  csat: Record<string, unknown> | {error: string}
  leaderboard: Record<string, unknown> | {error: string}
  time: Record<string, unknown> | {error: string}
  knowledge: Record<string, unknown> | {error: string}
  workload: Record<string, unknown> | {error: string} | null
  unavailable: {component: string; reason: string}[]
}
export type FeedPost = {
  id: string; group_id: number; author_id: number; author_name: string
  body: string; created_at: string; updated_at: string
}
export type SearchSection<T> = {items: T[]} | {error: string}
export type GlobalSearchResult = {
  q: string
  sections: {
    tickets: SearchSection<{id: number; number: string; title: string; state: string}>
    customers: SearchSection<{id: number; name: string; email: string; phone: string}>
    articles: SearchSection<{id: number; title: string; category: string}>
    community: SearchSection<{id: string; title: string; category: string}>
  }
}
export type CentreItem = {
  id: string; key: string; kind: string; title: string
  ticket_id: number | null; href: string; updated_at: string; read: boolean
}
export type AppearancePreference = 'light' | 'dark' | 'auto'
export type HqPreferences = {
  appearance: AppearancePreference
  font_size: 's' | 'm' | 'l'
  notify_approvals: boolean
  notify_incidents: boolean
  notify_reminders: boolean
  default_scope: DashboardScope
}

export const DEFAULT_PREFERENCES: HqPreferences = {
  appearance: 'light', font_size: 'm',
  notify_approvals: true, notify_incidents: true, notify_reminders: true,
  default_scope: 'workspace',
}

/**
 * Normalise a stored appearance value onto the current vocabulary.
 * Migration (DARK-SPEC.md §3.6): a stored `'night'` reads as `'dark'`,
 * a workstation `'system'` reads as `'auto'`; anything unrecognised
 * falls back to the default, `'light'`. The client maps on read; no
 * server migration is required.
 */
export function normalizeAppearance(value: unknown): AppearancePreference {
  if (value === 'dark' || value === 'night') return 'dark'
  if (value === 'auto' || value === 'system') return 'auto'
  if (value === 'light') return 'light'
  return 'light'
}

/** Build a full preferences object from a server payload, dropping any
 *  unknown/legacy keys (the bridge rejects unknown fields on PUT, so a
 *  value read back must never be re-sent verbatim). */
export function normalizePreferences(data: unknown): HqPreferences {
  const record = (typeof data === 'object' && data !== null ? data : {}) as Record<string, unknown>
  return {
    appearance: normalizeAppearance(record.appearance),
    font_size: record.font_size === 's' || record.font_size === 'l' ? record.font_size : 'm',
    notify_approvals: record.notify_approvals !== false,
    notify_incidents: record.notify_incidents !== false,
    notify_reminders: record.notify_reminders !== false,
    default_scope: record.default_scope === 'mine' ? 'mine' : 'workspace',
  }
}

/** A section failed to load when it carries an `error` key. */
export function isSectionError(value: unknown): value is {error: string} {
  return typeof value === 'object' && value !== null && typeof (value as {error?: unknown}).error === 'string'
}

/**
 * Resolve the appearance preference to the concrete mode the CSS reacts
 * to. `auto` follows the operating system; `dark` forces the
 * whole-workspace dark theme (DARK-SPEC.md §3.2). A legacy stored
 * `'night'` normalises to `'dark'` first.
 */
export function resolveAppearance(prefs: HqPreferences, prefersDark: boolean): 'light' | 'dark' {
  const appearance = normalizeAppearance(prefs.appearance)
  if (appearance === 'dark') return 'dark'
  if (appearance === 'auto' && prefersDark) return 'dark'
  return 'light'
}

/** Local cache of the *resolved* mode (`'dark'` or `'light'`), for
 *  first paint. The server is the source of truth; the cache only
 *  prevents a white flash before the server value loads, and is
 *  overwritten whenever the server value is applied. */
export const THEME_CACHE_KEY = 'priyo:appearance'

export function readCachedTheme(): 'light' | 'dark' | null {
  try {
    if (typeof localStorage === 'undefined') return null
    const value = localStorage.getItem(THEME_CACHE_KEY)
    return value === 'dark' || value === 'light' ? value : null
  } catch {
    return null
  }
}

function writeCachedTheme(mode: 'light' | 'dark'): void {
  try {
    if (typeof localStorage !== 'undefined') localStorage.setItem(THEME_CACHE_KEY, mode)
  } catch { /* private mode / blocked storage: theme still applies this session */ }
}

/** Apply the cached theme before the first render. Returns the cached
 *  mode, or null when nothing was cached. */
export function applyCachedTheme(): 'light' | 'dark' | null {
  const cached = readCachedTheme()
  if (cached !== null && typeof document !== 'undefined' && document.documentElement) {
    document.documentElement.dataset.theme = cached
  }
  return cached
}

function prefersDarkNow(): boolean {
  try {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false
    return window.matchMedia('(prefers-color-scheme: dark)').matches
  } catch {
    return false
  }
}

/** What the single OS-change listener follows: the stored preference
 *  when it is `'auto'`, or the visitor's OS outright (`'os'`, portal
 *  and widget — never the agent's preference). */
let themeSource: 'light' | 'dark' | 'auto' | 'os' | 'fixed' | null = null
let themeMedia: MediaQueryList | null = null

function ensureThemeListener(): void {
  if (themeMedia !== null) return
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return
  try {
    const query = window.matchMedia('(prefers-color-scheme: dark)')
    const onChange = () => {
      if (themeSource !== 'auto' && themeSource !== 'os') return
      const mode = query.matches ? 'dark' : 'light'
      if (typeof document !== 'undefined' && document.documentElement) {
        document.documentElement.dataset.theme = mode
      }
      if (themeSource === 'auto') writeCachedTheme(mode)
    }
    query.addEventListener('change', onChange)
    themeMedia = query
  } catch { /* matchMedia listener unsupported: Auto still resolves once */ }
}

/**
 * Apply preferences to the document element; safe to call without a
 * DOM. Sets `dataset.theme` to the resolved whole-workspace mode and
 * `dataset.hqFont` for the scoped font size. The old scoped Night
 * datasets (`hqAppearance`, `hqLightPanel`) are no longer set, and any
 * stale values left by an earlier version are removed. Also refreshes
 * the first-paint cache and the single OS-change listener.
 */
export function applyPreferences(prefs: HqPreferences): void {
  if (typeof document === 'undefined' || typeof window === 'undefined') return
  const normalized: HqPreferences = {...prefs, appearance: normalizeAppearance(prefs.appearance)}
  const mode = resolveAppearance(normalized, prefersDarkNow())
  document.documentElement.dataset.theme = mode
  document.documentElement.dataset.hqFont = normalized.font_size
  delete document.documentElement.dataset.hqAppearance
  delete document.documentElement.dataset.hqLightPanel
  writeCachedTheme(mode)
  themeSource = normalized.appearance
  ensureThemeListener()
}

/** Resolve the theme from the visitor's OS (portal, sign-in gates and
 *  the public widget — DARK-SPEC.md §3.7). Never reads the agent's
 *  stored preference. Live-updates on OS change. */
export function applyOsTheme(): 'light' | 'dark' {
  const mode = prefersDarkNow() ? 'dark' : 'light'
  themeSource = 'os'
  if (typeof document !== 'undefined' && document.documentElement) {
    document.documentElement.dataset.theme = mode
  }
  ensureThemeListener()
  return mode
}

/** Apply an explicit, fixed theme (the visitor widget's config choice,
 *  DARK-SPEC.md §3.7). The OS-change listener stays installed but
 *  ignores changes while the source is fixed. Deliberately does NOT
 *  write the first-paint cache: the widget page shares this origin's
 *  localStorage with the agent console, and a visitor theme must never
 *  overwrite the agent's cached theme. */
export function applyFixedTheme(mode: 'light' | 'dark'): 'light' | 'dark' {
  themeSource = 'fixed'
  if (typeof document !== 'undefined' && document.documentElement) {
    document.documentElement.dataset.theme = mode
  }
  return mode
}

/** Pre-paint theme for the app entry: the portal resolves from the
 *  visitor's OS, the agent console from the cached resolved mode. */
export function initTheme(): 'light' | 'dark' | null {
  if (typeof location !== 'undefined' && location.hash.startsWith('#portal')) return applyOsTheme()
  return applyCachedTheme()
}

/** Shared appearance getter (DARK-SPEC.md §3.2): read the server
 *  preference, apply it, return the normalised preference. The server
 *  wins over the cache on reconciliation. */
export async function getAppearance(): Promise<AppearancePreference> {
  const prefs = normalizePreferences(await api<Record<string, unknown>>('/hq/preferences'))
  applyPreferences(prefs)
  return prefs.appearance
}

/** Shared appearance setter: read the current server preferences,
 *  replace only the appearance, save the full object, apply it.
 *  Applies immediately — no reload, no re-login. */
export async function setAppearance(value: AppearancePreference): Promise<AppearancePreference> {
  const appearance = normalizeAppearance(value)
  const current = normalizePreferences(await api<Record<string, unknown>>('/hq/preferences'))
  const next: HqPreferences = {...current, appearance}
  await api('/hq/preferences', 'PUT', next)
  applyPreferences(next)
  return appearance
}

/** KPI value for one card under a scope. `null` means "not a number under
 *  this scope" — the card shows a dash and the note, never a zero. */
export function kpiValue(
  counts: Record<string, number | null>,
  slug: string,
  scope: DashboardScope,
): {value: number | null; note: string} {
  if (scope === 'mine' && (slug === 'unassigned' || slug === 'high_priority')) {
    return {value: null, note: 'Team number — switch scope to Whole workspace'}
  }
  if (scope === 'mine' && slug === 'total') {
    return {value: counts.total ?? null, note: 'Tickets assigned to you'}
  }
  const value = counts[slug] ?? null
  return {value, note: ''}
}

/** Happiness rate (0–100) from a CSAT report section, or null when there
 *  is nothing to show yet. */
export function happinessRate(csat: Record<string, unknown> | {error: string}): number | null {
  if (isSectionError(csat)) return null
  const value = csat.satisfied_percent
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

/** Unread centre items. */
export function unreadCount(items: CentreItem[]): number {
  return items.filter(item => !item.read).length
}

/** Centre tabs. The delivery-failures tab has no feed in the bridge yet,
 *  so it is rendered disabled with the reason — never as an empty list
 *  that looks like "no failures". */
export type CentreTab = 'all' | 'approval' | 'incident' | 'reminder' | 'delivery' | 'mention' | 'tickets'
export const CENTRE_TABS: {key: CentreTab; label: string; disabled?: string}[] = [
  {key: 'all', label: 'All'},
  {key: 'mention', label: 'Mentions'},
  {key: 'tickets', label: 'My tickets'},
  {key: 'approval', label: 'Approvals'},
  {key: 'incident', label: 'Incidents'},
  {key: 'reminder', label: 'Reminders'},
  {key: 'delivery', label: 'Email failures'},
]
/** The short line under a notification's title. */
export const CENTRE_KIND_LABELS: Record<string, string> = {
  approval: 'Approval needed', incident: 'Incident coordination', reminder: 'Follow-up reminder',
  assigned: 'Assigned to you', mention: 'Mention', customer_reply: 'Customer message', snooze_ended: 'Snooze ended',
  new_ticket: 'New ticket', status_changed: 'Status changed', email_failed: 'Email failed',
  contract_expiry: 'Contract', automation_alert: 'Automation', activity_reminder: 'Activity',
}
export function centreKindLabel(kind: string): string { return CENTRE_KIND_LABELS[kind] || 'Notification' }

export function centreTabItems(items: CentreItem[], tab: CentreTab): CentreItem[] {
  if (tab === 'all') return items
  if (tab === 'delivery') return items.filter(item => item.kind === 'email_failed')
  if (tab === 'tickets') return items.filter(item => ['assigned', 'customer_reply', 'snooze_ended', 'new_ticket', 'status_changed', 'email_failed'].includes(item.kind))
  return items.filter(item => item.kind === tab)
}

/**
 * Quick-add actions. Every action lands on a screen that exists in dev
 * or in this increment — nothing here points at a module that still needs
 * another increment. Shortcuts fire only from the quick-add menu, never
 * while typing (see TopBar).
 */
export type QuickAddAction = {key: string; shortcut: string; label: string; hint: string; href: string}
export const QUICK_ADD_ACTIONS: QuickAddAction[] = [
  {key: 'ticket', shortcut: 'T', label: 'New ticket', hint: 'Open a ticket for a customer', href: '#tickets/new'},
  {key: 'article', shortcut: 'K', label: 'New article', hint: 'Start a knowledge draft', href: '#knowledge?new=1'},
  {key: 'customer', shortcut: 'C', label: 'New customer', hint: 'Add a customer to the directory', href: '#customers?new=1'},
  {key: 'topic', shortcut: 'F', label: 'New community topic', hint: 'Post to the community forum', href: '#operations/community?new=1'},
  {key: 'dashboard', shortcut: 'D', label: 'New dashboard', hint: 'Build a dashboard', href: '#hq?new=1'},
  {key: 'feed', shortcut: 'P', label: 'New feed post', hint: 'Share an update with your team', href: '#feeds?new=1'},
]

/**
 * App launcher modules. Only modules that exist in dev (or in this
 * increment) are listed; Contracts and Social are listed with a Preview label until they are live.
 */
export type LauncherModule = {key: string; label: string; hint: string; href: string; preview?: boolean; icon: 'tickets' | 'customers' | 'knowledge' | 'reports' | 'operations' | 'hq' | 'feeds' | 'community' | 'widget' | 'admin' | 'portal' | 'contracts' | 'social' | 'activities' | 'setup' | 'marketplace'}
export const LAUNCHER_MODULES: LauncherModule[] = [
  {key: 'tickets', label: 'Tickets', hint: 'The unified inbox', href: '#tickets', icon: 'tickets'},
  {key: 'customers', label: 'Customers', hint: 'Customer directory and profiles', href: '#customers', icon: 'customers'},
  {key: 'knowledge', label: 'Knowledge', hint: 'Articles and drafts', href: '#knowledge', icon: 'knowledge'},
  {key: 'reports', label: 'Reports', hint: 'Support overview and analytics', href: '#reports', icon: 'reports'},
  {key: 'hq', label: 'Headquarters', hint: 'Dashboards for the whole team', href: '#hq', icon: 'hq'},
  {key: 'feeds', label: 'Team Feeds', hint: 'Internal updates from your team', href: '#feeds', icon: 'feeds'},
  {key: 'operations', label: 'Operations', hint: 'Incidents, approvals, quality and coverage', href: '#operations/incidents', icon: 'operations'},
  {key: 'community', label: 'Community Q&A', hint: 'Staff questions and answers', href: '#operations/community', icon: 'community'},
  {key: 'contracts', label: 'Contracts', hint: 'Support plans and renewal dates', href: '#contracts', icon: 'contracts'},
  {key: 'social', label: 'Social', hint: 'Preview — not live. Social inboxes in test mode', href: '#social', icon: 'social', preview: true},
  {key: 'activities', label: 'Activities', hint: 'Calls, meetings, tasks and reminders', href: '#activities', icon: 'activities'},
  {key: 'marketplace', label: 'Marketplace', hint: 'Preview — not live. Look at add-ons; nothing connects yet', href: '#marketplace', icon: 'marketplace', preview: true},
  {key: 'setup', label: 'Setup', hint: 'Organisation, people, data and privacy', href: '#setup', icon: 'setup'},
  {key: 'portal', label: 'Help centre', hint: 'The customer-facing portal', href: '#portal', icon: 'portal'},
]

/** Display name + timezone line for the signed-in agent. */
export function agentLine(user: User): string {
  return user.timezone ? `${user.name} · ${user.timezone}` : user.name
}

// --- Supervisor UI fix (D9/D10/D11/D20/D22) — pure helpers --------------
// These helpers are pure and dependency-free (no runtime imports) so
// the node test suite can assert them without a browser, like the
// helpers above. They never invent data: every value they format
// comes from a bridge endpoint or from rows already loaded on the page.

/**
 * Plain-language change line for a headline card (D22). The old text —
 * "No change since opened" — read as if nothing ever changes. The delta
 * is always measured against the first poll of this page view, so say
 * that: what changed is "since you opened this page".
 */
export function statDeltaText(delta: number): string {
  if (delta === 0) return 'No change since you opened this page'
  return `${delta > 0 ? '+' : ''}${delta} since you opened this page`
}

/**
 * Display name for an agent id (D11). Owner id 1 is the native
 * "unassigned" owner, not a person. Any other id with no known name
 * gets a readable label — never a raw "Agent #N".
 */
export function agentDisplayName(agentId: number, names: Record<number, string>): string {
  if (agentId === 1) return 'Unassigned'
  return names[agentId] ?? 'Agent (name unavailable)'
}

export type AgentLoadRow = {
  agentId: number; name: string; open: number
  oldestWaitingMs: number | null; cap: number | null; onLeave: boolean; status: string
}

/** One-word load status for a team-load row (D11). */
export function agentLoadStatus(open: number, cap: number | null, onLeave: boolean, overloaded: boolean): string {
  if (onLeave) return 'On leave'
  if (overloaded) return 'Over capacity'
  if (cap !== null && open > 0 && open >= cap) return 'At cap'
  if (open === 0) return 'Free'
  return 'No cap set'
}

export type WorkloadAgent = {
  agent_id: number; open_tickets: number; max_open_tickets: number
  overloaded: boolean; on_leave: boolean; available_for_routing: boolean
}

export type LoadTicket = { owner_id: number; owner?: string | null; created_at: string }

/**
 * Per-agent load rows for the team queue (D11): who is loaded, who is
 * free, what is stuck. Counts come from the queue endpoint's by_agent
 * map; names come from the loaded tickets' `owner` field first (the
 * queue endpoint already carries the real name per ticket) and from a
 * `/people/:id` lookup map second. Capacity rows, when the workforce
 * endpoint returns any, add the cap / leave / overload status; when
 * it returns none, the status honestly says no cap is set. Unassigned
 * sorts first — it is the pile that still needs an owner. `now` is
 * injectable so tests can fix the oldest-waiting clock.
 */
export function teamLoadRows(
  byAgent: Record<number, number>,
  tickets: LoadTicket[],
  names: Record<number, string>,
  workload: WorkloadAgent[] | null,
  now = Date.now(),
): AgentLoadRow[] {
  const capById = new Map((workload ?? []).map(w => [w.agent_id, w]))
  const ids = new Set<number>([
    ...Object.keys(byAgent).map(Number),
    ...(workload ?? []).map(w => w.agent_id),
  ])
  const nameFromTickets = new Map<number, string>()
  for (const ticket of tickets) {
    if (ticket.owner) nameFromTickets.set(ticket.owner_id, ticket.owner)
  }
  const rows: AgentLoadRow[] = []
  for (const id of ids) {
    const profile = capById.get(id)
    const open = byAgent[id] ?? profile?.open_tickets ?? 0
    const mine = tickets.filter(t => t.owner_id === id)
    const created = mine.map(t => Date.parse(t.created_at)).filter(n => Number.isFinite(n))
    const oldestWaitingMs = created.length ? Math.max(0, now - Math.min(...created)) : null
    const cap = profile?.max_open_tickets ?? null
    const onLeave = profile?.on_leave ?? false
    rows.push({
      agentId: id,
      name: id === 1 ? 'Unassigned' : nameFromTickets.get(id) ?? names[id] ?? 'Agent (name unavailable)',
      open,
      oldestWaitingMs,
      cap,
      onLeave,
      status: agentLoadStatus(open, cap, onLeave, profile?.overloaded ?? false),
    })
  }
  rows.sort((a, b) => {
    if (a.agentId === 1) return -1
    if (b.agentId === 1) return 1
    return b.open - a.open || a.name.localeCompare(b.name)
  })
  return rows
}

export type DailyPoint = { date: string; created: number; closed: number }

/**
 * Daily-volume series for the trend chart (D9). The analytics endpoint
 * already returns one created/closed pair per day for the last 30 days,
 * so the chart can be drawn the moment the page opens instead of
 * recording points only while the page stays open. Returns null when
 * there is no daily history at all; callers fall back to a
 * right-now snapshot rather than an empty chart.
 */
export function dailyVolumeSeries(daily: DailyPoint[]): { labels: string[]; created: number[]; closed: number[] } | null {
  if (daily.length === 0) return null
  return {
    labels: daily.map(day => day.date),
    created: daily.map(day => day.created),
    closed: daily.map(day => day.closed),
  }
}

/**
 * Split due-date buckets into the ones with tickets and the empty ones
 * (D11). The team queue renders only the non-empty buckets as columns;
 * the empty labels collapse into one summary line instead of five
 * boxes that mostly say "Nothing here". Insertion order is preserved,
 * so the buckets keep their countdown order.
 */
export function splitBuckets(buckets: Record<string, unknown[]>): { shown: string[]; empty: string[] } {
  const shown: string[] = []
  const empty: string[] = []
  for (const [key, value] of Object.entries(buckets)) {
    ;(Array.isArray(value) && value.length > 0 ? shown : empty).push(key)
  }
  return { shown, empty }
}
