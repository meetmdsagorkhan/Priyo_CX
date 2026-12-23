// Increment 26 — shared bits for the Settings pages: notes, fields,
// toggles, a group picker and a small list-loading hook. Every Setup
// page is manager-gated for writes and group-scoped for reads.
import {useCallback,useEffect,useState} from 'react'
import {Info} from 'lucide-react'
import {api} from './types'
import type {Group,User} from './types'

export function SetupNote({children}: {children: React.ReactNode}) {
  return <p className="cx-setup-note"><Info size={14} aria-hidden="true" /> <span>{children}</span></p>
}

export function Field({label, children, hint}: {label: string; children: React.ReactNode; hint?: string}) {
  return <label className="cx-setup-field"><span>{label}</span>{children}{hint ? <small>{hint}</small> : null}</label>
}

export function Toggle({checked, onChange, label, disabled}: {checked: boolean; onChange: (value: boolean) => void; label: string; disabled?: boolean}) {
  return <label className="cx-setup-toggle"><input type="checkbox" checked={checked} disabled={disabled} onChange={e => onChange(e.target.checked)} /><span>{label}</span></label>
}

export function GroupPicker({groups, groupId, onChange}: {groups: Group[]; groupId: number; onChange: (id: number) => void}) {
  if (groups.length <= 1) return null
  return (
    <label className="cx-setup-field cx-setup-group-picker"><span>Support group</span>
      <select value={groupId} onChange={e => onChange(Number(e.target.value))}>
        {groups.map(g => <option key={g.id} value={g.id}>{g.name}</option>)}
      </select>
    </label>
  )
}

export function useWritableGroups(user: User, groups: Group[]) {
  const writable = groups.filter(g => g.can_write !== false)
  return {writable, canManage: user.manager && writable.length > 0}
}

export function useSetupList<T>(path: string, groupId: number) {
  const [items, setItems] = useState<T[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const load = useCallback(async () => {
    if (!groupId) return
    setLoading(true); setError('')
    try {
      const res = await api<{items: T[]}>(`${path}?group_id=${groupId}`)
      setItems(res.items)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setLoading(false)
    }
  }, [path, groupId])
  useEffect(() => { void load() }, [load])
  return {items, setItems, loading, error, load}
}

export async function setupDelete(path: string, groupId: number): Promise<void> {
  // Empty-object body: the mutation guard requires application/json.
  await api(`${path}?group_id=${groupId}`, 'POST', {})
}

export function Section({title, blurb, children}: {title: string; blurb?: string; children: React.ReactNode}) {
  return (
    <section className="cx-setup-section">
      <header><h3>{title}</h3>{blurb ? <p>{blurb}</p> : null}</header>
      {children}
    </section>
  )
}

export function Empty({message}: {message: string}) {
  return <p className="cx-setup-empty">{message}</p>
}

/** A Setup list that could not load: says so and offers a retry, instead of an empty state that reads as "none yet". */
export function ListError({error, onRetry}: {error: string; onRetry: () => void}) {
  return <div className="desk-error cx-setup-list-error" role="alert"><span>Could not load this list: {error}</span> <button type="button" className="desk-secondary" onClick={onRetry}>Try again</button></div>
}
