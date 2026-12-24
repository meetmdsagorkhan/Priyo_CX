import { useEffect, useRef, useState } from 'react'
import { ArrowDown, ArrowUp, Check, ChevronDown, Trash2 } from 'lucide-react'
import { api } from './types'
import { WORK_MODES } from './ticketCore'
import type { SortDir, SortKey, WorkMode } from './ticketCore'

/* Custom views, saved filters, sort, work modes and queue layout.
 *
 * A view is a saved queue definition (filters + sort + work mode +
 * layout). Applying one maps its filters onto the list parameters the
 * bridge already supports; the due band is applied page-locally and
 * labelled, because due dates live in the overlay, not native search.
 */

export type ViewFilters = {
  view: string; group_id?: number | null; source?: string | null
  tag?: string | null; due?: string | null
}

export type CustomView = {
  id: string; name: string; owner_id: number; filters: ViewFilters
  sort: SortKey; sort_dir: SortDir; work_mode: WorkMode
  layout: 'classic' | 'compact' | 'table'
}

export type SavedFilter = { id: string; name: string; owner_id: number; filters: ViewFilters }

export const VIEW_SORTS: { key: SortKey; label: string }[] = [
  { key: 'updated', label: 'Recently updated' },
  { key: 'created', label: 'Recently created' },
  { key: 'due_date', label: 'Due date' },
  { key: 'waiting', label: 'Longest waiting' },
]

