import { useEffect, useState } from 'react'
import { Bookmark, ChevronDown, Trash2 } from 'lucide-react'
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

export function TicketViewsBar({ views, activeViewId, onApplyView, onClearView, sort, sortDir, onSort, workMode, onWorkMode, layout, onLayout, savedFilters, onApplyFilter, onRefreshViews }: {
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
}) {
  const [viewsOpen, setViewsOpen] = useState(false)
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [moreOpen, setMoreOpen] = useState(false)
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
    <div className="inc16-views-bar">
      <div className="inc16-views-menu">
        <button type="button" className="desk-secondary" aria-expanded={viewsOpen} onClick={() => { setViewsOpen((v) => !v); setFiltersOpen(false); setMoreOpen(false) }}>
          {activeViewId ? views.find((v) => v.id === activeViewId)?.name ?? 'Custom view' : 'All views'} <ChevronDown size={13} />
        </button>
        {viewsOpen && (
          <div className="inc16-views-popover" role="menu">
            <button type="button" role="menuitem" onClick={() => { onClearView(); setViewsOpen(false) }}>All views (built-in)</button>
            {views.map((v) => (
              <div key={v.id} className="inc16-views-row">
                <button type="button" role="menuitem" onClick={() => { onApplyView(v); setViewsOpen(false) }}>{v.name}</button>
                <button type="button" className="desk-icon" aria-label={`Delete view ${v.name}`} disabled={busy} onClick={() => void deleteView(v.id)}><Trash2 size={13} /></button>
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
          </div>
        )}
      </div>
      <div className="inc16-views-menu">
        <button type="button" className="desk-secondary" aria-expanded={filtersOpen} onClick={() => { setFiltersOpen((v) => !v); setViewsOpen(false); setMoreOpen(false) }}>
          <Bookmark size={13} /> Saved filters <ChevronDown size={13} />
        </button>
        {filtersOpen && (
          <div className="inc16-views-popover" role="menu">
            {savedFilters.length === 0 && <p className="composer-channel-note">No saved filters yet.</p>}
            {savedFilters.map((f) => (
              <div key={f.id} className="inc16-views-row">
                <button type="button" role="menuitem" onClick={() => { onApplyFilter(f); setFiltersOpen(false) }}>{f.name}</button>
                <button type="button" className="desk-icon" aria-label={`Delete filter ${f.name}`} disabled={busy} onClick={() => void deleteFilter(f.id)}><Trash2 size={13} /></button>
              </div>
            ))}
          </div>
        )}
      </div>
      <label className="inc16-sort">Sort
        <select aria-label="Sort tickets" value={sort} onChange={(e) => onSort(e.target.value as SortKey, sortDir)}>
          {VIEW_SORTS.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
        </select>
        <select aria-label="Sort direction" value={sortDir} onChange={(e) => onSort(sort, e.target.value as SortDir)}>
          <option value="desc">Latest first</option>
          <option value="asc">Oldest first</option>
        </select>
      </label>
      <div className="inc16-views-menu">
        <button type="button" className="desk-secondary" aria-expanded={moreOpen} onClick={() => { setMoreOpen((v) => !v); setViewsOpen(false); setFiltersOpen(false) }}>
          More <ChevronDown size={13} />
        </button>
        {moreOpen && (
          <div className="inc16-views-popover" role="menu">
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
