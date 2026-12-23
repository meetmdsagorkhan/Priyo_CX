import {useEffect, useState} from 'react'
import {LoaderCircle} from 'lucide-react'
import {ApiError, api} from './types'
import {parseTerms} from './outboundGuard'
import {Field, Section, SetupNote} from './SetupShared'

type Terms = {terms: string[]; version: number | null; updated_at: string | null; configured: boolean}

/** Supervisors keep the list of partner, provider and internal names
    that must never appear in a customer-facing reply. The list lives in
    the bridge database, never in source code. Every save is audited
    (counts only). */
export default function OutboundGuardTerms({canManage}: {canManage: boolean}) {
  const [data, setData] = useState<Terms | null>(null)
  const [text, setText] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  function load() {
    setLoading(true); setError('')
    api<Terms>('/desk/outbound-guard/terms')
      .then((d) => { setData(d); setText(d.terms.join('\n')) })
      .catch((e: unknown) => setError((e as Error).message))
      .finally(() => setLoading(false))
  }
  useEffect(load, [])

  async function save(e: React.FormEvent) {
    e.preventDefault()
    if (!canManage || saving) return
    setSaving(true); setError(''); setNotice('')
    try {
      const saved = await api<Terms>('/desk/outbound-guard/terms', 'PUT', {terms: parseTerms(text), version: data?.version ?? undefined})
      setData(saved); setText(saved.terms.join('\n'))
      setNotice(`Saved ${saved.terms.length} protected ${saved.terms.length === 1 ? 'term' : 'terms'}.`)
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) setError('Someone else changed this list. Reload it before saving again; your text is kept below.')
      else setError((err as Error).message + ' The list may not have been saved; reload to check.')
    } finally { setSaving(false) }
  }

  const count = parseTerms(text).length
  return (
    <Section title="Customer reply safety" blurb="Every email, public reply, forward and live-chat message is checked before it reaches a customer. Full card numbers and security codes are always refused. Requests for passwords, codes or PINs, and the names below, need the agent to confirm, and the confirmation is recorded in the audit log.">
      {loading ? <p className="cx-setup-note"><LoaderCircle size={14} className="spin" aria-hidden="true" /> Loading protected terms…</p> : (
        <form className="cx-setup-form" onSubmit={(e) => void save(e)}>
          <Field label="Protected terms (one per line)" hint={`${count} ${count === 1 ? 'term' : 'terms'}. Partner, provider and internal system names customers are not shown. Whole words, not case-sensitive.`}>
            <textarea rows={6} value={text} disabled={!canManage || saving} onChange={(e) => setText(e.target.value)} placeholder="One name per line" />
          </Field>
          {data && !data.configured && <SetupNote>No protected terms yet. Card numbers, security codes and requests for secrets are still checked.</SetupNote>}
          {!canManage && <SetupNote>Only a supervisor can change this list.</SetupNote>}
          {error && <p className="desk-error" role="alert">{error} <button type="button" onClick={load}>Reload</button></p>}
          {notice && <p className="cx-setup-note" role="status">{notice}</p>}
          <button className="cx-setup-primary" type="submit" disabled={!canManage || saving}>{saving ? 'Saving…' : 'Save protected terms'}</button>
        </form>
      )}
    </Section>
  )
}
