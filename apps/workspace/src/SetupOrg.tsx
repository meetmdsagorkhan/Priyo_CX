import {formatTime} from './datetime'
// Increment 26 — Setup: Organisation (company, rebranding, business
// hours, holiday lists, products, customer happiness, quality board).
// Departments are native Zammad groups (read-only elsewhere); the trial
// row is not built — Priyo is self-hosted, there is no trial.
import {useCallback,useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Building2,Palette,Plus,Trash2,Trophy} from 'lucide-react'
import {api} from './types'
import {text} from './present'
import type {Group,User} from './types'
import {Field,GroupPicker,InlineField,Section,SetupNote,Toggle,useSetupList,useWritableGroups,setupDelete,ListError} from './SetupShared'
import {isValidHexColour,parseHolidayDates} from './setupValidation'

type Named = {id: string; data: Record<string, unknown>}

export default function SetupOrg({user, groups}: {user: User; groups: Group[]}) {
  const {writable, canManage} = useWritableGroups(user, groups)
  const [groupId, setGroupId] = useState(writable[0]?.id || 0)
  useEffect(() => { if (!groupId && writable[0]) setGroupId(writable[0].id) }, [groupId, writable])
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const [company, setCompany] = useState({name: 'Priyo', employee_count: 1, primary_contact_email: '', phone: '', currency: 'BDT', locale: 'bn-BD', website: '', address: ''})
  // Brand colours start empty ("not loaded yet") — the saved rebranding
  // singleton (or the bridge's own #RRGGBB defaults) fills them in on load.
  // Hex literals must not appear in TSX: the UI contract checker forbids
  // raw hex colour literals in workspace source.
  const [brand, setBrand] = useState({portal_name: 'Priyo Support', primary_colour: '', accent_colour: '', help_centre_title: '', logo_url: '', footer_text: ''})
  const [happy, setHappy] = useState({enabled: true, rating_question: 'How would you rate our customer service?', scale: 'three', rating_link_placement: 'every_reply', reopen_on_bad_rating: false, notify_owner_on_bad_rating: true, template_id: ''})
  const [templates, setTemplates] = useState<{id: string; name: string}[]>([])
  const [gamescope, setGamescope] = useState({show_leaderboard: true, period: 'month'})

  const hours = useSetupList<Named>('/desk/setup/org/business-hours', groupId)
  const holidays = useSetupList<Named>('/desk/setup/org/holiday-lists', groupId)
  const products = useSetupList<Named>('/desk/setup/org/products', groupId)

  const [hoursName, setHoursName] = useState('')
  const [hoursTz, setHoursTz] = useState('Asia/Dhaka')
  const [hoursCheck, setHoursCheck] = useState('')
  const [holidayName, setHolidayName] = useState('')
  const [holidayDates, setHolidayDates] = useState('')
  const [productName, setProductName] = useState('')
  const [productSku, setProductSku] = useState('')

  const loadSingletons = useCallback(async () => {
    if (!groupId) return
    try {
      const [c, b, h, g] = await Promise.all([
        api<Record<string, unknown>>(`/desk/setup/org/company?group_id=${groupId}`),
        api<Record<string, unknown>>(`/desk/setup/org/rebranding?group_id=${groupId}`),
        api<Record<string, unknown>>(`/desk/setup/org/happiness?group_id=${groupId}`),
        api<Record<string, unknown>>(`/desk/setup/org/gamescope?group_id=${groupId}`),
      ])
      setCompany(prev => ({...prev, ...(c as typeof company)}))
      setBrand(prev => ({...prev, ...(b as typeof brand)}))
      setHappy(prev => ({...prev, ...(h as typeof happy)}))
      setGamescope({show_leaderboard: Boolean(g.show_leaderboard), period: String(g.period || 'month')})
      const t = await api<{items: {id: string; name: string}[]}>('/desk/setup/org/happiness/templates').catch(() => ({items: []}))
      setTemplates(t.items)
    } catch (e) { setError((e as Error).message) }
  }, [groupId])
  useEffect(() => { void loadSingletons() }, [loadSingletons])

  async function saveSingleton(path: string, body: Record<string, unknown>, what: string) {
    if (!canManage) return
    setError(''); setNotice('')
    try {
      await api(`${path}`, 'PUT', {group_id: groupId, ...body})
      setNotice(`${what} saved.`)
    } catch (e) { setError((e as Error).message) }
  }

  async function createHours(e: React.FormEvent) {
    e.preventDefault()
    if (!canManage || !hoursName.trim()) return
    setError(''); setNotice('')
    try {
      await api('/desk/setup/org/business-hours', 'POST', {group_id: groupId, name: hoursName.trim(), timezone: hoursTz, windows: {}, holiday_list_id: '', active: true})
      setHoursName(''); hours.load(); setNotice('Business-hours calendar created (weekdays 09:00–18:00 by default).')
    } catch (err) { setError((err as Error).message) }
  }

  async function checkHours(id: string, name: string) {
    try {
      const res = await api<{is_business_time: boolean; at: string}>(`/desk/setup/org/business-hours/${id}/check?group_id=${groupId}`)
      setHoursCheck(`${name}: ${res.is_business_time ? 'open now' : 'closed now'} (checked ${formatTime(res.at,{labelled:true})}).`)
    } catch (err) { setError((err as Error).message) }
  }

  async function createHoliday(e: React.FormEvent) {
    e.preventDefault()
    if (!canManage || !holidayName.trim()) return
    const parsed = parseHolidayDates(holidayDates)
    if (!parsed.ok) { setError(parsed.error); return }
    setError(''); setNotice('')
    try {
      await api('/desk/setup/org/holiday-lists', 'POST', {group_id: groupId, name: holidayName.trim(), description: '', dates: parsed.dates})
      setHolidayName(''); setHolidayDates(''); holidays.load(); setNotice(`Holiday list created with ${parsed.dates.length} date(s).`)
    } catch (err) { setError((err as Error).message) }
  }

  async function createProduct(e: React.FormEvent) {
    e.preventDefault()
    if (!canManage || !productName.trim()) return
    setError(''); setNotice('')
    try {
      await api('/desk/setup/org/products', 'POST', {group_id: groupId, name: productName.trim(), sku: productSku.trim(), category: '', description: '', active: true})
      setProductName(''); setProductSku(''); products.load(); setNotice('Product created.')
    } catch (err) { setError((err as Error).message) }
  }

  async function remove(kind: string, id: string, reload: () => void, what: string) {
    if (!canManage) return
    setError(''); setNotice('')
    try { await setupDelete(`/desk/setup/org/${kind}/${id}/delete`, groupId); reload(); setNotice(`${what} removed (kept in the recycle bin).`) }
    catch (err) { setError((err as Error).message) }
  }

  if (!groupId) return <EmptyState compact title="No writable support group — a supervisor must grant access first."/>
  return (
    <div className="cx-setup-page">
      <GroupPicker groups={writable} groupId={groupId} onChange={setGroupId} />
      {error ? <p className="cx-setup-error" role="alert">{error}</p> : null}
      {notice ? <p className="cx-setup-notice" role="status">{notice}</p> : null}

      <Section title="Company" blurb="Name, contact, currency and locale for this workspace.">
        <form className="cx-setup-form" onSubmit={e => { e.preventDefault(); void saveSingleton('/desk/setup/org/company', company as unknown as Record<string, unknown>, 'Company') }}>
          <Field label="Company name" required><input value={company.name} disabled={!canManage} onChange={e => setCompany({...company, name: e.target.value})} /></Field>
          <Field label="Primary contact email" required><input value={company.primary_contact_email} disabled={!canManage} onChange={e => setCompany({...company, primary_contact_email: e.target.value})} /></Field>
          <Field label="Phone"><input value={company.phone} disabled={!canManage} onChange={e => setCompany({...company, phone: e.target.value})} /></Field>
          <Field label="Employees"><input className="cx-input-sm" type="number" min={1} value={company.employee_count} disabled={!canManage} onChange={e => setCompany({...company, employee_count: Number(e.target.value)})} /></Field>
          <Field label="Currency" required><input value={company.currency} disabled={!canManage} onChange={e => setCompany({...company, currency: e.target.value.toUpperCase()})} /></Field>
          <Field label="Locale"><input value={company.locale} disabled={!canManage} onChange={e => setCompany({...company, locale: e.target.value})} /></Field>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Building2 size={14} /> Save company</button>
        </form>
      </Section>

      <Section title="Rebranding" blurb="Portal name and colours.">
        <form className="cx-setup-form" onSubmit={e => { e.preventDefault(); if (!isValidHexColour(brand.primary_colour) || !isValidHexColour(brand.accent_colour)) { setError('Enter colours as a hex value, for example #196E4B.'); return } void saveSingleton('/desk/setup/org/rebranding', brand as unknown as Record<string, unknown>, 'Rebranding') }}>
          <Field label="Portal name" required><input value={brand.portal_name} disabled={!canManage} onChange={e => setBrand({...brand, portal_name: e.target.value})} /></Field>
          <Field label="Primary colour" required><input value={brand.primary_colour} disabled={!canManage} onChange={e => setBrand({...brand, primary_colour: e.target.value})} /></Field>
          <Field label="Accent colour" required><input value={brand.accent_colour} disabled={!canManage} onChange={e => setBrand({...brand, accent_colour: e.target.value})} /></Field>
          <Field label="Help centre title"><input value={brand.help_centre_title} disabled={!canManage} onChange={e => setBrand({...brand, help_centre_title: e.target.value})} /></Field>
          <Field label="Logo link" hint="A web address starting with https://"><input value={brand.logo_url} disabled={!canManage} onChange={e => setBrand({...brand, logo_url: e.target.value})} /></Field>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Palette size={14} /> Save branding</button>
        </form>
      </Section>

      <Section title="Business hours" blurb="Named opening calendars. Weekdays default to 09:00–18:00; assign a holiday list to close on shared holidays.">
        {hours.loading ? <LoadingState>Loading…</LoadingState> : hours.error ? <ListError error={hours.error} onRetry={() => void hours.load()} /> : hours.items.length === 0 ? <EmptyState compact title="No business-hours calendars yet."/> : (
          <ul className="cx-setup-list">{hours.items.map(item => (
            <li key={item.id}><strong>{text(item.data.name)}</strong><span>{text(item.data.timezone)} · {item.data.active ? 'Active' : 'Inactive'}</span>
              <span className="cx-setup-row-actions">
                <button type="button" onClick={() => void checkHours(item.id, text(item.data.name))}>Check now</button>
                <button type="button" disabled={!canManage} onClick={() => void remove('business-hours', item.id, hours.load, 'Calendar')} aria-label={`Delete ${text(item.data.name)}`}><Trash2 size={14} /></button>
              </span></li>))}
          </ul>)}
        {hoursCheck ? <p className="cx-setup-notice" role="status">{hoursCheck}</p> : null}
        <form className="cx-setup-inline" onSubmit={createHours}>
          <InlineField label="Calendar name" required><input required value={hoursName} disabled={!canManage} onChange={e => setHoursName(e.target.value)} /></InlineField>
          <InlineField label="Timezone" required><input required value={hoursTz} disabled={!canManage} onChange={e => setHoursTz(e.target.value)} placeholder="Asia/Dhaka" /></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New calendar</button>
        </form>
      </Section>

      <Section title="Holiday lists" blurb="Shared holiday dates. A list in use by a calendar cannot be deleted until it is unassigned.">
        {holidays.loading ? <LoadingState>Loading…</LoadingState> : holidays.error ? <ListError error={holidays.error} onRetry={() => void holidays.load()} /> : holidays.items.length === 0 ? <EmptyState compact title="No holiday lists yet."/> : (
          <ul className="cx-setup-list">{holidays.items.map(item => (
            <li key={item.id}><strong>{text(item.data.name)}</strong><span>{((item.data.dates as string[]) || []).length} {((item.data.dates as string[]) || []).length === 1 ? 'date' : 'dates'}</span>
              <span className="cx-setup-row-actions"><button type="button" disabled={!canManage} onClick={() => void remove('holiday-lists', item.id, holidays.load, 'Holiday list')} aria-label={`Delete ${text(item.data.name)}`}><Trash2 size={14} /></button></span></li>))}
          </ul>)}
        <form className="cx-setup-form" onSubmit={createHoliday}>
          <Field label="List name" required><input value={holidayName} disabled={!canManage} onChange={e => setHolidayName(e.target.value)} /></Field>
          <Field label="Dates" required hint="One date per line, for example 2026-12-25"><textarea rows={3} value={holidayDates} disabled={!canManage} onChange={e => setHolidayDates(e.target.value)} placeholder={'2026-12-25\n2027-01-01'} /></Field>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New holiday list</button>
        </form>
      </Section>

      <Section title="Products" blurb="The product catalogue tickets and contracts can point at.">
        {products.loading ? <LoadingState>Loading…</LoadingState> : products.error ? <ListError error={products.error} onRetry={() => void products.load()} /> : products.items.length === 0 ? <EmptyState compact title="No products yet."/> : (
          <ul className="cx-setup-list">{products.items.map(item => (
            <li key={item.id}><strong>{text(item.data.name)}</strong><span>{text(item.data.sku, 'No SKU')}</span>
              <span className="cx-setup-row-actions"><button type="button" disabled={!canManage} onClick={() => void remove('products', item.id, products.load, 'Product')} aria-label={`Delete ${text(item.data.name)}`}><Trash2 size={14} /></button></span></li>))}
          </ul>)}
        <form className="cx-setup-inline" onSubmit={createProduct}>
          <InlineField label="Product name" required><input required value={productName} disabled={!canManage} onChange={e => setProductName(e.target.value)} /></InlineField>
          <InlineField label="SKU (optional)"><input value={productSku} disabled={!canManage} onChange={e => setProductSku(e.target.value)} /></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New product</button>
        </form>
      </Section>

      <Section title="Customer happiness" blurb="Satisfaction ratings: Good, Okay or Bad, or five stars.">
        <form className="cx-setup-form" onSubmit={e => { e.preventDefault(); void saveSingleton('/desk/setup/org/happiness', happy as unknown as Record<string, unknown>, 'Customer happiness') }}>
          <Toggle checked={happy.enabled} disabled={!canManage} onChange={v => setHappy({...happy, enabled: v})} label="Ask customers to rate our service" />
          <Field label="Rating question" required><input value={happy.rating_question} disabled={!canManage} onChange={e => setHappy({...happy, rating_question: e.target.value})} /></Field>
          <Field label="Scale"><select value={happy.scale} disabled={!canManage} onChange={e => setHappy({...happy, scale: e.target.value})}><option value="three">Good / Okay / Bad</option><option value="five">Five stars</option></select></Field>
          <Field label="Ask for a rating"><select value={happy.rating_link_placement} disabled={!canManage} onChange={e => setHappy({...happy, rating_link_placement: e.target.value})}><option value="every_reply">With every outgoing reply</option><option value="on_close">When a ticket is closed</option></select></Field>
          <Field label="Survey template"><select value={happy.template_id} disabled={!canManage} onChange={e => setHappy({...happy, template_id: e.target.value})}><option value="">No template</option>{templates.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}</select></Field>
          <Toggle checked={happy.reopen_on_bad_rating} disabled={!canManage} onChange={v => setHappy({...happy, reopen_on_bad_rating: v})} label="Reopen the ticket on a bad rating" />
          <Toggle checked={happy.notify_owner_on_bad_rating} disabled={!canManage} onChange={v => setHappy({...happy, notify_owner_on_bad_rating: v})} label="Notify the ticket owner on a bad rating" />
          <button className="cx-setup-primary" type="submit" disabled={!canManage}>Save happiness settings</button>
        </form>
      </Section>

      <Section title="Quality board" blurb="The team quality leaderboard.">
        <SetupNote>The leaderboard ranks agents on quality-review scores, never on raw ticket volume.</SetupNote>
        <form className="cx-setup-form" onSubmit={e => { e.preventDefault(); void saveSingleton('/desk/setup/org/gamescope', gamescope as unknown as Record<string, unknown>, 'Quality board') }}>
          <Toggle checked={gamescope.show_leaderboard} disabled={!canManage} onChange={v => setGamescope({...gamescope, show_leaderboard: v})} label="Show the quality leaderboard" />
          <Field label="Period"><select value={gamescope.period} disabled={!canManage} onChange={e => setGamescope({...gamescope, period: e.target.value})}><option value="week">This week</option><option value="month">This month</option><option value="quarter">This quarter</option></select></Field>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Trophy size={14} /> Save quality board</button>
        </form>
      </Section>
    </div>
  )
}
