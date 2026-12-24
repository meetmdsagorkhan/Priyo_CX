import {formatDateTime} from './datetime'
// Setup › Personal — two-step recovery codes and sign-in sessions
// (Wave 3 G2 backend): recovery codes are shown once, regeneration needs
// a current authenticator (TOTP) code, and any of your sessions can be
// revoked. Codes are never stored or shown again by the server.
import {useCallback,useEffect,useState} from 'react'
import {KeyRound,MonitorSmartphone} from 'lucide-react'
import {api,ApiError} from './types'
import {Field,Section,SetupNote} from './SetupShared'
import {EmptyState,LoadingState} from './States'

type Session={id:string;created_at:string|null;last_seen_at:string|null;expires_at:string|null;
 idle_expires_at:string|null;ip:string;user_agent:string;current:boolean;expired:boolean}
type SessionsReply={items:Session[];idle_timeout_hours:number;absolute_timeout_days:number;recovery_codes_left:number}

function when(value:string|null){
 if(!value)return '—'
 const d=new Date(value)
 return formatDateTime(d,{labelled:true})
}

export default function PersonalSecurity(){
 const [data,setData]=useState<SessionsReply|null>(null)
 const [unavailable,setUnavailable]=useState(false)
 const [error,setError]=useState('');const [notice,setNotice]=useState('');const [busy,setBusy]=useState(false)
 const [code,setCode]=useState('');const [codeError,setCodeError]=useState('')
 const [codes,setCodes]=useState<string[]|null>(null)
 const load=useCallback(async()=>{
  try{setData(await api<SessionsReply>('/auth/sessions'));setUnavailable(false)}
  catch{setUnavailable(true)}
 },[])
 useEffect(()=>{void load()},[load])
 async function run(action:()=>Promise<void>){
  setBusy(true);setError('');setNotice('')
  try{await action()}catch(e){
   const err=e as ApiError
   if(err.fieldErrors?.code)setCodeError(err.fieldErrors.code)
   setError(err.message)
  }finally{setBusy(false)}
 }
 if(unavailable)return <Section title="Recovery codes and sessions">
  <SetupNote>Recovery codes and sessions need the Priyo core sign-in, so they are not available on this account.</SetupNote></Section>
 return <>
  <Section title="Two-step recovery codes" blurb="If you lose your authenticator app, a recovery code signs you in once. Codes are shown only when they are made; the server keeps hashes, never the codes.">
   {error?<p className="cx-setup-error" role="alert">{error}</p>:null}
   {notice?<p className="cx-setup-notice" role="status">{notice}</p>:null}
   {data===null?<LoadingState label="Loading recovery codes…"/>
    :<p role="status"><KeyRound size={15} aria-hidden="true"/> {data.recovery_codes_left} recovery code{data.recovery_codes_left===1?'':'s'} left.</p>}
   {codes?<div className="cx-setup-notice" role="status">
     <p><strong>Save these one-time recovery codes somewhere safe now.</strong> Each works once if you lose your authenticator. They are shown only now; making new codes stops the old ones working.</p>
     <ul className="cx-recovery-codes">{codes.map(c=><li key={c}><code>{c}</code></li>)}</ul>
     <button type="button" onClick={()=>void navigator.clipboard?.writeText(codes.join('\n')).then(()=>setNotice('Recovery codes copied.'))}>Copy codes</button>{' '}
     <button type="button" onClick={()=>setCodes(null)}>I saved them — hide</button>
    </div>:null}
   <form className="cx-setup-inline" noValidate onSubmit={e=>{
     e.preventDefault()
     if(!/^[0-9]{6}$/.test(code)){setCodeError('Enter the current 6-digit code from your authenticator app.');return}
     if(!window.confirm('Make new recovery codes? Your old recovery codes will stop working.'))return
     void run(async()=>{
      const r=await api<{recovery_codes:string[];recovery_codes_left:number}>('/auth/mfa/recovery/regenerate','POST',{code})
      setCodes(r.recovery_codes);setCode('');setCodeError('')
      setNotice('New recovery codes made. Save them now — they are shown only once.')
      await load()
     })}}>
    <Field label="Current authenticator code" required error={codeError||undefined}>
     <input className="cx-input-xs" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6}
      required aria-invalid={!!codeError} value={code}
      onChange={e=>{setCode(e.target.value.replace(/\D/g,''));setCodeError('')}}/></Field>
    <button className="cx-setup-primary" type="submit" disabled={busy}>{busy?'Making…':'Make new recovery codes'}</button>
   </form>
  </Section>
  <Section title="Your sign-in sessions" blurb={data?`Sessions end after ${data.idle_timeout_hours} hours idle or ${data.absolute_timeout_days} days, whichever comes first. Revoke any session you do not recognise.`:'Sessions you are signed in with.'}>
   {data===null?<LoadingState label="Loading sessions…" variant="skeleton" rows={3}/>
    :data.items.length===0?<EmptyState title="No active sessions">You are not signed in anywhere else.</EmptyState>
    :<><ul className="cx-setup-list">{data.items.map(session=><li key={session.id}>
        <strong><MonitorSmartphone size={15} aria-hidden="true"/> {session.current?'This session':'Another session'}{session.expired?' · Expired':''}</strong>
        <span>{session.user_agent||'Unknown device'}{session.ip?` · ${session.ip}`:''}</span>
        <span>Signed in {when(session.created_at)} · last seen {when(session.last_seen_at)} · ends {when(session.expires_at)}</span>
        <span className="cx-setup-row-actions">
         <button type="button" className="cx-danger-action" disabled={busy}
          onClick={()=>{if(!window.confirm(session.current?'Revoke this session? You will be signed out here.':'Revoke this session? That device will be signed out.'))return
           void run(async()=>{await api(`/auth/sessions/${session.id}`,'DELETE');setNotice('Session revoked.');await load()})}}>
          Revoke</button></span>
       </li>)}</ul>
      <div className="cx-setup-row-actions">
       <button type="button" disabled={busy} onClick={()=>{if(!window.confirm('Sign out everywhere else? Only this session stays signed in.'))return
        void run(async()=>{await api('/auth/sessions/revoke-others','POST',{});setNotice('Other sessions revoked.');await load()})}}>
        Sign out everywhere else</button>
      </div></>}
  </Section>
 </>
}