export function TicketViewsBar({ views, activeViewId, onApplyView, onClearView, sort, sortDir, onSort, workMode, onWorkMode, layout, onLayout, savedFilters, onApplyFilter, onRefreshViews, searchControl }: {
  views: CustomView[]
  activeViewId: string | null
  onApplyView: (view: CustomView) => void
  onClearView: () => void
  sort: SortKey
  sortDir: SortDir
  onSort: (sort: SortKey, dir: SortDir) => void
  workMode: WorkMode
  onWorkMode: (mode: WorkMode) => void
  layout: 'classic' | 'compact' | 'table'
  onLayout: (layout: 'classic' | 'compact' | 'table') => void
  savedFilters: SavedFilter[]
  onApplyFilter: (filter: SavedFilter) => void
  onRefreshViews: () => void
  // Queue-local search control, rendered at the end of the row by the
  // caller (TicketDesk owns the search state). Kept as a slot so this
  // bar stays the single compact view/sort row.
  searchControl?: React.ReactNode
}) {
  const [viewsOpen, setViewsOpen] = useState(false)
  const [moreOpen, setMoreOpen] = useState(false)
  const [sortOpen, setSortOpen] = useState(false)
  /* Toolbar menus are position:fixed popovers anchored to their trigger
     button's viewport rect. They used to be absolute inside the toolbar,
     which now has overflow-x:hidden (spec §2: no horizontal scrollbar) —
     the bar clipped every menu to its own height, so only the first item
     peeked out. Fixed positioning escapes the bar entirely. */
  const [menuPos, setMenuPos] = useState<{ top: number; left: number } | null>(null)
  const menuRef = useRef<HTMLDivElement | null>(null)
  const barRef = useRef<HTMLDivElement | null>(null)
  // Top-nav redesign round 2: "All views" and "Saved filters" were two
  // separate menus doing one job (pick a saved queue definition), so
  // they are now one "Views & filters" menu with two sections. The sort
  // button + direction and the More menu (work mode, layout) are
  // unchanged — every function stays reachable, in fewer controls.
  const closeMenus = () => { setViewsOpen(false); setMoreOpen(false); setSortOpen(false); setMenuPos(null) }
  const toggleMenu = (which: 'views' | 'sort' | 'more', e: React.MouseEvent<HTMLButtonElement>) => {
    const isOpen = which === 'views' ? viewsOpen : which === 'sort' ? sortOpen : moreOpen
    if (isOpen) { closeMenus(); return }
    const r = e.currentTarget.getBoundingClientRect()
    setMenuPos({ top: Math.min(r.bottom + 4, window.innerHeight - 48), left: Math.max(8, Math.min(r.left, window.innerWidth - 248)) })
    setViewsOpen(which === 'views'); setSortOpen(which === 'sort'); setMoreOpen(which === 'more')
  }
  useEffect(() => {
    if (!viewsOpen && !sortOpen && !moreOpen) return
    const onDown = (e: MouseEvent) => {
      const t = e.target as Node
      if (menuRef.current?.contains(t) || barRef.current?.contains(t)) return
      closeMenus()
    }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') closeMenus() }
    const onResize = () => closeMenus()
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    window.addEventListener('resize', onResize)
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey); window.removeEventListener('resize', onResize) }
  }, [viewsOpen, sortOpen, moreOpen])
  const [creating, setCreating] = useState(false)
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function createView() {
    if (!name.trim() || busy) return
    setBusy(true); setError('')
    try {
      await api('/desk/views', 'POST', {
        name: name.trim(), sort, sort_dir: sortDir, work_mode: workMode, layout,
        filters: { view: 'open' },
      })
      setName(''); setCreating(false); onRefreshViews()
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  async function deleteView(id: string) {
    if (busy) return
    setBusy(true); setError('')
    try { await api(`/desk/views/${id}/delete`, 'POST', {}); onRefreshViews() }
    catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  async function deleteFilter(id: string) {
    if (busy) return
    setBusy(true); setError('')
    try { await api(`/desk/saved-filters/${id}/delete`, 'POST', {}); onRefreshViews() }
    catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  return (
    <div className="inc16-views-bar" ref={barRef}>
      <div className="inc16-views-menu">
        <button type="button" className="desk-secondary" aria-expanded={viewsOpen} aria-label="Views and saved filters" title="Views and saved filters" onClick={(e) => toggleMenu('views', e)}>
          {activeViewId ? views.find((v) => v.id === activeViewId)?.name ?? 'Custom view' : 'All views'} <ChevronDown size={13} />
        </button>
        {viewsOpen && (
          <div className="inc16-views-popover" role="menu" ref={menuRef} style={menuPos ? { top: menuPos.top, left: menuPos.left } : undefined}>
            <p className="inc16-views-section">Views</p>
            <button type="button" role="menuitem" onClick={() => { onClearView(); setViewsOpen(false) }}>All views (built-in)</button>
            {views.map((v) => (
              <div key={v.id} className="inc16-views-row">
                <button type="button" role="menuitem" onClick={() => { onApplyView(v); setViewsOpen(false) }}>{v.name}</button>
                <button type="button" className="desk-icon" aria-label={`Delete view ${v.name}`} title={`Delete view ${v.name}`} disabled={busy} onClick={() => void deleteView(v.id)}><Trash2 size={13} /></button>
              </div>
            ))}
            {creating ? (
              <div className="inc16-views-create">
                <input aria-label="New view name" maxLength={80} value={name} disabled={busy} onChange={(e) => setName(e.target.value)} placeholder="View name…" />
                <button type="button" className="desk-primary" disabled={!name.trim() || busy} onClick={() => void createView()}>Save current set-up as a view</button>
              </div>
            ) : (
              <button type="button" role="menuitem" onClick={() => setCreating(true)}>Create a new view</button>
            )}
            <button type="button" role="menuitem" onClick={() => { setViewsOpen(false); onRefreshViews() }}>Manage views (reload list)</button>
            <p className="inc16-views-section">Saved filters</p>
            {savedFilters.length === 0 && <p className="composer-channel-note">No saved filters yet.</p>}
            {savedFilters.map((f) => (
              <div key={f.id} className="inc16-views-row">
                <button type="button" role="menuitem" onClick={() => { onApplyFilter(f); setViewsOpen(false) }}>{f.name}</button>
                <button type="button" className="desk-icon" aria-label={`Delete filter ${f.name}`} title={`Delete filter ${f.name}`} disabled={busy} onClick={() => void deleteFilter(f.id)}><Trash2 size={13} /></button>
              </div>
            ))}
          </div>
        )}
      </div>
      {/* Sort = one button + one direction icon button (UI redesign, spec §2).
          The old two <select>s sized to their longest option plus the 32px
          chevron gutter, so "Recently updated" truncated mid-word and the
          direction control was pushed off the pane. The menu lists every
          sort with the current value check-marked; direction is a separate
          36px button with a visible pressed state. */}
      <div className="inc16-sort">
        <div className="inc16-views-menu">
          <button type="button" className="desk-secondary inc16-sort-button" aria-haspopup="menu" aria-expanded={sortOpen} aria-label={`Sort tickets: ${VIEW_SORTS.find((s) => s.key === sort)?.label ?? sort}`} title={`Sort tickets: ${VIEW_SORTS.find((s) => s.key === sort)?.label ?? sort}`} onClick={(e) => toggleMenu('sort', e)}>
            <span className="inc16-sort-value">{VIEW_SORTS.find((s) => s.key === sort)?.label ?? sort}</span>
            <span className="inc16-sort-short">Sort</span>
            <ChevronDown size={13} />
          </button>
          {sortOpen && (
            <div className="inc16-views-popover" role="menu" aria-label="Sort tickets" ref={menuRef} style={menuPos ? { top: menuPos.top, left: menuPos.left } : undefined}>
              {VIEW_SORTS.map((s) => (
                <button key={s.key} type="button" role="menuitemradio" aria-checked={sort === s.key} onClick={() => { onSort(s.key, sortDir); setSortOpen(false) }}>
                  {sort === s.key ? <Check size={13} /> : <span className="inc16-sort-check" />}
                  {s.label}
                </button>
              ))}
            </div>
          )}
        </div>
        <button type="button" className="desk-icon inc16-sort-direction" aria-label={sortDir === 'desc' ? 'Sort direction: descending, latest first' : 'Sort direction: ascending, oldest first'} title={sortDir === 'desc' ? 'Sort direction: descending' : 'Sort direction: ascending'} aria-pressed={sortDir === 'asc'} onClick={() => onSort(sort, sortDir === 'desc' ? 'asc' : 'desc')}>
          {sortDir === 'desc' ? <ArrowDown size={16} /> : <ArrowUp size={16} />}
        </button>
      </div>
      <div className="inc16-views-menu">
        <button type="button" className="desk-secondary" aria-expanded={moreOpen} onClick={(e) => toggleMenu('more', e)}>
          More <ChevronDown size={13} />
        </button>
        {moreOpen && (
          <div className="inc16-views-popover" role="menu" ref={menuRef} style={menuPos ? { top: menuPos.top, left: menuPos.left } : undefined}>
            <label className="inc16-sort">Work mode
              <select aria-label="Work mode" value={workMode} onChange={(e) => onWorkMode(e.target.value as WorkMode)}>
                {WORK_MODES.map((m) => <option key={m.key} value={m.key} title={m.hint}>{m.label}</option>)}
              </select>
            </label>
            <div className="inc16-layout-switch" role="group" aria-label="Queue layout">
              {(['classic', 'compact', 'table'] as const).map((mode) => (
                <button key={mode} type="button" aria-pressed={layout === mode} className={layout === mode ? 'active' : ''} onClick={() => onLayout(mode)}>
                  {mode === 'classic' ? 'Classic' : mode === 'compact' ? 'Compact' : 'Table'}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
      {searchControl}
      {error && <p className="desk-error" role="alert">{error}</p>}
    </div>
  )
}

export function useTicketViews() {
  const [views, setViews] = useState<CustomView[]>([])
  const [savedFilters, setSavedFilters] = useState<SavedFilter[]>([])
  const [error, setError] = useState('')

  function refresh() {
    void api<{ items: CustomView[] }>('/desk/views')
      .then((d) => setViews(d.items))
      .catch((e) => setError((e as Error).message))
    void api<{ items: SavedFilter[] }>('/desk/saved-filters')
      .then((d) => setSavedFilters(d.items))
      .catch((e) => setError((e as Error).message))
  }
  useEffect(refresh, [])
  return { views, savedFilters, error, refresh }
}
