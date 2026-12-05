// Headquarters dashboard, Team Feeds and top-bar chrome (Zoho rebuild,
// increment 17). Shared types and pure helpers — no DOM, no network — so
// the node test suite can assert them without a browser.
//
// The top bar here is a utility strip (search, quick add, notifications,
// preferences, app launcher), NOT a navigation bar: the product rail and
// the evergreen inbox layout stay exactly as approved. No module links
// live in the strip; module navigation stays in the rail.
import type {User} from './types'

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
export type HqPreferences = {
  appearance: 'light' | 'night' | 'auto'
  font_size: 's' | 'm' | 'l'
  left_panel_light: boolean
  notify_approvals: boolean
  notify_incidents: boolean
  notify_reminders: boolean
  default_scope: DashboardScope
}

export const DEFAULT_PREFERENCES: HqPreferences = {
  appearance: 'light', font_size: 'm', left_panel_light: false,
  notify_approvals: true, notify_incidents: true, notify_reminders: true,
  default_scope: 'workspace',
}

/** A section failed to load when it carries an `error` key. */
export function isSectionError(value: unknown): value is {error: string} {
  return typeof value === 'object' && value !== null && typeof (value as {error?: unknown}).error === 'string'
}

/**
 * Resolve the appearance preference to the concrete mode the CSS reacts
 * to. `auto` follows the operating system; `night` is a scoped dark
 * treatment for the top bar and the HQ/Feeds screens only — the rest of
 * the workspace keeps its approved light tokens (see zoho-inc17.css).
 */
export function resolveAppearance(prefs: HqPreferences, prefersDark: boolean): 'light' | 'night' {
  if (prefs.appearance === 'night') return 'night'
  if (prefs.appearance === 'auto' && prefersDark) return 'night'
  return 'light'
}

/** Apply preferences to the document element; safe to call without a DOM. */
export function applyPreferences(prefs: HqPreferences): void {
  if (typeof document === 'undefined' || typeof window === 'undefined') return
  const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches
  const mode = resolveAppearance(prefs, prefersDark)
  document.documentElement.dataset.hqAppearance = mode
  document.documentElement.dataset.hqFont = prefs.font_size
  document.documentElement.dataset.hqLightPanel = prefs.left_panel_light ? 'on' : 'off'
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
export type CentreTab = 'all' | 'approval' | 'incident' | 'reminder' | 'delivery'
export const CENTRE_TABS: {key: CentreTab; label: string; disabled?: string}[] = [
  {key: 'all', label: 'All'},
  {key: 'approval', label: 'Approvals'},
  {key: 'incident', label: 'Incidents'},
  {key: 'reminder', label: 'Reminders'},
  {key: 'delivery', label: 'Delivery failures', disabled: 'No delivery-failure feed exists yet — failed sends are shown on each ticket.'},
]
export function centreTabItems(items: CentreItem[], tab: CentreTab): CentreItem[] {
  if (tab === 'all') return items
  if (tab === 'delivery') return []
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
  {key: 'article', shortcut: 'K', label: 'New article', hint: 'Start a knowledge draft', href: '#knowledge'},
  {key: 'customer', shortcut: 'C', label: 'New customer', hint: 'Add a customer to the directory', href: '#customers'},
  {key: 'topic', shortcut: 'F', label: 'New community topic', hint: 'Post to the community forum', href: '#operations/community'},
  {key: 'dashboard', shortcut: 'D', label: 'New dashboard', hint: 'Build a Headquarters dashboard', href: '#hq'},
  {key: 'feed', shortcut: 'P', label: 'New feed post', hint: 'Share an update with your team', href: '#feeds'},
]

/**
 * App launcher modules. Only modules that exist in dev (or in this
 * increment) are listed; Contracts and Social are added at push time
 * when their increments land (see PUSH-WIRING.md).
 */
export type LauncherModule = {key: string; label: string; hint: string; href: string; icon: 'tickets' | 'customers' | 'knowledge' | 'reports' | 'operations' | 'hq' | 'feeds' | 'community' | 'widget' | 'admin' | 'portal' | 'contracts' | 'social' | 'activities' | 'setup' | 'marketplace'}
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
  {key: 'social', label: 'Social', hint: 'Social inboxes and brand mentions', href: '#social', icon: 'social'},
  {key: 'activities', label: 'Activities', hint: 'Calls, meetings, tasks and reminders', href: '#activities', icon: 'activities'},
  {key: 'marketplace', label: 'Marketplace', hint: 'Connections, add-ons and integrations', href: '#marketplace', icon: 'marketplace'},
  {key: 'setup', label: 'Setup', hint: 'Organisation, people, data and privacy', href: '#setup', icon: 'setup'},
  {key: 'portal', label: 'Help centre', hint: 'The customer-facing portal', href: '#portal', icon: 'portal'},
]

/** Display name + timezone line for the signed-in agent. */
export function agentLine(user: User): string {
  return user.timezone ? `${user.name} · ${user.timezone}` : user.name
}
