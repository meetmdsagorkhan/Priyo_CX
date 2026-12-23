// Preferences panel (Zoho rebuild, increment 17). Per-agent display and
// notification preferences from GET/PUT /cx/hq/preferences, applied with
// applyPreferences() from hqTypes.
//
// Dark-mode round (DARK-SPEC.md §3): appearance is one whole-workspace
// theme — Light / Dark / Auto — stored in /hq/preferences. The old
// scoped dark treatment and the per-panel light option are deleted,
// not kept alongside the real theme.
import {useEffect,useState} from 'react'
import {LoaderCircle,Monitor,Moon,Sun} from 'lucide-react'
import {api} from './types'
import type {User} from './types'
import type {HqPreferences} from './hqTypes'
import {DEFAULT_PREFERENCES,agentLine,applyPreferences,normalizePreferences} from './hqTypes'

export default function PreferencesPanel({open,onClose,user,localSignIn=false}:{open:boolean;onClose:()=>void;user:User;localSignIn?:boolean}){
 const [prefs,setPrefs]=useState<HqPreferences>(DEFAULT_PREFERENCES);const [loading,setLoading]=useState(false);const [error,setError]=useState('');const [notice,setNotice]=useState('');const [saving,setSaving]=useState(false)
 useEffect(()=>{if(!open)return;setLoading(true);setError('');void api<HqPreferences>('/hq/preferences').then(data=>setPrefs(normalizePreferences(data))).catch(e=>setError((e as Error).message)).finally(()=>setLoading(false))},[open])
 useEffect(()=>{const onKey=(e:KeyboardEvent)=>{if(e.key==='Escape')onClose()};if(open)window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey)},[open,onClose])
 async function save(next:HqPreferences){setPrefs(next);setSaving(true);setNotice('');setError('');try{await api('/hq/preferences','PUT',next);applyPreferences(next);setNotice('Preferences saved.')}catch(e){setError((e as Error).message)}finally{setSaving(false)}}
 if(!open)return null
 const set=<K extends keyof HqPreferences>(key:K,value:HqPreferences[K])=>{void save({...prefs,[key]:value})}
 return <div className="hq-panel-pop" role="dialog" aria-label="Preferences">
  <header><div><strong>Preferences</strong><span>{agentLine(user)}</span></div></header>
  {loading?<p className="desk-empty" role="status"><LoaderCircle size={18} className="spin"/>Loading preferences…</p>:<>
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {notice&&<p className="hq-panel-note" role="status">{notice}</p>}
  <section className="hq-pref-section" aria-label="Appearance"><h3>Appearance</h3><div className="hq-pref-choices" role="group" aria-label="Appearance">
   <button type="button" className={prefs.appearance==='light'?'selected':''} aria-pressed={prefs.appearance==='light'} disabled={saving} onClick={()=>set('appearance','light')}><Sun size={16}/>Light</button>
   <button type="button" className={prefs.appearance==='dark'?'selected':''} aria-pressed={prefs.appearance==='dark'} disabled={saving} onClick={()=>set('appearance','dark')}><Moon size={16}/>Dark</button>
   <button type="button" className={prefs.appearance==='auto'?'selected':''} aria-pressed={prefs.appearance==='auto'} disabled={saving} onClick={()=>set('appearance','auto')}><Monitor size={16}/>Auto</button>
  </div><p className="hq-pref-hint">Dark applies to the whole workspace, including tickets, chat and the portal.</p></section>
  <section className="hq-pref-section" aria-label="Text size"><h3>Text size</h3><div className="hq-pref-choices" role="group" aria-label="Text size">
   <button type="button" className={prefs.font_size==='s'?'selected':''} aria-pressed={prefs.font_size==='s'} disabled={saving} onClick={()=>set('font_size','s')}>Compact</button>
   <button type="button" className={prefs.font_size==='m'?'selected':''} aria-pressed={prefs.font_size==='m'} disabled={saving} onClick={()=>set('font_size','m')}>Comfortable</button>
   <button type="button" className={prefs.font_size==='l'?'selected':''} aria-pressed={prefs.font_size==='l'} disabled={saving} onClick={()=>set('font_size','l')}>Large</button>
  </div><p className="hq-pref-hint">Applies to the top bar and the Headquarters and Team Feeds screens.</p></section>
  <section className="hq-pref-section" aria-label="Notification kinds"><h3>Notify me about</h3>
   <label className="hq-check"><input type="checkbox" checked={prefs.notify_approvals} disabled={saving} onChange={e=>set('notify_approvals',e.target.checked)}/> Approvals waiting on me</label>
   <label className="hq-check"><input type="checkbox" checked={prefs.notify_incidents} disabled={saving} onChange={e=>set('notify_incidents',e.target.checked)}/> Incidents I coordinate</label>
   <label className="hq-check"><input type="checkbox" checked={prefs.notify_reminders} disabled={saving} onChange={e=>set('notify_reminders',e.target.checked)}/> Due ticket follow-ups</label>
   <p className="hq-pref-hint">These choose which kinds the notification panel highlights. Pending work itself is unchanged — read state never clears an approval or an incident.</p></section>
  <section className="hq-pref-section" aria-label="Dashboard scope"><h3>Dashboard scope</h3><div className="hq-pref-choices" role="group" aria-label="Default dashboard scope">
   <button type="button" className={prefs.default_scope==='workspace'?'selected':''} aria-pressed={prefs.default_scope==='workspace'} disabled={saving} onClick={()=>set('default_scope','workspace')}>Whole workspace</button>
   <button type="button" className={prefs.default_scope==='mine'?'selected':''} aria-pressed={prefs.default_scope==='mine'} disabled={saving} onClick={()=>set('default_scope','mine')}>Only me</button>
  </div></section>
  <footer><span>Profile and access are managed by your administrator.</span>{user.manager&&<a href={localSignIn?'#setup':'/#manage'} onClick={onClose}>{localSignIn?'Setup':'Administration'}</a>}</footer>
  </>}
 </div>
}
