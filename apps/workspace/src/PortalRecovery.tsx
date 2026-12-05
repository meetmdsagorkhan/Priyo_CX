import {useEffect,useState} from 'react'
import {CheckCircle2,KeyRound,LogIn,Mail} from 'lucide-react'
import {api} from './types'
import {validateRecovery,validateReset} from './inc28Validation'
import './zoho-inc28.css'

/** Increment 28 — customer password recovery for the portal.
 *
 * Replaces the native `/#password_reset` link with Priyo's own
 * flow. The request screen always answers the same way, whether or
 * not an account exists for the address — the bridge never confirms
 * or denies an account. Live, native Zammad sends its own reset
 * mail; until a live mail provider lands, the bridge sends a
 * test-fake link (see increment-28/README.md) that opens the reset
 * screen below.
 *
 * Two screens: ask for the link (email), then — when mounted with a
 * `token` from `#portal?reset=…` — choose a new password. A reset
 * the bridge cannot finish in Zammad yet says so plainly and points
 * at the sign-in page's own reset link instead of pretending.
 */
export default function PortalRecovery({token}:{token?:string|null}){
 const [email,setEmail]=useState('')
 const [password,setPassword]=useState('')
 const [confirm,setConfirm]=useState('')
 const [error,setError]=useState('')
 const [busy,setBusy]=useState(false)
 const [requested,setRequested]=useState(false)
 const [completed,setCompleted]=useState(false)
 useEffect(()=>{setError('')},[token])
 async function requestLink(){
  const problem=validateRecovery(email)
  if(problem){setError(problem);return}
  if(busy)return
  setBusy(true)
  setError('')
  try{
   await api<{status:string;message:string}>('/portal/recover','POST',{email:email.trim()})
   setRequested(true)
  }catch(e){setError((e as Error).message)}
  finally{setBusy(false)}
 }
 async function reset(){
  const problem=validateReset({password,confirm})
  if(problem){setError(problem);return}
  if(busy||!token)return
  setBusy(true)
  setError('')
  try{
   await api<{status:string;message:string}>('/portal/recover/reset','POST',{token,password})
   setCompleted(true)
  }catch(e){setError((e as Error).message)}
  finally{setBusy(false)}
 }
 if(token){
  if(completed){
   return <section className="inc28-portal" aria-label="Password reset">
    <h2>Password reset</h2>
    <p className="inc28-portal-ok" role="status"><CheckCircle2 size={16}/> Your password has been reset.</p>
    <a className="desk-primary" href="/"><LogIn size={16}/> Sign in with your new password</a>
   </section>
  }
  return <section className="inc28-portal" aria-label="Choose a new password">
   <h2><KeyRound size={18}/> Choose a new password</h2>
   <p>This link works for 1 hour and can be used once.</p>
   <form onSubmit={e=>{e.preventDefault();void reset()}}>
    <label>New password<input type="password" value={password} maxLength={200} autoComplete="new-password" disabled={busy} onChange={e=>setPassword(e.target.value)}/><small>At least 10 characters, with a letter and a number.</small></label>
    <label>Repeat new password<input type="password" value={confirm} maxLength={200} autoComplete="new-password" disabled={busy} onChange={e=>setConfirm(e.target.value)}/></label>
    {error&&<p className="desk-error" role="alert">{error}</p>}
    <button type="submit" className="desk-primary" disabled={busy}>{busy?'Resetting your password…':'Reset password'}</button>
   </form>
   <p><a href="/">Back to sign in</a></p>
  </section>
 }
 if(requested){
  return <section className="inc28-portal" aria-label="Reset link sent">
   <h2>Check your email</h2>
   <p className="inc28-portal-ok" role="status"><Mail size={16}/> If an account exists for {email}, a password reset link has been sent.</p>
   <p>The link works for 1 hour. Nothing arrived? Check your spam folder, then ask again.</p>
   <a className="desk-primary" href="/"><LogIn size={16}/> Back to sign in</a>
  </section>
 }
 return <section className="inc28-portal" aria-label="Reset your password">
  <h2><KeyRound size={18}/> Reset your password</h2>
  <p>Enter the email address for your Priyo Support account and a reset link will be sent to it.</p>
  <form onSubmit={e=>{e.preventDefault();void requestLink()}}>
   <label>Email address<input type="email" value={email} maxLength={254} autoComplete="email" disabled={busy} onChange={e=>setEmail(e.target.value)}/></label>
   {error&&<p className="desk-error" role="alert">{error}</p>}
   <button type="submit" className="desk-primary" disabled={busy}>{busy?'Sending…':'Send reset link'}</button>
  </form>
  <p><a href="/">Back to sign in</a></p>
 </section>
}
