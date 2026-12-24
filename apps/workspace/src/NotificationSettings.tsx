// Round 2.8 — Setup › Personal › Notifications: which ticket notifications reach me in the bell, by email and as
// browser pop-ups. Email needs the helpdesk switch (shown with the reason when off); pop-ups need the browser's
// permission, asked only when the agent presses the button.
import {useEffect,useState} from 'react'
import {LoadingState} from './States'
import {api} from './types'
import {Section} from './SetupShared'
import {PREFS_PATH,browserPermission,prefsPayload,toggle} from './notificationPrefs'
import type {KindPref,Permission,PrefsResponse,Way} from './notificationPrefs'

export default function NotificationSettings(){
 const [data,setData]=useState<PrefsResponse|null>(null);const [draft,setDraft]=useState<KindPref[]>([])
 const [error,setError]=useState('');const [notice,setNotice]=useState('');const [saving,setSaving]=useState(false);const [uncertain,setUncertain]=useState(false)
 const [permission,setPermission]=useState<Permission>(browserPermission())
 async function load(){setError('');try{const r=await api<PrefsResponse>(PREFS_PATH);setData(r);setDraft(r.kinds);setUncertain(false)}catch(e){setError((e as Error).message||'Notification settings are unavailable.')}}
 useEffect(()=>{void load()},[])
 const changed=!!data&&JSON.stringify(prefsPayload(draft))!==JSON.stringify(prefsPayload(data.kinds))
 async function save(){
  setSaving(true);setError('');setNotice('')
  try{const r=await api<PrefsResponse>(PREFS_PATH,'PUT',prefsPayload(draft));setData(r);setDraft(r.kinds);setNotice('Your notification settings were saved.');window.dispatchEvent(new Event('priyo:notification-prefs'))}
  catch(e){const err=e as Error&{status?:number};if(!err.status||err.status===502||err.status===504){setUncertain(true)}else setError(err.message)}
  finally{setSaving(false)}
 }
 async function allow(){
  if(typeof Notification==='undefined')return
  try{setPermission((await Notification.requestPermission()) as Permission)}catch{setPermission(browserPermission())}
 }
 function box(k:KindPref,way:Way){
  const disabled=saving||(way==='browser'&&!k.bell)||(way==='email'&&!k.email_available&&!k.email)
  const title=way==='browser'&&!k.bell?'Pop-ups come from the bell: turn the bell on first.':way==='email'&&!k.email_available?k.email_why_not:undefined
  return<td><input type="checkbox" checked={k[way]} disabled={disabled} title={title} aria-label={`${k.label}: ${way==='bell'?'bell':way==='email'?'email':'browser pop-up'}`}
   onChange={e=>setDraft(d=>toggle(d,k.key,way,e.target.checked))}/>{way==='email'&&k.email&&!k.email_available?<small className="notif-pref-off"> not sent</small>:null}</td>
 }
 const emailOff=draft.filter(k=>!k.email_available)
 return<Section title="Notifications" blurb="Choose what you hear about and where: the bell in the top bar, an email, or a pop-up from your browser while Priyo is open in another tab or window.">
  {error?<p className="cx-setup-error" role="alert">{error} <button type="button" className="desk-secondary" onClick={()=>void load()}>Try again</button></p>:null}
  {uncertain?<p className="cx-setup-error" role="alert">We could not tell whether your settings were saved. <button type="button" className="desk-secondary" onClick={()=>void load()}>Check again</button></p>:null}
  {notice?<p className="cx-setup-notice" role="status">{notice}</p>:null}
  {!data&&!error?<LoadingState>Loading your notification settings…</LoadingState>:null}
  {data?<>
   <table className="customer-table notif-pref-table"><thead><tr><th scope="col">When</th><th scope="col">Bell</th><th scope="col">Email</th><th scope="col">Browser</th></tr></thead>
    <tbody>{draft.map(k=><tr key={k.key}><th scope="row">{k.label}</th>{box(k,'bell')}{box(k,'email')}{box(k,'browser')}</tr>)}</tbody></table>
   <p className="analytics-note">{data.email_address?`Emails go to ${data.email_address}. `:'Your account has no email address, so no emails can be sent. '}
    {emailOff.length?emailOff[emailOff.length-1].email_why_not+' ':''}Emails come from the ticket department's mailbox and never contain the customer's message.</p>
   <div className="notif-browser">
    <strong>Browser pop-ups</strong>
    {permission==='granted'?<span>Allowed in this browser.</span>
     :permission==='denied'?<span>Blocked in this browser. Allow notifications for this site in your browser's site settings, then reload.</span>
     :permission==='unsupported'?<span>This browser cannot show notifications.</span>
     :<><span>Not allowed yet in this browser.</span><button type="button" className="desk-secondary" onClick={()=>void allow()}>Allow browser notifications</button></>}
   </div>
   <div className="cx-setup-actions"><button type="button" className="cx-setup-primary" disabled={!changed||saving} onClick={()=>void save()}>{saving?'Saving…':'Save notification settings'}</button>
    {changed?<button type="button" className="desk-secondary" disabled={saving} onClick={()=>setDraft(data.kinds)}>Undo changes</button>:null}</div>
  </>:null}
 </Section>
}
